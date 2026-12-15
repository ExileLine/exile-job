# -*- coding: utf-8 -*-
# @Time    : 2026-12-16 00:20:00
# @Author  : yangyuexiong
# @File    : 0003.py

"""任务执行实例表新增命令执行器进程退出码列（exit_code）。"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在 ej_job_runs 新增 exit_code 字段。"""
    op.add_column(
        "ej_job_runs",
        sa.Column("exit_code", sa.Integer(), nullable=True, comment="命令执行器进程退出码"),
    )


def downgrade() -> None:
    """回退删除 ej_job_runs.exit_code 字段。"""
    op.drop_column("ej_job_runs", "exit_code")
