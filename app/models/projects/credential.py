# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : credential.py

"""项目级加密凭据模型定义。"""

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import CredentialType
from app.models.base import CustomBaseModel


class Credential(CustomBaseModel):
    """项目内可复用的加密凭据与密钥模型。"""

    __table_name__ = "credentials"
    __table_args__ = (
        Index("uq_ej_credentials_project_key", "project_id", "key", unique=True),
        {
            "comment": "项目加密凭据表",
        },
    )

    project_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属项目ID")
    key: Mapped[str] = mapped_column(String(64), nullable=False, comment="项目内唯一凭据引用键")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="凭据显示名称")
    secret_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=CredentialType.API_TOKEN.value,
        comment="凭据类型:api_token;basic_auth;webhook_secret;generic",
    )
    description: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="凭据用途说明")
    encrypted_value: Mapped[str] = mapped_column(Text, nullable=False, comment="对称加密后的凭据密文")
    masked_preview: Mapped[str] = mapped_column(String(64), nullable=False, comment="用于界面展示的掩码预览")
    creator: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="创建人")
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="创建人ID")
    modifier: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="更新人")
    modifier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="更新人ID")
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
