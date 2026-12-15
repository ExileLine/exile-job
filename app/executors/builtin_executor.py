# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:52:00
# @Author  : yangyuexiong
# @File    : builtin_executor.py

"""内置白名单函数执行器（支持异步协程与线程池卸载的同步函数）。"""

import asyncio
import inspect
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import delete

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.enums import LogStreamType, RunStatus
from app.db import session as db_session
from app.executors.base import BaseExecutor, ExecutionContext, ExecutionResult
from app.models.alerts.alert_delivery import AlertDelivery
from app.models.base import shanghai_now
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.utils.sanitize import mask_sensitive_data


@dataclass(frozen=True)
class BuiltinHandlerSpec:
    """已注册内置任务处理器元信息。"""

    name: str
    description: str
    func: Callable[..., Any]
    is_async: bool


_BUILTIN_HANDLERS: dict[str, BuiltinHandlerSpec] = {}


def register_builtin_handler(name: str, description: str, func: Callable[..., Any]) -> None:
    """向平台白名单注册一个可调度的内置 Python 函数。"""
    _BUILTIN_HANDLERS[name] = BuiltinHandlerSpec(
        name=name,
        description=description,
        func=func,
        is_async=inspect.iscoroutinefunction(func),
    )


def list_builtin_handlers() -> list[dict[str, Any]]:
    """返回所有已注册内置处理器的只读描述列表。"""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "is_async": spec.is_async,
        }
        for spec in sorted(_BUILTIN_HANDLERS.values(), key=lambda item: item.name)
    ]


def get_builtin_handler(name: str) -> BuiltinHandlerSpec | None:
    """按名称查找已注册的内置任务处理器。"""
    return _BUILTIN_HANDLERS.get(name)


async def echo_task(
    message: str = "hello exile-job",
    delay_seconds: float = 0.0,
    should_fail: bool = False,
) -> dict[str, Any]:
    """平台内置诊断异步任务：支持延迟模拟与故障注入以便验证超时、取消和重试。"""
    if delay_seconds and delay_seconds > 0:
        await asyncio.sleep(float(delay_seconds))
    if should_fail:
        raise RuntimeError(f"echo_task 主动触发失败: {message}")
    return {
        "message": message,
        "executed_at": shanghai_now(naive=True).strftime("%Y-%m-%d %H:%M:%S"),
    }


def health_ping_task(label: str = "ping") -> dict[str, Any]:
    """平台内置同步探活任务：用于验证同步函数在工作线程中安全执行。"""
    return {
        "label": label,
        "status": "ok",
        "executed_at": shanghai_now(naive=True).strftime("%Y-%m-%d %H:%M:%S"),
    }


async def cleanup_history_task(
    run_days: int | None = None,
    log_days: int | None = None,
    delivery_days: int | None = None,
) -> dict[str, Any]:
    """平台内置历史数据清理任务：按保留天数清理过期日志、历史终态运行及告警投递记录。"""
    settings = get_config()
    effective_run_days = max(int(run_days if run_days is not None else settings.RETENTION_RUN_DAYS), 1)
    effective_log_days = max(int(log_days if log_days is not None else settings.RETENTION_LOG_DAYS), 1)
    effective_delivery_days = max(int(delivery_days if delivery_days is not None else settings.RETENTION_DELIVERY_DAYS), 1)

    now = shanghai_now(naive=True)
    log_cutoff = now - timedelta(days=effective_log_days)
    run_cutoff = now - timedelta(days=effective_run_days)
    delivery_cutoff = now - timedelta(days=effective_delivery_days)

    terminal_statuses = (
        RunStatus.SUCCEEDED.value,
        RunStatus.FAILED.value,
        RunStatus.TIMED_OUT.value,
        RunStatus.CANCELLED.value,
        RunStatus.SKIPPED.value,
    )

    async with db_session.AsyncSessionLocal() as db:
        del_logs = await db.execute(delete(JobRunLog).where(JobRunLog.logged_at < log_cutoff))
        del_runs = await db.execute(
            delete(JobRun).where(
                JobRun.create_time < run_cutoff,
                JobRun.run_status.in_(terminal_statuses),
            ),
        )
        del_deliveries = await db.execute(delete(AlertDelivery).where(AlertDelivery.sent_at < delivery_cutoff))
        await db.commit()

    return {
        "deleted_logs": int(del_logs.rowcount or 0),
        "deleted_runs": int(del_runs.rowcount or 0),
        "deleted_deliveries": int(del_deliveries.rowcount or 0),
        "run_days": effective_run_days,
        "log_days": effective_log_days,
        "delivery_days": effective_delivery_days,
    }


register_builtin_handler("echo_task", "诊断异步任务：支持回显消息、延迟模拟与失败注入", echo_task)
register_builtin_handler("health_ping_task", "诊断同步探活任务：验证工作线程卸载执行", health_ping_task)
register_builtin_handler("cleanup_history_task", "系统维护任务：按保留天数清理过期执行日志、历史运行与告警投递记录", cleanup_history_task)


class BuiltinExecutor(BaseExecutor):
    """白名单内置函数任务执行器。"""

    def validate_config(self, config: dict[str, Any]) -> None:
        """校验内置处理器名称是否在白名单中以及参数结构是否合法。"""
        if not isinstance(config, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="executor_config 必须为对象")
        handler_name = str(config.get("handler_name", "")).strip()
        if not handler_name:
            raise CustomException(status_code=400, custom_code=10006, detail="builtin 执行器缺少 handler_name 参数")
        if handler_name not in _BUILTIN_HANDLERS:
            raise CustomException(status_code=400, custom_code=10006, detail=f"未注册的内置任务函数: {handler_name}")
        args = config.get("args")
        if args is not None and not isinstance(args, list):
            raise CustomException(status_code=400, custom_code=10006, detail="builtin 参数 args 必须为列表")
        kwargs = config.get("kwargs")
        if kwargs is not None and not isinstance(kwargs, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="builtin 参数 kwargs 必须为对象")

    async def execute(self, ctx: ExecutionContext) -> ExecutionResult:
        """执行白名单内的异步或同步内置函数并记录执行日志。"""
        config = ctx.executor_config
        self.validate_config(config)

        handler_name = str(config["handler_name"]).strip()
        spec = _BUILTIN_HANDLERS[handler_name]
        args = list(config.get("args") or [])
        kwargs = dict(config.get("kwargs") or {})

        await ctx.log(
            f"开始执行内置任务: handler={handler_name} args={mask_sensitive_data(args)} kwargs={mask_sensitive_data(kwargs)}",
            LogStreamType.SYSTEM,
        )
        try:
            if spec.is_async:
                result = await spec.func(*args, **kwargs)
            else:
                result = await asyncio.to_thread(spec.func, *args, **kwargs)
            summary = str(result) if result is not None else "执行完成"
            await ctx.log(f"内置任务返回: {summary}", LogStreamType.STDOUT)
            return ExecutionResult(succeeded=True, result_summary=summary[:1000])
        except asyncio.CancelledError:
            await ctx.log("内置任务收到取消信号并中止执行", LogStreamType.STDERR)
            raise
        except Exception as exc:
            error_msg = f"内置任务执行失败: {exc}"
            await ctx.log(error_msg, LogStreamType.STDERR)
            return ExecutionResult(succeeded=False, error_message=error_msg)
