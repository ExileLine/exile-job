# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 17:50:00
# @Author  : yangyuexiong
# @File    : init_admin.py

"""幂等初始化超级管理员账号与默认项目的命令行脚本。"""

import argparse
import asyncio
import sys
from pathlib import Path

from loguru import logger
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


async def bootstrap_admin_and_project(username: str, password: str, nickname: str = "超级管理员") -> None:
    """幂等创建超级管理员账号、默认项目及项目成员关系。"""
    # 延迟导入：直接运行 scripts/init_admin.py 时需先将仓库根目录加入 sys.path。
    from app.core.enums import LoginType, ProjectRole, SystemRole
    from app.db.session import AsyncSessionLocal, close_db, init_db
    from app.models.projects.project import Project
    from app.models.projects.project_member import ProjectMember
    from app.models.system.admin import Admin

    await init_db()
    try:
        async with AsyncSessionLocal() as db:
            user_stmt = select(Admin).where(Admin.username == username, Admin.is_deleted == 0)
            admin = (await db.execute(user_stmt)).scalars().first()
            if not admin:
                admin = Admin(
                    username=username,
                    password="",
                    nickname=nickname,
                    role=SystemRole.SUPER_ADMIN.value,
                    login_type=LoginType.many.value,
                    is_tourist=1,
                    status=1,
                )
                await admin.set_password(password)
                db.add(admin)
                await db.flush()
                logger.info(f"已创建超级管理员账号: {username} (id={admin.id})")
            else:
                if admin.role != SystemRole.SUPER_ADMIN.value:
                    admin.role = SystemRole.SUPER_ADMIN.value
                logger.info(f"超级管理员账号已存在: {username} (id={admin.id})")

            project_stmt = select(Project).where(Project.code == "default", Project.is_deleted == 0)
            project = (await db.execute(project_stmt)).scalars().first()
            if not project:
                project = Project(
                    code="default",
                    name="默认项目",
                    description="系统初始化默认任务命名空间",
                    owner_id=admin.id,
                    creator=admin.username,
                    creator_id=admin.id,
                    modifier=admin.username,
                    modifier_id=admin.id,
                )
                db.add(project)
                await db.flush()
                logger.info(f"已创建默认项目: default (id={project.id})")

            member_stmt = select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == admin.id,
                ProjectMember.is_deleted == 0,
            )
            member = (await db.execute(member_stmt)).scalars().first()
            if not member:
                db.add(
                    ProjectMember(
                        project_id=project.id,
                        user_id=admin.id,
                        role=ProjectRole.MAINTAINER.value,
                        creator=admin.username,
                        creator_id=admin.id,
                    ),
                )
            await db.commit()
    finally:
        await close_db()


def main() -> None:
    """解析命令行参数并执行初始化流程。"""
    # 延迟导入：直接运行 scripts/init_admin.py 时需先将仓库根目录加入 sys.path。
    from app.core.config import get_config

    settings = get_config()
    parser = argparse.ArgumentParser(description="初始化 exile-job 超级管理员账号与默认项目")
    parser.add_argument("--username", default=settings.AUTH_BOOTSTRAP_ADMIN_USERNAME, help="超级管理员用户名")
    parser.add_argument("--password", default=settings.AUTH_BOOTSTRAP_ADMIN_PASSWORD, help="超级管理员密码（至少 8 位）")
    parser.add_argument("--nickname", default="超级管理员", help="超级管理员昵称")
    args = parser.parse_args()

    if not args.password or len(args.password.strip()) < 8:
        logger.error("必须通过 --password 或环境变量 AUTH_BOOTSTRAP_ADMIN_PASSWORD 提供至少 8 位密码")
        sys.exit(1)

    asyncio.run(bootstrap_admin_and_project(args.username.strip(), args.password.strip(), args.nickname.strip()))


if __name__ == "__main__":
    main()
