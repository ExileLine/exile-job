# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:47:00
# @Author  : yangyuexiong
# @File    : job_run_log.py

"""任务执行分段日志模型定义。"""

from datetime import datetime

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import LogStreamType
from app.models.base import CustomBaseModel, ShanghaiDateTime


class JobRunLog(CustomBaseModel):
    """任务执行过程中的分段日志明细模型。"""

    __table_name__ = "job_run_logs"
    __table_args__ = (
        Index("uq_ej_job_run_logs_run_seq", "run_id", "seq", unique=True),
        {
            "comment": "任务执行日志表",
        },
    )

    run_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联执行实例ID")
    seq: Mapped[int] = mapped_column(Integer, nullable=False, comment="日志分段递增序号")
    stream: Mapped[str] = mapped_column(String(16), nullable=False, default=LogStreamType.SYSTEM.value, comment="日志流类型:stdout;stderr;system")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="日志正文内容")
    logged_at: Mapped[datetime] = mapped_column(ShanghaiDateTime(), nullable=False, comment="日志产生时间")
