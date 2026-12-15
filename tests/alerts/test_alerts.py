# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:44:00
# @Author  : yangyuexiong
# @File    : test_alerts.py

"""告警载荷格式、连续失败阈值、冷却防风暴与恢复告警单元测试。"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.crypto import encrypt_secret
from app.core.enums import (
    AlertChannelType,
    AlertDeliveryStatus,
    AlertEventType,
    ConcurrencyPolicy,
    ExecutorType,
    MisfirePolicy,
    RetryBackoff,
    RunStatus,
    TriggerSource,
    TriggerType,
)
from app.db import session as db_session
from app.models.alerts.alert_channel import AlertChannel
from app.models.alerts.alert_delivery import AlertDelivery
from app.models.alerts.alert_rule import AlertRule
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.projects.project import Project
from app.models.runs.job_run import JobRun
from app.services.alerts.alert_service import evaluate_and_dispatch_alerts
from app.services.alerts.notifier import build_channel_request

ROOT = Path(__file__).resolve().parents[2]


def test_alert_channel_request_builders():
    """验证飞书、钉钉、企微与通用 Webhook 四种渠道均生成预期签名与消息结构。"""
    base_payload = {
        "event_type": "run_failed",
        "job_key": "sync-order",
    }

    url, _headers, body = build_channel_request(
        AlertChannelType.FEISHU,
        {
            "url": "https://open.feishu.cn/hook/abc",
            "secret": "feishu-sec",
        },
        title="告警标题",
        message="失败详情",
        payload=base_payload,
    )
    assert url == "https://open.feishu.cn/hook/abc"
    assert body["msg_type"] == "text"
    assert "sign" in body and "timestamp" in body

    dt_url, _dt_headers, dt_body = build_channel_request(
        AlertChannelType.DINGTALK,
        {
            "url": "https://oapi.dingtalk.com/robot/send?access_token=abc",
            "secret": "ding-sec",
        },
        title="告警标题",
        message="失败详情",
        payload=base_payload,
    )
    assert "timestamp=" in dt_url and "sign=" in dt_url
    assert dt_body["msgtype"] == "text"

    wc_url, _wc_headers, wc_body = build_channel_request(
        AlertChannelType.WECOM,
        {
            "url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc",
        },
        title="告警标题",
        message="失败详情",
        payload=base_payload,
    )
    assert wc_url.startswith("https://qyapi.weixin.qq.com")
    assert wc_body["msgtype"] == "text"

    wh_url, wh_headers, wh_body = build_channel_request(
        AlertChannelType.WEBHOOK,
        {
            "url": "https://hooks.example.com/alert",
            "secret": "wh-secret",
        },
        title="告警标题",
        message="失败详情",
        payload=base_payload,
    )
    assert wh_url == "https://hooks.example.com/alert"
    assert "X-Exile-Signature" in wh_headers
    assert wh_body["job_key"] == "sync-order"


@pytest.fixture
def isolated_alert_db(tmp_path):
    """创建隔离 SQLite 数据库用于测试告警规则评估。"""
    db_file = tmp_path / "alert_test.db"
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


def test_consecutive_failures_cooldown_suppression_and_recovery(isolated_alert_db):
    """验证连续失败阈值过滤、冷却防风暴抑制(SUPPRESSED)以及任务恢复(RUN_RECOVERED)通知。"""
    del isolated_alert_db
    sent_requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """记录所有发出的告警请求并返回 200。"""
        sent_requests.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)

    async def run() -> None:
        """依次写入失败1、失败2、失败3、成功恢复并验证告警投递状态。"""
        async with db_session.AsyncSessionLocal() as db:
            project = Project(code="alert-proj", name="告警测试项目")
            db.add(project)
            await db.flush()

            channel = AlertChannel(
                project_id=project.id,
                name="测试 Webhook",
                channel_type=AlertChannelType.WEBHOOK.value,
                config_encrypted=encrypt_secret(
                    json.dumps(
                        {
                            "url": "https://hooks.example.com/notify",
                        },
                    ),
                ),
                config_preview={
                    "url": "https://hooks.example.com/***",
                },
                enabled=True,
            )
            db.add(channel)
            await db.flush()

            job = Job(
                project_id=project.id,
                job_key="billing-job",
                name="账单对账任务",
                enabled=True,
                trigger_type=TriggerType.manual.value,
                trigger_config={},
                timezone="Asia/Shanghai",
                executor_type=ExecutorType.BUILTIN.value,
                executor_config={
                    "handler_name": "echo_task",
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

            rule = AlertRule(
                project_id=project.id,
                job_id=job.id,
                name="连续失败2次告警",
                events=[AlertEventType.RUN_FAILED.value, AlertEventType.RUN_RECOVERED.value],
                consecutive_failures=2,
                cooldown_seconds=300,
                channel_ids=[channel.id],
                enabled=True,
            )
            db.add(rule)
            await db.commit()
            project_id, job_id = project.id, job.id

        async def add_run(rid: str, status: RunStatus) -> None:
            """写入一条指定终态的执行实例。"""
            async with db_session.AsyncSessionLocal() as db:
                db.add(
                    JobRun(
                        run_id=rid,
                        project_id=project_id,
                        job_id=job_id,
                        job_key_snapshot="billing-job",
                        job_name_snapshot="账单对账任务",
                        job_version=1,
                        trigger_source=TriggerSource.MANUAL.value,
                        executor_type=ExecutorType.BUILTIN.value,
                        executor_config_snapshot={},
                        run_status=status.value,
                        attempt=1,
                        max_retries=0,
                        scheduled_time=shanghai_now(naive=True),
                        error_message="boom" if status == RunStatus.FAILED else None,
                    ),
                )
                await db.commit()

        # 第 1 次失败：未达 consecutive_failures=2，不发告警
        await add_run("r-fail-1", RunStatus.FAILED)
        assert await evaluate_and_dispatch_alerts("r-fail-1", transport=transport) == 0

        # 第 2 次失败：达到阈值，发出第 1 条真实告警
        await add_run("r-fail-2", RunStatus.FAILED)
        assert await evaluate_and_dispatch_alerts("r-fail-2", transport=transport) == 1

        # 第 3 次失败：在 300s 冷却期内，应记为 SUPPRESSED 而不重复轰炸
        await add_run("r-fail-3", RunStatus.FAILED)
        assert await evaluate_and_dispatch_alerts("r-fail-3", transport=transport) == 0

        # 随后执行成功且前一次状态为 FAILED -> 立即发出恢复告警（不受失败冷却阻塞）
        await add_run("r-ok-4", RunStatus.SUCCEEDED)
        assert await evaluate_and_dispatch_alerts("r-ok-4", previous_job_status=RunStatus.FAILED.value, transport=transport) == 1

        assert len(sent_requests) == 2
        assert sent_requests[0]["event_type"] == AlertEventType.RUN_FAILED.value
        assert sent_requests[1]["event_type"] == AlertEventType.RUN_RECOVERED.value

        async with db_session.AsyncSessionLocal() as db:
            deliveries = (await db.execute(select(AlertDelivery).order_by(AlertDelivery.id.asc()))).scalars().all()
            assert [d.delivery_status for d in deliveries] == [
                AlertDeliveryStatus.SENT.value,
                AlertDeliveryStatus.SUPPRESSED.value,
                AlertDeliveryStatus.SENT.value,
            ]

    asyncio.run(run())
