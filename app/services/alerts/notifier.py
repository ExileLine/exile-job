# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : notifier.py

"""多渠道告警消息格式化与异步 HTTP 投递器（飞书 / 钉钉 / 企微 / 通用 Webhook）。"""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.core.config import get_config
from app.core.enums import AlertChannelType


@dataclass
class AlertNotifyResult:
    """单次告警渠道 HTTP 投递结果。"""

    succeeded: bool
    http_status: int | None = None
    response_summary: str = ""
    error_message: str | None = None


def _build_feishu_sign(secret: str, timestamp: str) -> str:
    """计算飞书自定义机器人签名。"""
    string_to_sign = f"{timestamp}\n{secret}".encode()
    hmac_code = hmac.new(string_to_sign, digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def _build_dingtalk_sign(secret: str, timestamp_ms: str) -> str:
    """计算钉钉自定义机器人加签值。"""
    string_to_sign = f"{timestamp_ms}\n{secret}".encode()
    hmac_code = hmac.new(secret.encode("utf-8"), string_to_sign, digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def _append_query_params(url: str, extra_params: dict[str, str]) -> str:
    """向 URL 安全追加查询参数。"""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update(extra_params)
    return urlunparse(parsed._replace(query=urlencode(query)))


def build_channel_request(
    channel_type: AlertChannelType | str,
    config: dict[str, Any],
    *,
    title: str,
    message: str,
    payload: dict[str, Any],
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """按告警渠道类型构建目标 URL、请求头与请求体 JSON。"""
    resolved = AlertChannelType(channel_type)
    url = str(config.get("url", "")).strip()
    secret = str(config.get("secret", "") or "").strip()
    headers: dict[str, str] = {
        "Content-Type": "application/json",
    }
    if isinstance(config.get("headers"), dict):
        for key, value in config["headers"].items():
            headers[str(key)] = str(value)

    full_text = f"{title}\n{message}".strip()

    if resolved == AlertChannelType.FEISHU:
        body: dict[str, Any] = {
            "msg_type": "text",
            "content": {
                "text": full_text,
            },
        }
        if secret:
            ts = str(int(time.time()))
            body["timestamp"] = ts
            body["sign"] = _build_feishu_sign(secret, ts)
        return url, headers, body

    if resolved == AlertChannelType.DINGTALK:
        target_url = url
        if secret:
            ts_ms = str(int(time.time() * 1000))
            sign = _build_dingtalk_sign(secret, ts_ms)
            target_url = _append_query_params(
                url,
                {
                    "timestamp": ts_ms,
                    "sign": sign,
                },
            )
        body = {
            "msgtype": "text",
            "text": {
                "content": full_text,
            },
        }
        return target_url, headers, body

    if resolved == AlertChannelType.WECOM:
        body = {
            "msgtype": "text",
            "text": {
                "content": full_text,
            },
        }
        return url, headers, body

    # 通用 Webhook
    body = {
        "title": title,
        "message": message,
        **payload,
    }
    if secret:
        raw_bytes = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
        headers["X-Exile-Signature"] = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
    return url, headers, body


async def send_alert_notification(
    channel_type: AlertChannelType | str,
    config: dict[str, Any],
    *,
    title: str,
    message: str,
    payload: dict[str, Any],
    transport: httpx.AsyncBaseTransport | None = None,
) -> AlertNotifyResult:
    """使用异步 httpx 客户端向目标告警渠道投递通知。"""
    settings = get_config()
    url, headers, body = build_channel_request(channel_type, config, title=title, message=message, payload=payload)
    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(settings.ALERT_HTTP_TIMEOUT_SECONDS),
        "follow_redirects": False,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.post(url, headers=headers, json=body)
            preview = response.text[:500]
            if 200 <= response.status_code < 300:
                return AlertNotifyResult(
                    succeeded=True,
                    http_status=response.status_code,
                    response_summary=f"HTTP {response.status_code}: {preview}".strip(),
                )
            return AlertNotifyResult(
                succeeded=False,
                http_status=response.status_code,
                response_summary=f"HTTP {response.status_code}: {preview}".strip(),
                error_message=f"上游告警渠道返回非 2xx 状态码: {response.status_code}",
            )
    except httpx.TimeoutException as exc:
        return AlertNotifyResult(succeeded=False, error_message=f"告警请求超时: {exc}")
    except httpx.HTTPError as exc:
        return AlertNotifyResult(succeeded=False, error_message=f"告警网络请求失败: {exc}")
