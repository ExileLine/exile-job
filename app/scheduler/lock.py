# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:55:00
# @Author  : yangyuexiong
# @File    : lock.py

"""多 Worker 部署下的调度器主节点互斥锁（Redis 分布式锁 / 本机文件锁）。"""

import asyncio
import os
import secrets
import socket
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from loguru import logger

from app.db.redis_client import get_redis_pool

try:
    import fcntl
except ImportError:
    fcntl = None

_REDIS_LOCK_RENEW_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("EXPIRE", KEYS[1], tonumber(ARGV[2]))
end
return 0
"""

_REDIS_LOCK_RELEASE_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
end
return 0
"""


class SchedulerLock:
    """保证同一时间仅有一个调度节点运行定时扫描的互斥锁。"""

    def __init__(self, on_lost: Callable[[], None] | None = None) -> None:
        """初始化锁状态及租约丢失回调函数。"""
        self._on_lost = on_lost
        self._mode: str | None = None
        self._lock_key: str | None = None
        self._lock_token: str | None = None
        self._lock_ttl: int = 60
        self._renew_task: asyncio.Task[None] | None = None
        self._lock_file = None

    @property
    def is_held(self) -> bool:
        """返回当前实例是否仍持有调度主节点锁。"""
        return self._mode is not None

    async def acquire(
        self,
        *,
        use_redis: bool,
        app_name: str,
        lock_ttl: int = 60,
        lock_file: str | None = None,
    ) -> bool:
        """按运行模式抢占分布式 Redis 锁或本机文件锁，防止多 Worker 重复调度。"""
        if self._mode is not None:
            return True

        if use_redis:
            ttl = max(int(lock_ttl), 15)
            lock_key = f"{app_name}:scheduler:leader"
            lock_token = f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(8)}"
            pool = await get_redis_pool()
            acquired = await pool.set(lock_key, lock_token, nx=True, ex=ttl)
            if not acquired:
                return False
            self._mode = "redis"
            self._lock_key = lock_key
            self._lock_token = lock_token
            self._lock_ttl = ttl
            self._renew_task = asyncio.create_task(self._renew_loop())
            return True

        path = Path(lock_file) if lock_file else Path(tempfile.gettempdir()) / f"{app_name}_scheduler.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        fp = path.open("a+", encoding="utf-8")
        if fcntl is not None:
            try:
                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fp.close()
                return False
        fp.seek(0)
        fp.truncate()
        fp.write(f"{os.getpid()}\n")
        fp.flush()
        self._mode = "file"
        self._lock_file = fp
        return True

    async def _renew_loop(self) -> None:
        """定期续期 Redis 调度锁，锁失效时触发回调以停止本地调度避免脑裂。"""
        interval = max(self._lock_ttl / 3, 5)
        while self._mode == "redis":
            await asyncio.sleep(interval)
            try:
                pool = await get_redis_pool()
                renewed = await pool.eval(_REDIS_LOCK_RENEW_SCRIPT, 1, self._lock_key, self._lock_token, self._lock_ttl)
                if not renewed:
                    logger.warning("定时任务调度锁已失效，自动停止当前节点调度循环")
                    self._mode = None
                    self._lock_key = None
                    self._lock_token = None
                    if self._on_lost is not None:
                        self._on_lost()
                    return
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("续期定时任务调度锁失败")

    async def release(self) -> None:
        """取消续期任务并释放已持有的 Redis 锁或本机文件锁。"""
        renew_task = self._renew_task
        self._renew_task = None
        if renew_task is not None:
            renew_task.cancel()
            with suppress(asyncio.CancelledError):
                await renew_task

        if self._mode == "redis" and self._lock_key and self._lock_token:
            lock_key = self._lock_key
            lock_token = self._lock_token
            self._mode = None
            self._lock_key = None
            self._lock_token = None
            try:
                pool = await get_redis_pool()
                await pool.eval(_REDIS_LOCK_RELEASE_SCRIPT, 1, lock_key, lock_token)
            except Exception:
                logger.exception("释放 Redis 定时任务调度锁失败")
        elif self._mode == "file" and self._lock_file is not None:
            fp = self._lock_file
            self._mode = None
            self._lock_file = None
            try:
                if fcntl is not None:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            finally:
                fp.close()
        else:
            self._mode = None
            self._lock_key = None
            self._lock_token = None
