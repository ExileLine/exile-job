# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:52:00
# @Author  : yangyuexiong
# @File    : http_executor.py

"""异步 HTTP / Webhook 任务执行器（含超时控制、响应断言、日志脱敏与 SSRF 防护）。"""

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.enums import LogStreamType
from app.executors.base import BaseExecutor, ExecutionContext, ExecutionResult
from app.utils.sanitize import mask_sensitive_data

ALLOWED_HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"}
ALLOWED_BODY_TYPES = {"json", "text", "form"}
MAX_REDIRECT_HOPS = 5


def _is_blocked_ip(ip_text: str) -> bool:
    """判断解析出的目标 IP 是否属于环回、私网、链路本地或保留地址。"""
    ip_obj = ipaddress.ip_address(ip_text)
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified,
    )


async def _validate_target_network(url: str, *, allow_private_network: bool) -> None:
    """解析目标主机 DNS 并校验协议与目标 IP，防范 SSRF 攻击。"""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise CustomException(status_code=400, custom_code=10006, detail="HTTP 执行器仅支持合法的 http/https 地址")
    if allow_private_network:
        return

    hostname = parsed.hostname
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if _is_blocked_ip(str(ip_obj)):
            raise CustomException(status_code=400, custom_code=10005, detail=f"禁止访问内网或受限地址: {hostname}")
        return
    except ValueError:
        pass

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise CustomException(status_code=400, custom_code=10005, detail=f"目标主机域名解析失败: {hostname}") from exc

    for info in infos:
        sockaddr = info[4]
        ip_text = str(sockaddr[0])
        if _is_blocked_ip(ip_text):
            raise CustomException(status_code=400, custom_code=10005, detail=f"目标主机 {hostname} 解析到受限内网地址，已拒绝访问")


class HttpExecutor(BaseExecutor):
    """基于 httpx.AsyncClient 的 HTTP/Webhook 任务执行器。"""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """允许在单元测试中注入自定义 httpx 传输层。"""
        self._transport = transport

    def validate_config(self, config: dict[str, Any]) -> None:
        """校验 HTTP 执行器配置的 URL、方法、体类型与期望状态码。"""
        if not isinstance(config, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="executor_config 必须为对象")

        url = str(config.get("url", "")).strip()
        parsed = urlparse(url)
        if not url or parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise CustomException(status_code=400, custom_code=10006, detail="HTTP 执行器必须提供合法的 http/https url")

        method = str(config.get("method", "GET")).upper().strip()
        if method not in ALLOWED_HTTP_METHODS:
            raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的 HTTP 方法: {method}")

        headers = config.get("headers")
        if headers is not None and not isinstance(headers, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="HTTP headers 必须为对象")

        params = config.get("params")
        if params is not None and not isinstance(params, dict):
            raise CustomException(status_code=400, custom_code=10006, detail="HTTP params 必须为对象")

        body_type = str(config.get("body_type", "json")).lower().strip()
        if body_type not in ALLOWED_BODY_TYPES:
            raise CustomException(status_code=400, custom_code=10006, detail=f"不支持的 body_type: {body_type}")

        expected = config.get("expected_status_codes")
        if expected is not None:
            if not isinstance(expected, list) or not expected or not all(isinstance(code, int) and 100 <= code <= 599 for code in expected):
                raise CustomException(status_code=400, custom_code=10006, detail="expected_status_codes 必须为有效 HTTP 状态码整数列表")

    async def execute(self, ctx: ExecutionContext) -> ExecutionResult:
        """发送异步 HTTP 请求，按规则校验响应并记录脱敏日志。"""
        config = ctx.executor_config
        self.validate_config(config)

        settings = get_config()
        url = str(config["url"]).strip()
        method = str(config.get("method", "GET")).upper().strip()
        headers = {str(k): str(v) for k, v in (config.get("headers") or {}).items()}
        params = config.get("params") or None
        body = config.get("body")
        body_type = str(config.get("body_type", "json")).lower().strip()
        expected_codes: list[int] = config.get("expected_status_codes") or list(range(200, 300))
        response_contains = config.get("response_contains")
        follow_redirects = bool(config.get("follow_redirects", False))

        masked_headers = mask_sensitive_data(headers)
        await ctx.log(f"发起 HTTP 请求: {method} {url} headers={masked_headers}", LogStreamType.SYSTEM)

        try:
            await _validate_target_network(url, allow_private_network=settings.EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK)
        except CustomException as exc:
            await ctx.log(f"SSRF 安全校验拦截: {exc.detail}", LogStreamType.STDERR)
            return ExecutionResult(succeeded=False, error_message=str(exc.detail))

        request_kwargs: dict[str, Any] = {
            "headers": headers,
            "params": params,
        }
        if body is not None and method not in {"GET", "HEAD"}:
            if body_type == "json":
                request_kwargs["json"] = body
            elif body_type == "form":
                request_kwargs["data"] = body
            else:
                request_kwargs["content"] = str(body)

        timeout = httpx.Timeout(ctx.timeout_seconds)
        client_kwargs: dict[str, Any] = {
            "timeout": timeout,
            "follow_redirects": False,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        current_url = url
        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                response: httpx.Response | None = None
                for hop in range(MAX_REDIRECT_HOPS + 1):
                    response = await client.request(method, current_url, **request_kwargs)
                    if not follow_redirects or response.status_code not in {301, 302, 303, 307, 308}:
                        break
                    location = response.headers.get("location")
                    if not location:
                        break
                    if hop == MAX_REDIRECT_HOPS:
                        return ExecutionResult(
                            succeeded=False,
                            http_status=response.status_code,
                            error_message=f"HTTP 重定向次数超过上限({MAX_REDIRECT_HOPS})",
                        )
                    next_url = urljoin(current_url, location)
                    await _validate_target_network(next_url, allow_private_network=settings.EXECUTOR_HTTP_ALLOW_PRIVATE_NETWORK)
                    current_url = next_url
                    if response.status_code == 303:
                        method = "GET"
                        request_kwargs.pop("json", None)
                        request_kwargs.pop("data", None)
                        request_kwargs.pop("content", None)

                assert response is not None
                raw_bytes = response.content[: settings.EXECUTOR_HTTP_MAX_RESPONSE_BYTES]
                truncated = len(response.content) > settings.EXECUTOR_HTTP_MAX_RESPONSE_BYTES
                body_preview = raw_bytes.decode("utf-8", errors="replace")
                if truncated:
                    body_preview += "...[响应体超长已截断]"

                await ctx.log(f"HTTP 响应状态码: {response.status_code}", LogStreamType.STDOUT)
                if body_preview:
                    await ctx.log(body_preview, LogStreamType.STDOUT)

                if response.status_code not in expected_codes:
                    error_msg = f"HTTP 状态码 {response.status_code} 不在预期列表 {expected_codes} 中"
                    await ctx.log(error_msg, LogStreamType.STDERR)
                    return ExecutionResult(
                        succeeded=False,
                        http_status=response.status_code,
                        result_summary=body_preview[:500],
                        error_message=error_msg,
                    )

                if response_contains and str(response_contains) not in body_preview:
                    error_msg = f"HTTP 响应体未包含预期内容: {response_contains}"
                    await ctx.log(error_msg, LogStreamType.STDERR)
                    return ExecutionResult(
                        succeeded=False,
                        http_status=response.status_code,
                        result_summary=body_preview[:500],
                        error_message=error_msg,
                    )

                return ExecutionResult(
                    succeeded=True,
                    http_status=response.status_code,
                    result_summary=f"HTTP {response.status_code}: {body_preview[:300]}".strip(),
                )
        except httpx.TimeoutException as exc:
            error_msg = f"HTTP 请求超时({ctx.timeout_seconds}s): {exc}"
            await ctx.log(error_msg, LogStreamType.STDERR)
            raise TimeoutError(error_msg) from exc
        except httpx.HTTPError as exc:
            error_msg = f"HTTP 请求异常: {exc}"
            await ctx.log(error_msg, LogStreamType.STDERR)
            return ExecutionResult(succeeded=False, error_message=error_msg)
