# -*- coding: utf-8 -*-
"""截止日期提醒：扫描今日到期与已超期的未完成工作项。"""
from __future__ import annotations

from datetime import date

from . import database
from .models import COMPLETED_STATUSES, WorkItem


def find_due_items(today: str | None = None) -> tuple[list[WorkItem], list[WorkItem]]:
    """返回 (今日到期列表, 已超期列表)，均为未完成工作项。"""
    day = today or date.today().isoformat()
    conn = database.get_conn()
    marks = ",".join("?" * len(COMPLETED_STATUSES))
    rows = conn.execute(
        f"""SELECT w.*, p.name AS project_name, 0 AS attachment_count
            FROM work_items w JOIN projects p ON p.id = w.project_id
            WHERE w.deadline IS NOT NULL AND w.deadline <= ?
              AND w.status NOT IN ({marks})""",
        (day, *sorted(COMPLETED_STATUSES)),
    ).fetchall()
    due_today, overdue = [], []
    for r in rows:
        item = WorkItem.from_row(r)
        if item.deadline == day:
            due_today.append(item)
        else:
            overdue.append(item)
    return due_today, overdue
