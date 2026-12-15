# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:35:00
# @Author  : yangyuexiong
# @File    : alert.py

"""告警渠道、触发事件与发送状态枚举定义。"""

from enum import StrEnum


class AlertChannelType(StrEnum):
    """告警通知渠道类型。"""

    WEBHOOK = "webhook"
    FEISHU = "feishu"
    DINGTALK = "dingtalk"
    WECOM = "wecom"


class AlertEventType(StrEnum):
    """可订阅的告警事件类型。"""

    RUN_FAILED = "run_failed"
    RUN_TIMED_OUT = "run_timed_out"
    RUN_RECOVERED = "run_recovered"
    RUN_SKIPPED = "run_skipped"


class AlertDeliveryStatus(StrEnum):
    """告警消息投递结果状态。"""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SUPPRESSED = "suppressed"
