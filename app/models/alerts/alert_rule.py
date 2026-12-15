# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : alert_rule.py

"""告警触发规则模型定义。"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CustomBaseModel, ShanghaiDateTime


class AlertRule(CustomBaseModel):
    """任务异常事件匹配、连续失败阈值与静默防风暴规则模型。"""

    __table_name__ = "alert_rules"
    __table_args__ = (
        Index("idx_ej_alert_rules_project_job", "project_id", "job_id", "enabled", "is_deleted"),
        {
            "comment": "告警触发规则表",
        },
    )

    project_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属项目ID")
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="绑定任务ID(空表示覆盖项目下全部任务)")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="告警规则名称")
    events: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, comment="订阅的告警事件列表")
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="触发告警所需的连续失败次数")
    cooldown_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300, comment="同类告警静默冷却秒数")
    channel_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list, comment="关联通知渠道ID列表")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否启用该告警规则")
    last_triggered_at: Mapped[datetime | None] = mapped_column(ShanghaiDateTime(), nullable=True, comment="最近一次触发告警时间")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="创建人ID")
    modifier: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="更新人ID")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
