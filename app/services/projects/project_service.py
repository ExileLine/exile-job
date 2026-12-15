# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:02:00
# @Author  : yangyuexiong
# @File    : project_service.py

"""项目与项目成员 RBAC 管理服务。"""

import time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.custom_exception import CustomException
from app.core.enums import ProjectRole
from app.core.security import check_project_permission, get_accessible_project_ids
from app.models.jobs.job import Job
from app.models.projects.project import Project
from app.models.projects.project_member import ProjectMember
from app.models.system.admin import Admin
from app.schemas.pagination import page_size, query_result
from app.schemas.projects.project import ProjectCreateIn, ProjectMemberIn, ProjectMemberUpdateIn, ProjectQuery, ProjectUpdateIn
from app.services.system.audit_service import record_audit_log


def serialize_project(project: Project) -> dict[str, Any]:
    """序列化项目基础信息。"""
    return project.to_dict(
        include={
            "id",
            "code",
            "name",
            "description",
            "owner_id",
            "creator",
            "create_time",
            "update_time",
        },
    )


async def list_projects(db: AsyncSession, *, query: ProjectQuery, user: Admin) -> dict[str, Any]:
    """按权限范围分页查询当前用户可见的项目列表。"""
    accessible_ids = await get_accessible_project_ids(db, user)
    if accessible_ids is not None and not accessible_ids:
        return query_result(records=[], now_page=query.page, total=0)

    conditions = [Project.is_deleted == 0]
    if accessible_ids is not None:
        conditions.append(Project.id.in_(accessible_ids))
    if query.keyword:
        pattern = f"%{query.keyword.strip()}%"
        conditions.append(or_(Project.code.ilike(pattern), Project.name.ilike(pattern)))

    total = int((await db.execute(select(func.count(Project.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(Project).where(*conditions).order_by(Project.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return query_result(records=[serialize_project(row) for row in rows], now_page=query.page, total=total)


async def create_project(
    db: AsyncSession,
    *,
    payload: ProjectCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """创建新项目并自动将创建人加入为项目维护者。"""
    code = payload.code.strip().lower()
    dup_stmt = select(Project).where(Project.code == code, Project.is_deleted == 0)
    if (await db.execute(dup_stmt)).scalars().first():
        raise CustomException(status_code=409, custom_code=10003, detail=f"项目编码 {code} 已存在")

    project = Project(
        code=code,
        name=payload.name.strip(),
        description=payload.description,
        owner_id=operator.id,
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    db.add(project)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise CustomException(status_code=409, custom_code=10003, detail=f"项目编码 {code} 冲突") from exc

    db.add(
        ProjectMember(
            project_id=project.id,
            user_id=operator.id,
            role=ProjectRole.MAINTAINER.value,
            creator=operator.username,
            creator_id=operator.id,
        ),
    )
    await record_audit_log(
        db,
        action="project.create",
        resource_type="project",
        resource_id=project.id,
        project_id=project.id,
        summary=f"创建项目 {project.code}",
        operator=operator,
        detail={
            "code": project.code,
            "name": project.name,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return serialize_project(project)


async def get_project_detail(db: AsyncSession, *, project_id: int, user: Admin) -> dict[str, Any]:
    """校验读取权限后返回项目详情。"""
    project = await check_project_permission(db, user, project_id, ProjectRole.VIEWER)
    return serialize_project(project)


async def update_project(
    db: AsyncSession,
    *,
    project_id: int,
    payload: ProjectUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """校验维护者权限后更新项目名称与描述。"""
    project = await check_project_permission(db, operator, project_id, ProjectRole.MAINTAINER)
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"]:
        project.name = updates["name"].strip()
    if "description" in updates:
        project.description = updates["description"]
    if "remark" in updates:
        project.remark = updates["remark"]
    project.modifier = operator.username
    project.modifier_id = operator.id

    await record_audit_log(
        db,
        action="project.update",
        resource_type="project",
        resource_id=project.id,
        project_id=project.id,
        summary=f"更新项目 {project.code}",
        operator=operator,
        detail=updates,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return serialize_project(project)


async def delete_project(
    db: AsyncSession,
    *,
    project_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """删除项目前校验名下无未删除任务，随后执行逻辑删除与成员清理。"""
    project = await check_project_permission(db, operator, project_id, ProjectRole.MAINTAINER)
    job_count_stmt = select(func.count(Job.id)).where(Job.project_id == project_id, Job.is_deleted == 0)
    active_jobs = int((await db.execute(job_count_stmt)).scalar() or 0)
    if active_jobs > 0:
        raise CustomException(status_code=400, custom_code=10005, detail=f"项目下仍有 {active_jobs} 个未删除任务，请先清理任务后再删除项目")

    deleted_ts = int(time.time())
    project.is_deleted = deleted_ts
    project.modifier = operator.username
    project.modifier_id = operator.id

    members_stmt = select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.is_deleted == 0)
    for member in (await db.execute(members_stmt)).scalars().all():
        member.is_deleted = deleted_ts

    await record_audit_log(
        db,
        action="project.delete",
        resource_type="project",
        resource_id=project.id,
        project_id=project.id,
        summary=f"删除项目 {project.code}",
        operator=operator,
        detail={
            "code": project.code,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()


async def list_project_members(db: AsyncSession, *, project_id: int, user: Admin) -> list[dict[str, Any]]:
    """查询指定项目的全部有效成员及用户信息。"""
    await check_project_permission(db, user, project_id, ProjectRole.VIEWER)
    stmt = (
        select(ProjectMember, Admin)
        .join(Admin, Admin.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.is_deleted == 0,
            Admin.is_deleted == 0,
        )
        .order_by(ProjectMember.id.asc())
    )
    rows = (await db.execute(stmt)).all()
    results: list[dict[str, Any]] = []
    for member, admin in rows:
        item = member.to_dict(include={"id", "project_id", "user_id", "role", "create_time"})
        item["username"] = admin.username
        item["nickname"] = admin.nickname
        results.append(item)
    return results


async def add_project_member(
    db: AsyncSession,
    *,
    project_id: int,
    payload: ProjectMemberIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """向项目添加成员或恢复已逻辑删除的成员关系。"""
    project = await check_project_permission(db, operator, project_id, ProjectRole.MAINTAINER)
    target_user = (await db.execute(select(Admin).where(Admin.id == payload.user_id, Admin.is_deleted == 0))).scalars().first()
    if not target_user:
        raise CustomException(status_code=404, custom_code=10002, detail=f"用户 {payload.user_id} 不存在")

    existing_stmt = select(ProjectMember).where(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == payload.user_id,
    )
    existing = (await db.execute(existing_stmt)).scalars().first()
    if existing:
        if existing.is_deleted == 0:
            raise CustomException(status_code=409, custom_code=10003, detail="该用户已是项目成员")
        existing.is_deleted = 0
        existing.role = payload.role.value
        member = existing
    else:
        member = ProjectMember(
            project_id=project_id,
            user_id=payload.user_id,
            role=payload.role.value,
            creator=operator.username,
            creator_id=operator.id,
        )
        db.add(member)
        await db.flush()

    await record_audit_log(
        db,
        action="project.member.add",
        resource_type="project_member",
        resource_id=f"{project_id}:{payload.user_id}",
        project_id=project.id,
        summary=f"向项目 {project.code} 添加成员 {target_user.username} ({payload.role.value})",
        operator=operator,
        detail={
            "user_id": payload.user_id,
            "role": payload.role.value,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    item = member.to_dict(include={"id", "project_id", "user_id", "role", "create_time"})
    item["username"] = target_user.username
    item["nickname"] = target_user.nickname
    return item


async def update_project_member(
    db: AsyncSession,
    *,
    project_id: int,
    user_id: int,
    payload: ProjectMemberUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """修改指定项目成员的角色。"""
    project = await check_project_permission(db, operator, project_id, ProjectRole.MAINTAINER)
    stmt = select(ProjectMember).where(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user_id,
        ProjectMember.is_deleted == 0,
    )
    member = (await db.execute(stmt)).scalars().first()
    if not member:
        raise CustomException(status_code=404, custom_code=10002, detail="目标项目成员不存在")

    old_role = member.role
    member.role = payload.role.value
    target_user = (await db.execute(select(Admin).where(Admin.id == user_id))).scalars().first()

    await record_audit_log(
        db,
        action="project.member.update",
        resource_type="project_member",
        resource_id=f"{project_id}:{user_id}",
        project_id=project.id,
        summary=f"调整项目 {project.code} 成员 {user_id} 角色: {old_role} -> {payload.role.value}",
        operator=operator,
        detail={
            "old_role": old_role,
            "new_role": payload.role.value,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    item = member.to_dict(include={"id", "project_id", "user_id", "role", "create_time"})
    item["username"] = target_user.username if target_user else None
    item["nickname"] = target_user.nickname if target_user else None
    return item


async def remove_project_member(
    db: AsyncSession,
    *,
    project_id: int,
    user_id: int,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> None:
    """将指定成员从项目中移除。"""
    project = await check_project_permission(db, operator, project_id, ProjectRole.MAINTAINER)
    stmt = select(ProjectMember).where(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user_id,
        ProjectMember.is_deleted == 0,
    )
    member = (await db.execute(stmt)).scalars().first()
    if not member:
        raise CustomException(status_code=404, custom_code=10002, detail="目标项目成员不存在")

    member.is_deleted = int(time.time())
    await record_audit_log(
        db,
        action="project.member.remove",
        resource_type="project_member",
        resource_id=f"{project_id}:{user_id}",
        project_id=project.id,
        summary=f"从项目 {project.code} 移除成员 {user_id}",
        operator=operator,
        detail={
            "user_id": user_id,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
