# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:50:00
# @Author  : yangyuexiong
# @File    : auth_service.py

"""用户认证、会话签发、令牌刷新与登出服务（兼容 Redis 与纯 DB 双模式）。"""

import json
import secrets
from datetime import timedelta
from typing import Any

import shortuuid
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.enums import LoginType
from app.core.security import access_cache_key, hash_token
from app.db.redis_client import get_redis_pool
from app.models.base import shanghai_now
from app.models.system.admin import Admin
from app.models.system.user_session import UserSession
from app.services.system.audit_service import record_audit_log


async def _cache_access_token(token_hash: str, payload: dict[str, Any], ttl: int) -> None:
    """在启用 Redis 时将访问令牌元数据写入缓存。"""
    settings = get_config()
    if not settings.REDIS_ENABLED:
        return
    try:
        pool = await get_redis_pool()
        await pool.set(access_cache_key(token_hash), json.dumps(payload), ex=ttl)
    except Exception as exc:
        logger.warning(f"写入 Redis 认证缓存失败，继续使用数据库会话: {exc}")


async def _evict_access_tokens(token_hashes: list[str]) -> None:
    """在启用 Redis 时批量清除已吊销访问令牌的缓存。"""
    settings = get_config()
    if not settings.REDIS_ENABLED or not token_hashes:
        return
    try:
        pool = await get_redis_pool()
        keys = [access_cache_key(item) for item in token_hashes]
        await pool.delete(*keys)
    except Exception as exc:
        logger.warning(f"清理 Redis 认证缓存失败: {exc}")


def serialize_user_profile(user: Admin) -> dict[str, Any]:
    """序列化对外暴露的脱敏用户信息。"""
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "mail": user.mail,
        "phone": user.phone,
        "role": user.role,
        "login_type": user.login_type,
        "status": user.status,
        "last_login_time": user.to_dict(include={"last_login_time"}).get("last_login_time"),
        "create_time": user.to_dict(include={"create_time"}).get("create_time"),
    }


async def revoke_user_sessions(db: AsyncSession, user_id: int) -> int:
    """吊销指定用户的全部活跃会话并清理对应缓存。"""
    stmt = select(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.revoked.is_(False),
        UserSession.is_deleted == 0,
    )
    sessions = (await db.execute(stmt)).scalars().all()
    if not sessions:
        return 0
    hashes: list[str] = []
    for item in sessions:
        item.revoked = True
        hashes.append(item.access_token_hash)
    await _evict_access_tokens(hashes)
    return len(sessions)


async def login_user(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    client_ip: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """校验用户名与密码并签发新的访问令牌和刷新令牌。"""
    stmt = select(Admin).where(Admin.username == username, Admin.is_deleted == 0)
    user = (await db.execute(stmt)).scalars().first()
    if not user or not await user.verify_password(password):
        raise CustomException(status_code=401, detail="用户名或密码错误")
    if user.status != 1:
        raise CustomException(status_code=403, custom_code=403, detail="当前账号已被禁用")

    settings = get_config()
    if user.login_type == LoginType.single.value:
        await revoke_user_sessions(db, user.id)

    now = shanghai_now(naive=True)
    access_ttl = settings.AUTH_ACCESS_TOKEN_EXPIRE_SECONDS
    refresh_ttl = settings.AUTH_REFRESH_TOKEN_EXPIRE_SECONDS
    access_token = secrets.token_urlsafe(32)
    refresh_token = secrets.token_urlsafe(48)
    access_hash = hash_token(access_token)
    refresh_hash = hash_token(refresh_token)

    session = UserSession(
        session_id=shortuuid.uuid(),
        user_id=user.id,
        access_token_hash=access_hash,
        refresh_token_hash=refresh_hash,
        access_expires_at=now + timedelta(seconds=access_ttl),
        refresh_expires_at=now + timedelta(seconds=refresh_ttl),
        revoked=False,
        client_ip=client_ip,
        user_agent=(user_agent or "")[:255] or None,
    )
    user.last_login_time = now
    db.add(session)
    await record_audit_log(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        summary=f"用户 {user.username} 登录系统",
        operator=user,
        detail={
            "session_id": session.session_id,
            "login_type": user.login_type,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()

    await _cache_access_token(
        access_hash,
        {
            "user_id": user.id,
            "session_id": session.session_id,
            "role": user.role,
        },
        access_ttl,
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": access_ttl,
        "user": serialize_user_profile(user),
    }


async def refresh_user_session(
    db: AsyncSession,
    *,
    refresh_token: str,
    client_ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """使用刷新令牌轮换新的访问令牌与刷新令牌。"""
    if not refresh_token or not refresh_token.strip():
        raise CustomException(status_code=401, detail="缺少刷新令牌")

    now = shanghai_now(naive=True)
    refresh_hash = hash_token(refresh_token.strip())
    stmt = select(UserSession).where(
        UserSession.refresh_token_hash == refresh_hash,
        UserSession.revoked.is_(False),
        UserSession.is_deleted == 0,
        UserSession.refresh_expires_at > now,
    )
    session = (await db.execute(stmt)).scalars().first()
    if not session:
        raise CustomException(status_code=401, detail="刷新令牌无效或已过期，请重新登录")

    user_stmt = select(Admin).where(Admin.id == session.user_id, Admin.is_deleted == 0)
    user = (await db.execute(user_stmt)).scalars().first()
    if not user or user.status != 1:
        session.revoked = True
        await db.commit()
        await _evict_access_tokens([session.access_token_hash])
        raise CustomException(status_code=401, detail="账号不可用，请重新登录")

    settings = get_config()
    access_ttl = settings.AUTH_ACCESS_TOKEN_EXPIRE_SECONDS
    refresh_ttl = settings.AUTH_REFRESH_TOKEN_EXPIRE_SECONDS
    old_access_hash = session.access_token_hash

    new_access_token = secrets.token_urlsafe(32)
    new_refresh_token = secrets.token_urlsafe(48)
    new_access_hash = hash_token(new_access_token)
    new_refresh_hash = hash_token(new_refresh_token)

    session.access_token_hash = new_access_hash
    session.refresh_token_hash = new_refresh_hash
    session.access_expires_at = now + timedelta(seconds=access_ttl)
    session.refresh_expires_at = now + timedelta(seconds=refresh_ttl)
    if client_ip:
        session.client_ip = client_ip
    if user_agent:
        session.user_agent = user_agent[:255]
    await db.commit()

    await _evict_access_tokens([old_access_hash])
    await _cache_access_token(
        new_access_hash,
        {
            "user_id": user.id,
            "session_id": session.session_id,
            "role": user.role,
        },
        access_ttl,
    )
    return {
        "access_token": new_access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
        "expires_in": access_ttl,
        "user": serialize_user_profile(user),
    }


async def logout_user(
    db: AsyncSession,
    *,
    raw_access_token: str,
    user: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """吊销当前访问令牌对应的登录会话并清除缓存。"""
    token_hash = hash_token(raw_access_token)
    stmt = select(UserSession).where(
        UserSession.access_token_hash == token_hash,
        UserSession.revoked.is_(False),
        UserSession.is_deleted == 0,
    )
    session = (await db.execute(stmt)).scalars().first()
    if session:
        session.revoked = True
    await record_audit_log(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=user.id,
        summary=f"用户 {user.username} 退出登录",
        operator=user,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    await _evict_access_tokens([token_hash])
