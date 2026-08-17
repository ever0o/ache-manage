# -*- coding: utf-8 -*-
"""业务层：状态流转校验、activity_log 自动记录、finished_at 维护等。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from . import attachments as attachments_mod
from . import repository
from .models import (
    COMPLETED_STATUSES, DEFAULT_STATUS, DOING_STATUSES, TYPE_STATUSES,
    WorkItem, column_status_map,
)


class BusinessError(ValueError):
    """业务规则错误（如非法状态流转）。"""


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---------- 项目 ----------

def create_project(name: str, description: str = ""):
    name = name.strip()
    if not name:
        raise BusinessError("项目名不能为空")
    return repository.create_project(name, description)


def update_project(project_id: int, name: str, description: str) -> None:
    name = name.strip()
    if not name:
        raise BusinessError("项目名不能为空")
    repository.update_project(project_id, name, description)


def delete_project(project_id: int) -> None:
    """删除项目：先清理其下工作项的附件文件，再级联删除数据。"""
    items = repository.list_work_items(project_id=project_id)
    for item in items:
        attachments_mod.cleanup_item_files(item.id)
    repository.delete_project(project_id)


# ---------- 工作项 ----------

def create_work_item(project_id: int, type_: str, title: str, description: str = "",
                     status: Optional[str] = None, priority: str = "medium",
                     deadline: Optional[str] = None) -> WorkItem:
    title = title.strip()
    if not title:
        raise BusinessError("标题不能为空")
    if type_ not in TYPE_STATUSES:
        raise BusinessError(f"未知的工作项类型: {type_}")
    status = status or DEFAULT_STATUS[type_]
    if status not in TYPE_STATUSES[type_]:
        raise BusinessError("状态与类型不匹配")
    item = repository.create_work_item(
        project_id, type_, title, description, status, priority, deadline
    )
    repository.log_activity(project_id, item.id, "created")
    return item


def update_work_item(item_id: int, title: str, description: str, priority: str,
                     deadline: Optional[str], status: str) -> WorkItem:
    """编辑工作项；若状态变化则走状态流转逻辑。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    title = title.strip()
    if not title:
        raise BusinessError("标题不能为空")
    repository.update_work_item_fields(
        item_id, title=title, description=description,
        priority=priority, deadline=deadline,
    )
    if status != item.status:
        change_status(item_id, status)
    repository.log_activity(item.project_id, item_id, "updated")
    return repository.get_work_item(item_id)


def change_status(item_id: int, new_status: str) -> WorkItem:
    """状态流转：校验合法性，维护 finished_at，记录 activity_log。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    old_status = item.status
    if new_status == old_status:
        return item
    if new_status not in TYPE_STATUSES[item.type]:
        raise BusinessError("非法状态流转")

    finished_at = item.finished_at
    if new_status in COMPLETED_STATUSES:
        finished_at = datetime.now().isoformat(timespec="seconds")
    elif old_status in COMPLETED_STATUSES:
        finished_at = None
    repository.set_status(item_id, new_status, finished_at)

    # 自动记录每日进度
    if new_status in DOING_STATUSES and old_status not in DOING_STATUSES:
        action = "started"
    elif new_status in COMPLETED_STATUSES and old_status not in COMPLETED_STATUSES:
        action = "completed"
    elif old_status in COMPLETED_STATUSES and new_status not in COMPLETED_STATUSES:
        action = "reopened"
    else:
        action = "updated"
    repository.log_activity(item.project_id, item_id, action)
    return repository.get_work_item(item_id)


def move_item_to_column(item_id: int, column_key: str) -> WorkItem:
    """看板拖拽：按列映射目标状态。需求/任务禁止拖入已关闭列。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
    target = column_status_map(column_key).get(item.type)
    if target is None:
        raise BusinessError("该类型工作项不允许拖入此列")
    if target == item.status:
        return item
    return change_status(item_id, target)


def delete_work_item(item_id: int) -> None:
    item = repository.get_work_item(item_id)
    if item is None:
        return
    attachments_mod.cleanup_item_files(item_id)
    repository.delete_work_item(item_id)
