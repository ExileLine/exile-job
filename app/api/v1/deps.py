# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : deps.py

"""API 路由层通用请求上下文提取工具（避免服务层依赖 FastAPI Request）。"""

from fastapi import Request


def extract_request_meta(request: Request) -> tuple[str | None, str | None, str | None]:
    """提取请求标识、客户端真实 IP 与 User-Agent。"""
    request_id = getattr(request.state, "request_id", None) or request.headers.get("x-request-id")
    xff = request.headers.get("x-forwarded-for")
    if xff:
        client_ip = xff.split(",")[0].strip()
    elif request.client:
        client_ip = request.client.host
    else:
        client_ip = None
    user_agent = request.headers.get("user-agent")
    return request_id, client_ip, user_agent
