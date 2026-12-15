# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : node.py

"""集群节点心跳与审计日志接口契约。"""

from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import NodeHealthStatus, NodeRole
from app.schemas.pagination import CommonPage


class ClusterNodeOut(BaseModel):
    """集群节点心跳响应对象。"""

    id: int = Field(description="记录主键 ID", examples=[1])
    node_id: str = Field(description="节点唯一标识", examples=["worker-01:12345"])
    hostname: str = Field(description="节点主机名", examples=["worker-01"])
    pid: int = Field(description="进程 ID", examples=[12345])
    role: NodeRole = Field(description="节点角色", examples=[NodeRole.HYBRID])
    is_leader: bool = Field(description="是否为当前调度主节点", examples=[True])
    health_status: NodeHealthStatus = Field(description="根据心跳超时派生的节点健康状态", examples=[NodeHealthStatus.ONLINE])
    active_runs: int = Field(ge=0, description="当前运行中任务数", examples=[2])
    max_concurrency: int = Field(ge=1, description="最大执行并发数", examples=[20])
    last_heartbeat_at: str | None = Field(default=None, description="最近心跳时间", examples=["2026-12-15 18:00:00"])
    meta: dict[str, Any] = Field(default_factory=dict, description="节点扩展元数据", examples=[{"env": "production"}])


class AuditLogQuery(CommonPage):
    """操作审计日志分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按关联项目 ID 筛选", examples=[1])
    resource_type: str | None = Field(default=None, max_length=64, description="按资源类型筛选", examples=["job"])
    action: str | None = Field(default=None, max_length=64, description="按动作标识筛选", examples=["job.trigger"])
    operator_id: int | None = Field(default=None, ge=1, description="按操作人 ID 筛选", examples=[1])


class AuditLogOut(BaseModel):
    """操作审计日志响应对象。"""

    id: int = Field(description="审计记录主键 ID", examples=[1])
    request_id: str | None = Field(default=None, description="关联请求 ID", examples=["req-123"])
    operator_id: int | None = Field(default=None, description="操作人 ID", examples=[1])
    operator_name: str | None = Field(default=None, description="操作人用户名", examples=["admin"])
    action: str = Field(description="操作动作", examples=["job.create"])
    resource_type: str = Field(description="资源类型", examples=["job"])
    resource_id: str = Field(description="资源 ID", examples=["10"])
    project_id: int | None = Field(default=None, description="关联项目 ID", examples=[1])
    summary: str = Field(description="操作摘要", examples=["创建定时任务 daily-sync"])
    detail: dict[str, Any] = Field(default_factory=dict, description="脱敏后的变更详情", examples=[{"job_key": "daily-sync"}])
    client_ip: str | None = Field(default=None, description="客户端 IP", examples=["127.0.0.1"])
    create_time: str | None = Field(default=None, description="操作时间", examples=["2026-12-15 18:00:00"])
