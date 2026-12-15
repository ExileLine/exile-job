# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : run.py

"""任务执行实例与分段日志查询契约。"""

from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import ExecutorType, LogStreamType, RunStatus, TriggerSource
from app.schemas.pagination import CommonPage


class RunQuery(CommonPage):
    """执行记录分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按项目 ID 筛选", examples=[1])
    job_id: int | None = Field(default=None, ge=1, description="按任务 ID 筛选", examples=[10])
    run_status: RunStatus | None = Field(default=None, description="按执行状态筛选", examples=[RunStatus.FAILED])
    trigger_source: TriggerSource | None = Field(default=None, description="按触发来源筛选", examples=[TriggerSource.SCHEDULED])


class RunOut(BaseModel):
    """任务执行实例响应对象。"""

    id: int = Field(description="记录主键 ID", examples=[1])
    run_id: str = Field(description="执行实例唯一标识", examples=["run_abc123"])
    project_id: int = Field(description="所属项目 ID", examples=[1])
    job_id: int = Field(description="关联任务 ID", examples=[10])
    job_key_snapshot: str = Field(description="执行时任务标识快照", examples=["daily-report-sync"])
    job_name_snapshot: str = Field(description="执行时任务名称快照", examples=["每日报表同步"])
    job_version: int = Field(description="执行时任务版本号", examples=[1])
    schedule_key: str | None = Field(default=None, description="定时调度幂等键", examples=["10:1765792800"])
    trigger_source: TriggerSource = Field(description="触发来源", examples=[TriggerSource.MANUAL])
    executor_type: ExecutorType = Field(description="执行器类型", examples=[ExecutorType.BUILTIN])
    executor_config_snapshot: dict[str, Any] = Field(default_factory=dict, description="脱敏后的执行配置快照", examples=[{"handler_name": "echo_task"}])
    run_status: RunStatus = Field(description="执行状态", examples=[RunStatus.SUCCEEDED])
    attempt: int = Field(ge=1, description="当前尝试次数", examples=[1])
    max_retries: int = Field(ge=0, description="最大重试次数", examples=[0])
    parent_run_id: str | None = Field(default=None, description="前序或父级 run_id", examples=[None])
    scheduled_time: str | None = Field(default=None, description="计划调度时间", examples=["2026-12-15 18:00:00"])
    retry_at: str | None = Field(default=None, description="待重试计划时间", examples=[None])
    started_time: str | None = Field(default=None, description="实际开始时间", examples=["2026-12-15 18:00:01"])
    finished_time: str | None = Field(default=None, description="实际结束时间", examples=["2026-12-15 18:00:02"])
    duration_ms: int | None = Field(default=None, description="执行耗时(毫秒)", examples=[120])
    worker_node: str | None = Field(default=None, description="执行节点标识", examples=["worker-01:12345"])
    http_status: int | None = Field(default=None, description="HTTP 响应状态码", examples=[200])
    exit_code: int | None = Field(default=None, description="命令执行器进程退出码", examples=[0])
    result_summary: str | None = Field(default=None, description="执行结果摘要", examples=["执行完成"])
    error_message: str | None = Field(default=None, description="错误详情", examples=[None])
    triggered_by: str | None = Field(default=None, description="手动触发操作人", examples=["admin"])
    request_id: str | None = Field(default=None, description="关联请求 ID", examples=["req-123"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 18:00:00"])


class RunLogItemOut(BaseModel):
    """单条分段日志响应对象。"""

    seq: int = Field(ge=1, description="递增日志序号", examples=[1])
    stream: LogStreamType = Field(description="日志输出流类型", examples=[LogStreamType.STDOUT])
    content: str = Field(description="日志内容", examples=["HTTP 响应状态码: 200"])
    logged_at: str | None = Field(default=None, description="日志产生时间", examples=["2026-12-15 18:00:01"])


class RunLogsOut(BaseModel):
    """增量日志拉取响应对象。"""

    run_id: str = Field(description="执行实例唯一标识", examples=["run_abc123"])
    run_status: RunStatus = Field(description="当前执行状态", examples=[RunStatus.RUNNING])
    is_terminal: bool = Field(description="当前执行实例是否已进入终态", examples=[False])
    next_seq: int = Field(ge=0, description="下次增量拉取应传入的 after_seq", examples=[3])
    items: list[RunLogItemOut] = Field(default_factory=list, description="本次返回的分段日志列表")
