# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:00:00
# @Author  : yangyuexiong
# @File    : job.py

"""定时任务管理与调度预览接口契约。"""

from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import ConcurrencyPolicy, ExecutorType, MisfirePolicy, RetryBackoff, TriggerType
from app.schemas.pagination import CommonPage


class JobCreateIn(BaseModel):
    """创建定时任务请求参数。"""

    project_id: int = Field(ge=1, description="所属项目 ID", examples=[1])
    job_key: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$", description="项目内唯一任务标识", examples=["daily-report-sync"])
    name: str = Field(min_length=1, max_length=128, description="任务显示名称", examples=["每日报表同步"])
    description: str | None = Field(default=None, max_length=500, description="任务用途说明", examples=["每日凌晨同步业务统计报表"])
    tags: list[str] = Field(default_factory=list, max_length=20, description="任务标签列表", examples=[["report", "core"]])
    enabled: bool = Field(default=True, description="创建后是否立即启用自动调度", examples=[True])
    trigger_type: TriggerType = Field(description="触发器类型", examples=[TriggerType.cron])
    trigger_config: dict[str, Any] = Field(default_factory=dict, description="触发器配置参数", examples=[{"expression": "0 2 * * *"}])
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=64, description="IANA 调度时区", examples=["Asia/Shanghai"])
    executor_type: ExecutorType = Field(description="执行器类型", examples=[ExecutorType.HTTP])
    executor_config: dict[str, Any] = Field(
        default_factory=dict,
        description="执行器配置参数",
        examples=[{"url": "https://example.com/hook", "method": "POST"}],
    )
    concurrency_policy: ConcurrencyPolicy = Field(default=ConcurrencyPolicy.FORBID, description="并发冲突策略", examples=[ConcurrencyPolicy.FORBID])
    misfire_policy: MisfirePolicy = Field(default=MisfirePolicy.FIRE_ONCE, description="错过调度窗口策略", examples=[MisfirePolicy.FIRE_ONCE])
    timeout_seconds: int = Field(default=60, ge=1, le=3600, description="单次执行超时时间(秒)", examples=[60])
    max_retries: int = Field(default=0, ge=0, le=10, description="失败最大重试次数", examples=[2])
    retry_interval_seconds: int = Field(default=30, ge=1, le=86400, description="基础重试间隔(秒)", examples=[30])
    retry_backoff: RetryBackoff = Field(default=RetryBackoff.FIXED, description="重试退避策略", examples=[RetryBackoff.EXPONENTIAL])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class JobUpdateIn(BaseModel):
    """更新定时任务请求参数（强校验乐观锁 version）。"""

    version: int = Field(ge=1, description="当前编辑对象的乐观锁版本号", examples=[1])
    name: str | None = Field(default=None, min_length=1, max_length=128, description="任务显示名称", examples=["每日报表同步"])
    description: str | None = Field(default=None, max_length=500, description="任务用途说明", examples=["更新任务说明"])
    tags: list[str] | None = Field(default=None, max_length=20, description="任务标签列表", examples=[["report"]])
    enabled: bool | None = Field(default=None, description="是否启用自动调度", examples=[True])
    trigger_type: TriggerType | None = Field(default=None, description="触发器类型", examples=[TriggerType.cron])
    trigger_config: dict[str, Any] | None = Field(default=None, description="触发器配置参数", examples=[{"expression": "*/10 * * * *"}])
    timezone: str | None = Field(default=None, min_length=1, max_length=64, description="IANA 调度时区", examples=["Asia/Shanghai"])
    executor_type: ExecutorType | None = Field(default=None, description="执行器类型", examples=[ExecutorType.BUILTIN])
    executor_config: dict[str, Any] | None = Field(default=None, description="执行器配置参数", examples=[{"handler_name": "echo_task"}])
    concurrency_policy: ConcurrencyPolicy | None = Field(default=None, description="并发冲突策略", examples=[ConcurrencyPolicy.QUEUE])
    misfire_policy: MisfirePolicy | None = Field(default=None, description="错过调度窗口策略", examples=[MisfirePolicy.IGNORE])
    timeout_seconds: int | None = Field(default=None, ge=1, le=3600, description="单次执行超时时间(秒)", examples=[120])
    max_retries: int | None = Field(default=None, ge=0, le=10, description="失败最大重试次数", examples=[3])
    retry_interval_seconds: int | None = Field(default=None, ge=1, le=86400, description="基础重试间隔(秒)", examples=[15])
    retry_backoff: RetryBackoff | None = Field(default=None, description="重试退避策略", examples=[RetryBackoff.FIXED])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class JobQuery(CommonPage):
    """任务目录分页筛选参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按所属项目 ID 筛选", examples=[1])
    keyword: str | None = Field(default=None, max_length=128, description="按任务标识或名称模糊搜索", examples=["sync"])
    enabled: bool | None = Field(default=None, description="按启停状态筛选", examples=[True])
    trigger_type: TriggerType | None = Field(default=None, description="按触发器类型筛选", examples=[TriggerType.cron])
    executor_type: ExecutorType | None = Field(default=None, description="按执行器类型筛选", examples=[ExecutorType.HTTP])
    tag: str | None = Field(default=None, max_length=64, description="按单个标签精确筛选", examples=["core"])


class JobOut(BaseModel):
    """定时任务响应对象。"""

    id: int = Field(description="任务主键 ID", examples=[1])
    project_id: int = Field(description="所属项目 ID", examples=[1])
    job_key: str = Field(description="项目内唯一任务标识", examples=["daily-report-sync"])
    name: str = Field(description="任务名称", examples=["每日报表同步"])
    description: str | None = Field(default=None, description="任务描述", examples=["每日凌晨同步"])
    tags: list[str] = Field(default_factory=list, description="任务标签列表", examples=[["core"]])
    enabled: bool = Field(description="是否启用自动调度", examples=[True])
    trigger_type: TriggerType = Field(description="触发器类型", examples=[TriggerType.cron])
    trigger_config: dict[str, Any] = Field(default_factory=dict, description="触发器配置", examples=[{"expression": "0 2 * * *"}])
    timezone: str = Field(description="调度时区", examples=["Asia/Shanghai"])
    executor_type: ExecutorType = Field(description="执行器类型", examples=[ExecutorType.HTTP])
    executor_config: dict[str, Any] = Field(default_factory=dict, description="脱敏后的执行器配置", examples=[{"url": "https://example.com/hook"}])
    concurrency_policy: ConcurrencyPolicy = Field(description="并发策略", examples=[ConcurrencyPolicy.FORBID])
    misfire_policy: MisfirePolicy = Field(description="错过策略", examples=[MisfirePolicy.FIRE_ONCE])
    timeout_seconds: int = Field(description="超时秒数", examples=[60])
    max_retries: int = Field(description="最大重试次数", examples=[2])
    retry_interval_seconds: int = Field(description="基础重试间隔(秒)", examples=[30])
    retry_backoff: RetryBackoff = Field(description="重试退避策略", examples=[RetryBackoff.FIXED])
    next_run_time: str | None = Field(default=None, description="下次计划执行时间", examples=["2026-12-16 02:00:00"])
    last_run_time: str | None = Field(default=None, description="最近一次执行时间", examples=["2026-12-15 02:00:00"])
    last_run_status: str | None = Field(default=None, description="最近一次执行状态", examples=["succeeded"])
    version: int = Field(description="乐观锁版本号", examples=[1])
    creator: str | None = Field(default=None, description="创建人", examples=["admin"])
    modifier: str | None = Field(default=None, description="更新人", examples=["admin"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 18:00:00"])
    update_time: str | None = Field(default=None, description="更新时间", examples=["2026-12-15 18:00:00"])


class JobTriggerIn(BaseModel):
    """手动触发任务请求参数。"""

    executor_config_override: dict[str, Any] | None = Field(
        default=None,
        description="本次手动运行的临时执行参数覆盖（不会修改任务持久化配置）",
        examples=[{"kwargs": {"message": "manual-test"}}],
    )
    ignore_concurrency: bool = Field(default=False, description="是否忽略并发策略强制立即运行", examples=[False])


class SchedulePreviewIn(BaseModel):
    """预览触发器未来执行时间请求参数。"""

    trigger_type: TriggerType = Field(description="触发器类型", examples=[TriggerType.cron])
    trigger_config: dict[str, Any] = Field(default_factory=dict, description="触发器配置参数", examples=[{"expression": "*/15 * * * *"}])
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=64, description="IANA 调度时区", examples=["Asia/Shanghai"])
    count: int = Field(default=5, ge=1, le=20, description="预期返回的未来执行次数", examples=[5])


class SchedulePreviewOut(BaseModel):
    """触发器未来执行时间预览响应。"""

    timezone: str = Field(description="预览使用的时区", examples=["Asia/Shanghai"])
    fire_times: list[str] = Field(description="未来触发时间列表（上海本地时间格式）", examples=[["2026-12-15 18:15:00", "2026-12-15 18:30:00"]])


class BuiltinHandlerOut(BaseModel):
    """内置白名单函数描述信息。"""

    name: str = Field(description="处理器注册名称", examples=["echo_task"])
    description: str = Field(description="处理器用途说明", examples=["诊断异步任务：支持回显消息、延迟模拟与失败注入"])
    is_async: bool = Field(description="是否为原生异步协程函数", examples=[True])
