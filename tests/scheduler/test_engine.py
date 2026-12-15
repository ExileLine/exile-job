# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:10:00
# @Author  : yangyuexiong
# @File    : test_engine.py

"""DB 驱动调度引擎核心机制测试（防重、Misfire、并发策略、自动重试与单次任务停用）。"""

import asyncio
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.enums import ConcurrencyPolicy, ExecutorType, MisfirePolicy, RetryBackoff, RunStatus, TriggerType
from app.db import session as db_session
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.projects.project import Project
from app.models.runs.job_run import JobRun
from app.scheduler.engine import SchedulerEngine

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """为每个调度引擎测试用例创建已迁移的独立 SQLite 数据库。"""
    db_file = tmp_path / "engine_test.db"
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


async def _seed_project_and_job(**job_overrides) -> tuple[int, int]:
    """在当前隔离数据库中创建默认项目与测试任务。"""
    async with db_session.AsyncSessionLocal() as db:
        project = Project(code="p1", name="测试项目")
        db.add(project)
        await db.flush()

        defaults = {
            "project_id": project.id,
            "job_key": "job-1",
            "name": "测试任务",
            "enabled": True,
            "trigger_type": TriggerType.interval.value,
            "trigger_config": {
                "seconds": 60,
            },
            "timezone": "Asia/Shanghai",
            "executor_type": ExecutorType.BUILTIN.value,
            "executor_config": {
                "handler_name": "echo_task",
                "kwargs": {
                    "message": "ok",
                },
            },
            "concurrency_policy": ConcurrencyPolicy.FORBID.value,
            "misfire_policy": MisfirePolicy.FIRE_ONCE.value,
            "timeout_seconds": 10,
            "max_retries": 0,
            "retry_interval_seconds": 5,
            "retry_backoff": RetryBackoff.FIXED.value,
            "next_run_time": shanghai_now(naive=True) - timedelta(seconds=5),
            "version": 1,
        }
        defaults.update(job_overrides)
        job = Job(**defaults)
        db.add(job)
        await db.commit()
        return project.id, job.id


def test_due_job_execution_and_date_auto_disable(isolated_db):
    """验证到期任务正确执行落库，且一次性 date 任务触发后自动停用。"""
    del isolated_db

    async def run() -> None:
        """创建一次性 date 任务并验证执行闭环。"""
        now = shanghai_now(naive=True)
        run_at = now - timedelta(seconds=2)
        _, job_id = await _seed_project_and_job(
            job_key="once-job",
            trigger_type=TriggerType.date.value,
            trigger_config={
                "run_at": run_at.strftime("%Y-%m-%d %H:%M:%S"),
            },
            next_run_time=run_at,
        )
        engine = SchedulerEngine()
        dispatched = await engine.process_due_jobs(now=now)
        assert dispatched == 1
        await engine.dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            job = (await db.execute(select(Job).where(Job.id == job_id))).scalars().first()
            assert job is not None
            assert job.enabled is False
            assert job.next_run_time is None
            assert job.last_run_status == RunStatus.SUCCEEDED.value

            runs = (await db.execute(select(JobRun).where(JobRun.job_id == job_id))).scalars().all()
            assert len(runs) == 1
            assert runs[0].run_status == RunStatus.SUCCEEDED.value
            assert runs[0].schedule_key == f"{job_id}:{int(run_at.timestamp())}"

    asyncio.run(run())


def test_misfire_ignore_skips_missed_tick(isolated_db):
    """验证超过容忍窗口且 misfire_policy=ignore 时跳过错过调度并推进 next_run_time。"""
    del isolated_db

    async def run() -> None:
        """模拟错过 5 分钟的任务被按 ignore 策略跳过。"""
        now = shanghai_now(naive=True)
        missed_time = now - timedelta(minutes=5)
        _, job_id = await _seed_project_and_job(
            job_key="misfire-ignore",
            misfire_policy=MisfirePolicy.IGNORE.value,
            next_run_time=missed_time,
        )
        engine = SchedulerEngine()
        dispatched = await engine.process_due_jobs(now=now)
        assert dispatched == 0

        async with db_session.AsyncSessionLocal() as db:
            job = (await db.execute(select(Job).where(Job.id == job_id))).scalars().first()
            assert job is not None
            assert job.next_run_time is not None and job.next_run_time > now
            runs = (await db.execute(select(JobRun).where(JobRun.job_id == job_id))).scalars().all()
            assert len(runs) == 1
            assert runs[0].run_status == RunStatus.SKIPPED.value

    asyncio.run(run())


def test_concurrency_forbid_and_queue_policies(isolated_db):
    """验证并发策略 forbid 跳过冲突触发，queue 排队等待前序完成后自动拉起。"""
    del isolated_db

    async def run() -> None:
        """分别测试 forbid 与 queue 两种并发阻塞策略。"""
        now = shanghai_now(naive=True)
        _, forbid_job_id = await _seed_project_and_job(
            job_key="forbid-job",
            concurrency_policy=ConcurrencyPolicy.FORBID.value,
            executor_config={
                "handler_name": "echo_task",
                "kwargs": {
                    "delay_seconds": 0.3,
                },
            },
            next_run_time=now - timedelta(seconds=2),
        )
        engine = SchedulerEngine()
        assert await engine.process_due_jobs(now=now) == 1

        # 强制将 next_run_time 回调 1 秒模拟第二次触发在第一次运行期间到来
        async with db_session.AsyncSessionLocal() as db:
            job = (await db.execute(select(Job).where(Job.id == forbid_job_id))).scalars().first()
            assert job is not None
            job.next_run_time = now - timedelta(seconds=1)
            await db.commit()

        assert await engine.process_due_jobs(now=now) == 0
        await engine.dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            runs = (await db.execute(select(JobRun).where(JobRun.job_id == forbid_job_id).order_by(JobRun.id.asc()))).scalars().all()
            assert [r.run_status for r in runs] == [RunStatus.SUCCEEDED.value, RunStatus.SKIPPED.value]

        # 测试 queue 策略：前序未结束时仅入队，前序完成后通过 process_pending_runs 拉起执行
        async with db_session.AsyncSessionLocal() as db:
            project = (await db.execute(select(Project))).scalars().first()
            assert project is not None
            queue_job = Job(
                project_id=project.id,
                job_key="queue-job",
                name="串行排队任务",
                enabled=True,
                trigger_type=TriggerType.interval.value,
                trigger_config={
                    "seconds": 60,
                },
                timezone="Asia/Shanghai",
                executor_type=ExecutorType.BUILTIN.value,
                executor_config={
                    "handler_name": "echo_task",
                    "kwargs": {
                        "delay_seconds": 0.2,
                    },
                },
                concurrency_policy=ConcurrencyPolicy.QUEUE.value,
                misfire_policy=MisfirePolicy.FIRE_ONCE.value,
                timeout_seconds=10,
                max_retries=0,
                retry_interval_seconds=5,
                retry_backoff=RetryBackoff.FIXED.value,
                next_run_time=now - timedelta(seconds=2),
                version=1,
            )
            db.add(queue_job)
            await db.commit()
            queue_job_id = queue_job.id

        assert await engine.process_due_jobs(now=now) == 1
        async with db_session.AsyncSessionLocal() as db:
            q_job = (await db.execute(select(Job).where(Job.id == queue_job_id))).scalars().first()
            assert q_job is not None
            q_job.next_run_time = now - timedelta(seconds=1)
            await db.commit()

        assert await engine.process_due_jobs(now=now) == 0
        await engine.dispatcher.wait_all()
        assert await engine.process_pending_runs(now=shanghai_now(naive=True)) == 1
        await engine.dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            q_runs = (await db.execute(select(JobRun).where(JobRun.job_id == queue_job_id).order_by(JobRun.id.asc()))).scalars().all()
            assert [r.run_status for r in q_runs] == [RunStatus.SUCCEEDED.value, RunStatus.SUCCEEDED.value]

    asyncio.run(run())


def test_auto_retry_creates_linked_child_run_with_backoff(isolated_db):
    """验证失败任务按指数退避自动创建关联 parent_run_id 的重试实例并可执行。"""
    del isolated_db

    async def run() -> None:
        """触发必败任务，检查自动生成第 2 次重试实例及其退避时间。"""
        now = shanghai_now(naive=True)
        _, job_id = await _seed_project_and_job(
            job_key="retry-job",
            executor_config={
                "handler_name": "echo_task",
                "kwargs": {
                    "message": "fail-once",
                    "should_fail": True,
                },
            },
            max_retries=2,
            retry_interval_seconds=10,
            retry_backoff=RetryBackoff.EXPONENTIAL.value,
            next_run_time=now - timedelta(seconds=2),
        )
        engine = SchedulerEngine()
        assert await engine.process_due_jobs(now=now) == 1
        await engine.dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            runs = (await db.execute(select(JobRun).where(JobRun.job_id == job_id).order_by(JobRun.id.asc()))).scalars().all()
            assert len(runs) == 2
            first, second = runs
            assert first.run_status == RunStatus.FAILED.value
            assert second.run_status == RunStatus.QUEUED.value
            assert second.attempt == 2
            assert second.parent_run_id == first.run_id
            assert second.retry_at is not None

        # 快进时间到 retry_at 之后，调度器自动拉起第 2 次尝试
        dispatched_retries = await engine.process_pending_runs(now=second.retry_at + timedelta(seconds=1))
        assert dispatched_retries == 1
        await engine.dispatcher.wait_all()

        async with db_session.AsyncSessionLocal() as db:
            runs = (await db.execute(select(JobRun).where(JobRun.job_id == job_id).order_by(JobRun.id.asc()))).scalars().all()
            assert len(runs) == 3
            assert runs[1].run_status == RunStatus.FAILED.value
            assert runs[2].attempt == 3
            assert runs[2].parent_run_id == runs[1].run_id

    asyncio.run(run())
