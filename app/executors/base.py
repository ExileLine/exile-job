# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:52:00
# @Author  : yangyuexiong
# @File    : base.py

"""执行器抽象基类、上下文对象与有界脱敏日志采集器。"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_config
from app.core.crypto import redact_secret_values
from app.core.enums import LogStreamType

LogWriter = Callable[[str, LogStreamType], Awaitable[None]]


@dataclass
class ExecutionResult:
    """单次执行器调用返回的结构化结果。"""

    succeeded: bool
    http_status: int | None = None
    exit_code: int | None = None
    result_summary: str = ""
    error_message: str | None = None


@dataclass
class ExecutionContext:
    """传递给执行器的运行时上下文与日志回调。"""

    run_id: str
    job_id: int
    project_id: int
    executor_config: dict[str, Any]
    timeout_seconds: int
    attempt: int
    log_writer: LogWriter
    extra: dict[str, Any] = field(default_factory=dict)

    async def log(self, message: str, stream: LogStreamType = LogStreamType.SYSTEM) -> None:
        """写入一条结构化执行日志。"""
        await self.log_writer(message, stream)


class RunLogCollector:
    """有界执行日志采集器，负责单块截断、总量限制与落库转发。"""

    def __init__(
        self,
        sink: Callable[[int, str, LogStreamType], Awaitable[None]],
        *,
        max_chunk_bytes: int | None = None,
        max_total_bytes: int | None = None,
        redact_values: list[str] | None = None,
    ) -> None:
        """初始化日志序号计数器、字节上限与凭据脱敏值列表。"""
        settings = get_config()
        self._sink = sink
        self._max_chunk_bytes = max_chunk_bytes or settings.EXECUTOR_LOG_MAX_CHUNK_BYTES
        self._max_total_bytes = max_total_bytes or settings.EXECUTOR_LOG_MAX_TOTAL_BYTES
        self._redact_values: list[str] = list(redact_values or [])
        self._seq = 0
        self._total_bytes = 0
        self._truncated_notified = False

    def add_redact_values(self, values: list[str]) -> None:
        """动态追加需要从日志中屏蔽的凭据明文值。"""
        self._redact_values.extend(values)

    async def write(self, content: str, stream: LogStreamType = LogStreamType.SYSTEM) -> None:
        """校验长度限制、执行凭据明文脱敏后按递增序号落盘日志片段。"""
        if not content:
            return
        if self._redact_values:
            content = redact_secret_values(content, self._redact_values)
        if self._total_bytes >= self._max_total_bytes:
            if not self._truncated_notified:
                self._truncated_notified = True
                self._seq += 1
                await self._sink(self._seq, "[日志输出已达到最大字节上限，后续内容已省略]", LogStreamType.SYSTEM)
            return

        encoded = content.encode("utf-8", errors="replace")
        if len(encoded) > self._max_chunk_bytes:
            encoded = encoded[: self._max_chunk_bytes]
            text = encoded.decode("utf-8", errors="ignore") + "\n...[单条日志超长已截断]"
        else:
            text = content

        remaining = self._max_total_bytes - self._total_bytes
        text_bytes = text.encode("utf-8", errors="replace")
        if len(text_bytes) > remaining:
            text = text_bytes[:remaining].decode("utf-8", errors="ignore") + "\n...[总日志超长已截断]"
            self._total_bytes = self._max_total_bytes
            self._truncated_notified = True
        else:
            self._total_bytes += len(text_bytes)

        self._seq += 1
        await self._sink(self._seq, text, stream)


class BaseExecutor(ABC):
    """所有任务执行器必须实现的抽象策略基类。"""

    @abstractmethod
    def validate_config(self, config: dict[str, Any]) -> None:
        """校验任务执行器配置参数，非法时抛出 CustomException。"""

    @abstractmethod
    async def execute(self, ctx: ExecutionContext) -> ExecutionResult:
        """异步执行任务并返回结构化结果。"""
