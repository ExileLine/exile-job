# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:10:00
# @Author  : yangyuexiong
# @File    : test_platform_flow.py

"""定时任务管理平台端到端 API 集成测试（无 Redis SQLite 离线模式）。"""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.enums import LoginType, SystemRole
from app.db import session as db_session
from app.main import create_app, project_config
from app.models.system.admin import Admin
from app.scheduler.engine import scheduler_engine

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(tmp_path, monkeypatch):
    """创建已迁移且包含初始超级管理员账号的独立测试客户端。"""
    db_file = tmp_path / "api_flow.db"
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
        """写入测试超级管理员账号。"""
        async with db_session.AsyncSessionLocal() as db:
            admin = Admin(
                username="rootadmin",
                password="",
                nickname="系统管理员",
                role=SystemRole.SUPER_ADMIN.value,
                login_type=LoginType.single.value,
                is_tourist=1,
                status=1,
            )
            await admin.set_password("RootPass123!")
            db.add(admin)
            await db.commit()

    asyncio.run(seed_admin())

    monkeypatch.setattr(project_config, "REDIS_ENABLED", False)
    monkeypatch.setattr(project_config, "SCHEDULER_ENABLED", False)
    monkeypatch.setattr(project_config, "DEBUG", True)

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    asyncio.run(scheduler_engine.dispatcher.shutdown(wait=False))
    asyncio.run(test_engine.dispose())
    db_session.engine = old_engine
    db_session.AsyncSessionLocal = old_factory


def _auth_headers(token: str) -> dict[str, str]:
    """构建标准 Bearer 认证请求头。"""
    return {
        "Authorization": f"Bearer {token}",
    }


def test_end_to_end_auth_rbac_job_run_and_audit(client: TestClient):
    """端到端覆盖登录互踢、令牌刷新、RBAC 权限隔离、任务乐观锁、手动触发、日志拉取与审计记录。"""
    # 1. 就绪探针
    ready_resp = client.get("/api/v1/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json()["data"]["status"] == "ready"
    assert ready_resp.json()["data"]["redis"] == "disabled"

    # 2. 登录 + 单端互踢 + 令牌刷新
    login1 = client.post(
        "/api/v1/auth/login",
        json={
            "username": "rootadmin",
            "password": "RootPass123!",
        },
    )
    assert login1.status_code == 200
    token1 = login1.json()["data"]["access_token"]

    login2 = client.post(
        "/api/v1/auth/login",
        json={
            "username": "rootadmin",
            "password": "RootPass123!",
        },
    )
    assert login2.status_code == 200
    token2 = login2.json()["data"]["access_token"]
    refresh2 = login2.json()["data"]["refresh_token"]

    # 单端登录模式下旧 token1 应已失效
    assert client.get("/api/v1/auth/me", headers=_auth_headers(token1)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_auth_headers(token2)).status_code == 200

    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        json={
            "refresh_token": refresh2,
        },
    )
    assert refresh_resp.status_code == 200
    admin_token = refresh_resp.json()["data"]["access_token"]
    assert client.get("/api/v1/auth/me", headers=_auth_headers(token2)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_auth_headers(admin_token)).status_code == 200

    # 3. 管理员创建普通用户 + 项目 + 成员授权（viewer 无法创建任务）
    create_user_resp = client.post(
        "/api/v1/system/users",
        headers=_auth_headers(admin_token),
        json={
            "username": "viewer01",
            "password": "ViewerPass123!",
            "nickname": "只读成员",
            "role": "member",
            "login_type": "many",
        },
    )
    assert create_user_resp.status_code == 201
    viewer_id = create_user_resp.json()["data"]["id"]

    proj_resp = client.post(
        "/api/v1/projects",
        headers=_auth_headers(admin_token),
        json={
            "code": "core-jobs",
            "name": "核心调度项目",
            "description": "测试项目",
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["data"]["id"]

    add_member_resp = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=_auth_headers(admin_token),
        json={
            "user_id": viewer_id,
            "role": "viewer",
        },
    )
    assert add_member_resp.status_code == 201

    viewer_login = client.post(
        "/api/v1/auth/login",
        json={
            "username": "viewer01",
            "password": "ViewerPass123!",
        },
    )
    viewer_token = viewer_login.json()["data"]["access_token"]

    # viewer 访问系统管理接口应返回 403
    assert client.get("/api/v1/system/users", headers=_auth_headers(viewer_token)).status_code == 403
    # viewer 可以查看项目列表但不能创建任务
    assert client.get("/api/v1/projects", headers=_auth_headers(viewer_token)).status_code == 200
    forbidden_job_create = client.post(
        "/api/v1/jobs",
        headers=_auth_headers(viewer_token),
        json={
            "project_id": project_id,
            "job_key": "forbidden-job",
            "name": "越权任务",
            "trigger_type": "manual",
            "executor_type": "builtin",
            "executor_config": {
                "handler_name": "echo_task",
            },
        },
    )
    assert forbidden_job_create.status_code == 403

    # 4. 预览 Cron 与查询内置处理器
    preview_resp = client.post(
        "/api/v1/jobs/preview-schedule",
        headers=_auth_headers(admin_token),
        json={
            "trigger_type": "cron",
            "trigger_config": {
                "expression": "*/10 * * * *",
            },
            "timezone": "Asia/Shanghai",
            "count": 3,
        },
    )
    assert preview_resp.status_code == 200
    assert len(preview_resp.json()["data"]["fire_times"]) == 3

    handlers_resp = client.get("/api/v1/jobs/builtin-handlers", headers=_auth_headers(admin_token))
    assert handlers_resp.status_code == 200
    assert any(item["name"] == "echo_task" for item in handlers_resp.json()["data"])

    # 5. 创建任务（验证返回中敏感参数脱敏）、测试乐观锁 409、启停
    create_job_resp = client.post(
        "/api/v1/jobs",
        headers=_auth_headers(admin_token),
        json={
            "project_id": project_id,
            "job_key": "echo-sync",
            "name": "回显同步任务",
            "tags": ["core", "demo"],
            "enabled": True,
            "trigger_type": "cron",
            "trigger_config": {
                "expression": "*/5 * * * *",
            },
            "executor_type": "builtin",
            "executor_config": {
                "handler_name": "echo_task",
                "kwargs": {
                    "message": "hello",
                    "api_token": "plain-secret-123",
                },
            },
        },
    )
    assert create_job_resp.status_code == 201
    job_data = create_job_resp.json()["data"]
    job_id = job_data["id"]
    assert job_data["version"] == 1
    assert job_data["next_run_time"] is not None
    assert job_data["executor_config"]["kwargs"]["api_token"] == "***"

    # 有活跃任务时不能删除项目
    assert client.delete(f"/api/v1/projects/{project_id}", headers=_auth_headers(admin_token)).status_code == 400

    # 使用正确 version 更新 -> version 变为 2
    update_ok = client.put(
        f"/api/v1/jobs/{job_id}",
        headers=_auth_headers(admin_token),
        json={
            "version": 1,
            "name": "回显同步任务-v2",
        },
    )
    assert update_ok.status_code == 200
    assert update_ok.json()["data"]["version"] == 2

    # 使用过期 version=1 更新 -> 409 版本冲突
    update_conflict = client.put(
        f"/api/v1/jobs/{job_id}",
        headers=_auth_headers(admin_token),
        json={
            "version": 1,
            "name": "冲突更新",
        },
    )
    assert update_conflict.status_code == 409
    assert update_conflict.json()["code"] == 10008
    assert update_conflict.json()["data"]["current_version"] == 2

    # 停用与启用
    disable_resp = client.post(f"/api/v1/jobs/{job_id}/disable", headers=_auth_headers(admin_token))
    assert disable_resp.status_code == 200
    assert disable_resp.json()["data"]["enabled"] is False
    assert disable_resp.json()["data"]["next_run_time"] is None

    enable_resp = client.post(f"/api/v1/jobs/{job_id}/enable", headers=_auth_headers(admin_token))
    assert enable_resp.status_code == 200
    assert enable_resp.json()["data"]["enabled"] is True
    assert enable_resp.json()["data"]["next_run_time"] is not None

    # 6. 手动触发任务 + 轮询结果 + 增量日志拉取 + 手动重试
    trigger_resp = client.post(
        f"/api/v1/jobs/{job_id}/trigger",
        headers=_auth_headers(admin_token),
        json={
            "executor_config_override": {
                "kwargs": {
                    "message": "manual-run-ok",
                },
            },
        },
    )
    assert trigger_resp.status_code == 201
    run_id = trigger_resp.json()["data"]["run_id"]

    # 等待本地异步执行完成
    run_detail = None
    for _ in range(30):
        resp = client.get(f"/api/v1/runs/{run_id}", headers=_auth_headers(admin_token))
        assert resp.status_code == 200
        run_detail = resp.json()["data"]
        if run_detail["run_status"] == "succeeded":
            break
        time.sleep(0.05)
    assert run_detail is not None and run_detail["run_status"] == "succeeded"

    logs_resp = client.get(f"/api/v1/runs/{run_id}/logs?after_seq=0", headers=_auth_headers(admin_token))
    assert logs_resp.status_code == 200
    logs_data = logs_resp.json()["data"]
    assert logs_data["is_terminal"] is True
    assert logs_data["next_seq"] >= 1
    assert any("manual-run-ok" in item["content"] for item in logs_data["items"])

    # 手动重试关联 parent_run_id
    retry_resp = client.post(f"/api/v1/runs/{run_id}/retry", headers=_auth_headers(admin_token))
    assert retry_resp.status_code == 201
    retry_data = retry_resp.json()["data"]
    assert retry_data["parent_run_id"] == run_id
    assert retry_data["attempt"] == 2

    # 7. 审计日志与登出
    audit_resp = client.get("/api/v1/system/audit-logs", headers=_auth_headers(admin_token))
    assert audit_resp.status_code == 200
    assert audit_resp.json()["data"]["total"] >= 5

    nodes_resp = client.get("/api/v1/system/nodes", headers=_auth_headers(admin_token))
    assert nodes_resp.status_code == 200

    logout_resp = client.post("/api/v1/auth/logout", headers=_auth_headers(admin_token))
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth_headers(admin_token)).status_code == 401
