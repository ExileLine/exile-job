# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:40:00
# @Author  : yangyuexiong
# @File    : credentials.py

"""项目加密凭据管理路由。"""

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.enums import CredentialType
from app.core.response import api_response
from app.core.security import get_current_user
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.schemas.projects.credential import CredentialCreateIn, CredentialQuery, CredentialUpdateIn
from app.services.projects.credential_service import (
    create_credential,
    delete_credential,
    get_credential_detail,
    list_credentials,
    update_credential,
)

router = APIRouter(prefix="/credentials", tags=["credentials"])


@router.get("", summary="分页查询项目加密凭据（仅返回脱敏预览）")
async def api_list_credentials(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按所属项目 ID 筛选"),
    keyword: str | None = Query(default=None, max_length=128, description="按凭据键或名称搜索"),
    secret_type: CredentialType | None = Query(default=None, description="按凭据类型筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """分页返回当前用户有权限查看的项目凭据脱敏清单与引用计数。"""
    query = CredentialQuery(page=page, size=size, project_id=project_id, keyword=keyword, secret_type=secret_type)
    result = await list_credentials(db, query=query, user=current_user)
    return api_response(data=result)


@router.post("", summary="创建项目加密凭据")
async def api_create_credential(
    payload: CredentialCreateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """加密保存新凭据并返回掩码预览。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_credential(db, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.get("/{credential_id}", summary="获取单个凭据脱敏详情")
async def api_get_credential(
    credential_id: int,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """返回单个凭据的脱敏元信息与引用任务数。"""
    result = await get_credential_detail(db, credential_id=credential_id, user=current_user)
    return api_response(data=result)


@router.put("/{credential_id}", summary="编辑或轮换项目凭据")
async def api_update_credential(
    credential_id: int,
    payload: CredentialUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """更新凭据名称说明或安全轮换凭据密文。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_credential(
        db,
        credential_id=credential_id,
        payload=payload,
        operator=current_user,
        request_id=request_id,
        client_ip=client_ip,
    )
    return api_response(code=203, data=result)


@router.delete("/{credential_id}", summary="删除项目凭据")
async def api_delete_credential(
    credential_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """在确认无任务引用后逻辑删除指定凭据。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await delete_credential(db, credential_id=credential_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)
