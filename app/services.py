# -*- coding: utf-8 -*-
"""业务层：状态流转校验、activity_log 自动记录、started_at/finished_at 维护等。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from . import attachments as attachments_mod
from . import repository
from .models import (
    COMPLETED_STATUSES, DEFAULT_STATUS, DOING_STATUSES, PRIORITY_LABELS,
    STATUS_TO_COLUMN, TODO_STATUSES, TYPE_STATUSES, WorkItem,
    column_status_map,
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
    # 活动时间轴仅记录状态修改，创建不写入 activity_log
    return repository.create_work_item(
        project_id, type_, title, description, status, priority, deadline
    )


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
    # 非状态字段的修改不写入时间轴；状态变化由 change_status 记录
    if status != item.status:
        change_status(item_id, status)
    return repository.get_work_item(item_id)


def change_status(item_id: int, new_status: str) -> WorkItem:
    """状态流转：校验合法性，维护 started_at/finished_at，记录 activity_log。"""
    item = repository.get_work_item(item_id)
    if item is None:
        raise BusinessError("工作项不存在")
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
    repository.set_status(item_id, new_status, finished_at, started_at)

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
                      type_: Optional[str] = None) -> tuple[int, list[str]]:
    """批量修改工作项：类型、状态（按看板列映射）、优先级、截止日期。

    deadline_mode: keep=不修改 / set=设置为 deadline / clear=清除。
    类型变更时旧状态自动映射为新类型的对应状态。
    返回 (成功修改条数, 跳过原因列表)。状态变化照常写入活动时间轴。
    """
    if deadline_mode not in ("keep", "set", "clear"):
        raise BusinessError("非法的截止日期模式")
    if column_key is not None and not column_status_map(column_key):
        raise BusinessError("未知的目标列")
    if priority is not None and priority not in PRIORITY_LABELS:
        raise BusinessError("未知的优先级")
    if type_ is not None and type_ not in TYPE_STATUSES:
        raise BusinessError(f"未知的工作项类型: {type_}")

    modified = 0
    errors: list[str] = []
    for item_id in item_ids:
        item = repository.get_work_item(item_id)
        if item is None:
            errors.append(f"工作项 #{item_id} 不存在")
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
        if type_ is not None and type_ != item.type:
            fields["type"] = type_
        if fields:
            repository.update_work_item_fields(item_id, **fields)

        current_status = item.status
        if type_ is not None and type_ != item.type:
            # 类型已变更：先把旧状态映射为新类型的合法状态
            mapped = _convert_status_for_type(item.status, type_)
            if mapped != current_status:
                change_status(item_id, mapped)
                current_status = mapped

        if target is not None and target != current_status:
            change_status(item_id, target)
        modified += 1
    return modified, errors


def delete_work_item(item_id: int) -> None:
    item = repository.get_work_item(item_id)
    if item is None:
        return
    attachments_mod.cleanup_item_files(item_id)
    repository.delete_work_item(item_id)
