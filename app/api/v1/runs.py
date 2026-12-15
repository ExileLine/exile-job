# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : runs.py

"""任务执行实例查询、取消、重试与日志拉取路由。"""

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import extract_request_meta
from app.core.enums import RunStatus, TriggerSource
from app.core.response import api_response
from app.core.security import get_current_user
from app.db import session as db_session
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.schemas.runs.run import RunQuery
from app.services.runs.run_service import cancel_run, get_run_detail, get_run_logs, list_runs, retry_run

router = APIRouter(prefix="/runs", tags=["runs"])


@router.get("", summary="分页查询任务执行记录")
async def api_list_runs(
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=200, description="每页数量"),
    project_id: int | None = Query(default=None, ge=1, description="按项目 ID 筛选"),
    job_id: int | None = Query(default=None, ge=1, description="按任务 ID 筛选"),
    run_status: RunStatus | None = Query(default=None, description="按执行状态筛选"),
    trigger_source: TriggerSource | None = Query(default=None, description="按触发来源筛选"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """按权限与条件分页查询任务执行流水。"""
    query = RunQuery(
        page=page,
        size=size,
        project_id=project_id,
        job_id=job_id,
        run_status=run_status,
        trigger_source=trigger_source,
    )
    result = await list_runs(db, query=query, user=current_user)
    return api_response(data=result)


@router.get("/{run_id}", summary="获取单个执行实例详情")
async def api_get_run(
    run_id: str,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """返回指定执行实例的完整状态、耗时、快照与结果摘要。"""
    result = await get_run_detail(db, run_id=run_id, user=current_user)
    return api_response(data=result)


@router.post("/{run_id}/cancel", summary="取消执行中的任务实例")
async def api_cancel_run(
    run_id: str,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """向排队中或运行中的任务实例发送取消信号。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await cancel_run(db, run_id=run_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(data=result)


@router.post("/{run_id}/retry", summary="手动重试任务执行实例")
async def api_retry_run(
    run_id: str,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """基于指定历史执行实例创建新的重试运行并立即派发。"""
    request_id, client_ip, _ = extract_request_meta(request)
    result = await retry_run(db, run_id=run_id, operator=current_user, request_id=request_id, client_ip=client_ip)
    return api_response(http_code=201, code=201, data=result)


@router.get("/{run_id}/logs", summary="增量拉取任务执行日志")
async def api_get_run_logs(
    run_id: str,
    after_seq: int = Query(default=0, ge=0, description="上次已拉取的最后日志序号"),
    limit: int = Query(default=200, ge=1, le=500, description="单次返回最大日志条数"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """按递增序号增量拉取指定执行实例的分段日志。"""
    result = await get_run_logs(db, run_id=run_id, user=current_user, after_seq=after_seq, limit=limit)
    return api_response(data=result)


@router.get("/{run_id}/logs/stream", summary="SSE 实时推送任务执行日志")
async def api_stream_run_logs(
    run_id: str,
    request: Request,
    after_seq: int = Query(default=0, ge=0, description="起始日志序号"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """通过 Server-Sent Events 按递增序号流式推送执行日志，进入终态后自动结束流。"""
    # 在建立流式响应前先校验存在性与项目查看权限，避免建立流后再抛异常。
    await get_run_detail(db, run_id=run_id, user=current_user)

    async def event_generator():
        """循环读取增量日志并推送 SSE 事件。"""
        cursor = after_seq
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            async with db_session.AsyncSessionLocal() as stream_db:
                chunk = await get_run_logs(stream_db, run_id=run_id, user=current_user, after_seq=cursor, limit=200)

            for item in chunk["items"]:
                payload = json.dumps(item, ensure_ascii=False)
                yield f"event: log\ndata: {payload}\n\n"
                cursor = item["seq"]
                idle_ticks = 0

            status_payload = json.dumps(
                {
                    "run_id": chunk["run_id"],
                    "run_status": chunk["run_status"],
                    "is_terminal": chunk["is_terminal"],
                    "next_seq": cursor,
                },
                ensure_ascii=False,
            )
            if chunk["is_terminal"]:
                yield f"event: status\ndata: {status_payload}\n\n"
                break

            idle_ticks += 1
            if idle_ticks % 10 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
