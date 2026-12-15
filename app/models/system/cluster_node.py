# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:46:00
# @Author  : yangyuexiong
# @File    : cluster_node.py

"""调度与执行节点心跳模型定义。"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import NodeRole
from app.models.base import CustomBaseModel, ShanghaiDateTime


class ClusterNode(CustomBaseModel):
    """集群节点心跳与负载状态记录。"""

    __table_name__ = "cluster_nodes"
    __table_args__ = (
        Index("uq_ej_cluster_nodes_node_id", "node_id", unique=True),
        Index("idx_ej_cluster_nodes_heartbeat", "last_heartbeat_at"),
        {
            "comment": "集群节点心跳表",
        },
    )

    node_id: Mapped[str] = mapped_column(String(128), nullable=False, comment="节点唯一标识")
    hostname: Mapped[str] = mapped_column(String(128), nullable=False, comment="节点主机名")
    pid: Mapped[int] = mapped_column(Integer, nullable=False, comment="节点进程ID")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=NodeRole.HYBRID.value, comment="节点角色:scheduler;api_worker;hybrid")
    is_leader: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="当前是否持有调度主节点锁")
    active_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="当前运行中任务数量")
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=20, comment="节点最大执行并发数")
    last_heartbeat_at: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="最近心跳时间")
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="节点扩展元数据")
