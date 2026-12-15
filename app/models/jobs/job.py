# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:47:00
# @Author  : yangyuexiong
# @File    : job.py

"""定时任务主表模型定义。"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ConcurrencyPolicy, MisfirePolicy, RetryBackoff
from app.models.base import CustomBaseModel, ShanghaiDateTime


class Job(CustomBaseModel):
    """定时任务定义与调度状态真源模型。"""

    __table_name__ = "jobs"
    __table_args__ = (
        Index("uq_ej_jobs_project_key", "project_id", "job_key", unique=True),
        Index("idx_ej_jobs_schedule", "enabled", "is_deleted", "next_run_time"),
        Index("idx_ej_jobs_project_enabled", "project_id", "enabled", "is_deleted"),
        {
            "comment": "定时任务表",
        },
    )

    project_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属项目ID")
    job_key: Mapped[str] = mapped_column(String(64), nullable=False, comment="项目内唯一任务标识")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="任务名称")
    description: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="任务描述")
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, comment="任务标签列表")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否启用自动调度")
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="触发器类型:cron;interval;date;manual")
    trigger_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="触发器配置参数")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai", comment="调度时区")
    executor_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="执行器类型:http;builtin;command")
    executor_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="执行器配置参数")
    concurrency_policy: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=ConcurrencyPolicy.FORBID.value,
        comment="并发策略:allow;forbid;queue;replace",
    )
    misfire_policy: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=MisfirePolicy.FIRE_ONCE.value,
        comment="错过策略:ignore;fire_once",
    )
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60, comment="单次执行超时时间(秒)")
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="失败最大重试次数")
    retry_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30, comment="基础重试间隔(秒)")
    retry_backoff: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=RetryBackoff.FIXED.value,
        comment="重试退避策略:fixed;exponential",
    )
    next_run_time: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="下次计划执行时间")
    last_run_time: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="最近一次执行时间")
    last_run_status: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="最近一次执行状态")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="乐观锁版本号")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="创建人ID")
    modifier: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="更新人ID")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
