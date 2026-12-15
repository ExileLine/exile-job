# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:47:00
# @Author  : yangyuexiong
# @File    : job_run.py

"""任务执行实例模型定义。"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import RunStatus
from app.models.base import CustomBaseModel, ShanghaiDateTime


class JobRun(CustomBaseModel):
    """单次任务触发与执行全生命周期记录模型。"""

    __table_name__ = "job_runs"
    __table_args__ = (
        Index("uq_ej_job_runs_run_id", "run_id", unique=True),
        Index("uq_ej_job_runs_schedule_key", "schedule_key", unique=True),
        Index("idx_ej_job_runs_job_created", "job_id", "create_time"),
        Index("idx_ej_job_runs_project_status", "project_id", "run_status", "create_time"),
        Index("idx_ej_job_runs_status_retry", "run_status", "retry_at"),
        {
            "comment": "任务执行实例表",
        },
    )

    run_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="执行实例唯一标识")
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属项目ID")
    job_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="关联任务ID")
    job_key_snapshot: Mapped[str] = mapped_column(String(64), nullable=False, comment="执行时任务标识快照")
    job_name_snapshot: Mapped[str] = mapped_column(String(128), nullable=False, comment="执行时任务名称快照")
    job_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="执行时任务版本号")
    schedule_key: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="定时调度幂等键(job_id:scheduled_ts)")
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False, comment="触发来源:scheduled;manual;retry;api")
    executor_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="执行器类型")
    executor_config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="脱敏后的执行配置快照")
    run_status: Mapped[str] = mapped_column(String(32), nullable=False, default=RunStatus.QUEUED.value, comment="执行状态")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="当前尝试次数(从1开始)")
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="最大重试次数")
    parent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="上游或前序重试的run_id")
    scheduled_time: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="计划调度时间")
    retry_at: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="待重试计划执行时间")
    started_time: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="实际开始时间")
    finished_time: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="实际结束时间")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="执行耗时(毫秒)")
    worker_node: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="执行节点标识")
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="HTTP执行器响应状态码")
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="命令执行器进程退出码")
    result_summary: Mapped[str | None] = mapped_column(String(1000), nullable=True, comment="执行结果摘要")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="错误详情")
    triggered_by: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="手动触发操作人")
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="关联请求ID")
