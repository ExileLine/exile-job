# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:38:00
# @Author  : yangyuexiong
# @File    : alert.py

"""告警渠道、告警规则与投递历史接口契约。"""

from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import AlertChannelType, AlertDeliveryStatus, AlertEventType
from app.schemas.pagination import CommonPage


class AlertChannelCreateIn(BaseModel):
    """创建告警通知渠道请求参数。"""

    project_id: int | None = Field(default=None, ge=1, description="所属项目 ID（不传则创建全局渠道，仅管理员）", examples=[1])
    name: str = Field(min_length=1, max_length=128, description="渠道名称", examples=["核心业务飞书群"])
    channel_type: AlertChannelType = Field(description="通知渠道类型", examples=[AlertChannelType.FEISHU])
    config: dict[str, Any] = Field(
        description="渠道连接配置（含 url 及可选 secret/headers，落库自动加密）",
        examples=[{"url": "https://open.feishu.cn/open-apis/bot/v2/hook/xxx"}],
    )
    enabled: bool = Field(default=True, description="是否启用该渠道", examples=[True])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class AlertChannelUpdateIn(BaseModel):
    """编辑告警通知渠道请求参数。"""

    name: str | None = Field(default=None, min_length=1, max_length=128, description="渠道名称", examples=["核心业务飞书群"])
    channel_type: AlertChannelType | None = Field(default=None, description="通知渠道类型", examples=[AlertChannelType.FEISHU])
    config: dict[str, Any] | None = Field(
        default=None,
        description="新的渠道连接配置（不传则保留既有加密配置）",
        examples=[{"url": "https://open.feishu.cn/open-apis/bot/v2/hook/new"}],
    )
    enabled: bool | None = Field(default=None, description="是否启用该渠道", examples=[True])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class AlertChannelQuery(CommonPage):
    """告警渠道分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按项目 ID 筛选（同时包含全局渠道）", examples=[1])
    channel_type: AlertChannelType | None = Field(default=None, description="按渠道类型筛选", examples=[AlertChannelType.WEBHOOK])
    enabled: bool | None = Field(default=None, description="按启用状态筛选", examples=[True])


class AlertChannelOut(BaseModel):
    """脱敏后的告警渠道响应对象。"""

    id: int = Field(description="渠道主键 ID", examples=[1])
    project_id: int | None = Field(default=None, description="所属项目 ID（空表示全局）", examples=[1])
    name: str = Field(description="渠道名称", examples=["核心业务飞书群"])
    channel_type: AlertChannelType = Field(description="渠道类型", examples=[AlertChannelType.FEISHU])
    config_preview: dict[str, Any] = Field(
        default_factory=dict,
        description="脱敏后的配置预览",
        examples=[
            {
                "url": "https://open.feishu.cn/...",
                "has_secret": True,
            },
        ],
    )
    enabled: bool = Field(description="是否启用", examples=[True])
    creator: str | None = Field(default=None, description="创建人", examples=["admin"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 23:30:00"])
    update_time: str | None = Field(default=None, description="更新时间", examples=["2026-12-15 23:30:00"])


class AlertRuleCreateIn(BaseModel):
    """创建告警规则请求参数。"""

    project_id: int = Field(ge=1, description="所属项目 ID", examples=[1])
    job_id: int | None = Field(default=None, ge=1, description="绑定任务 ID（为空则监控项目下全部任务）", examples=[10])
    name: str = Field(min_length=1, max_length=128, description="告警规则名称", examples=["核心任务失败即告警"])
    events: list[AlertEventType] = Field(
        min_length=1,
        max_length=10,
        description="订阅事件类型列表",
        examples=[[AlertEventType.RUN_FAILED, AlertEventType.RUN_TIMED_OUT]],
    )
    consecutive_failures: int = Field(default=1, ge=1, le=20, description="连续失败或超时多少次才触发告警", examples=[1])
    cooldown_seconds: int = Field(default=300, ge=0, le=86400, description="同类事件告警冷却静默秒数", examples=[300])
    channel_ids: list[int] = Field(min_length=1, max_length=20, description="关联的通知渠道 ID 列表", examples=[[1]])
    enabled: bool = Field(default=True, description="是否启用规则", examples=[True])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class AlertRuleUpdateIn(BaseModel):
    """编辑告警规则请求参数。"""

    job_id: int | None = Field(default=None, ge=1, description="绑定任务 ID", examples=[10])
    name: str | None = Field(default=None, min_length=1, max_length=128, description="告警规则名称", examples=["核心任务失败即告警"])
    events: list[AlertEventType] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="订阅事件类型列表",
        examples=[[AlertEventType.RUN_FAILED]],
    )
    consecutive_failures: int | None = Field(default=None, ge=1, le=20, description="连续失败次数阈值", examples=[2])
    cooldown_seconds: int | None = Field(default=None, ge=0, le=86400, description="静默冷却秒数", examples=[600])
    channel_ids: list[int] | None = Field(default=None, min_length=1, max_length=20, description="通知渠道 ID 列表", examples=[[1]])
    enabled: bool | None = Field(default=None, description="是否启用规则", examples=[True])
    remark: str | None = Field(default=None, max_length=255, description="备注", examples=[""])


class AlertRuleQuery(CommonPage):
    """告警规则分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按项目 ID 筛选", examples=[1])
    job_id: int | None = Field(default=None, ge=1, description="按任务 ID 筛选", examples=[10])
    enabled: bool | None = Field(default=None, description="按启用状态筛选", examples=[True])


class AlertRuleOut(BaseModel):
    """告警规则响应对象。"""

    id: int = Field(description="规则主键 ID", examples=[1])
    project_id: int = Field(description="所属项目 ID", examples=[1])
    job_id: int | None = Field(default=None, description="绑定任务 ID（空表示全项目）", examples=[10])
    name: str = Field(description="规则名称", examples=["核心任务失败即告警"])
    events: list[AlertEventType] = Field(description="订阅事件列表", examples=[[AlertEventType.RUN_FAILED]])
    consecutive_failures: int = Field(description="连续失败阈值", examples=[1])
    cooldown_seconds: int = Field(description="冷却秒数", examples=[300])
    channel_ids: list[int] = Field(description="关联渠道 ID 列表", examples=[[1]])
    enabled: bool = Field(description="是否启用", examples=[True])
    last_triggered_at: str | None = Field(default=None, description="最近触发时间", examples=["2026-12-15 23:30:00"])
    creator: str | None = Field(default=None, description="创建人", examples=["admin"])
    create_time: str | None = Field(default=None, description="创建时间", examples=["2026-12-15 23:30:00"])
    update_time: str | None = Field(default=None, description="更新时间", examples=["2026-12-15 23:30:00"])


class AlertDeliveryQuery(CommonPage):
    """告警投递历史分页查询参数。"""

    project_id: int | None = Field(default=None, ge=1, description="按项目 ID 筛选", examples=[1])
    rule_id: int | None = Field(default=None, ge=1, description="按规则 ID 筛选", examples=[1])
    channel_id: int | None = Field(default=None, ge=1, description="按渠道 ID 筛选", examples=[1])
    run_id: str | None = Field(default=None, max_length=64, description="按执行实例 ID 筛选", examples=["run_abc"])
    delivery_status: AlertDeliveryStatus | None = Field(default=None, description="按投递状态筛选", examples=[AlertDeliveryStatus.SENT])


class AlertDeliveryOut(BaseModel):
    """告警投递历史响应对象。"""

    id: int = Field(description="投递主键 ID", examples=[1])
    project_id: int | None = Field(default=None, description="关联项目 ID", examples=[1])
    rule_id: int | None = Field(default=None, description="关联规则 ID", examples=[1])
    channel_id: int = Field(description="目标渠道 ID", examples=[1])
    job_id: int | None = Field(default=None, description="关联任务 ID", examples=[10])
    run_id: str | None = Field(default=None, description="关联执行实例 ID", examples=["run_abc"])
    event_type: str = Field(description="告警事件类型", examples=["run_failed"])
    delivery_status: AlertDeliveryStatus = Field(description="投递状态", examples=[AlertDeliveryStatus.SENT])
    request_summary: str | None = Field(default=None, description="告警摘要", examples=["[FAILED] 每日报表同步"])
    response_summary: str | None = Field(default=None, description="上游响应摘要", examples=["HTTP 200"])
    error_message: str | None = Field(default=None, description="失败错误信息", examples=[None])
    sent_at: str | None = Field(default=None, description="发送或抑制时间", examples=["2026-12-15 23:30:00"])
