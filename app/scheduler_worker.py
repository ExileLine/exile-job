# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:55:00
# @Author  : yangyuexiong
# @File    : scheduler_worker.py

"""独立调度进程入口（适用于生产环境 API 多 Worker + 独立调度 Worker 部署）。"""

import asyncio
import signal

from loguru import logger

from app.core.config import get_config
from app.core.enums import NodeRole
from app.db.redis_client import close_redis_connection_pool, create_redis_connection_pool
from app.db.session import close_db, init_db
from app.scheduler.engine import scheduler_engine


async def run_scheduler_worker() -> None:
    """初始化基础连接并以后台常驻模式运行调度引擎，响应退出信号优雅关闭。"""
    settings = get_config()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    await init_db()
    if settings.REDIS_ENABLED:
        pool = await create_redis_connection_pool()
        await pool.ping()

    try:
        started = await scheduler_engine.start(settings, role=NodeRole.SCHEDULER)
        if not started:
            logger.warning("当前独立调度进程未抢占到调度锁，退出运行")
            return
        await stop_event.wait()
    finally:
        await scheduler_engine.stop()
        if settings.REDIS_ENABLED:
            await close_redis_connection_pool()
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_scheduler_worker())
