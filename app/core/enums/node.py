# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:45:00
# @Author  : yangyuexiong
# @File    : node.py

"""集群节点与健康状态枚举定义。"""

from enum import StrEnum


class NodeRole(StrEnum):
    """节点在平台中的职责角色。"""

    SCHEDULER = "scheduler"
    API_WORKER = "api_worker"
    HYBRID = "hybrid"


class NodeHealthStatus(StrEnum):
    """节点心跳健康状态。"""

    ONLINE = "online"
    DEGRADED = "degraded"
    OFFLINE = "offline"
