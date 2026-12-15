# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:44:00
# @Author  : yangyuexiong
# @File    : test_phase2_features.py

"""Phase 2 API 集成测试（凭据 CRUD/引用保护、告警管理、SSE 日志流、总览统计与历史数据清理）。"""

import asyncio
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.enums import LoginType, RunStatus, SystemRole, TriggerSource
from app.db import session as db_session
from app.executors.builtin_executor import cleanup_history_task
from app.main import create_app, project_config
from app.models.base import shanghai_now
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.models.system.admin import Admin
from app.scheduler.engine import scheduler_engine

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def phase2_client(tmp_path, monkeypatch):
    """创建包含超级管理员的 Phase 2 隔离测试客户端。"""
    db_file = tmp_path / "phase2_api.db"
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

    async def seed_admin() -> None:
        """创建超级管理员账号。"""
        async with db_session.AsyncSessionLocal() as db:
            admin = Admin(
                username="admin",
                password="",
                nickname="管理员",
                role=SystemRole.SUPER_ADMIN.value,
                login_type=LoginType.many.value,
                is_tourist=1,
                status=1,
            )
            await admin.set_password("AdminPass123!")
            db.add(admin)
            await db.commit()

    asyncio.run(seed_admin())
    monkeypatch.setattr(project_config, "REDIS_ENABLED", False)
    monkeypatch.setattr(project_config, "SCHEDULER_ENABLED", False)

    app = create_app()
    with TestClient(app) as client:
        yield client

    asyncio.run(scheduler_engine.dispatcher.shutdown(wait=False))
    asyncio.run(test_engine.dispose())
    db_session.engine = old_engine
    db_session.AsyncSessionLocal = old_factory


def test_credentials_alerts_sse_dashboard_and_cleanup(phase2_client: TestClient):
    """端到端验证凭据引用保护、告警规则 CRUD、SSE 日志流、总览指标和过期记录清理。"""
    login_resp = phase2_client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "AdminPass123!",
        },
    )
    assert login_resp.status_code == 200
    headers = {
        "Authorization": f"Bearer {login_resp.json()['data']['access_token']}",
    }

    # 1. 创建项目与凭据
    proj_id = phase2_client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "code": "ops",
            "name": "运维项目",
        },
    ).json()["data"]["id"]

    cred_resp = phase2_client.post(
        "/api/v1/credentials",
        headers=headers,
        json={
            "project_id": proj_id,
            "key": "hook_token",
            "name": "Webhook 令牌",
            "secret_type": "api_token",
            "value": "secret-token-value-8888",
        },
    )
    assert cred_resp.status_code == 201
    cred_data = cred_resp.json()["data"]
    cred_id = cred_data["id"]
    assert cred_data["placeholder"] == "{{secret.hook_token}}"
    assert "secret-token-value-8888" not in str(cred_data)

    # 2. 创建引用该凭据的任务，校验引用计数与删除保护
    job_resp = phase2_client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "project_id": proj_id,
            "job_key": "ops-echo",
            "name": "带凭据任务",
            "trigger_type": "cron",
            "trigger_config": {
                "expression": "0 * * * *",
            },
            "executor_type": "builtin",
            "executor_config": {
                "handler_name": "echo_task",
                "kwargs": {
                    "message": "ping-{{secret.hook_token}}",
                },
            },
        },
    )
    assert job_resp.status_code == 201
    job_id = job_resp.json()["data"]["id"]

    cred_detail = phase2_client.get(f"/api/v1/credentials/{cred_id}", headers=headers).json()["data"]
    assert cred_detail["reference_count"] == 1
    assert phase2_client.delete(f"/api/v1/credentials/{cred_id}", headers=headers).status_code == 400

    # 3. 告警渠道与规则 CRUD
    ch_resp = phase2_client.post(
        "/api/v1/alert-channels",
        headers=headers,
        json={
            "project_id": proj_id,
            "name": "运维飞书群",
            "channel_type": "feishu",
            "config": {
                "url": "https://open.feishu.cn/open-apis/bot/v2/hook/secret-key",
            },
        },
    )
    assert ch_resp.status_code == 201
    ch_id = ch_resp.json()["data"]["id"]
    assert "secret-key" not in str(ch_resp.json()["data"])

    rule_resp = phase2_client.post(
        "/api/v1/alert-rules",
        headers=headers,
        json={
            "project_id": proj_id,
            "job_id": job_id,
            "name": "失败立即通知",
            "events": ["run_failed", "run_timed_out"],
            "consecutive_failures": 1,
            "cooldown_seconds": 60,
            "channel_ids": [ch_id],
        },
    )
    assert rule_resp.status_code == 201
    # 渠道被规则绑定时不能直接删除
    assert phase2_client.delete(f"/api/v1/alert-channels/{ch_id}", headers=headers).status_code == 400

    # 4. 手动触发并验证 SSE 实时日志流与总览统计
    trig_resp = phase2_client.post(f"/api/v1/jobs/{job_id}/trigger", headers=headers, json={})
    assert trig_resp.status_code == 201
    run_id = trig_resp.json()["data"]["run_id"]

    for _ in range(30):
        status = phase2_client.get(f"/api/v1/runs/{run_id}", headers=headers).json()["data"]["run_status"]
        if status == "succeeded":
            break
        time.sleep(0.05)

    sse_resp = phase2_client.get(f"/api/v1/runs/{run_id}/logs/stream?after_seq=0", headers=headers)
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert "event: log" in sse_resp.text
    assert "event: status" in sse_resp.text
    assert "secret-token-value-8888" not in sse_resp.text

    dash_resp = phase2_client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash_resp.status_code == 200
    dash = dash_resp.json()["data"]
    assert dash["project_count"] == 1
    assert dash["job_total"] == 1
    assert dash["today_succeeded"] == 1
    assert dash["today_success_rate"] == 100.0
    assert len(dash["upcoming_jobs"]) == 1

    # 5. 验证内置 cleanup_history_task 清理过期数据而不影响新数据
    async def seed_old_data_and_cleanup() -> dict:
        """插入 60 天前的历史执行和日志并调用清理任务。"""
        old_time = shanghai_now(naive=True) - timedelta(days=60)
        async with db_session.AsyncSessionLocal() as db:
            old_run = JobRun(
                run_id="old-run-60d",
                project_id=proj_id,
                job_id=job_id,
                job_key_snapshot="ops-echo",
                job_name_snapshot="带凭据任务",
                job_version=1,
                trigger_source=TriggerSource.MANUAL.value,
                executor_type="builtin",
                executor_config_snapshot={},
                run_status=RunStatus.SUCCEEDED.value,
                attempt=1,
                max_retries=0,
                scheduled_time=old_time,
                create_time=old_time,
            )
            db.add(old_run)
            db.add(
                JobRunLog(
                    run_id="old-run-60d",
                    seq=1,
                    stream="stdout",
                    content="old log",
                    logged_at=old_time,
                ),
            )
            await db.commit()

        result = await cleanup_history_task(run_days=30, log_days=14, delivery_days=30)
        async with db_session.AsyncSessionLocal() as db:
            remaining = (await db.execute(select(JobRun.run_id))).scalars().all()
            assert "old-run-60d" not in remaining
            assert run_id in remaining
        return result

    cleanup_res = asyncio.run(seed_old_data_and_cleanup())
    assert cleanup_res["deleted_runs"] == 1
    assert cleanup_res["deleted_logs"] == 1
