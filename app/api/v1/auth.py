# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : auth.py

"""用户登录、令牌刷新、登出与个人信息路由。"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.config import get_config
from app.core.response import api_response
from app.core.security import extract_bearer_token, get_current_user
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.schemas.system.auth import LoginIn, RefreshTokenIn
from app.services.system.auth_service import login_user, logout_user, refresh_user_session, serialize_user_profile

router = APIRouter(prefix="/auth", tags=["auth"])


def _attach_refresh_cookie(response, refresh_token: str) -> None:
    """将刷新令牌写入 HttpOnly Cookie，供前端无本地存储自动续期使用。"""
    settings = get_config()
    response.set_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.AUTH_REFRESH_TOKEN_EXPIRE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.AUTH_REFRESH_COOKIE_SECURE,
        path="/api/v1/auth",
    )


@router.post("/login", summary="用户名密码登录")
async def auth_login(
    payload: LoginIn,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
):
    """校验凭据并返回访问令牌、刷新令牌与脱敏用户信息。"""
    request_id, client_ip, user_agent = extract_request_meta(request)
    result = await login_user(
        db,
        username=payload.username.strip(),
        password=payload.password,
        client_ip=client_ip,
        user_agent=user_agent,
        request_id=request_id,
    )
    response = api_response(data=result)
    _attach_refresh_cookie(response, result["refresh_token"])
    return response


@router.post("/refresh", summary="刷新访问令牌")
async def auth_refresh(
    request: Request,
    payload: RefreshTokenIn | None = None,
    db: AsyncSession = Depends(get_db_session),
):
    """使用请求体或 HttpOnly Cookie 中的刷新令牌轮换新会话。"""
    settings = get_config()
    _, client_ip, user_agent = extract_request_meta(request)
    raw_refresh = (payload.refresh_token if payload else None) or request.cookies.get(settings.AUTH_REFRESH_COOKIE_NAME, "")
    result = await refresh_user_session(
        db,
        refresh_token=raw_refresh,
        client_ip=client_ip,
        user_agent=user_agent,
    )
    response = api_response(data=result)
    _attach_refresh_cookie(response, result["refresh_token"])
    return response


@router.post("/logout", summary="退出当前登录会话")
async def auth_logout(
    request: Request,
    raw_token: str = Depends(extract_bearer_token),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """吊销当前会话并清除刷新令牌 Cookie。"""
    settings = get_config()
    request_id, client_ip, _ = extract_request_meta(request)
    await logout_user(
        db,
        raw_access_token=raw_token,
        user=current_user,
        request_id=request_id,
        client_ip=client_ip,
    )
    response = api_response(message="已退出登录")
    response.delete_cookie(key=settings.AUTH_REFRESH_COOKIE_NAME, path="/api/v1/auth")
    return response


@router.get("/me", summary="获取当前登录用户信息")
async def auth_me(current_user: Admin = Depends(get_current_user)):
    """返回当前认证用户的脱敏个人资料与角色信息。"""
    return api_response(data=serialize_user_profile(current_user))
