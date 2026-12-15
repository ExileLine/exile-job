# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:10:00
# @Author  : yangyuexiong
# @File    : test_executors.py

"""HTTP 执行器与内置函数执行器单元测试（全离线 Mock 传输层）。"""

import asyncio
import threading

import httpx
import pytest

from app.core.config import get_config
from app.core.enums import LogStreamType
from app.executors.base import ExecutionContext
from app.executors.builtin_executor import BuiltinExecutor, register_builtin_handler
from app.executors.http_executor import HttpExecutor


def _make_ctx(config: dict, logs: list[tuple[str, LogStreamType]], timeout: int = 5) -> ExecutionContext:
    """构造带内存日志记录器的执行上下文。"""

    async def writer(message: str, stream: LogStreamType) -> None:
        """收集执行器输出日志供断言检查。"""
        logs.append((message, stream))

    return ExecutionContext(
        run_id="test-run-1",
        job_id=1,
        project_id=1,
        executor_config=config,
        timeout_seconds=timeout,
        attempt=1,
        log_writer=writer,
    )


def test_http_executor_success_and_header_masking():
    """验证 HTTP 执行器正常断言成功且日志中屏蔽敏感请求头。"""

    def handler(request: httpx.Request) -> httpx.Response:
        """模拟上游 HTTP 服务返回成功 JSON。"""
        assert request.headers["Authorization"] == "Bearer super-secret-token"
        return httpx.Response(200, json={"status": "healthy"})

    logs: list[tuple[str, LogStreamType]] = []
    executor = HttpExecutor(transport=httpx.MockTransport(handler))
    ctx = _make_ctx(
        {
            "url": "https://service.example.com/hook",
            "method": "POST",
            "headers": {
                "Authorization": "Bearer super-secret-token",
                "X-Trace": "trace-1",
            },
            "body": {
                "action": "sync",
            },
            "expected_status_codes": [200],
            "response_contains": "healthy",
        },
        logs,
    )
    result = asyncio.run(executor.execute(ctx))
    assert result.succeeded is True
    assert result.http_status == 200
    all_logs = "\n".join(text for text, _ in logs)
    assert "super-secret-token" not in all_logs
    assert "***" in all_logs


def test_http_executor_status_and_content_mismatch():
    """验证 HTTP 状态码或响应体断言不匹配时返回失败结果。"""

    def handler(_request: httpx.Request) -> httpx.Response:
        """模拟上游返回 502 错误。"""
        return httpx.Response(502, text="bad gateway")

    logs: list[tuple[str, LogStreamType]] = []
    executor = HttpExecutor(transport=httpx.MockTransport(handler))
    ctx = _make_ctx(
        {
            "url": "https://service.example.com/hook",
            "method": "GET",
            "expected_status_codes": [200],
        },
        logs,
    )
    result = asyncio.run(executor.execute(ctx))
    assert result.succeeded is False
    assert result.http_status == 502
    assert "不在预期列表" in (result.error_message or "")


def test_http_executor_ssrf_blocks_private_network(monkeypatch):
    """验证关闭私网访问开关时拦截回环地址与云元数据地址。"""
    settings = get_config()
    monkeypatch.setattr(settings, "EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK", False)
    executor = HttpExecutor()

    for blocked_url in ("http://127.0.0.1:8080/internal", "http://169.254.169.254/latest/meta-data"):
        logs: list[tuple[str, LogStreamType]] = []
        ctx = _make_ctx(
            {
                "url": blocked_url,
                "method": "GET",
            },
            logs,
        )
        result = asyncio.run(executor.execute(ctx))
        assert result.succeeded is False
        assert "禁止访问" in (result.error_message or "")


def test_http_executor_timeout_raises_timeout_error():
    """验证 HTTP 超时时抛出标准 TimeoutError 交由调度池记录 TIMED_OUT。"""

    def handler(_request: httpx.Request) -> httpx.Response:
        """模拟网络读取超时异常。"""
        raise httpx.ReadTimeout("timed out")

    logs: list[tuple[str, LogStreamType]] = []
    executor = HttpExecutor(transport=httpx.MockTransport(handler))
    ctx = _make_ctx(
        {
            "url": "https://service.example.com/slow",
            "method": "GET",
        },
        logs,
        timeout=1,
    )
    with pytest.raises(TimeoutError):
        asyncio.run(executor.execute(ctx))


def test_builtin_executor_async_and_sync_worker_thread():
    """验证 BuiltinExecutor 正确执行异步函数并将同步函数卸载至工作线程。"""
    observed_threads: list[int] = []

    def sync_probe(value: str) -> str:
        """记录同步函数执行所在线程 ID。"""
        observed_threads.append(threading.get_ident())
        return f"probe:{value}"

    register_builtin_handler("test_sync_probe", "测试同步线程卸载", sync_probe)
    executor = BuiltinExecutor()

    async def run() -> None:
        """分别运行同步探测处理器和异步 echo_task。"""
        loop_tid = threading.get_ident()
        logs_sync: list[tuple[str, LogStreamType]] = []
        res_sync = await executor.execute(
            _make_ctx(
                {
                    "handler_name": "test_sync_probe",
                    "kwargs": {
                        "value": "ok",
                    },
                },
                logs_sync,
            ),
        )
        assert res_sync.succeeded is True
        assert "probe:ok" in res_sync.result_summary
        assert observed_threads and observed_threads[-1] != loop_tid

        logs_fail: list[tuple[str, LogStreamType]] = []
        res_fail = await executor.execute(
            _make_ctx(
                {
                    "handler_name": "echo_task",
                    "kwargs": {
                        "message": "boom",
                        "should_fail": True,
                    },
                },
                logs_fail,
            ),
        )
        assert res_fail.succeeded is False
        assert "boom" in (res_fail.error_message or "")

    asyncio.run(run())
