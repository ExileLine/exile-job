# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:02:00
# @Author  : yangyuexiong
# @File    : node_service.py

"""集群节点心跳查询与健康状态评估服务。"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.enums import NodeHealthStatus
from app.models.base import shanghai_now
from app.models.system.cluster_node import ClusterNode


def _derive_health_status(elapsed_seconds: float, stale_threshold: int) -> NodeHealthStatus:
    """根据心跳间隔推导节点在线、亚健康或离线状态。"""
    if elapsed_seconds <= stale_threshold:
        return NodeHealthStatus.ONLINE
    if elapsed_seconds <= stale_threshold * 2:
        return NodeHealthStatus.DEGRADED
    return NodeHealthStatus.OFFLINE


async def list_cluster_nodes(db: AsyncSession) -> list[dict[str, Any]]:
    """查询全部已注册集群节点并附加基于心跳超时推导的健康状态。"""
    settings = get_config()
    now = shanghai_now(naive=True)
    stale_threshold = max(int(settings.SCHEDULER_STALE_NODE_SECONDS), 15)

    stmt = select(ClusterNode).where(ClusterNode.is_deleted == 0).order_by(ClusterNode.is_leader.desc(), ClusterNode.last_heartbeat_at.desc())
    nodes = (await db.execute(stmt)).scalars().all()
    results: list[dict[str, Any]] = []
    for node in nodes:
        elapsed = (now - node.last_heartbeat_at).total_seconds() if node.last_heartbeat_at else float(stale_threshold * 10)
        health = _derive_health_status(elapsed, stale_threshold)
        data = node.to_dict(
            include={
                "id",
                "node_id",
                "hostname",
                "pid",
                "role",
                "is_leader",
                "active_runs",
                "max_concurrency",
                "last_heartbeat_at",
                "meta",
            },
        )
        data["health_status"] = health.value
        results.append(data)
    return results
