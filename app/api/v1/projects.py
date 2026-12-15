# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : projects.py

"""项目与项目成员 RBAC 管理路由。"""

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.response import api_response
from app.core.security import get_current_user
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.schemas.projects.project import ProjectCreateIn, ProjectMemberIn, ProjectMemberUpdateIn, ProjectQuery, ProjectUpdateIn
from app.services.projects.project_service import (
    add_project_member,
    create_project,
    delete_project,
    get_project_detail,
    list_project_members,
    list_projects,
    remove_project_member,
    update_project,
    update_project_member,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", summary="分页查询可见项目列表")
async def api_list_projects(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    keyword: str | None = Query(default=None, max_length=128, description="按编码或名称模糊搜索"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """按当前用户权限范围分页查询项目目录。"""
    query = ProjectQuery(page=page, size=size, keyword=keyword)
    result = await list_projects(db, query=query, user=current_user)
    return api_response(data=result)


@router.post("", summary="创建新项目")
async def api_create_project(
    payload: ProjectCreateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """创建新项目并将创建人自动设为项目维护者。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_project(db, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.get("/{project_id}", summary="获取项目详情")
async def api_get_project(
    project_id: int,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """返回指定项目的详细信息。"""
    result = await get_project_detail(db, project_id=project_id, user=current_user)
    return api_response(data=result)


@router.put("/{project_id}", summary="编辑项目信息")
async def api_update_project(
    project_id: int,
    payload: ProjectUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """更新项目名称、描述与备注。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_project(db, project_id=project_id, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=203, data=result)


@router.delete("/{project_id}", summary="删除项目")
async def api_delete_project(
    project_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """在项目下无活跃任务时逻辑删除项目及成员关系。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await delete_project(db, project_id=project_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)


@router.get("/{project_id}/members", summary="查询项目成员列表")
async def api_list_project_members(
    project_id: int,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """返回指定项目的有效成员与角色清单。"""
    result = await list_project_members(db, project_id=project_id, user=current_user)
    return api_response(data=result)


@router.post("/{project_id}/members", summary="添加项目成员")
async def api_add_project_member(
    project_id: int,
    payload: ProjectMemberIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """向项目添加指定用户并授予项目角色。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await add_project_member(db, project_id=project_id, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.put("/{project_id}/members/{user_id}", summary="修改项目成员角色")
async def api_update_project_member(
    project_id: int,
    user_id: int,
    payload: ProjectMemberUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """调整指定项目成员的角色权限。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_project_member(
        db,
        project_id=project_id,
        user_id=user_id,
        payload=payload,
        operator=current_user,
        request_id=request_id,
        client_ip=client_ip,
    )
    return api_response(code=203, data=result)


@router.delete("/{project_id}/members/{user_id}", summary="移除项目成员")
async def api_remove_project_member(
    project_id: int,
    user_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """将指定用户从项目中移除。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await remove_project_member(db, project_id=project_id, user_id=user_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)
