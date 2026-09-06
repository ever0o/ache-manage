# -*- coding: utf-8 -*-
"""业务层：鉴权校验、状态流转校验、activity_log 自动记录、started_at/finished_at 维护等。

所有写操作在本层完成权限校验（auth.require）。界面层的按钮隐藏与列表过滤只是
体验优化，不构成安全边界。
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime
from typing import Optional

from . import attachments as attachments_mod
from . import auth, config
from . import database, repository
# 异常基类移至 errors.py，以便 auth.py 共用而不产生循环导入；此处重新导出，
# 保持 `services.BusinessError` 与 `from app.services import BusinessError` 继续有效。
from .errors import BusinessError, PasswordNotSet
from .models import (
    COMPLETED_STATUSES, DEFAULT_STATUS, DOING_STATUSES, PRIORITY_LABELS,
    STATUS_TO_COLUMN, TODO_STATUSES, TYPE_STATUSES, WorkItem,
    column_status_map,
)


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _actor() -> int | None:
    """当前操作人（本机登录的团队成员）。"""
    return database.current_user_id()


def _ctx() -> auth.AuthContext:
    """当前操作人的鉴权上下文（权限点与可见项目一次性解析）。"""
    return auth.context(_actor())


# ---------- 登录与密码 ----------

_PBKDF2_ROUNDS = 100_000


def hash_password(password: str) -> str:
    """pbkdf2-sha256 加盐哈希，存为 salt$hash 十六进制。"""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                             _PBKDF2_ROUNDS)
    return salt.hex() + "$" + dk.hex()


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except (ValueError, AttributeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                             _PBKDF2_ROUNDS)
    return hmac.compare_digest(dk.hex(), hash_hex)


def login(username: str, password: str):
    """按登录用户名 + 密码登录。

    密码未设置时抛 PasswordNotSet（引导本人首次设密）；用户名不存在与
    密码错误返回同一提示，避免账号枚举。
    """
    username = (username or "").strip()
    if not username:
        raise BusinessError("请输入用户名")
    user = repository.find_user_by_username(username)
    if user is None:
        raise BusinessError("用户名或密码错误")
    stored = repository.get_password_hash(user.id)
    if not stored:
        raise PasswordNotSet()
    if not _verify_password(password, stored):
        raise BusinessError("用户名或密码错误")
    return user


def _check_password_strength(password: str) -> None:
    if len(password) < 6:
        raise BusinessError("密码至少 6 位")


def _normalize_username(username) -> str:
    """校验并规范登录用户名（唯一性由调用方结合场景校验）。"""
    value = (username or "").strip() if isinstance(username, str) else ""
    if not value:
        raise BusinessError("登录用户名不能为空")
    if len(value) > 100:
        raise BusinessError("登录用户名不能超过 100 个字符")
    return value


def bootstrap_admin():
    """首次启动引导：团队库中还没有任何成员时，按 config.ini [bootstrap] 建管理员。

    已有成员时不做任何事，因此可安全地在每次启动时调用（幂等）。
    新建账号带 must_change_password 标记，首次登录后强制改密。
    返回新建的管理员；未启用引导或库非空时返回 None。
    """
    if repository.count_users() > 0:
        return None
    cfg = config.load_bootstrap_config()
    if not cfg.get("enabled"):
        return None
    username = _normalize_username(cfg.get("username"))
    password = cfg.get("password") or ""
    _check_password_strength(password)
    name = (cfg.get("name") or "").strip() or username
    admin_role = next((r for r in repository.list_roles() if r.is_admin), None)
    user = repository.create_user(
        name, (cfg.get("title") or "").strip(), "",
        role_id=admin_role.id if admin_role else None,
        username=username, must_change_password=True,
    )
    repository.set_password(user.id, hash_password(password))
    return user


def set_first_password(user_id: int, password: str) -> None:
    """首次登录设置密码（仅当前无密码时允许）。"""
    if repository.get_password_hash(user_id):
        raise BusinessError("该成员已有密码，请使用修改密码")
    _check_password_strength(password)
    repository.set_password(user_id, hash_password(password))
    repository.set_must_change_password(user_id, False)


def change_password(user_id: int, old_password: str, new_password: str) -> None:
    """本人修改密码：需验证旧密码；成功后清除强制改密标记。"""
    stored = repository.get_password_hash(user_id)
    if not stored or not _verify_password(old_password, stored):
        raise BusinessError("原密码错误")
    _check_password_strength(new_password)
    repository.set_password(user_id, hash_password(new_password))
    repository.set_must_change_password(user_id, False)


def reset_password(user_id: int, new_password: str) -> None:
    """管理员重置成员密码。"""
    auth.require(_ctx(), "org.member.manage")
    if repository.get_user(user_id) is None:
        raise BusinessError("成员不存在")
    _check_password_strength(new_password)
    repository.set_password(user_id, hash_password(new_password))


# ---------- 组织管理：成员账号与平台角色（仅管理员可操作） ----------

def create_member(name: str, title: str = "", avatar_path: str = "",
                  role_id: int | None = None, username: str | None = None):
    auth.require(_ctx(), "org.member.manage")
    name = name.strip()
    if not name:
        raise BusinessError("姓名不能为空")
    # 未显式指定登录用户名时以姓名为默认值
    username = _normalize_username(username if username is not None else name)
    if repository.username_exists(username):
        raise BusinessError(f"登录用户名「{username}」已被占用")
    if role_id is not None and repository.get_role(role_id) is None:
        raise BusinessError("所选角色不存在")
    return repository.create_user(name, title, avatar_path, role_id,
                                  username=username)


def update_member(user_id: int, name: str, title: str, avatar_path: str,
                  role_id=repository._KEEP, username=repository._KEEP) -> None:
    auth.require(_ctx(), "org.member.manage")
    name = name.strip()
    if not name:
        raise BusinessError("姓名不能为空")
    if username is not repository._KEEP:
        username = _normalize_username(username)
        if repository.username_exists(username, exclude_id=user_id):
            raise BusinessError(f"登录用户名「{username}」已被占用")
    if role_id is not repository._KEEP:
        if role_id is not None and repository.get_role(role_id) is None:
            raise BusinessError("所选角色不存在")
        new_role = repository.get_role(role_id) if role_id else None
        still_admin = bool(new_role and new_role.is_admin)
        if repository.is_admin(user_id) and not still_admin \
                and repository.count_admins() <= 1:
            raise BusinessError("不能取消最后一名管理员的管理员角色")
    repository.update_user(user_id, name, title, avatar_path, role_id, username)


def delete_member(user_id: int) -> None:
    auth.require(_ctx(), "org.member.manage")
    if user_id == _actor():
        raise BusinessError("不能删除自己，请先切换到其他成员操作")
    if repository.is_admin(user_id) and repository.count_admins() <= 1:
        raise BusinessError("不能删除最后一名管理员")
    repository.delete_user(user_id)


def create_role(name: str):
    auth.require(_ctx(), "org.platform_role.manage")
    name = name.strip()
    if not name:
        raise BusinessError("角色名不能为空")
    if any(r.name == name for r in repository.list_roles()):
        raise BusinessError(f"角色「{name}」已存在")
    return repository.create_role(name)


def rename_role(role_id: int, name: str) -> None:
    auth.require(_ctx(), "org.platform_role.manage")
    name = name.strip()
    if not name:
        raise BusinessError("角色名不能为空")
    role = repository.get_role(role_id)
    if role is None:
        raise BusinessError("角色不存在")
    if role.is_admin:
        raise BusinessError("内置管理员角色不可重命名")
    if any(r.name == name and r.id != role_id for r in repository.list_roles()):
        raise BusinessError(f"角色「{name}」已存在")
    repository.rename_role(role_id, name)


def delete_role(role_id: int) -> None:
    auth.require(_ctx(), "org.platform_role.manage")
    role = repository.get_role(role_id)
    if role is None:
        raise BusinessError("角色不存在")
    if role.is_admin:
        raise BusinessError("内置管理员角色不可删除")
    if repository.count_role_users(role_id) > 0:
        raise BusinessError("该角色下还有成员，请先调整成员角色")
    repository.delete_role(role_id)


# ---------- 项目 ----------

def create_project(name: str, description: str = ""):
    auth.require(_ctx(), "project.create")
    name = name.strip()
    if not name:
        raise BusinessError("项目名不能为空")
    project = repository.create_project(name, description)
    # 创建人自动成为项目成员，保证自己可见；管理员不受可见性限制
    if _actor():
        repository.assign_project_member(project.id, _actor())
    return project


def update_project(project_id: int, name: str, description: str) -> None:
    auth.require(_ctx(), "project.update", project_id=project_id)
    name = name.strip()
    if not name:
        raise BusinessError("项目名不能为空")
    repository.update_project(project_id, name, description)


def delete_project(project_id: int) -> None:
    """删除项目：先清理其下工作项的附件文件，再级联删除数据。"""
    auth.require(_ctx(), "project.delete", project_id=project_id)
    items = repository.list_work_items(project_id=project_id)
    for item in items:
        attachments_mod.cleanup_item_files(item.id)
    repository.delete_project(project_id)


def update_project_members(project_id: int, user_ids: list[int]) -> None:
    """管理员设置项目成员名单（全量替换）；仅被分配者可见该项目。"""
    auth.require(_ctx(), "project.members", project_id=project_id)
    if repository.get_project(project_id) is None:
        raise BusinessError("项目不存在")
    for uid in user_ids:
        if repository.get_user(uid) is None:
            raise BusinessError("存在无效成员")
    repository.set_project_members(project_id, user_ids)


# ---------- 工作项 ----------

def create_work_item(project_id: int, type_: str, title: str, description: str = "",
                     status: Optional[str] = None, priority: str = "medium",
                     deadline: Optional[str] = None,
                     assignee_id: Optional[int] = None) -> WorkItem:
    auth.require(_ctx(), "item.create", project_id=project_id)
    title = title.strip()
    if not title:
        raise BusinessError("标题不能为空")
    if type_ not in TYPE_STATUSES:
        raise BusinessError(f"未知的工作项类型: {type_}")
    status = status or DEFAULT_STATUS[type_]
    if status not in TYPE_STATUSES[type_]:
        raise BusinessError("状态与类型不匹配")
    # 活动时间轴仅记录状态修改，创建不写入 activity_log
    return repository.create_work_item(
        project_id, type_, title, description, status, priority, deadline,
        creator_id=_actor(), assignee_id=assignee_id,
    )


_KEEP = object()  # 哨兵：未传入 assignee_id 时不改动指派人


def update_work_item(item_id: int, title: str, description: str, priority: str,
                     deadline: Optional[str], status: str,
                     assignee_id=_KEEP) -> WorkItem:
    """编辑工作项；若状态变化则走状态流转逻辑。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    auth.require(_ctx(), "item.update", project_id=item.project_id)
    title = title.strip()
    if not title:
        raise BusinessError("标题不能为空")
    fields = dict(title=title, description=description,
                  priority=priority, deadline=deadline)
    if assignee_id is not _KEEP:
        fields["assignee_id"] = assignee_id
    repository.update_work_item_fields(item_id, **fields)
    # 非状态字段的修改不写入时间轴；状态变化照常记录。本函数不改类型，可直接
    # 复用已取的 item 走 _apply_status，避开 change_status 的二次鉴权。
    if status != item.status:
        _apply_status(item, status)
    return repository.get_work_item(item_id)


def change_status(item_id: int, new_status: str) -> WorkItem:
    """状态流转：校验权限与合法性，维护 started_at/finished_at，记录 activity_log。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    auth.require(_ctx(), "item.update", project_id=item.project_id)
    return _apply_status(item, new_status)


def _apply_status(item: WorkItem, new_status: str) -> WorkItem:
    """执行状态流转；调用者须已完成鉴权与工作项存在性校验。

    抽出本函数是为了避开重复鉴权：若 move_item_to_column 校验过 item.move 后再调
    change_status，会被二次校验 item.update，导致「只有拖拽权限的成员无法拖拽」。
    """
    old_status = item.status
    if new_status == old_status:
        return item
    if new_status not in TYPE_STATUSES[item.type]:
        raise BusinessError("非法状态流转")

    now = datetime.now().isoformat(timespec="seconds")
    # 开始时间：进入进行中时记录；退回待处理时清除；流向完成时保留以便计算耗时
    started_at = item.started_at
    if new_status in DOING_STATUSES and old_status not in DOING_STATUSES:
        started_at = now
    elif new_status in TODO_STATUSES:
        started_at = None

    finished_at = item.finished_at
    if new_status in COMPLETED_STATUSES:
        finished_at = now
    elif old_status in COMPLETED_STATUSES:
        finished_at = None
    repository.set_status(item.id, new_status, finished_at, started_at)

    # 自动记录每日进度
    if new_status in DOING_STATUSES and old_status not in DOING_STATUSES:
        action = "started"
    elif new_status in COMPLETED_STATUSES and old_status not in COMPLETED_STATUSES:
        action = "completed"
    elif old_status in COMPLETED_STATUSES and new_status not in COMPLETED_STATUSES:
        action = "reopened"
    else:
        action = "updated"
    repository.log_activity(item.project_id, item.id, action, actor_id=_actor())
    return repository.get_work_item(item.id)


def _apply_status_by_id(item_id: int, new_status: str) -> WorkItem:
    """按 id 执行状态流转，不做鉴权（调用者须已校验）。

    每次都重新读取工作项，以拿到批量修改中刚写入的新类型；若沿用调用方的旧对象，
    会用旧类型校验新状态，误报「非法状态流转」。
    """
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    return _apply_status(item, new_status)


def move_item_to_column(item_id: int, column_key: str) -> WorkItem:
    """看板拖拽：按列映射目标状态。需求/任务禁止拖入已关闭列。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    auth.require(_ctx(), "item.move", project_id=item.project_id)
    target = column_status_map(column_key).get(item.type)
    if target is None:
        raise BusinessError("该类型工作项不允许拖入此列")
    if target == item.status:
        return item
    return _apply_status(item, target)


def _convert_status_for_type(old_status: str, new_type: str) -> str:
    """类型变更时，把旧状态按看板列映射为新类型的合法状态。

    如 任务 doing → Bug fixing；已关闭的 Bug 改为需求/任务时
    无法进入已关闭列，回落到该类型的完成状态（done）。
    """
    column = STATUS_TO_COLUMN.get(old_status)
    target = column_status_map(column).get(new_type) if column else None
    if target is None:
        target = column_status_map("done").get(new_type)
    return target


def bulk_update_items(item_ids: list[int], column_key: Optional[str] = None,
                      priority: Optional[str] = None,
                      deadline_mode: str = "keep",
                      deadline: Optional[str] = None,
                      type_: Optional[str] = None,
                      assignee_mode: str = "keep",
                      assignee_id: Optional[int] = None) -> tuple[int, list[str]]:
    """批量修改工作项：类型、状态（按看板列映射）、优先级、截止日期、指派人。

    deadline_mode: keep=不修改 / set=设置为 deadline / clear=清除。
    assignee_mode: keep=不修改 / set=设置为 assignee_id / clear=清除。
    类型变更时旧状态自动映射为新类型的对应状态。
    返回 (成功修改条数, 跳过原因列表)。状态变化照常写入活动时间轴。
    """
    if deadline_mode not in ("keep", "set", "clear"):
        raise BusinessError("非法的截止日期模式")
    if assignee_mode not in ("keep", "set", "clear"):
        raise BusinessError("非法的指派人模式")
    if column_key is not None and not column_status_map(column_key):
        raise BusinessError("未知的目标列")
    if priority is not None and priority not in PRIORITY_LABELS:
        raise BusinessError("未知的优先级")
    if type_ is not None and type_ not in TYPE_STATUSES:
        raise BusinessError(f"未知的工作项类型: {type_}")

    modified = 0
    errors: list[str] = []
    ctx = _ctx()
    for item_id in item_ids:
        item = repository.get_work_item(item_id)
        if item is None:
            errors.append(f"工作项 #{item_id} 不存在")
            continue
        # 逐项校验数据归属：无权项计入跳过原因，不让整批失败
        try:
            auth.require(ctx, "item.update", project_id=item.project_id)
        except auth.PermissionDenied as exc:
            errors.append(f"「{item.title}」：{exc}")
            continue

        # 先校验目标列对生效类型（变更后的类型）是否允许，非法则整项跳过
        effective_type = type_ if type_ is not None else item.type
        target: Optional[str] = None
        if column_key is not None:
            target = column_status_map(column_key).get(effective_type)
            if target is None:
                errors.append(f"「{item.title}」：该类型不允许移动到此列")
                continue

        fields: dict = {}
        if priority is not None:
            fields["priority"] = priority
        if deadline_mode == "set":
            fields["deadline"] = deadline
        elif deadline_mode == "clear":
            fields["deadline"] = None
        if assignee_mode == "set":
            fields["assignee_id"] = assignee_id
        elif assignee_mode == "clear":
            fields["assignee_id"] = None
        if type_ is not None and type_ != item.type:
            fields["type"] = type_
        if fields:
            repository.update_work_item_fields(item_id, **fields)

        current_status = item.status
        if type_ is not None and type_ != item.type:
            # 类型已变更：先把旧状态映射为新类型的合法状态
            mapped = _convert_status_for_type(item.status, type_)
            if mapped != current_status:
                _apply_status_by_id(item_id, mapped)
                current_status = mapped

        if target is not None and target != current_status:
            _apply_status_by_id(item_id, target)
        modified += 1
    return modified, errors


def delete_work_item(item_id: int) -> None:
    item = repository.get_work_item(item_id)
    if item is None:
        return
    auth.require(_ctx(), "item.delete", project_id=item.project_id)
    attachments_mod.cleanup_item_files(item_id)
    repository.delete_work_item(item_id)
