# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : __init__.py

"""显式导入全部 ORM 模型，供 Alembic 自动探测元数据。"""

from app.models.alerts.alert_channel import AlertChannel
from app.models.alerts.alert_delivery import AlertDelivery
from app.models.alerts.alert_rule import AlertRule
from app.models.jobs.job import Job
from app.models.projects.credential import Credential
from app.models.projects.project import Project
from app.models.projects.project_member import ProjectMember
from app.models.runs.job_run import JobRun
from app.models.runs.job_run_log import JobRunLog
from app.models.system.admin import Admin
from app.models.system.audit_log import AuditLog
from app.models.system.cluster_node import ClusterNode
from app.models.system.user_session import UserSession

__all__ = [
    "Admin",
    "AlertChannel",
    "AlertDelivery",
    "AlertRule",
    "AuditLog",
    "ClusterNode",
    "Credential",
    "Job",
    "JobRun",
    "JobRunLog",
    "Project",
    "ProjectMember",
    "UserSession",
]
