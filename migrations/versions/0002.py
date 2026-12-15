# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 23:36:00
# @Author  : yangyuexiong
# @File    : 0002.py

"""新增项目加密凭据与告警中心数据表（ej_credentials 与 ej_alert_*）。"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _audit_columns() -> list[sa.Column]:
    """返回所有业务表共用的审计与状态字段定义。"""
    return [
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("create_timestamp", sa.BigInteger(), nullable=False, comment="创建时间戳"),
        sa.Column("update_timestamp", sa.BigInteger(), nullable=False, comment="更新时间戳"),
        sa.Column("is_deleted", sa.BigInteger(), nullable=True, comment="逻辑删除标识"),
        sa.Column("status", sa.BigInteger(), nullable=True, comment="状态(通用字段)"),
    ]


def upgrade() -> None:
    """创建加密凭据与告警中心相关表及索引。"""
    op.create_table(
        "ej_credentials",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="所属项目ID"),
        sa.Column("key", sa.String(length=64), nullable=False, comment="项目内唯一凭据引用键"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="凭据显示名称"),
        sa.Column("secret_type", sa.String(length=32), nullable=False, comment="凭据类型:api_token;basic_auth;webhook_secret;generic"),
        sa.Column("description", sa.String(length=500), nullable=True, comment="凭据用途说明"),
        sa.Column("encrypted_value", sa.Text(), nullable=False, comment="对称加密后的凭据密文"),
        sa.Column("masked_preview", sa.String(length=64), nullable=False, comment="用于界面展示的掩码预览"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("modifier", sa.String(length=64), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="项目加密凭据表",
    )
    op.create_index("uq_ej_credentials_project_key", "ej_credentials", ["project_id", "key"], unique=True)

    op.create_table(
        "ej_alert_channels",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=True, comment="所属项目ID(空表示全局渠道)"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="渠道名称"),
        sa.Column("channel_type", sa.String(length=32), nullable=False, comment="渠道类型:webhook;feishu;dingtalk;wecom"),
        sa.Column("config_encrypted", sa.Text(), nullable=False, comment="加密后的渠道连接配置JSON"),
        sa.Column("config_preview", sa.JSON(), nullable=False, comment="脱敏后的渠道配置预览"),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用该通知渠道"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("modifier", sa.String(length=64), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="告警通知渠道表",
    )
    op.create_index("idx_ej_alert_channels_project", "ej_alert_channels", ["project_id", "enabled", "is_deleted"], unique=False)

    op.create_table(
        "ej_alert_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="所属项目ID"),
        sa.Column("job_id", sa.Integer(), nullable=True, comment="绑定任务ID(空表示覆盖项目下全部任务)"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="告警规则名称"),
        sa.Column("events", sa.JSON(), nullable=False, comment="订阅的告警事件列表"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, comment="触发告警所需的连续失败次数"),
        sa.Column("cooldown_seconds", sa.Integer(), nullable=False, comment="同类告警静默冷却秒数"),
        sa.Column("channel_ids", sa.JSON(), nullable=False, comment="关联通知渠道ID列表"),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用该告警规则"),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True, comment="最近一次触发告警时间"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("modifier", sa.String(length=64), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="告警触发规则表",
    )
    op.create_index("idx_ej_alert_rules_project_job", "ej_alert_rules", ["project_id", "job_id", "enabled", "is_deleted"], unique=False)

    op.create_table(
        "ej_alert_deliveries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=True, comment="关联项目ID"),
        sa.Column("rule_id", sa.Integer(), nullable=True, comment="触发规则ID(测试发送为空)"),
        sa.Column("channel_id", sa.Integer(), nullable=False, comment="目标通知渠道ID"),
        sa.Column("job_id", sa.Integer(), nullable=True, comment="关联任务ID"),
        sa.Column("run_id", sa.String(length=64), nullable=True, comment="关联执行实例ID"),
        sa.Column("event_type", sa.String(length=32), nullable=False, comment="告警事件类型"),
        sa.Column("delivery_status", sa.String(length=32), nullable=False, comment="投递状态:pending;sent;failed;suppressed"),
        sa.Column("request_summary", sa.String(length=500), nullable=True, comment="发送消息摘要"),
        sa.Column("response_summary", sa.String(length=1000), nullable=True, comment="上游渠道回执摘要"),
        sa.Column("error_message", sa.Text(), nullable=True, comment="发送失败错误原因"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, comment="实际发送或抑制时间"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="告警投递历史表",
    )
    op.create_index("idx_ej_alert_deliveries_project_created", "ej_alert_deliveries", ["project_id", "create_time"], unique=False)
    op.create_index("idx_ej_alert_deliveries_run", "ej_alert_deliveries", ["run_id"], unique=False)
    op.create_index("idx_ej_alert_deliveries_rule_job", "ej_alert_deliveries", ["rule_id", "job_id", "delivery_status", "sent_at"], unique=False)


def downgrade() -> None:
    """回退删除加密凭据与告警中心数据表。"""
    op.drop_table("ej_alert_deliveries")
    op.drop_table("ej_alert_rules")
    op.drop_table("ej_alert_channels")
    op.drop_table("ej_credentials")
