# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : system.py

"""系统管理路由（用户管理、节点心跳观测、操作审计日志）。"""

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.enums import SystemRole
from app.core.response import api_response
from app.core.security import require_super_admin
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.schemas.system.user import UserCreateIn, UserQuery, UserUpdateIn
from app.services.system.audit_service import list_audit_logs
from app.services.system.node_service import list_cluster_nodes
from app.services.system.user_service import create_user, list_users, update_user

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/users", summary="分页查询系统用户列表")
async def api_list_users(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    keyword: str | None = Query(default=None, max_length=128, description="按用户名或昵称搜索"),
    role: SystemRole | None = Query(default=None, description="按系统角色筛选"),
    status: int | None = Query(default=None, ge=0, le=1, description="按账号状态筛选"),
    _admin: Admin = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """由系统管理员分页查询平台用户清单。"""
    query = UserQuery(page=page, size=size, keyword=keyword, role=role, status=status)
    result = await list_users(db, query)
    return api_response(data=result)


@router.post("/users", summary="创建系统用户")
async def api_create_user(
    payload: UserCreateIn,
    request: Request,
    admin: Admin = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """由系统管理员创建新的平台用户账号。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_user(db, payload=payload, operator=admin, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.put("/users/{user_id}", summary="更新系统用户")
async def api_update_user(
    user_id: int,
    payload: UserUpdateIn,
    request: Request,
    admin: Admin = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """由系统管理员更新用户信息、角色、启停状态或重置密码。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_user(db, user_id=user_id, payload=payload, operator=admin, request_id=request_id, client_ip=client_ip)
    return api_response(code=203, data=result)


@router.get("/nodes", summary="查询集群调度与执行节点状态")
async def api_list_nodes(
    _admin: Admin = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """查询已注册调度节点的心跳状态、主节点标识与活跃并发数。"""
    result = await list_cluster_nodes(db)
    return api_response(data=result)


@router.get("/audit-logs", summary="分页查询操作审计日志")
async def api_list_audit_logs(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按项目 ID 筛选"),
    resource_type: str | None = Query(default=None, max_length=64, description="按资源类型筛选"),
    action: str | None = Query(default=None, max_length=64, description="按动作标识筛选"),
    operator_id: int | None = Query(default=None, ge=1, description="按操作人 ID 筛选"),
    _admin: Admin = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """由系统管理员按条件分页检索平台操作审计日志。"""
    result = await list_audit_logs(
        db,
        page=page,
        size=size,
        project_id=project_id,
        resource_type=resource_type,
        action=action,
        operator_id=operator_id,
    )
    return api_response(data=result)
