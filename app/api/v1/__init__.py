# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:40:00
# @Author  : yangyuexiong
# @File    : __init__.py

"""API v1 路由聚合注册入口。"""

from fastapi import APIRouter

from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.credentials import router as credentials_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.health import router as health_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.projects import router as projects_router
from app.api.v1.runs import router as runs_router
from app.api.v1.system import router as system_router

api_router = APIRouter(prefix="/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(dashboard_router)
api_router.include_router(projects_router)
api_router.include_router(credentials_router)
api_router.include_router(jobs_router)
api_router.include_router(runs_router)
api_router.include_router(alerts_router)
api_router.include_router(system_router)
