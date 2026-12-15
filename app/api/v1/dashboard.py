# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:40:00
# @Author  : yangyuexiong
# @File    : dashboard.py

"""调度总览统计路由。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.response import api_response
from app.core.security import get_current_user
from app.db.session import get_db_session
from app.models.system.admin import Admin
from app.services.dashboard.dashboard_service import get_dashboard_summary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", summary="获取调度平台总览指标与异常摘要")
async def api_dashboard_summary(
    project_id: int | None = Query(default=None, ge=1, description="可选项目 ID 过滤"),
    current_user: Admin = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """聚合当前用户权限范围内的任务数、今日执行成功率、近期异常与节点健康摘要。"""
    result = await get_dashboard_summary(db, user=current_user, project_id=project_id)
    return api_response(data=result)
