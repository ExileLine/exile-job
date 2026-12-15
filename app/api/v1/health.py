# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:05:00
# @Author  : yangyuexiong
# @File    : health.py

"""服务存活与就绪探针路由。"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.custom_exception import CustomException
from app.core.response import api_response
from app.db.redis_client import get_redis_pool
from app.db.session import get_db_session
from app.scheduler.engine import scheduler_engine

router = APIRouter(tags=["health"])


@router.get("/health", summary="检查 API 存活状态")
def health_check():
    """返回 API 进程的基础存活状态。"""
    return api_response(
        data={
            "status": "ok",
        },
    )


@router.get("/health/ready", summary="检查服务与依赖就绪状态")
async def readiness_check(db: AsyncSession = Depends(get_db_session)):
    """探测数据库、可选 Redis 及调度引擎状态。"""
    settings = get_config()
    db_ok = False
    redis_status = "disabled"

    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        raise CustomException(status_code=503, custom_code=503, detail=f"数据库不可用: {exc}") from exc

    if settings.REDIS_ENABLED:
        try:
            pool = await get_redis_pool()
            await pool.ping()
            redis_status = "ok"
        except Exception as exc:
            raise CustomException(status_code=503, custom_code=503, detail=f"Redis 不可用: {exc}") from exc

    return api_response(
        data={
            "status": "ready",
            "database": "ok" if db_ok else "error",
            "redis": redis_status,
            "scheduler": {
                "enabled": settings.SCHEDULER_ENABLED,
                "running": scheduler_engine.running,
                "is_leader": scheduler_engine.is_leader,
                "active_runs": scheduler_engine.dispatcher.active_count(),
            },
        },
    )
