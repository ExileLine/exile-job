# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:45:00
# @Author  : yangyuexiong
# @File    : run.py

"""任务执行实例与日志相关业务枚举定义。"""

from enum import StrEnum


class RunStatus(StrEnum):
    """任务执行实例生命周期状态。"""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class TriggerSource(StrEnum):
    """任务执行实例的触发来源。"""

    SCHEDULED = "scheduled"
    MANUAL = "manual"
    RETRY = "retry"
    API = "api"


class LogStreamType(StrEnum):
    """执行日志输出流类型。"""

    STDOUT = "stdout"
    STDERR = "stderr"
    SYSTEM = "system"
