# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:46:00
# @Author  : yangyuexiong
# @File    : audit_log.py

"""平台操作审计日志模型定义。"""

from typing import Any

from sqlalchemy import JSON, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CustomBaseModel


class AuditLog(CustomBaseModel):
    """关键业务变更审计记录模型。"""

    __table_name__ = "audit_logs"
    __table_args__ = (
        Index("idx_ej_audit_logs_resource", "resource_type", "resource_id", "create_time"),
        Index("idx_ej_audit_logs_project", "project_id", "create_time"),
        {
            "comment": "操作审计日志表",
        },
    )

    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="关联请求ID")
    operator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="操作人ID")
    operator_name: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="操作人用户名")
    action: Mapped[str] = mapped_column(String(64), nullable=False, comment="操作动作标识")
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="目标资源类型")
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="目标资源标识")
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="关联项目ID")
    summary: Mapped[str] = mapped_column(String(255), nullable=False, comment="操作摘要说明")
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict, comment="脱敏后的变更详情")
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="客户端IP")
