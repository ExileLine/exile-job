# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : alert_delivery.py

"""告警通知投递历史模型定义。"""

from datetime import datetime

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import AlertDeliveryStatus
from app.models.base import CustomBaseModel, ShanghaiDateTime


class AlertDelivery(CustomBaseModel):
    """每次告警发送与静默抑制的审计记录模型。"""

    __table_name__ = "alert_deliveries"
    __table_args__ = (
        Index("idx_ej_alert_deliveries_project_created", "project_id", "create_time"),
        Index("idx_ej_alert_deliveries_run", "run_id"),
        Index("idx_ej_alert_deliveries_rule_job", "rule_id", "job_id", "delivery_status", "sent_at"),
        {
            "comment": "告警投递历史表",
        },
    )

    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="关联项目ID")
    rule_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="触发规则ID(测试发送为空)")
    channel_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="目标通知渠道ID")
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="关联任务ID")
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="关联执行实例ID")
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="告警事件类型")
    delivery_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AlertDeliveryStatus.PENDING.value,
        comment="投递状态:pending;sent;failed;suppressed",
    )
    request_summary: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="发送消息摘要")
    response_summary: Mapped[str | None] = mapped_column(String(1000), nullable=True, comment="上游渠道回执摘要")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="发送失败错误原因")
    sent_at: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="实际发送或抑制时间")
