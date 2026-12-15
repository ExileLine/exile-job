# -*- coding: utf-8 -*-
# @Time    : 2026-12-15 18:02:00
# @Author  : yangyuexiong
# @File    : user_service.py

"""系统用户管理服务。"""

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.custom_exception import CustomException
from app.models.system.admin import Admin
from app.schemas.pagination import page_size, query_result
from app.schemas.system.user import UserCreateIn, UserQuery, UserUpdateIn
from app.services.system.audit_service import record_audit_log
from app.services.system.auth_service import revoke_user_sessions, serialize_user_profile


async def list_users(db: AsyncSession, query: UserQuery) -> dict[str, Any]:
    """按关键字、角色和状态分页查询系统用户列表。"""
    conditions = [Admin.is_deleted == 0]
    if query.keyword:
        pattern = f"%{query.keyword.strip()}%"
        conditions.append(or_(Admin.username.ilike(pattern), Admin.nickname.ilike(pattern)))
    if query.role is not None:
        conditions.append(Admin.role == query.role.value)
    if query.status is not None:
        conditions.append(Admin.status == query.status)

    total = int((await db.execute(select(func.count(Admin.id)).where(*conditions))).scalar() or 0)
    offset, limit = page_size(query.page, query.size)
    stmt = select(Admin).where(*conditions).order_by(Admin.id.desc()).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    records = [
        {
            **serialize_user_profile(row),
            "remark": row.remark,
        }
        for row in rows
    ]
    return query_result(records=records, now_page=query.page, total=total)


async def create_user(
    db: AsyncSession,
    *,
    payload: UserCreateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """创建新系统用户并记录操作审计。"""
    exists_stmt = select(Admin).where(Admin.username == payload.username.strip(), Admin.is_deleted == 0)
    if (await db.execute(exists_stmt)).scalars().first():
        raise CustomException(status_code=409, custom_code=10003, detail=f"用户名 {payload.username} 已存在")

    if payload.mail:
        mail_stmt = select(Admin).where(Admin.mail == payload.mail.strip(), Admin.is_deleted == 0)
        if (await db.execute(mail_stmt)).scalars().first():
            raise CustomException(status_code=409, custom_code=10003, detail=f"邮箱 {payload.mail} 已被使用")

    user = Admin(
        username=payload.username.strip(),
        password="",
        nickname=payload.nickname,
        mail=payload.mail.strip() if payload.mail else None,
        phone=payload.phone,
        role=payload.role.value,
        login_type=payload.login_type.value,
        is_tourist=1,
        status=1,
        creator=operator.username,
        creator_id=operator.id,
        modifier=operator.username,
        modifier_id=operator.id,
        remark=payload.remark,
    )
    await user.set_password(payload.password)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise CustomException(status_code=409, custom_code=10003, detail="用户名或邮箱冲突") from exc

    await record_audit_log(
        db,
        action="user.create",
        resource_type="user",
        resource_id=user.id,
        summary=f"创建用户 {user.username}",
        operator=operator,
        detail={
            "username": user.username,
            "role": user.role,
        },
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return {
        **serialize_user_profile(user),
        "remark": user.remark,
    }


async def update_user(
    db: AsyncSession,
    *,
    user_id: int,
    payload: UserUpdateIn,
    operator: Admin,
    request_id: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    """更新系统用户属性；禁用或重置密码时自动吊销其活跃会话。"""
    stmt = select(Admin).where(Admin.id == user_id, Admin.is_deleted == 0)
    user = (await db.execute(stmt)).scalars().first()
    if not user:
        raise CustomException(status_code=404, custom_code=10002, detail=f"用户 {user_id} 不存在")

    updates = payload.model_dump(exclude_unset=True)
    should_revoke_sessions = False

    if "mail" in updates and updates["mail"]:
        mail_val = updates["mail"].strip()
        dup_stmt = select(Admin).where(Admin.mail == mail_val, Admin.id != user_id, Admin.is_deleted == 0)
        if (await db.execute(dup_stmt)).scalars().first():
            raise CustomException(status_code=409, custom_code=10003, detail=f"邮箱 {mail_val} 已被其他用户使用")
        user.mail = mail_val
    elif "mail" in updates:
        user.mail = None

    if "nickname" in updates:
        user.nickname = updates["nickname"]
    if "phone" in updates:
        user.phone = updates["phone"]
    if "role" in updates and updates["role"] is not None:
        user.role = updates["role"].value if hasattr(updates["role"], "value") else str(updates["role"])
    if "login_type" in updates and updates["login_type"] is not None:
        user.login_type = updates["login_type"].value if hasattr(updates["login_type"], "value") else str(updates["login_type"])
    if "status" in updates and updates["status"] is not None:
        if user.id == operator.id and updates["status"] == 0:
            raise CustomException(status_code=400, custom_code=10005, detail="不能禁用当前登录账号自身")
        user.status = updates["status"]
        if updates["status"] == 0:
            should_revoke_sessions = True
    if "password" in updates and updates["password"]:
        await user.set_password(updates["password"])
        should_revoke_sessions = True
    if "remark" in updates:
        user.remark = updates["remark"]

    user.modifier = operator.username
    user.modifier_id = operator.id

    if should_revoke_sessions:
        await revoke_user_sessions(db, user.id)

    await record_audit_log(
        db,
        action="user.update",
        resource_type="user",
        resource_id=user.id,
        summary=f"更新用户 {user.username}",
        operator=operator,
        detail=updates,
        request_id=request_id,
        client_ip=client_ip,
    )
    await db.commit()
    return {
        **serialize_user_profile(user),
        "remark": user.remark,
    }
