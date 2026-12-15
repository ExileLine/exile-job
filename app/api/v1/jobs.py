# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : jobs.py

"""定时任务管理、启停、手动触发与调度预览路由。"""

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.enums import ExecutorType, TriggerType
from app.core.response import api_response
from app.core.security import get_current_user
from app.db.session import get_db_session
from app.executors.builtin_executor import list_builtin_handlers
from app.models.system.admin import Admin
from app.schemas.jobs.job import JobCreateIn, JobQuery, JobTriggerIn, JobUpdateIn, SchedulePreviewIn
from app.services.jobs.job_service import (
    create_job,
    delete_job,
    get_job_detail,
    list_jobs,
    preview_job_schedule,
    set_job_enabled,
    trigger_job_manually,
    update_job,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", summary="分页查询定时任务列表")
async def api_list_jobs(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按所属项目 ID 筛选"),
    keyword: str | None = Query(default=None, max_length=128, description="按任务标识或名称模糊搜索"),
    enabled: bool | None = Query(default=None, description="按启停状态筛选"),
    trigger_type: TriggerType | None = Query(default=None, description="按触发器类型筛选"),
    executor_type: ExecutorType | None = Query(default=None, description="按执行器类型筛选"),
    tag: str | None = Query(default=None, max_length=64, description="按标签精确筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """按权限与组合筛选条件分页查询定时任务目录。"""
    query = JobQuery(
        page=page,
        size=size,
        project_id=project_id,
        keyword=keyword,
        enabled=enabled,
        trigger_type=trigger_type,
        executor_type=executor_type,
        tag=tag,
    )
    result = await list_jobs(db, query=query, user=current_user)
    return api_response(data=result)


@router.post("/preview-schedule", summary="预览触发器未来执行时间")
async def api_preview_schedule(
    payload: SchedulePreviewIn,
    _current_user: Admin = Depends(get_current_user),
):
    """无状态校验触发器配置并返回未来 N 次触发时间预览。"""
    result = preview_job_schedule(payload)
    return api_response(data=result)


@router.get("/builtin-handlers", summary="查询内置白名单任务函数列表")
async def api_list_builtin_handlers(_current_user: Admin = Depends(get_current_user)):
    """返回平台已注册可调度的内置 Python 函数列表。"""
    return api_response(data=list_builtin_handlers())


@router.post("", summary="创建定时任务")
async def api_create_job(
    payload: JobCreateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """校验配置后创建新定时任务并计算首次计划执行时间。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await create_job(db, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.get("/{job_id}", summary="获取定时任务详情")
async def api_get_job(
    job_id: int,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """返回指定任务的脱敏配置与调度状态详情。"""
    result = await get_job_detail(db, job_id=job_id, user=current_user)
    return api_response(data=result)


@router.put("/{job_id}", summary="更新定时任务配置")
async def api_update_job(
    job_id: int,
    payload: JobUpdateIn,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """基于乐观锁版本号更新定时任务，版本冲突返回 409。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await update_job(db, job_id=job_id, payload=payload, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=203, data=result)


@router.delete("/{job_id}", summary="删除定时任务")
async def api_delete_job(
    job_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """逻辑删除指定定时任务并立即停止后续自动调度。"""
    request_id, client_ip, _ = extract_request_meta(request)
    await delete_job(db, job_id=job_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(code=204)


@router.post("/{job_id}/enable", summary="启用定时任务调度")
async def api_enable_job(
    job_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """启用定时任务自动调度并重新计算下次执行时间。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await set_job_enabled(db, job_id=job_id, enabled=True, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(data=result)


@router.post("/{job_id}/disable", summary="停用定时任务调度")
async def api_disable_job(
    job_id: int,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """停用定时任务自动调度并清空下次计划执行时间。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await set_job_enabled(db, job_id=job_id, enabled=False, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(data=result)


@router.post("/{job_id}/trigger", summary="手动立即触发一次任务执行")
async def api_trigger_job(
    job_id: int,
    request: Request,
    payload: JobTriggerIn | None = None,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """手动触发任务并立即派发执行实例，支持临时参数覆盖。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await trigger_job_manually(
        db,
        job_id=job_id,
        payload=payload or JobTriggerIn(),
        operator=current_user,
        request_id=request_id,
        client_ip=client_ip,
    )
    return api_response(http_code=201, code=201, data=result)
