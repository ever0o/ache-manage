# -*- coding: utf-8 -*-
"""数据访问层：所有 SQL 集中在此。"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Optional

from . import database
from .models import (
    Attachment, COMPLETED_STATUSES, DOING_STATUSES, Mood, PRIORITY_ORDER,
    Project, User, WorkItem,
)

PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITY_ORDER)}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---------- 用户 ----------

def get_user() -> Optional[User]:
    row = database.get_conn().execute(
        "SELECT * FROM users ORDER BY id LIMIT 1"
    ).fetchone()
    return User.from_row(row) if row else None


def create_user(name: str, title: str = "", avatar_path: str = "") -> User:
    conn = database.get_conn()
    cur = conn.execute(
        "INSERT INTO users(name, title, avatar_path, created_at) VALUES (?,?,?,?)",
        (name, title, avatar_path, _now()),
    )
    conn.commit()
    return get_user() if cur.lastrowid else None


def update_user(user_id: int, name: str, title: str, avatar_path: str) -> None:
    conn = database.get_conn()
    conn.execute(
        "UPDATE users SET name=?, title=?, avatar_path=? WHERE id=?",
        (name, title, avatar_path, user_id),
    )
    conn.commit()


# ---------- 项目 ----------

def list_projects() -> list[Project]:
    rows = database.get_conn().execute(
        "SELECT * FROM projects ORDER BY id"
    ).fetchall()
    return [Project.from_row(r) for r in rows]


def get_project(project_id: int) -> Optional[Project]:
    row = database.get_conn().execute(
        "SELECT * FROM projects WHERE id=?", (project_id,)
    ).fetchone()
    return Project.from_row(row) if row else None


def count_work_items(project_id: int) -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM work_items WHERE project_id=?", (project_id,)
    ).fetchone()
    return row["c"] if row else 0


def create_project(name: str, description: str = "") -> Project:
    conn = database.get_conn()
    now = _now()
    cur = conn.execute(
        "INSERT INTO projects(name, description, created_at, updated_at) VALUES (?,?,?,?)",
        (name, description, now, now),
    )
    conn.commit()
    return get_project(cur.lastrowid)


def update_project(project_id: int, name: str, description: str) -> None:
    conn = database.get_conn()
    conn.execute(
        "UPDATE projects SET name=?, description=?, updated_at=? WHERE id=?",
        (name, description, _now(), project_id),
    )
    conn.commit()


def delete_project(project_id: int) -> None:
    """删除项目；work_items 通过外键级联删除，附件文件由 services 层清理。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    conn.execute("DELETE FROM activity_log WHERE project_id=?", (project_id,))
    conn.commit()


# ---------- 工作项 ----------

_ITEM_SELECT = """
    SELECT w.*, p.name AS project_name,
           (SELECT COUNT(*) FROM attachments a WHERE a.work_item_id = w.id) AS attachment_count
    FROM work_items w
    JOIN projects p ON p.id = w.project_id
"""


def _build_filter(project_id=None, types=None, priority=None, keyword=None,
                  only_open=False):
    where, params = [], []
    if project_id is not None:
        where.append("w.project_id = ?")
        params.append(project_id)
    if types:
        marks = ",".join("?" * len(types))
        where.append(f"w.type IN ({marks})")
        params.extend(types)
    if priority:
        where.append("w.priority = ?")
        params.append(priority)
    if keyword:
        where.append("(w.title LIKE ? OR w.description LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    if only_open:
        marks = ",".join("?" * len(COMPLETED_STATUSES))
        where.append(f"w.status NOT IN ({marks})")
        params.extend(sorted(COMPLETED_STATUSES))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    return clause, params


def list_work_items(project_id=None, types=None, priority=None, keyword=None,
                    only_open=False, order="updated") -> list[WorkItem]:
    """查询工作项。order: updated=按更新时间倒序；deadline=按截止日期与优先级排序（仪表盘用）。"""
    clause, params = _build_filter(project_id, types, priority, keyword, only_open)
    if order == "deadline":
        rank_case = "CASE w.priority " + " ".join(
            f"WHEN '{p}' THEN {i}" for p, i in PRIORITY_RANK.items()
        ) + " END"
        sql = (_ITEM_SELECT + clause +
               f" ORDER BY (w.deadline IS NULL), w.deadline ASC, {rank_case}, w.updated_at DESC")
    else:
        sql = _ITEM_SELECT + clause + " ORDER BY w.updated_at DESC"
    rows = database.get_conn().execute(sql, params).fetchall()
    return [WorkItem.from_row(r) for r in rows]


def get_work_item(item_id: int) -> Optional[WorkItem]:
    row = database.get_conn().execute(
        _ITEM_SELECT + " WHERE w.id=?", (item_id,)
    ).fetchone()
    return WorkItem.from_row(row) if row else None


def create_work_item(project_id: int, type_: str, title: str, description: str = "",
                     status: str = "todo", priority: str = "medium",
                     deadline: Optional[str] = None) -> WorkItem:
    conn = database.get_conn()
    now = _now()
    finished = now if status in COMPLETED_STATUSES else None
    started = now if status in DOING_STATUSES or status in COMPLETED_STATUSES else None
    cur = conn.execute(
        """INSERT INTO work_items
           (project_id, type, title, description, status, priority, deadline,
            created_at, updated_at, finished_at, started_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (project_id, type_, title, description, status, priority, deadline,
         now, now, finished, started),
    )
    conn.commit()
    return get_work_item(cur.lastrowid)


def update_work_item_fields(item_id: int, **fields) -> None:
    """更新基础字段（不含 status，状态流转走 services.change_status）。"""
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    conn = database.get_conn()
    conn.execute(
        f"UPDATE work_items SET {keys} WHERE id=?",
        (*fields.values(), item_id),
    )
    conn.commit()


def set_status(item_id: int, status: str, finished_at: Optional[str],
               started_at: Optional[str]) -> None:
    conn = database.get_conn()
    conn.execute(
        "UPDATE work_items SET status=?, finished_at=?, started_at=?, updated_at=? WHERE id=?",
        (status, finished_at, started_at, _now(), item_id),
    )
    conn.commit()


def delete_work_item(item_id: int) -> None:
    conn = database.get_conn()
    conn.execute("DELETE FROM work_items WHERE id=?", (item_id,))
    conn.execute("DELETE FROM activity_log WHERE work_item_id=?", (item_id,))
    conn.commit()


# ---------- 操作日志 ----------

def log_activity(project_id: int, work_item_id: int, action: str,
                 occurred_on: Optional[str] = None) -> None:
    conn = database.get_conn()
    conn.execute(
        """INSERT INTO activity_log(project_id, work_item_id, action, occurred_on, created_at)
           VALUES (?,?,?,?,?)""",
        (project_id, work_item_id, action, occurred_on or _today(), _now()),
    )
    conn.commit()


def activity_items_on(day: str, action: str) -> list[WorkItem]:
    """某日某动作对应的工作项列表（关联当前数据，已删除的自动忽略）。"""
    sql = (
        _ITEM_SELECT +
        " JOIN activity_log al ON al.work_item_id = w.id"
        " WHERE al.occurred_on=? AND al.action=?"
        " ORDER BY al.created_at DESC"
    )
    rows = database.get_conn().execute(sql, (day, action)).fetchall()
    return [WorkItem.from_row(r) for r in rows]


def activity_entries_on(day: str) -> list:
    """某日全部活动记录（时间正序），已删除工作项的记录自动忽略。"""
    sql = """
        SELECT al.action, al.created_at, w.title, w.type, p.name AS project_name
        FROM activity_log al
        JOIN work_items w ON w.id = al.work_item_id
        JOIN projects p ON p.id = w.project_id
        WHERE al.occurred_on = ?
        ORDER BY al.created_at ASC
    """
    return database.get_conn().execute(sql, (day,)).fetchall()


def activity_entries_between(start_day: str, end_day: str,
                             action: Optional[str] = None) -> list:
    """日期范围内全部活动记录（按天倒序、天内时间倒序）。"""
    sql = """
        SELECT al.occurred_on, al.action, al.created_at, al.work_item_id,
               w.title, w.type,
               p.name AS project_name, w.started_at, w.finished_at
        FROM activity_log al
        JOIN work_items w ON w.id = al.work_item_id
        JOIN projects p ON p.id = w.project_id
        WHERE al.occurred_on >= ? AND al.occurred_on <= ?
    """
    params: list = [start_day, end_day]
    if action:
        sql += " AND al.action = ?"
        params.append(action)
    sql += " ORDER BY al.occurred_on DESC, al.created_at DESC"
    return database.get_conn().execute(sql, params).fetchall()


def project_status_counts() -> dict:
    """各项目按状态的工作项计数：{project_id: {status: count}}。"""
    rows = database.get_conn().execute(
        "SELECT project_id, status, COUNT(*) c FROM work_items"
        " GROUP BY project_id, status"
    ).fetchall()
    out: dict = {}
    for r in rows:
        out.setdefault(r["project_id"], {})[r["status"]] = r["c"]
    return out


def daily_completed_counts(since_day: str) -> dict[str, int]:
    """since_day 起每天完成数量（统一完成口径）。"""
    rows = database.get_conn().execute(
        "SELECT occurred_on, COUNT(DISTINCT work_item_id) AS cnt"
        " FROM activity_log WHERE action='completed' AND occurred_on>=?"
        " GROUP BY occurred_on",
        (since_day,),
    ).fetchall()
    return {r["occurred_on"]: r["cnt"] for r in rows}


def count_completed_between(start_day: str, end_day: str) -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(DISTINCT work_item_id) AS cnt FROM activity_log"
        " WHERE action='completed' AND occurred_on>=? AND occurred_on<=?",
        (start_day, end_day),
    ).fetchone()
    return row["cnt"] if row else 0


def day_summary(day: str) -> list:
    """某日各项目开始/完成数量（仅含有动态的项目，已删除项自动忽略）。"""
    sql = """
        SELECT p.name AS project_name,
               COUNT(DISTINCT CASE WHEN al.action='started' THEN al.work_item_id END) AS started,
               COUNT(DISTINCT CASE WHEN al.action='completed' THEN al.work_item_id END) AS completed
        FROM activity_log al
        JOIN projects p ON p.id = al.project_id
        WHERE al.occurred_on = ? AND al.action IN ('started', 'completed')
        GROUP BY al.project_id
        ORDER BY started + completed DESC, p.name
    """
    return database.get_conn().execute(sql, (day,)).fetchall()


# ---------- 统计（仪表盘） ----------

def dashboard_stats() -> dict:
    conn = database.get_conn()
    project_count = conn.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"]
    doing_marks = ",".join("?" * 2)
    doing_count = conn.execute(
        f"SELECT COUNT(*) c FROM work_items WHERE status IN ({doing_marks})",
        ("doing", "fixing"),
    ).fetchone()["c"]
    from datetime import date, timedelta
    today = date.today()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    week_completed = count_completed_between(week_start, today.isoformat())
    completed_marks = ",".join("?" * len(COMPLETED_STATUSES))
    overdue_count = conn.execute(
        f"""SELECT COUNT(*) c FROM work_items
            WHERE deadline IS NOT NULL AND deadline < ?
              AND status NOT IN ({completed_marks})""",
        (_today(), *sorted(COMPLETED_STATUSES)),
    ).fetchone()["c"]
    return {
        "project_count": project_count,
        "doing_count": doing_count,
        "week_completed": week_completed,
        "overdue_count": overdue_count,
    }


# ---------- 附件 ----------

def list_attachments(work_item_id: int) -> list[Attachment]:
    rows = database.get_conn().execute(
        "SELECT * FROM attachments WHERE work_item_id=? ORDER BY id",
        (work_item_id,),
    ).fetchall()
    return [Attachment.from_row(r) for r in rows]


def add_attachment(work_item_id: int, file_name: str, saved_path: str,
                   file_size: int) -> Attachment:
    conn = database.get_conn()
    cur = conn.execute(
        """INSERT INTO attachments(work_item_id, file_name, saved_path, file_size, created_at)
           VALUES (?,?,?,?,?)""",
        (work_item_id, file_name, saved_path, file_size, _now()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM attachments WHERE id=?", (cur.lastrowid,)
    ).fetchone()
    return Attachment.from_row(row)


def delete_attachment_row(attachment_id: int) -> None:
    conn = database.get_conn()
    conn.execute("DELETE FROM attachments WHERE id=?", (attachment_id,))
    conn.commit()


# ---------- 每日心情 ----------

def create_mood(content: str) -> Mood:
    conn = database.get_conn()
    cur = conn.execute(
        "INSERT INTO moods(content, created_at) VALUES (?,?)",
        (content, _now()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM moods WHERE id=?", (cur.lastrowid,)
    ).fetchone()
    return Mood.from_row(row)


def latest_mood() -> Optional[Mood]:
    row = database.get_conn().execute(
        "SELECT * FROM moods ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return Mood.from_row(row) if row else None


def list_moods(limit: int = 20) -> list[Mood]:
    rows = database.get_conn().execute(
        "SELECT * FROM moods ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [Mood.from_row(r) for r in rows]


def delete_mood(mood_id: int) -> None:
    conn = database.get_conn()
    conn.execute("DELETE FROM moods WHERE id=?", (mood_id,))
    conn.commit()


# ---------- 设置 ----------

def get_setting(key: str, default: str = "") -> str:
    row = database.get_conn().execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    conn = database.get_conn()
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


# ---------- 全量导出 / 合并导入（Git 多端同步） ----------

SYNC_TABLES = ("users", "projects", "work_items", "activity_log",
               "attachments", "moods")


def export_table(table: str) -> list[dict]:
    """导出单表全量数据为字典列表（供 JSON 快照）。"""
    if table not in SYNC_TABLES:
        raise ValueError(f"不支持的同步表: {table}")
    rows = database.get_conn().execute(
        f"SELECT * FROM {table} ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def import_table_merged(table: str, rows: list[dict]) -> tuple[int, int]:
    """单表合并导入：按 id 取并集；projects/work_items 以 updated_at 新者胜。

    返回 (新增条数, 更新条数)。外键引用缺失的脏数据会被跳过。
    """
    if table not in SYNC_TABLES or not rows:
        return 0, 0
    conn = database.get_conn()
    inserted = updated = 0
    for row in rows:
        row_id = row.get("id")
        if row_id is None:
            continue
        existing = conn.execute(
            f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
        if existing is None:
            cols = list(row.keys())
            try:
                conn.execute(
                    f"INSERT INTO {table} ({','.join(cols)}) "
                    f"VALUES ({','.join('?' * len(cols))})",
                    [row[c] for c in cols],
                )
                inserted += 1
            except sqlite3.Error:
                continue
        elif table in ("projects", "work_items"):
            if (row.get("updated_at") or "") > (existing["updated_at"] or ""):
                sets = ", ".join(f"{c}=?" for c in row if c != "id")
                conn.execute(
                    f"UPDATE {table} SET {sets} WHERE id=?",
                    [row[c] for c in row if c != "id"] + [row_id],
                )
                updated += 1
    conn.commit()
    return inserted, updated
