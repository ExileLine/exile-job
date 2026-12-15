# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:45:00
# @Author  : yangyuexiong
# @File    : job.py

"""定时任务配置相关业务枚举定义。"""

from enum import StrEnum


class TriggerType(StrEnum):
    """任务触发器类型。"""

    date = "date"
    interval = "interval"
    cron = "cron"
    manual = "manual"


class ExecutorType(StrEnum):
    """任务执行器类型。"""

    HTTP = "http"
    BUILTIN = "builtin"
    COMMAND = "command"


class ConcurrencyPolicy(StrEnum):
    """同任务并发触发时的阻塞策略。"""

    ALLOW = "allow"
    FORBID = "forbid"
    QUEUE = "queue"
    REPLACE = "replace"


class MisfirePolicy(StrEnum):
    """错过调度时间窗口时的补偿策略。"""

    IGNORE = "ignore"
    FIRE_ONCE = "fire_once"


class RetryBackoff(StrEnum):
    """任务失败重试间隔退避策略。"""

    FIXED = "fixed"
    EXPONENTIAL = "exponential"
