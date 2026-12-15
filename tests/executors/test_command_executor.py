# -*- coding: utf-8 -*-
# @Time    : 2026-12-16 00:25:00
# @Author  : yangyuexiong
# @File    : test_command_executor.py

"""命令与脚本执行器单元测试（流式日志、退出码、超时强杀、白名单安全与凭据环境变量脱敏）。"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_config
from app.core.crypto import encrypt_secret, mask_secret_preview
from app.core.custom_exception import CustomException
from app.core.enums import ConcurrencyPolicy, CredentialType, ExecutorType, LogStreamType, MisfirePolicy, RetryBackoff, RunStatus, TriggerSource, TriggerType
from app.db import session as db_session
from app.executors.base import ExecutionContext
from app.executors.command_executor import CommandExecutor
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.projects.credential import Credential
from app.models.projects.project import Project
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.scheduler.dispatcher import LocalAsyncDispatcher

ROOT = Path(__file__).resolve().parents[2]


def _make_ctx(config: dict, logs: list[tuple[str, LogStreamType]], timeout: int = 10) -> ExecutionContext:
    """构造带内存日志记录的命令执行上下文。"""

    async def writer(message: str, stream: LogStreamType) -> None:
        """收集执行器输出日志供断言检查。"""
        logs.append((message, stream))

    return ExecutionContext(
        run_id="cmd-run-1",
        job_id=1,
        project_id=1,
        executor_config=config,
        timeout_seconds=timeout,
        attempt=1,
        log_writer=writer,
    )


def test_command_executor_runs_python_script_with_cwd_env_and_streams(tmp_path):
    """验证 CommandExecutor 正确设置 cwd/env 并实时采集 stdout、stderr 与 exit_code=0。"""
    script = tmp_path / "sample_job.py"
    script.write_text(
        "\n".join(
            [
                "import os, sys",
                "print('cwd=' + os.getcwd())",
                "print('env_ok=' + os.environ.get('JOB_TAG', ''))",
                "print('warn-line', file=sys.stderr)",
            ],
        ),
        encoding="utf-8",
    )

    logs: list[tuple[str, LogStreamType]] = []
    executor = CommandExecutor()
    ctx = _make_ctx(
        {
            "command": f"{sys.executable} -u {script.name}",
            "cwd": str(tmp_path),
            "env": {
                "JOB_TAG": "metric-sync",
                "API_TOKEN": "raw-token-hidden",
            },
        },
        logs,
    )
    result = asyncio.run(executor.execute(ctx))
    assert result.succeeded is True
    assert result.exit_code == 0

    stdout_text = "\n".join(text for text, stream in logs if stream == LogStreamType.STDOUT)
    stderr_text = "\n".join(text for text, stream in logs if stream == LogStreamType.STDERR)
    system_text = "\n".join(text for text, stream in logs if stream == LogStreamType.SYSTEM)

    assert f"cwd={tmp_path.resolve()}" in stdout_text
    assert "env_ok=metric-sync" in stdout_text
    assert "warn-line" in stderr_text
    assert "raw-token-hidden" not in system_text
    assert "***" in system_text


def test_command_executor_nonzero_exit_code_fails():
    """验证子进程返回非零退出码时标记失败并准确记录 exit_code。"""
    logs: list[tuple[str, LogStreamType]] = []
    executor = CommandExecutor()
    ctx = _make_ctx(
        {
            "command": sys.executable,
            "args": ["-c", "import sys; print('failing now'); sys.exit(42)"],
        },
        logs,
    )
    result = asyncio.run(executor.execute(ctx))
    assert result.succeeded is False
    assert result.exit_code == 42
    assert "42" in (result.error_message or "")


def test_command_executor_security_guards(tmp_path, monkeypatch):
    """验证目录白名单、禁用开关与禁止 shell 模式的安全校验均生效。"""
    settings = get_config()
    executor = CommandExecutor()
    allowed_dir = tmp_path / "allowed"
    blocked_dir = tmp_path / "blocked"
    allowed_dir.mkdir()
    blocked_dir.mkdir()

    # 默认禁止 use_shell=True
    with pytest.raises(CustomException) as exc_shell:
        executor.validate_config(
            {
                "command": "echo hi | cat",
                "use_shell": True,
            },
        )
    assert exc_shell.value.status_code == 403

    # 配置目录白名单后拦截白名单之外的 cwd
    monkeypatch.setattr(settings, "EXECUTOR_COMMAND_ALLOWED_CWDS", [str(allowed_dir)])
    executor.validate_config(
        {
            "command": f"{sys.executable} --version",
            "cwd": str(allowed_dir),
        },
    )
    with pytest.raises(CustomException) as exc_cwd:
        executor.validate_config(
            {
                "command": f"{sys.executable} --version",
                "cwd": str(blocked_dir),
            },
        )
    assert exc_cwd.value.status_code == 403

    # 全局关闭命令执行器时拦截
    monkeypatch.setattr(settings, "EXECUTOR_COMMAND_ENABLED", False)
    with pytest.raises(CustomException) as exc_disabled:
        executor.validate_config(
            {
                "command": f"{sys.executable} --version",
                "cwd": str(allowed_dir),
            },
        )
    assert exc_disabled.value.status_code == 403


@pytest.fixture
def isolated_cmd_db(tmp_path):
    """创建隔离 SQLite 数据库用于测试 CommandExecutor 接入执行池的凭据注入与超时强杀。"""
    db_file = tmp_path / "cmd_dispatch.db"
    env = os.environ | {
        "FAST_API_ENV": "test",
        "DB_BACKEND": "sqlite",
        "SQLITE_DATABASE": str(db_file),
    }
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
    test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    old_engine = db_session.engine
    old_factory = db_session.AsyncSessionLocal
    db_session.configure_engine(test_engine)
    yield tmp_path
    asyncio.run(test_engine.dispose())
    db_session.engine = old_engine
    db_session.AsyncSessionLocal = old_factory


def test_dispatcher_command_secret_env_redaction_and_timeout(isolated_cmd_db):
    """验证执行池向子进程环境变量注入 {{secret.xxx}} 且日志脱敏，同时验证超时强杀记录 TIMED_OUT。"""
    work_dir = isolated_cmd_db
    plain_secret = "Huawei@1q2wSecret999"

    async def run() -> None:
        """分别运行凭据注入成功任务与超时强杀任务并校验数据库落盘结果。"""
        async with db_session.AsyncSessionLocal() as db:
            project = Project(code="intranet-ops", name="内网脚本项目")
            db.add(project)
            await db.flush()

            db.add(
                Credential(
                    project_id=project.id,
                    key="oms_pass",
                    name="OMS 密码",
                    secret_type=CredentialType.API_TOKEN.value,
                    encrypted_value=encrypt_secret(plain_secret),
                    masked_preview=mask_secret_preview(plain_secret),
                ),
            )

            ok_job = Job(
                project_id=project.id,
                job_key="metric-script",
                name="指标采集脚本",
                enabled=True,
                trigger_type=TriggerType.manual.value,
                trigger_config={},
                timezone="Asia/Shanghai",
                executor_type=ExecutorType.COMMAND.value,
                executor_config={
                    "command": sys.executable,
                    "args": ["-c", "import os; v = os.environ['OMS_PASS']; print('len=' + str(len(v)) + ' echo=' + v)"],
                    "cwd": str(work_dir),
                    "env": {
                        "OMS_PASS": "{{secret.oms_pass}}",
                    },
                },
                concurrency_policy=ConcurrencyPolicy.ALLOW.value,
                misfire_policy=MisfirePolicy.FIRE_ONCE.value,
                timeout_seconds=10,
                max_retries=0,
                retry_interval_seconds=5,
                retry_backoff=RetryBackoff.FIXED.value,
                version=1,
            )
            slow_job = Job(
                project_id=project.id,
                job_key="slow-script",
                name="超时脚本",
                enabled=True,
                trigger_type=TriggerType.manual.value,
                trigger_config={},
                timezone="Asia/Shanghai",
                executor_type=ExecutorType.COMMAND.value,
                executor_config={
                    "command": sys.executable,
                    "args": ["-c", "import time; time.sleep(15)"],
                    "cwd": str(work_dir),
                },
                concurrency_policy=ConcurrencyPolicy.ALLOW.value,
                misfire_policy=MisfirePolicy.FIRE_ONCE.value,
                timeout_seconds=1,
                max_retries=0,
                retry_interval_seconds=5,
                retry_backoff=RetryBackoff.FIXED.value,
                version=1,
            )
            db.add_all([ok_job, slow_job])
            await db.flush()

            db.add(
                JobRun(
                    run_id="cmd-ok-1",
                    project_id=project.id,
                    job_id=ok_job.id,
                    job_key_snapshot=ok_job.job_key,
                    job_name_snapshot=ok_job.name,
                    job_version=1,
                    trigger_source=TriggerSource.MANUAL.value,
                    executor_type=ExecutorType.COMMAND.value,
                    executor_config_snapshot=ok_job.executor_config,
                    run_status=RunStatus.QUEUED.value,
                    attempt=1,
                    max_retries=0,
                    scheduled_time=shanghai_now(naive=True),
                ),
            )
            db.add(
                JobRun(
                    run_id="cmd-timeout-1",
                    project_id=project.id,
                    job_id=slow_job.id,
                    job_key_snapshot=slow_job.job_key,
                    job_name_snapshot=slow_job.name,
                    job_version=1,
                    trigger_source=TriggerSource.MANUAL.value,
                    executor_type=ExecutorType.COMMAND.value,
                    executor_config_snapshot=slow_job.executor_config,
                    run_status=RunStatus.QUEUED.value,
                    attempt=1,
                    max_retries=0,
                    scheduled_time=shanghai_now(naive=True),
                ),
            )
            await db.commit()

        dispatcher = LocalAsyncDispatcher(node_id="intranet-worker")
        dispatcher.dispatch("cmd-ok-1")
        dispatcher.dispatch("cmd-timeout-1")
        await dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            ok_run = (await db.execute(select(JobRun).where(JobRun.run_id == "cmd-ok-1"))).scalars().first()
            assert ok_run is not None
            assert ok_run.run_status == RunStatus.SUCCEEDED.value
            assert ok_run.exit_code == 0
            assert f"len={len(plain_secret)}" in (ok_run.result_summary or "")
            assert plain_secret not in (ok_run.result_summary or "")

            ok_logs = (await db.execute(select(JobRunLog).where(JobRunLog.run_id == "cmd-ok-1"))).scalars().all()
            log_text = "\n".join(row.content for row in ok_logs)
            assert f"len={len(plain_secret)}" in log_text
            assert plain_secret not in log_text
            assert "***" in log_text

            timeout_run = (await db.execute(select(JobRun).where(JobRun.run_id == "cmd-timeout-1"))).scalars().first()
            assert timeout_run is not None
            assert timeout_run.run_status == RunStatus.TIMED_OUT.value

    asyncio.run(run())
