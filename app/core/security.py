# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:50:00
# @Author  : yangyuexiong
# @File    : security.py

"""认证令牌校验、双模式会话读取与 RBAC 权限依赖。"""

import hashlib
import json
import secrets
from typing import Any

from fastapi import Depends, Header
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.enums import ProjectRole, SystemRole
from app.db.redis_client import get_redis_pool, get_value, set_key_value
from app.db.session import get_db_session
from app.models.base import shanghai_now
from app.models.projects.project import Project
from app.models.projects.project_member import ProjectMember
from app.models.system.admin import Admin
from app.models.system.user_session import UserSession

PROJECT_ROLE_RANK: dict[str, int] = {
    ProjectRole.VIEWER.value: 1,
    ProjectRole.OPERATOR.value: 2,
    ProjectRole.MAINTAINER.value: 3,
}

AUTH_ACCESS_CACHE_PREFIX = "ej:auth:access:"


def hash_token(raw_token: str) -> str:
    """使用 SHA-256 计算令牌摘要，避免数据库或缓存日志存储明文。"""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def access_cache_key(token_hash: str) -> str:
    """生成访问令牌对应的 Redis 缓存键名。"""
    return f"{AUTH_ACCESS_CACHE_PREFIX}{token_hash}"


class Token:
    """兼容旧版 Redis 令牌管理器，支持单端与多端登录。"""

    def __init__(self) -> None:
        """初始化令牌及有效期。"""
        self.token: str | None = None
        self.timeout = 3600 * 24 * 30

    async def gen_token(self) -> str:
        """生成并保存随机登录令牌。"""
        token = secrets.token_urlsafe(32)
        self.token = token
        return token

    @staticmethod
    async def get_user_info(token: str) -> dict[str, Any] | bool:
        """按令牌读取用户信息。"""
        query_user_info = await get_value(token)
        if not query_user_info:
            return False
        user_info = json.loads(query_user_info)
        return user_info

    @staticmethod
    def _token_index_key(key: str) -> str:
        """构建按用户键维护活跃令牌集合的 Redis 索引键。"""
        return f"{key}__tokens"

    async def revoke_tokens(self, key: str) -> int:
        """通过用户令牌集合索引撤销该用户的全部旧令牌，避免使用 KEYS 扫描。"""
        pool = await get_redis_pool()
        index_key = self._token_index_key(key)
        old_tokens = [token for token in await pool.smembers(index_key) if token]
        if not old_tokens:
            return 0
        logger.debug(f"revoke tokens: index={index_key} count={len(old_tokens)}")
        await pool.delete(*old_tokens, index_key)
        return len(old_tokens)

    async def _store_token(self, key: str, user_info_json_str: str) -> str:
        """生成新令牌并写入用户信息与用户令牌集合索引。"""
        await self.gen_token()
        pool = await get_redis_pool()
        index_key = self._token_index_key(key)
        await set_key_value(self.token, user_info_json_str, self.timeout)
        await pool.sadd(index_key, self.token)
        await pool.expire(index_key, self.timeout)
        return self.token

    async def single_login(self, key: str, user_info_json_str: str) -> None:
        """撤销同一用户的旧令牌后登记本次登录。"""
        await self.revoke_tokens(key)
        await self._store_token(key, user_info_json_str)

    async def many_login(self, key: str, user_info_json_str: str) -> None:
        """登记允许多端并存的登录令牌。"""
        await self._store_token(key, user_info_json_str)


def extract_bearer_token(
    authorization: str | None = Header(default=None),
    token: str | None = Header(default=None),
) -> str:
    """优先从 Authorization Bearer 请求头提取令牌，同时兼容旧 token 头。"""
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    if token and token.strip():
        return token.strip()
    raise CustomException(status_code=401, detail="未授权，请先登录")


async def _try_read_access_cache(token_hash: str) -> dict[str, Any] | None:
    """在启用 Redis 且连接池可用时尝试读取访问令牌缓存。"""
    settings = get_config()
    if not settings.REDIS_ENABLED:
        return None
    try:
        pool = await get_redis_pool()
        raw = await pool.get(access_cache_key(token_hash))
    except Exception as exc:
        logger.warning(f"读取 Redis 认证缓存失败，回退数据库校验: {exc}")
        return None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def get_current_user(
    raw_token: str = Depends(extract_bearer_token),
    db: AsyncSession = Depends(get_db_session),
) -> Admin:
    """根据访问令牌解析并返回当前有效的已登录用户。"""
    token_hash = hash_token(raw_token)
    user_id: int | None = None

    cached = await _try_read_access_cache(token_hash)
    if cached is not None:
        try:
            user_id = int(cached["user_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CustomException(status_code=401, detail="无效的认证会话") from exc
    else:
        now = shanghai_now(naive=True)
        session_stmt = select(UserSession).where(
            UserSession.access_token_hash == token_hash,
            UserSession.revoked.is_(False),
            UserSession.is_deleted == 0,
            UserSession.access_expires_at > now,
        )
        user_session = (await db.execute(session_stmt)).scalars().first()
        if not user_session:
            raise CustomException(status_code=401, detail="未授权或登录已过期")
        user_id = user_session.user_id

    admin_stmt = select(Admin).where(Admin.id == user_id, Admin.is_deleted == 0)
    admin = (await db.execute(admin_stmt)).scalars().first()
    if not admin:
        raise CustomException(status_code=401, detail="当前账号不存在或已被删除")
    if admin.status != 1:
        raise CustomException(status_code=403, detail="当前账号已被禁用")
    return admin


async def require_super_admin(current_user: Admin = Depends(get_current_user)) -> Admin:
    """校验当前用户具备系统超级管理员角色。"""
    if current_user.role != SystemRole.SUPER_ADMIN.value:
        raise CustomException(status_code=403, custom_code=403, detail="需要系统管理员权限")
    return current_user


async def get_accessible_project_ids(db: AsyncSession, user: Admin) -> list[int] | None:
    """返回当前用户有权限访问的项目 ID 列表；超级管理员返回 None 表示全量可见。"""
    if user.role == SystemRole.SUPER_ADMIN.value:
        return None
    stmt = select(ProjectMember.project_id).where(
        ProjectMember.user_id == user.id,
        ProjectMember.is_deleted == 0,
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows)


async def check_project_permission(
    db: AsyncSession,
    user: Admin,
    project_id: int,
    min_role: ProjectRole = ProjectRole.VIEWER,
) -> Project:
    """校验目标项目存在且当前用户满足最低项目角色要求。

    Args:
        db: 异步数据库会话。
        user: 当前已登录用户。
        project_id: 目标项目 ID。
        min_role: 执行当前操作所需的最低项目角色。

    Returns:
        校验通过的目标项目 ORM 实例。

    Raises:
        CustomException: 项目不存在返回 404，权限不足返回 403。
    """
    project_stmt = select(Project).where(Project.id == project_id, Project.is_deleted == 0)
    project = (await db.execute(project_stmt)).scalars().first()
    if not project:
        raise CustomException(status_code=404, custom_code=10002, detail=f"项目 {project_id} 不存在")

    if user.role == SystemRole.SUPER_ADMIN.value:
        return project

    member_stmt = select(ProjectMember).where(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user.id,
        ProjectMember.is_deleted == 0,
    )
    member = (await db.execute(member_stmt)).scalars().first()
    if not member:
        raise CustomException(status_code=403, custom_code=403, detail="无权限访问该项目")

    required_rank = PROJECT_ROLE_RANK[min_role.value]
    actual_rank = PROJECT_ROLE_RANK.get(member.role, 0)
    if actual_rank < required_rank:
        raise CustomException(status_code=403, custom_code=403, detail=f"当前项目权限不足，需要 {min_role.value} 及以上角色")
    return project


async def get_token_header(token: str = Header()) -> dict[str, Any]:
    """保留旧版请求头令牌校验入口以兼容既有代码。"""
    query_user_info = await get_value(token)
    if not query_user_info:
        raise CustomException(status_code=401, detail="未授权")
    return json.loads(query_user_info)


async def check_admin_existence(
    user_info: dict[str, Any] = Depends(get_token_header),
    db: AsyncSession = Depends(get_db_session),
) -> Admin:
    """保留旧版用户存在性校验依赖以兼容既有代码。"""
    try:
        admin_id = int(user_info.get("id"))
    except (TypeError, ValueError) as exc:
        raise CustomException(status_code=401, detail="无效的用户身份") from exc
    stmt = select(Admin).where(Admin.id == admin_id, Admin.is_deleted == 0)
    admin = (await db.execute(stmt)).scalars().first()
    if not admin:
        raise CustomException(status_code=404, detail=f"后台用户 {admin_id} 不存在", custom_code=10002)
    return admin
