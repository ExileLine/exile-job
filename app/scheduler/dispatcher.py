# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:55:00
# @Author  : yangyuexiong
# @File    : dispatcher.py

"""任务执行派发抽象接口与单 Worker 异步并发执行池实现。"""

import asyncio
import os
import socket
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import suppress
from datetime import timedelta
from typing import Any

import shortuuid
from loguru import logger
from sqlalchemy import select

from app.core.config import get_config
from app.core.crypto import extract_secret_keys, redact_secret_values, resolve_secret_placeholders
from app.core.custom_exception import CustomException
from app.core.enums import LogStreamType, RetryBackoff, RunStatus, TriggerSource
from app.db import session as db_session
from app.executors.base import ExecutionContext, RunLogCollector
from app.executors.registry import get_executor
from app.models.base import shanghai_now
from app.models.jobs.job import Job
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.services.alerts.alert_service import evaluate_and_dispatch_alerts
from app.services.projects.credential_service import load_project_secret_map
from app.utils.sanitize import mask_sensitive_data


class RunDispatcher(ABC):
    """任务运行实例派发器抽象接口（便于未来扩展为多 Worker 队列模式）。"""

    @abstractmethod
    def dispatch(self, run_id: str, *, executor_config_override: dict[str, Any] | None = None) -> bool:
        """提交一个待执行实例进行异步执行。"""

    @abstractmethod
    async def cancel(self, run_id: str) -> bool:
        """向正在执行的实例发送取消信号。"""

    @abstractmethod
    def is_tracked(self, run_id: str) -> bool:
        """判断指定实例是否已在本节点执行池中调度。"""

    @abstractmethod
    def active_count(self) -> int:
        """返回当前执行池中活跃任务数量。"""

    @abstractmethod
    async def shutdown(self, *, wait: bool = False) -> None:
        """关闭执行池并回收未完成任务。"""


class LocalAsyncDispatcher(RunDispatcher):
    """基于 asyncio.Semaphore 的单 Worker 进程内异步执行池。"""

    def __init__(
        self,
        *,
        node_id: str | None = None,
        max_concurrency: int | None = None,
        on_run_finished: Callable[[int], None] | None = None,
    ) -> None:
        """初始化并发信号量、活跃任务表与结束通知回调。"""
        settings = get_config()
        self.node_id = node_id or f"{socket.gethostname()}:{os.getpid()}"
        self.max_concurrency = max_concurrency or settings.EXECUTOR_MAX_CONCURRENCY
        self._semaphore = asyncio.Semaphore(self.max_concurrency)
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._on_run_finished = on_run_finished

    def is_tracked(self, run_id: str) -> bool:
        """检查 run_id 是否已在当前本地执行池中。"""
        task = self._tasks.get(run_id)
        return task is not None and not task.done()

    def active_count(self) -> int:
        """返回当前尚未结束的本地执行协程数量。"""
        return sum(1 for task in self._tasks.values() if not task.done())

    def dispatch(self, run_id: str, *, executor_config_override: dict[str, Any] | None = None) -> bool:
        """创建协程任务并纳入本地并发执行池。"""
        if self.is_tracked(run_id):
            return False
        task = asyncio.create_task(self._execute_run(run_id, executor_config_override=executor_config_override))
        self._tasks[run_id] = task
        task.add_done_callback(lambda _t, rid=run_id: self._tasks.pop(rid, None))
        return True

    async def cancel(self, run_id: str) -> bool:
        """取消本地运行中的任务协程，若尚未开始运行则直接尝试将队列记录置为已取消。"""
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            return True
        return False

    async def shutdown(self, *, wait: bool = False) -> None:
        """停止执行池中全部活跃任务。"""
        pending = [task for task in self._tasks.values() if not task.done()]
        if not pending:
            return
        if not wait:
            for task in pending:
                task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()

    async def wait_all(self) -> None:
        """等待当前所有已派发的异步任务执行完毕（主要供测试与优雅退出使用）。"""
        while True:
            pending = [task for task in list(self._tasks.values()) if not task.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    @staticmethod
    async def _append_log(run_id: str, seq: int, content: str, stream: LogStreamType) -> None:
        """将单条执行日志片段持久化到 ej_job_run_logs。"""
        async with db_session.AsyncSessionLocal() as db:
            db.add(
                JobRunLog(
                    run_id=run_id,
                    seq=seq,
                    stream=stream.value,
                    content=content,
                    logged_at=shanghai_now(naive=True),
                ),
            )
            await db.commit()

    @staticmethod
    def _compute_retry_delay(interval: int, backoff: str, attempt: int) -> int:
        """根据退避策略和当前尝试次数计算下一次重试等待秒数。"""
        base = max(int(interval), 1)
        if backoff == RetryBackoff.EXPONENTIAL.value:
            return min(base * (2 ** max(attempt - 1, 0)), 86400)
        return base

    async def _execute_run(self, run_id: str, *, executor_config_override: dict[str, Any] | None = None) -> None:
        """在并发信号量保护下完成单次执行实例的全生命周期流转与重试创建。"""
        async with self._semaphore:
            job_id: int | None = None
            settings = get_config()

            async with db_session.AsyncSessionLocal() as db:
                run_stmt = select(JobRun).where(JobRun.run_id == run_id, JobRun.is_deleted == 0)
                run = (await db.execute(run_stmt)).scalars().first()
                if not run or run.run_status != RunStatus.QUEUED.value:
                    return

                job_stmt = select(Job).where(Job.id == run.job_id)
                job = (await db.execute(job_stmt)).scalars().first()
                job_id = run.job_id

                started_at = shanghai_now(naive=True)
                run.run_status = RunStatus.RUNNING.value
                run.started_time = started_at
                run.worker_node = self.node_id
                await db.commit()

                timeout_seconds = job.timeout_seconds if job else settings.EXECUTOR_DEFAULT_TIMEOUT_SECONDS
                retry_interval = job.retry_interval_seconds if job else 30
                retry_backoff = job.retry_backoff if job else RetryBackoff.FIXED.value
                live_config = dict(job.executor_config) if job else dict(run.executor_config_snapshot)
                if executor_config_override:
                    live_config.update(executor_config_override)
                executor_type = run.executor_type
                project_id = run.project_id
                attempt = run.attempt
                max_retries = run.max_retries
                referenced_keys = extract_secret_keys(live_config)
                secret_map = await load_project_secret_map(db, project_id=project_id, keys=referenced_keys) if referenced_keys else {}

            collector = RunLogCollector(
                sink=lambda seq, text, stream: self._append_log(run_id, seq, text, stream),
            )
            injected_secrets: list[str] = []
            resolved_config = live_config
            secret_resolve_error: str | None = None
            if referenced_keys:
                try:
                    resolved_config, injected_secrets = resolve_secret_placeholders(live_config, secret_map)
                    collector.add_redact_values(injected_secrets)
                except CustomException as exc:
                    secret_resolve_error = str(exc.detail)
                    await collector.write(f"凭据注入失败: {secret_resolve_error}", LogStreamType.STDERR)

            ctx = ExecutionContext(
                run_id=run_id,
                job_id=job_id,
                project_id=project_id,
                executor_config=resolved_config,
                timeout_seconds=timeout_seconds,
                attempt=attempt,
                log_writer=collector.write,
            )

            final_status = RunStatus.FAILED
            http_status: int | None = None
            exit_code: int | None = None
            result_summary: str | None = None
            error_message: str | None = None

            if secret_resolve_error is not None:
                final_status = RunStatus.FAILED
                error_message = secret_resolve_error
            else:
                try:
                    executor = get_executor(executor_type)
                    result = await asyncio.wait_for(executor.execute(ctx), timeout=timeout_seconds)
                    http_status = result.http_status
                    exit_code = result.exit_code
                    raw_summary = (result.result_summary or "")[:1000]
                    result_summary = redact_secret_values(raw_summary, injected_secrets) if raw_summary else None
                    error_message = redact_secret_values(result.error_message, injected_secrets) if result.error_message else None
                    final_status = RunStatus.SUCCEEDED if result.succeeded else RunStatus.FAILED
                except TimeoutError:
                    final_status = RunStatus.TIMED_OUT
                    error_message = f"任务执行超时，超过限制 {timeout_seconds} 秒"
                    await collector.write(error_message, LogStreamType.STDERR)
                except asyncio.CancelledError:
                    final_status = RunStatus.CANCELLED
                    error_message = "任务执行已被主动取消"
                    await collector.write(error_message, LogStreamType.STDERR)
                except Exception as exc:
                    logger.exception(f"执行任务实例异常: run_id={run_id}")
                    final_status = RunStatus.FAILED
                    error_message = redact_secret_values(f"执行器未预期异常: {exc}", injected_secrets)
                    await collector.write(error_message, LogStreamType.STDERR)

            finished_at = shanghai_now(naive=True)
            duration_ms = max(int((finished_at - started_at).total_seconds() * 1000), 0)
            previous_job_status: str | None = None

            async with db_session.AsyncSessionLocal() as db:
                run_stmt = select(JobRun).where(JobRun.run_id == run_id)
                run = (await db.execute(run_stmt)).scalars().first()
                if run:
                    run.run_status = final_status.value
                    run.finished_time = finished_at
                    run.duration_ms = duration_ms
                    run.worker_node = run.worker_node or self.node_id
                    run.http_status = http_status
                    run.exit_code = exit_code
                    run.result_summary = result_summary
                    run.error_message = error_message

                    job_stmt = select(Job).where(Job.id == run.job_id)
                    job = (await db.execute(job_stmt)).scalars().first()
                    if job:
                        previous_job_status = job.last_run_status
                        job.last_run_time = finished_at
                        job.last_run_status = final_status.value

                    if final_status in {RunStatus.FAILED, RunStatus.TIMED_OUT} and attempt <= max_retries:
                        delay_seconds = self._compute_retry_delay(retry_interval, retry_backoff, attempt)
                        retry_at = finished_at + timedelta(seconds=delay_seconds)
                        retry_run = JobRun(
                            run_id=shortuuid.uuid(),
                            project_id=run.project_id,
                            job_id=run.job_id,
                            job_key_snapshot=run.job_key_snapshot,
                            job_name_snapshot=run.job_name_snapshot,
                            job_version=run.job_version,
                            schedule_key=None,
                            trigger_source=TriggerSource.RETRY.value,
                            executor_type=run.executor_type,
                            executor_config_snapshot=mask_sensitive_data(live_config),
                            run_status=RunStatus.QUEUED.value,
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            parent_run_id=run.run_id,
                            scheduled_time=retry_at,
                            retry_at=retry_at,
                            triggered_by=run.triggered_by,
                            request_id=run.request_id,
                        )
                        db.add(retry_run)
                await db.commit()

            await evaluate_and_dispatch_alerts(run_id, previous_job_status=previous_job_status)

            if self._on_run_finished is not None and job_id is not None:
                self._on_run_finished(job_id)
