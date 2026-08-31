# -*- coding: utf-8 -*-
"""截止日期提醒：扫描今日到期与已超期的未完成工作项。"""
from __future__ import annotations

from datetime import date
from typing import Optional

from . import database
from .models import COMPLETED_STATUSES, WorkItem


def find_due_items(today: str | None = None,
                   project_ids: Optional[list[int]] = None,
                   ) -> tuple[list[WorkItem], list[WorkItem]]:
    """返回 (今日到期列表, 已超期列表)，均为未完成工作项。
    project_ids: 可见项目白名单，仅提醒当前登录成员可见的项目。"""
    day = today or date.today().isoformat()
    if project_ids is not None and not project_ids:
        return [], []
    conn = database.get_conn()
    marks = ",".join("?" * len(COMPLETED_STATUSES))
    sql = (f"""SELECT w.*, p.name AS project_name, 0 AS attachment_count
            FROM work_items w JOIN projects p ON p.id = w.project_id
            WHERE w.deadline IS NOT NULL AND w.deadline <= ?
              AND w.status NOT IN ({marks})""")
    params: list = [day, *sorted(COMPLETED_STATUSES)]
    if project_ids is not None:
        sql += f" AND w.project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    rows = conn.execute(sql, params).fetchall()
    due_today, overdue = [], []
    for r in rows:
        item = WorkItem.from_row(r)
        if item.deadline == day:
            due_today.append(item)
        else:
            overdue.append(item)
    return due_today, overdue
