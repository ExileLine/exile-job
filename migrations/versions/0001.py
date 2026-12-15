# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:48:00
# @Author  : yangyuexiong
# @File    : 0001.py

"""初始化定时任务管理平台核心表结构（ej_ 前缀）。"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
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
    """创建全部 ej_ 前缀基础平台表及索引。"""
    op.create_table(
        "ej_admin",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("username", sa.String(length=128), nullable=True, comment="用户名"),
        sa.Column("password", sa.String(length=255), nullable=False, comment="密码"),
        sa.Column("nickname", sa.String(length=128), nullable=True, comment="昵称"),
        sa.Column("phone", sa.String(length=64), nullable=True, comment="手机号"),
        sa.Column("mail", sa.String(length=191), nullable=True, comment="邮箱"),
        sa.Column("code", sa.String(length=64), nullable=True, comment="用户编号"),
        sa.Column("seat", sa.String(length=64), nullable=True, comment="座位编号"),
        sa.Column("department", sa.String(length=64), nullable=True, comment="部门"),
        sa.Column("position", sa.String(length=64), nullable=True, comment="职位"),
        sa.Column("superior", sa.String(length=64), nullable=True, comment="上级"),
        sa.Column("role", sa.String(length=32), nullable=False, comment="系统角色:super_admin;member"),
        sa.Column("login_type", sa.String(length=64), nullable=True, comment="登录类型:single;many"),
        sa.Column("is_tourist", sa.Integer(), nullable=False, comment="0-游客账户;1-非游客账户"),
        sa.Column("last_login_time", sa.DateTime(timezone=True), nullable=True, comment="最近登录时间"),
        sa.Column("creator", sa.String(length=32), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.BigInteger(), nullable=True, comment="创建人id"),
        sa.Column("modifier", sa.String(length=32), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.BigInteger(), nullable=True, comment="更新人id"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="用户表",
    )
    op.create_index("uq_ej_admin_username", "ej_admin", ["username"], unique=True)
    op.create_index("uq_ej_admin_mail", "ej_admin", ["mail"], unique=True)

    op.create_table(
        "ej_user_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("session_id", sa.String(length=64), nullable=False, comment="会话唯一标识"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="关联用户ID"),
        sa.Column("access_token_hash", sa.String(length=64), nullable=False, comment="访问令牌SHA256摘要"),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False, comment="刷新令牌SHA256摘要"),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False, comment="访问令牌过期时间"),
        sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False, comment="刷新令牌过期时间"),
        sa.Column("revoked", sa.Boolean(), nullable=False, comment="是否已吊销"),
        sa.Column("client_ip", sa.String(length=64), nullable=True, comment="登录客户端IP"),
        sa.Column("user_agent", sa.String(length=255), nullable=True, comment="登录客户端UA"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="用户登录会话表",
    )
    op.create_index("uq_ej_user_sessions_sid", "ej_user_sessions", ["session_id"], unique=True)
    op.create_index("uq_ej_user_sessions_access", "ej_user_sessions", ["access_token_hash"], unique=True)
    op.create_index("uq_ej_user_sessions_refresh", "ej_user_sessions", ["refresh_token_hash"], unique=True)
    op.create_index("idx_ej_user_sessions_user", "ej_user_sessions", ["user_id", "revoked"], unique=False)

    op.create_table(
        "ej_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("request_id", sa.String(length=64), nullable=True, comment="关联请求ID"),
        sa.Column("operator_id", sa.Integer(), nullable=True, comment="操作人ID"),
        sa.Column("operator_name", sa.String(length=128), nullable=True, comment="操作人用户名"),
        sa.Column("action", sa.String(length=64), nullable=False, comment="操作动作标识"),
        sa.Column("resource_type", sa.String(length=64), nullable=False, comment="目标资源类型"),
        sa.Column("resource_id", sa.String(length=64), nullable=False, comment="目标资源标识"),
        sa.Column("project_id", sa.Integer(), nullable=True, comment="关联项目ID"),
        sa.Column("summary", sa.String(length=255), nullable=False, comment="操作摘要说明"),
        sa.Column("detail", sa.JSON(), nullable=False, comment="脱敏后的变更详情"),
        sa.Column("client_ip", sa.String(length=64), nullable=True, comment="客户端IP"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="操作审计日志表",
    )
    op.create_index("idx_ej_audit_logs_resource", "ej_audit_logs", ["resource_type", "resource_id", "create_time"], unique=False)
    op.create_index("idx_ej_audit_logs_project", "ej_audit_logs", ["project_id", "create_time"], unique=False)

    op.create_table(
        "ej_cluster_nodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("node_id", sa.String(length=128), nullable=False, comment="节点唯一标识"),
        sa.Column("hostname", sa.String(length=128), nullable=False, comment="节点主机名"),
        sa.Column("pid", sa.Integer(), nullable=False, comment="节点进程ID"),
        sa.Column("role", sa.String(length=32), nullable=False, comment="节点角色:scheduler;api_worker;hybrid"),
        sa.Column("is_leader", sa.Boolean(), nullable=False, comment="当前是否持有调度主节点锁"),
        sa.Column("active_runs", sa.Integer(), nullable=False, comment="当前运行中任务数量"),
        sa.Column("max_concurrency", sa.Integer(), nullable=False, comment="节点最大执行并发数"),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=False, comment="最近心跳时间"),
        sa.Column("meta", sa.JSON(), nullable=False, comment="节点扩展元数据"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="集群节点心跳表",
    )
    op.create_index("uq_ej_cluster_nodes_node_id", "ej_cluster_nodes", ["node_id"], unique=True)
    op.create_index("idx_ej_cluster_nodes_heartbeat", "ej_cluster_nodes", ["last_heartbeat_at"], unique=False)

    op.create_table(
        "ej_projects",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("code", sa.String(length=64), nullable=False, comment="项目唯一标识编码"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="项目名称"),
        sa.Column("description", sa.String(length=500), nullable=True, comment="项目描述"),
        sa.Column("owner_id", sa.Integer(), nullable=True, comment="项目负责人ID"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("modifier", sa.String(length=64), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="项目表",
    )
    op.create_index("uq_ej_projects_code", "ej_projects", ["code"], unique=True)

    op.create_table(
        "ej_project_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="用户ID"),
        sa.Column("role", sa.String(length=32), nullable=False, comment="项目角色:maintainer;operator;viewer"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="添加人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="添加人ID"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="项目成员表",
    )
    op.create_index("uq_ej_project_members_pair", "ej_project_members", ["project_id", "user_id"], unique=True)
    op.create_index("idx_ej_project_members_user", "ej_project_members", ["user_id"], unique=False)

    op.create_table(
        "ej_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="所属项目ID"),
        sa.Column("job_key", sa.String(length=64), nullable=False, comment="项目内唯一任务标识"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="任务名称"),
        sa.Column("description", sa.String(length=500), nullable=True, comment="任务描述"),
        sa.Column("tags", sa.JSON(), nullable=False, comment="任务标签列表"),
        sa.Column("enabled", sa.Boolean(), nullable=False, comment="是否启用自动调度"),
        sa.Column("trigger_type", sa.String(length=16), nullable=False, comment="触发器类型:cron;interval;date;manual"),
        sa.Column("trigger_config", sa.JSON(), nullable=False, comment="触发器配置参数"),
        sa.Column("timezone", sa.String(length=64), nullable=False, comment="调度时区"),
        sa.Column("executor_type", sa.String(length=32), nullable=False, comment="执行器类型:http;builtin"),
        sa.Column("executor_config", sa.JSON(), nullable=False, comment="执行器配置参数"),
        sa.Column("concurrency_policy", sa.String(length=16), nullable=False, comment="并发策略:allow;forbid;queue;replace"),
        sa.Column("misfire_policy", sa.String(length=16), nullable=False, comment="错过策略:ignore;fire_once"),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, comment="单次执行超时时间(秒)"),
        sa.Column("max_retries", sa.Integer(), nullable=False, comment="失败最大重试次数"),
        sa.Column("retry_interval_seconds", sa.Integer(), nullable=False, comment="基础重试间隔(秒)"),
        sa.Column("retry_backoff", sa.String(length=16), nullable=False, comment="重试退避策略:fixed;exponential"),
        sa.Column("next_run_time", sa.DateTime(timezone=True), nullable=True, comment="下次计划执行时间"),
        sa.Column("last_run_time", sa.DateTime(timezone=True), nullable=True, comment="最近一次执行时间"),
        sa.Column("last_run_status", sa.String(length=32), nullable=True, comment="最近一次执行状态"),
        sa.Column("version", sa.Integer(), nullable=False, comment="乐观锁版本号"),
        sa.Column("creator", sa.String(length=64), nullable=True, comment="创建人"),
        sa.Column("creator_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("modifier", sa.String(length=64), nullable=True, comment="更新人"),
        sa.Column("modifier_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="定时任务表",
    )
    op.create_index("uq_ej_jobs_project_key", "ej_jobs", ["project_id", "job_key"], unique=True)
    op.create_index("idx_ej_jobs_schedule", "ej_jobs", ["enabled", "is_deleted", "next_run_time"], unique=False)
    op.create_index("idx_ej_jobs_project_enabled", "ej_jobs", ["project_id", "enabled", "is_deleted"], unique=False)

    op.create_table(
        "ej_job_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("run_id", sa.String(length=64), nullable=False, comment="执行实例唯一标识"),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="所属项目ID"),
        sa.Column("job_id", sa.Integer(), nullable=False, comment="关联任务ID"),
        sa.Column("job_key_snapshot", sa.String(length=64), nullable=False, comment="执行时任务标识快照"),
        sa.Column("job_name_snapshot", sa.String(length=128), nullable=False, comment="执行时任务名称快照"),
        sa.Column("job_version", sa.Integer(), nullable=False, comment="执行时任务版本号"),
        sa.Column("schedule_key", sa.String(length=128), nullable=True, comment="定时调度幂等键(job_id:scheduled_ts)"),
        sa.Column("trigger_source", sa.String(length=32), nullable=False, comment="触发来源:scheduled;manual;retry;api"),
        sa.Column("executor_type", sa.String(length=32), nullable=False, comment="执行器类型"),
        sa.Column("executor_config_snapshot", sa.JSON(), nullable=False, comment="脱敏后的执行配置快照"),
        sa.Column("run_status", sa.String(length=32), nullable=False, comment="执行状态"),
        sa.Column("attempt", sa.Integer(), nullable=False, comment="当前尝试次数(从1开始)"),
        sa.Column("max_retries", sa.Integer(), nullable=False, comment="最大重试次数"),
        sa.Column("parent_run_id", sa.String(length=64), nullable=True, comment="上游或前序重试的run_id"),
        sa.Column("scheduled_time", sa.DateTime(timezone=True), nullable=False, comment="计划调度时间"),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True, comment="待重试计划执行时间"),
        sa.Column("started_time", sa.DateTime(timezone=True), nullable=True, comment="实际开始时间"),
        sa.Column("finished_time", sa.DateTime(timezone=True), nullable=True, comment="实际结束时间"),
        sa.Column("duration_ms", sa.Integer(), nullable=True, comment="执行耗时(毫秒)"),
        sa.Column("worker_node", sa.String(length=128), nullable=True, comment="执行节点标识"),
        sa.Column("http_status", sa.Integer(), nullable=True, comment="HTTP执行器响应状态码"),
        sa.Column("result_summary", sa.String(length=1000), nullable=True, comment="执行结果摘要"),
        sa.Column("error_message", sa.Text(), nullable=True, comment="错误详情"),
        sa.Column("triggered_by", sa.String(length=64), nullable=True, comment="手动触发操作人"),
        sa.Column("request_id", sa.String(length=64), nullable=True, comment="关联请求ID"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="任务执行实例表",
    )
    op.create_index("uq_ej_job_runs_run_id", "ej_job_runs", ["run_id"], unique=True)
    op.create_index("uq_ej_job_runs_schedule_key", "ej_job_runs", ["schedule_key"], unique=True)
    op.create_index("idx_ej_job_runs_job_created", "ej_job_runs", ["job_id", "create_time"], unique=False)
    op.create_index("idx_ej_job_runs_project_status", "ej_job_runs", ["project_id", "run_status", "create_time"], unique=False)
    op.create_index("idx_ej_job_runs_status_retry", "ej_job_runs", ["run_status", "retry_at"], unique=False)

    op.create_table(
        "ej_job_run_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键 ID"),
        sa.Column("run_id", sa.String(length=64), nullable=False, comment="关联执行实例ID"),
        sa.Column("seq", sa.Integer(), nullable=False, comment="日志分段递增序号"),
        sa.Column("stream", sa.String(length=16), nullable=False, comment="日志流类型:stdout;stderr;system"),
        sa.Column("content", sa.Text(), nullable=False, comment="日志正文内容"),
        sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False, comment="日志产生时间"),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        comment="任务执行日志表",
    )
    op.create_index("uq_ej_job_run_logs_run_seq", "ej_job_run_logs", ["run_id", "seq"], unique=True)


def downgrade() -> None:
    """回退并删除全部 ej_ 前缀基础平台表。"""
    op.drop_table("ej_job_run_logs")
    op.drop_table("ej_job_runs")
    op.drop_table("ej_jobs")
    op.drop_table("ej_project_members")
    op.drop_table("ej_projects")
    op.drop_table("ej_cluster_nodes")
    op.drop_table("ej_audit_logs")
    op.drop_table("ej_user_sessions")
    op.drop_table("ej_admin")
