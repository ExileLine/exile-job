# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:44:00
# @Author  : yangyuexiong
# @File    : test_credentials.py

"""项目加密凭据加解密、执行期注入防泄漏与删除引用保护测试。"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.crypto import decrypt_secret, encrypt_secret, extract_secret_keys, mask_secret_preview, redact_secret_values, resolve_secret_placeholders
from app.core.enums import ConcurrencyPolicy, CredentialType, ExecutorType, MisfirePolicy, RetryBackoff, RunStatus, TriggerSource, TriggerType
from app.db import session as db_session
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.projects.credential import Credential
from app.models.projects.project import Project
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.scheduler.dispatcher import LocalAsyncDispatcher

ROOT = Path(__file__).resolve().parents[2]


def test_crypto_roundtrip_placeholder_and_redaction():
    """验证 Fernet 加密解密、占位符解析与明文日志脱敏均正确工作。"""
    secret = "sk-live-9876543210-secret"
    cipher = encrypt_secret(secret)
    assert cipher.startswith("v1:")
    assert secret not in cipher
    assert decrypt_secret(cipher) == secret
    assert mask_secret_preview(secret) == "sk****et"
    assert mask_secret_preview("123456") == "******"

    config = {
        "headers": {
            "Authorization": "Bearer {{secret.erp_token}}",
        },
        "nested": ["prefix-{{secret.erp_token}}-suffix"],
    }
    assert extract_secret_keys(config) == {"erp_token"}
    resolved, injected = resolve_secret_placeholders(config, {"erp_token": secret})
    assert resolved["headers"]["Authorization"] == f"Bearer {secret}"
    assert secret in injected
    assert secret not in redact_secret_values(f"echoed back: {secret}", injected)


@pytest.fixture
def isolated_cred_db(tmp_path):
    """创建隔离 SQLite 数据库用于测试凭据执行期注入。"""
    db_file = tmp_path / "cred_test.db"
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
    yield test_engine
    asyncio.run(test_engine.dispose())
    db_session.engine = old_engine
    db_session.AsyncSessionLocal = old_factory


def test_dispatcher_injects_secret_and_redacts_run_logs(isolated_cred_db):
    """验证执行池在运行时注入凭据明文，同时从日志和结果摘要中彻底抹除明文。"""
    del isolated_cred_db
    plain_secret = "ultra-secret-value-xyz999"

    async def run() -> None:
        """创建含凭据引用的 echo_task 并验证日志和摘要无明文泄漏。"""
        async with db_session.AsyncSessionLocal() as db:
            project = Project(code="sec-proj", name="安全项目")
            db.add(project)
            await db.flush()

            cred = Credential(
                project_id=project.id,
                key="api_key",
                name="接口密钥",
                secret_type=CredentialType.API_TOKEN.value,
                encrypted_value=encrypt_secret(plain_secret),
                masked_preview=mask_secret_preview(plain_secret),
            )
            db.add(cred)

            job = Job(
                project_id=project.id,
                job_key="secret-echo",
                name="含凭据回显任务",
                enabled=True,
                trigger_type=TriggerType.manual.value,
                trigger_config={},
                timezone="Asia/Shanghai",
                executor_type=ExecutorType.BUILTIN.value,
                executor_config={
                    "handler_name": "echo_task",
                    "kwargs": {
                        "message": "token={{secret.api_key}}",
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
            db.add(job)
            await db.flush()

            job_run = JobRun(
                run_id="run-secret-1",
                project_id=project.id,
                job_id=job.id,
                job_key_snapshot=job.job_key,
                job_name_snapshot=job.name,
                job_version=1,
                trigger_source=TriggerSource.MANUAL.value,
                executor_type=job.executor_type,
                executor_config_snapshot=job.executor_config,
                run_status=RunStatus.QUEUED.value,
                attempt=1,
                max_retries=0,
                scheduled_time=shanghai_now(naive=True),
            )
            db.add(job_run)
            await db.commit()

        dispatcher = LocalAsyncDispatcher(node_id="test-node")
        dispatcher.dispatch("run-secret-1")
        await dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            done_run = (await db.execute(select(JobRun).where(JobRun.run_id == "run-secret-1"))).scalars().first()
            assert done_run is not None
            assert done_run.run_status == RunStatus.SUCCEEDED.value
            assert plain_secret not in (done_run.result_summary or "")
            assert "***" in (done_run.result_summary or "")

            logs = (await db.execute(select(JobRunLog).where(JobRunLog.run_id == "run-secret-1"))).scalars().all()
            joined = "\n".join(item.content for item in logs)
            assert plain_secret not in joined
            assert "***" in joined

    asyncio.run(run())
