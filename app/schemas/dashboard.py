# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : dashboard.py

"""调度总览统计接口契约。"""

from typing import Any

from pydantic import BaseModel, Field


class NodeHealthSummaryOut(BaseModel):
    """节点健康统计摘要。"""

    online: int = Field(ge=0, description="在线节点数", examples=[1])
    degraded: int = Field(ge=0, description="亚健康节点数", examples=[0])
    offline: int = Field(ge=0, description="离线节点数", examples=[0])
    leader_node_id: str | None = Field(default=None, description="当前主调度节点标识", examples=["worker-01:12345"])


class DashboardSummaryOut(BaseModel):
    """调度总览核心运行指标与异常快捷视图。"""

    project_count: int = Field(ge=0, description="当前可见项目总数", examples=[3])
    job_total: int = Field(ge=0, description="任务总数", examples=[12])
    job_enabled: int = Field(ge=0, description="已启用任务数", examples=[10])
    job_disabled: int = Field(ge=0, description="已停用任务数", examples=[2])
    today_runs_total: int = Field(ge=0, description="今日执行总次数", examples=[48])
    today_succeeded: int = Field(ge=0, description="今日成功次数", examples=[45])
    today_failed: int = Field(ge=0, description="今日失败次数", examples=[2])
    today_timed_out: int = Field(ge=0, description="今日超时次数", examples=[1])
    today_running: int = Field(ge=0, description="当前运行中或排队实例数", examples=[0])
    today_success_rate: float | None = Field(default=None, description="今日终态成功率(百分比，无终态记录时为空)", examples=[93.75])
    recent_failures: list[dict[str, Any]] = Field(default_factory=list, description="近期失败或超时的执行记录列表")
    upcoming_jobs: list[dict[str, Any]] = Field(default_factory=list, description="即将触发的已启用任务列表")
    node_summary: NodeHealthSummaryOut = Field(description="调度与执行节点健康汇总")
