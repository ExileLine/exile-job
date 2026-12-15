# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : alert_channel.py

"""告警通知渠道模型定义。"""

from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import AlertChannelType
from app.models.base import CustomBaseModel


class AlertChannel(CustomBaseModel):
    """飞书、钉钉、企微与通用 Webhook 告警渠道配置模型。"""

    __table_name__ = "alert_channels"
    __table_args__ = (
        Index("idx_ej_alert_channels_project", "project_id", "enabled", "is_deleted"),
        {
            "comment": "告警通知渠道表",
        },
    )

    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="所属项目ID(空表示全局渠道)")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="渠道名称")
    channel_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AlertChannelType.WEBHOOK.value,
        comment="渠道类型:webhook;feishu;dingtalk;wecom",
    )
    config_encrypted: Mapped[str] = mapped_column(Text, nullable=False, comment="加密后的渠道连接配置JSON")
    config_preview: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="脱敏后的渠道配置预览")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否启用该通知渠道")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="创建人ID")
    modifier: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="更新人ID")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
