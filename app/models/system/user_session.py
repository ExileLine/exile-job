# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:46:00
# @Author  : yangyuexiong
# @File    : user_session.py

"""用户登录会话持久化模型定义。"""

from datetime import datetime

from sqlalchemy import Boolean, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CustomBaseModel, ShanghaiDateTime


class UserSession(CustomBaseModel):
    """用户登录会话与刷新令牌记录。"""

    __table_name__ = "user_sessions"
    __table_args__ = (
        Index("uq_ej_user_sessions_sid", "session_id", unique=True),
        Index("uq_ej_user_sessions_access", "access_token_hash", unique=True),
        Index("uq_ej_user_sessions_refresh", "refresh_token_hash", unique=True),
        Index("idx_ej_user_sessions_user", "user_id", "revoked"),
        {
            "comment": "用户登录会话表",
        },
    )

    session_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="会话唯一标识")
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="关联用户ID")
    access_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, comment="访问令牌SHA256摘要")
    refresh_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, comment="刷新令牌SHA256摘要")
    access_expires_at: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="访问令牌过期时间")
    refresh_expires_at: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="刷新令牌过期时间")
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否已吊销")
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="登录客户端IP")
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="登录客户端UA")
