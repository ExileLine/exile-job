# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:55:00
# @Author  : yangyuexiong
# @File    : engine.py

"""DB 驱动定时调度引擎（支持单 Worker 运行与多 Worker 水平扩展唤醒）。"""

import asyncio
import os
import socket
from contextlib import suppress
from datetime import datetime

import shortuuid
from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import BaseConfig, get_config
from app.core.enums import ConcurrencyPolicy, MisfirePolicy, NodeRole, RunStatus, TriggerSource, TriggerType
from app.db import session as db_session
from app.db.redis_client import get_redis_pool
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.runs.job_run import JobRun
from app.models.system.cluster_node import ClusterNode
from app.scheduler.dispatcher import LocalAsyncDispatcher, RunDispatcher
from app.scheduler.lock import SchedulerLock
from app.scheduler.trigger import compute_next_fire_time
from app.services.alerts.alert_service import evaluate_and_dispatch_alerts
from app.utils.sanitize import mask_sensitive_data

ACTIVE_RUN_STATUSES = (RunStatus.QUEUED.value, RunStatus.RUNNING.value)


class SchedulerEngine:
    """以数据库为唯一真源的定时调度与分发引擎。"""

    def __init__(
        self,
        *,
        role: NodeRole = NodeRole.HYBRID,
        dispatcher: RunDispatcher | None = None,
    ) -> None:
        """初始化节点标识、互斥锁、执行派发器与后台循环句柄。"""
        self.node_id = f"{socket.gethostname()}:{os.getpid()}"
        self.role = role
        self.lock = SchedulerLock(on_lost=self._handle_lock_lost)
        self.dispatcher: RunDispatcher = dispatcher or LocalAsyncDispatcher(
            node_id=self.node_id,
            on_run_finished=self._on_run_finished,
        )
        self._running = False
        self._wakeup_event = asyncio.Event()
        self._poll_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._pubsub_task: asyncio.Task[None] | None = None
        self._settings: BaseConfig | None = None

    @property
    def running(self) -> bool:
        """返回调度循环当前是否处于运行态。"""
        return self._running

    @property
    def is_leader(self) -> bool:
        """返回当前节点是否持有主调度锁。"""
        return self.lock.is_held

    def _handle_lock_lost(self) -> None:
        """在 Redis 分布式锁租约丢失时立即停止本地扫描循环。"""
        self._running = False
        self._wakeup_event.set()

    def _on_run_finished(self, _job_id: int) -> None:
        """在任一任务实例结束后唤醒调度循环，以便拉起排队任务或重试任务。"""
        self._wakeup_event.set()

    async def notify_wakeup(self) -> None:
        """唤醒本地调度循环，并在启用 Redis 时广播唤醒事件给主调度节点。"""
        self._wakeup_event.set()
        settings = self._settings or get_config()
        if not settings.REDIS_ENABLED:
            return
        try:
            pool = await get_redis_pool()
            await pool.publish(settings.SCHEDULER_NOTIFY_CHANNEL, "wakeup")
        except Exception as exc:
            logger.warning(f"发布 Redis 调度唤醒通知失败: {exc}")

    async def request_cancel_run(self, run_id: str) -> bool:
        """尝试取消本地运行中的任务，并在启用 Redis 时向集群广播取消信号。"""
        cancelled_locally = await self.dispatcher.cancel(run_id)
        settings = self._settings or get_config()
        if settings.REDIS_ENABLED:
            try:
                pool = await get_redis_pool()
                await pool.publish(settings.SCHEDULER_NOTIFY_CHANNEL, f"cancel:{run_id}")
            except Exception as exc:
                logger.warning(f"发布 Redis 取消运行通知失败: {exc}")
        return cancelled_locally

    async def start(self, config: BaseConfig | None = None, *, role: NodeRole | None = None) -> bool:
        """抢占调度主节点锁并启动到期扫描、心跳与可选 Redis 监听循环。"""
        if self._running:
            return True

        settings = config or get_config()
        self._settings = settings
        if role is not None:
            self.role = role

        acquired = await self.lock.acquire(
            use_redis=settings.REDIS_ENABLED,
            app_name=settings.APP_NAME,
            lock_ttl=settings.SCHEDULER_LOCK_TTL,
            lock_file=settings.SCHEDULER_LOCK_FILE,
        )
        if not acquired:
            logger.info("未获取到定时任务调度锁，当前节点以非主调度身份跳过调度循环")
            return False

        self._running = True
        self._wakeup_event.clear()
        await self.send_heartbeat()
        self._poll_task = asyncio.create_task(self._poll_loop())
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        if settings.REDIS_ENABLED:
            self._pubsub_task = asyncio.create_task(self._redis_pubsub_loop())
        logger.info(f"调度引擎已启动: node_id={self.node_id} role={self.role.value}")
        return True

    async def stop(self) -> None:
        """停止所有后台调度循环、回收执行任务并释放调度锁。"""
        self._running = False
        self._wakeup_event.set()

        for task_attr in ("_poll_task", "_heartbeat_task", "_pubsub_task"):
            task = getattr(self, task_attr)
            setattr(self, task_attr, None)
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

        await self.dispatcher.shutdown(wait=False)
        with suppress(Exception):
            await self.send_heartbeat(is_leader_override=False)
        await self.lock.release()

    async def _poll_loop(self) -> None:
        """周期扫描到期任务与待执行队列，支持事件立即唤醒。"""
        settings = self._settings or get_config()
        interval = max(float(settings.SCHEDULER_POLL_INTERVAL_SECONDS), 0.1)
        while self._running and self.lock.is_held:
            try:
                now = shanghai_now(naive=True)
                await self.process_due_jobs(now=now)
                await self.process_pending_runs(now=now)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("调度引擎扫描周期发生未预期异常")

            self._wakeup_event.clear()
            try:
                await asyncio.wait_for(self._wakeup_event.wait(), timeout=interval)
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                raise

    async def _heartbeat_loop(self) -> None:
        """定期向数据库上报节点心跳和当前活跃执行数。"""
        settings = self._settings or get_config()
        interval = max(int(settings.SCHEDULER_HEARTBEAT_INTERVAL_SECONDS), 5)
        while self._running:
            await asyncio.sleep(interval)
            try:
                await self.send_heartbeat()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("上报调度节点心跳失败")

    async def _redis_pubsub_loop(self) -> None:
        """订阅 Redis 唤醒和跨节点取消频道，支撑多 Worker 水平扩展。"""
        settings = self._settings or get_config()
        channel = settings.SCHEDULER_NOTIFY_CHANNEL
        while self._running:
            try:
                pool = await get_redis_pool()
                pubsub = pool.pubsub()
                await pubsub.subscribe(channel)
                try:
                    async for message in pubsub.listen():
                        if not self._running:
                            break
                        if message.get("type") != "message":
                            continue
                        data = str(message.get("data", ""))
                        if data == "wakeup":
                            self._wakeup_event.set()
                        elif data.startswith("cancel:"):
                            target_run_id = data.split(":", 1)[1].strip()
                            if target_run_id:
                                await self.dispatcher.cancel(target_run_id)
                finally:
                    with suppress(Exception):
                        await pubsub.unsubscribe(channel)
                        await pubsub.close()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"Redis 调度订阅通道异常，将在 3 秒后重连: {exc}")
                await asyncio.sleep(3)

    async def send_heartbeat(self, *, is_leader_override: bool | None = None) -> None:
        """写入或刷新当前节点在 ej_cluster_nodes 中的心跳记录。"""
        settings = self._settings or get_config()
        now = shanghai_now(naive=True)
        leader_flag = self.lock.is_held if is_leader_override is None else is_leader_override
        async with db_session.AsyncSessionLocal() as db:
            stmt = select(ClusterNode).where(ClusterNode.node_id == self.node_id)
            node = (await db.execute(stmt)).scalars().first()
            if node is None:
                node = ClusterNode(
                    node_id=self.node_id,
                    hostname=socket.gethostname(),
                    pid=os.getpid(),
                    role=self.role.value,
                    is_leader=leader_flag,
                    active_runs=self.dispatcher.active_count(),
                    max_concurrency=settings.EXECUTOR_MAX_CONCURRENCY,
                    last_heartbeat_at=now,
                    meta={
                        "app_name": settings.APP_NAME,
                        "env": settings.ENV_NAME,
                    },
                )
                db.add(node)
            else:
                node.role = self.role.value
                node.is_leader = leader_flag
                node.active_runs = self.dispatcher.active_count()
                node.max_concurrency = settings.EXECUTOR_MAX_CONCURRENCY
                node.last_heartbeat_at = now
                node.is_deleted = 0
            await db.commit()

    async def process_due_jobs(self, *, now: datetime | None = None) -> int:
        """扫描已到达计划时间的任务，按 Misfire 与并发策略推进调度并生成执行实例。"""
        settings = self._settings or get_config()
        current_time = now or shanghai_now(naive=True)
        grace_seconds = int(settings.SCHEDULER_MISFIRE_GRACE_SECONDS)
        batch_size = int(settings.SCHEDULER_BATCH_SIZE)
        processed = 0

        async with db_session.AsyncSessionLocal() as db:
            stmt = (
                select(Job)
                .where(
                    Job.enabled.is_(True),
                    Job.is_deleted == 0,
                    Job.next_run_time.is_not(None),
                    Job.next_run_time <= current_time,
                )
                .order_by(Job.next_run_time.asc())
                .limit(batch_size)
            )
            due_jobs = (await db.execute(stmt)).scalars().all()

        for job in due_jobs:
            dispatched_run_id = await self._schedule_single_job(job.id, current_time=current_time, grace_seconds=grace_seconds)
            if dispatched_run_id:
                self.dispatcher.dispatch(dispatched_run_id)
                processed += 1
        return processed

    async def _schedule_single_job(self, job_id: int, *, current_time: datetime, grace_seconds: int) -> str | None:
        """在单任务事务中通过乐观锁推进 next_run_time 并创建幂等执行实例。"""
        runs_to_cancel: list[str] = []
        run_id_to_dispatch: str | None = None

        async with db_session.AsyncSessionLocal() as db:
            stmt = select(Job).where(Job.id == job_id, Job.is_deleted == 0, Job.enabled.is_(True))
            job = (await db.execute(stmt)).scalars().first()
            if not job or job.next_run_time is None or job.next_run_time > current_time:
                return None

            scheduled_time = job.next_run_time
            schedule_key = f"{job.id}:{int(scheduled_time.timestamp())}"
            lag_seconds = (current_time - scheduled_time).total_seconds()
            is_misfire_ignore = lag_seconds > grace_seconds and job.misfire_policy == MisfirePolicy.IGNORE.value

            if job.trigger_type == TriggerType.date.value:
                new_next_run: datetime | None = None
                new_enabled = False
            else:
                advance_base = max(current_time, scheduled_time)
                new_next_run = compute_next_fire_time(
                    job.trigger_type,
                    job.trigger_config,
                    job.timezone,
                    after=advance_base,
                    previous_fire_time=scheduled_time if advance_base == scheduled_time else None,
                    strict_after=advance_base > scheduled_time,
                )
                new_enabled = job.enabled

            update_stmt = (
                update(Job)
                .where(Job.id == job.id, Job.version == job.version)
                .values(
                    next_run_time=new_next_run,
                    enabled=new_enabled,
                    version=job.version + 1,
                )
            )
            update_result = await db.execute(update_stmt)
            if update_result.rowcount != 1:
                await db.rollback()
                return None

            if is_misfire_ignore:
                skipped_run = JobRun(
                    run_id=shortuuid.uuid(),
                    project_id=job.project_id,
                    job_id=job.id,
                    job_key_snapshot=job.job_key,
                    job_name_snapshot=job.name,
                    job_version=job.version + 1,
                    schedule_key=schedule_key,
                    trigger_source=TriggerSource.SCHEDULED.value,
                    executor_type=job.executor_type,
                    executor_config_snapshot=mask_sensitive_data(job.executor_config),
                    run_status=RunStatus.SKIPPED.value,
                    attempt=1,
                    max_retries=job.max_retries,
                    scheduled_time=scheduled_time,
                    finished_time=current_time,
                    duration_ms=0,
                    result_summary=f"错过调度窗口({int(lag_seconds)}s > {grace_seconds}s)，按 misfire_policy=ignore 跳过",
                )
                db.add(skipped_run)
                try:
                    await db.commit()
                except IntegrityError:
                    await db.rollback()
                    return None
                await evaluate_and_dispatch_alerts(skipped_run.run_id)
                return None

            active_stmt = select(JobRun).where(
                JobRun.job_id == job.id,
                JobRun.is_deleted == 0,
                JobRun.run_status.in_(ACTIVE_RUN_STATUSES),
            )
            active_runs = (await db.execute(active_stmt)).scalars().all()
            has_active = bool(active_runs)

            policy = job.concurrency_policy
            if has_active and policy == ConcurrencyPolicy.FORBID.value:
                skipped_run = JobRun(
                    run_id=shortuuid.uuid(),
                    project_id=job.project_id,
                    job_id=job.id,
                    job_key_snapshot=job.job_key,
                    job_name_snapshot=job.name,
                    job_version=job.version + 1,
                    schedule_key=schedule_key,
                    trigger_source=TriggerSource.SCHEDULED.value,
                    executor_type=job.executor_type,
                    executor_config_snapshot=mask_sensitive_data(job.executor_config),
                    run_status=RunStatus.SKIPPED.value,
                    attempt=1,
                    max_retries=job.max_retries,
                    scheduled_time=scheduled_time,
                    finished_time=current_time,
                    duration_ms=0,
                    result_summary="并发策略为 forbid 且存在运行中或排队实例，跳过本次触发",
                )
                db.add(skipped_run)
                try:
                    await db.commit()
                except IntegrityError:
                    await db.rollback()
                    return None
                await evaluate_and_dispatch_alerts(skipped_run.run_id)
                return None

            should_dispatch_now = True
            if has_active and policy == ConcurrencyPolicy.QUEUE.value:
                should_dispatch_now = False
            elif has_active and policy == ConcurrencyPolicy.REPLACE.value:
                for active in active_runs:
                    if active.run_status == RunStatus.QUEUED.value and not self.dispatcher.is_tracked(active.run_id):
                        active.run_status = RunStatus.CANCELLED.value
                        active.finished_time = current_time
                        active.error_message = "被新触发实例按 concurrency_policy=replace 替换取消"
                    else:
                        runs_to_cancel.append(active.run_id)

            new_run = JobRun(
                run_id=shortuuid.uuid(),
                project_id=job.project_id,
                job_id=job.id,
                job_key_snapshot=job.job_key,
                job_name_snapshot=job.name,
                job_version=job.version + 1,
                schedule_key=schedule_key,
                trigger_source=TriggerSource.SCHEDULED.value,
                executor_type=job.executor_type,
                executor_config_snapshot=mask_sensitive_data(job.executor_config),
                run_status=RunStatus.QUEUED.value,
                attempt=1,
                max_retries=job.max_retries,
                scheduled_time=scheduled_time,
            )
            db.add(new_run)
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                return None

            if should_dispatch_now:
                run_id_to_dispatch = new_run.run_id

        for cancel_id in runs_to_cancel:
            await self.request_cancel_run(cancel_id)
        return run_id_to_dispatch

    async def process_pending_runs(self, *, now: datetime | None = None) -> int:
        """扫描已到期的重试实例以及可拉起的串行排队实例并派发执行。"""
        current_time = now or shanghai_now(naive=True)
        dispatched = 0

        async with db_session.AsyncSessionLocal() as db:
            retry_stmt = (
                select(JobRun)
                .where(
                    JobRun.is_deleted == 0,
                    JobRun.run_status == RunStatus.QUEUED.value,
                    JobRun.retry_at.is_not(None),
                    JobRun.retry_at <= current_time,
                )
                .order_by(JobRun.retry_at.asc(), JobRun.id.asc())
                .limit(50)
            )
            due_retries = (await db.execute(retry_stmt)).scalars().all()

            queued_stmt = (
                select(JobRun)
                .where(
                    JobRun.is_deleted == 0,
                    JobRun.run_status == RunStatus.QUEUED.value,
                    JobRun.retry_at.is_(None),
                )
                .order_by(JobRun.id.asc())
                .limit(50)
            )
            queued_runs = (await db.execute(queued_stmt)).scalars().all()

            running_job_ids_stmt = select(JobRun.job_id).where(
                JobRun.is_deleted == 0,
                JobRun.run_status == RunStatus.RUNNING.value,
            )
            running_job_ids = set((await db.execute(running_job_ids_stmt)).scalars().all())

        for retry_run in due_retries:
            if not self.dispatcher.is_tracked(retry_run.run_id):
                if self.dispatcher.dispatch(retry_run.run_id):
                    dispatched += 1

        dispatched_serial_jobs: set[int] = set()
        for queued_run in queued_runs:
            if self.dispatcher.is_tracked(queued_run.run_id):
                dispatched_serial_jobs.add(queued_run.job_id)
                continue
            if queued_run.job_id in running_job_ids or queued_run.job_id in dispatched_serial_jobs:
                continue
            if self.dispatcher.dispatch(queued_run.run_id):
                dispatched_serial_jobs.add(queued_run.job_id)
                dispatched += 1

        return dispatched


scheduler_engine = SchedulerEngine()
