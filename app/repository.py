# -*- coding: utf-8 -*-
"""数据访问层：所有 SQL 集中于此（MySQL 方言，? 占位符由 database 层自动转换）。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from . import database
from .models import (
    Attachment, COMPLETED_STATUSES, DOING_STATUSES, Mood, PRIORITY_ORDER,
    Project, Role, User, WorkItem,
)

PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITY_ORDER)}

_KEEP = object()  # 哨兵：未传入可选参数时不改动对应字段


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---------- 角色（团队角色，管理员内置） ----------

def list_roles() -> list[Role]:
    rows = database.get_conn().execute(
        "SELECT * FROM roles ORDER BY is_admin DESC, id"
    ).fetchall()
    return [Role.from_row(r) for r in rows]


def get_role(role_id: int) -> Optional[Role]:
    row = database.get_conn().execute(
        "SELECT * FROM roles WHERE id=?", (role_id,)
    ).fetchone()
    return Role.from_row(row) if row else None


def create_role(name: str) -> Role:
    conn = database.get_conn()
    cur = conn.execute(
        "INSERT INTO roles(name, is_admin, created_at) VALUES (?,0,?)",
        (name, _now()),
    )
    conn.commit()
    return get_role(cur.lastrowid)


def rename_role(role_id: int, name: str) -> None:
    conn = database.get_conn()
    conn.execute("UPDATE roles SET name=? WHERE id=?", (name, role_id))
    conn.commit()


def delete_role(role_id: int) -> None:
    """删除角色；成员外键 ON DELETE SET NULL，删除后成员角色置空。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM roles WHERE id=?", (role_id,))
    conn.commit()


def count_role_users(role_id: int) -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM users WHERE role_id=?", (role_id,)
    ).fetchone()
    return row["c"] if row else 0


def count_admins() -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM users u JOIN roles r ON r.id = u.role_id "
        "WHERE r.is_admin = 1"
    ).fetchone()
    return row["c"] if row else 0


# ---------- 用户（团队成员，多记录） ----------

_USER_SELECT = """
    SELECT u.*, r.name AS role_name
    FROM users u
    LEFT JOIN roles r ON r.id = u.role_id
"""


def list_users() -> list[User]:
    rows = database.get_conn().execute(
        _USER_SELECT + " ORDER BY u.id"
    ).fetchall()
    return [User.from_row(r) for r in rows]


def get_user(user_id: int) -> Optional[User]:
    row = database.get_conn().execute(
        _USER_SELECT + " WHERE u.id=?", (user_id,)
    ).fetchone()
    return User.from_row(row) if row else None


def find_user_by_username(username: str) -> Optional[User]:
    """按登录用户名查成员；用户名全库唯一，故至多一条。"""
    row = database.get_conn().execute(
        _USER_SELECT + " WHERE u.username=?", ((username or "").strip(),)
    ).fetchone()
    return User.from_row(row) if row else None


def username_exists(username: str, exclude_id: Optional[int] = None) -> bool:
    """用户名是否已被占用（编辑成员时排除自身）。"""
    conn = database.get_conn()
    if exclude_id is None:
        row = conn.execute(
            "SELECT 1 FROM users WHERE username=? LIMIT 1", (username,)
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM users WHERE username=? AND id<>? LIMIT 1",
            (username, exclude_id),
        ).fetchone()
    return row is not None


def count_users() -> int:
    """成员总数；为 0 时说明是全新团队库，可执行首次引导。"""
    row = database.get_conn().execute("SELECT COUNT(*) c FROM users").fetchone()
    return row["c"] if row else 0


def get_current_user() -> Optional[User]:
    """本机使用者（团队成员），id 存于本机配置。"""
    user_id = database.current_user_id()
    return get_user(user_id) if user_id else None


def is_admin(user_id: Optional[int]) -> bool:
    """指定成员是否拥有管理员角色。"""
    if not user_id:
        return False
    row = database.get_conn().execute(
        "SELECT 1 FROM users u JOIN roles r ON r.id = u.role_id "
        "WHERE u.id=? AND r.is_admin = 1 LIMIT 1",
        (user_id,),
    ).fetchone()
    return row is not None


def create_user(name: str, title: str = "", avatar_path: str = "",
                role_id: Optional[int] = None,
                username: Optional[str] = None,
                must_change_password: bool = False) -> User:
    """创建成员；username 缺省时用姓名。重名由服务层校验，绕过校验时
    会触发数据库唯一约束错误。"""
    conn = database.get_conn()
    cur = conn.execute(
        "INSERT INTO users(name, title, avatar_path, role_id, username, "
        "must_change_password, created_at) VALUES (?,?,?,?,?,?,?)",
        (name, title, avatar_path, role_id,
         (username or "").strip() or name.strip(),
         1 if must_change_password else 0, _now()),
    )
    conn.commit()
    return get_user(cur.lastrowid) if cur.lastrowid else None


def update_user(user_id: int, name: str, title: str, avatar_path: str,
                role_id=_KEEP, username=_KEEP) -> None:
    """更新成员档案；role_id / username 传 _KEEP 时保持原值不变。"""
    conn = database.get_conn()
    sets = ["name=?", "title=?", "avatar_path=?"]
    params: list = [name, title, avatar_path]
    if role_id is not _KEEP:
        sets.append("role_id=?")
        params.append(role_id)
    if username is not _KEEP:
        sets.append("username=?")
        params.append(username)
    params.append(user_id)
    conn.execute(
        f"UPDATE users SET {', '.join(sets)} WHERE id=?", tuple(params)
    )
    conn.commit()


def delete_user(user_id: int) -> None:
    """删除成员；创建人/指派人/操作人外键置空，仅删除档案本身。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.execute("DELETE FROM project_members WHERE user_id=?", (user_id,))
    conn.commit()


def set_password(user_id: int, password_hash: Optional[str]) -> None:
    conn = database.get_conn()
    conn.execute(
        "UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id)
    )
    conn.commit()


def get_password_hash(user_id: int) -> Optional[str]:
    row = database.get_conn().execute(
        "SELECT password_hash FROM users WHERE id=?", (user_id,)
    ).fetchone()
    return row["password_hash"] if row else None


def set_must_change_password(user_id: int, value: bool) -> None:
    """置位/清除“登录后必须改密”标记。"""
    conn = database.get_conn()
    conn.execute(
        "UPDATE users SET must_change_password=? WHERE id=?",
        (1 if value else 0, user_id),
    )
    conn.commit()


# ---------- 项目 ----------

def list_projects(project_ids: Optional[list[int]] = None) -> list[Project]:
    """project_ids=None 不过滤；传空列表返回空（无可见项目）。"""
    sql = "SELECT * FROM projects"
    params: tuple = ()
    if project_ids is not None:
        if not project_ids:
            return []
        sql += f" WHERE id IN ({','.join('?' * len(project_ids))})"
        params = tuple(project_ids)
    rows = database.get_conn().execute(sql + " ORDER BY id", params).fetchall()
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
    conn.execute("DELETE FROM project_members WHERE project_id=?", (project_id,))
    conn.commit()


# ---------- 项目成员分配（可见性授权） ----------

def visible_project_ids(user_id: Optional[int]) -> Optional[list[int]]:
    """返回成员可见的项目 id 列表；None 表示不受限（管理员/未登录态不过滤）。"""
    if not user_id or is_admin(user_id):
        return None
    rows = database.get_conn().execute(
        "SELECT project_id FROM project_members WHERE user_id=?", (user_id,)
    ).fetchall()
    return [r["project_id"] for r in rows]


def list_project_members(project_id: int) -> list[int]:
    rows = database.get_conn().execute(
        "SELECT user_id FROM project_members WHERE project_id=? ORDER BY user_id",
        (project_id,),
    ).fetchall()
    return [r["user_id"] for r in rows]


def set_project_members(project_id: int, user_ids: list[int]) -> None:
    """全量替换项目成员名单。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM project_members WHERE project_id=?", (project_id,))
    for uid in dict.fromkeys(user_ids):
        conn.execute(
            "INSERT INTO project_members(project_id, user_id) VALUES (?,?)",
            (project_id, uid),
        )
    conn.commit()


def assign_project_member(project_id: int, user_id: int) -> None:
    conn = database.get_conn()
    conn.execute(
        "INSERT IGNORE INTO project_members(project_id, user_id) VALUES (?,?)",
        (project_id, user_id),
    )
    conn.commit()


# ---------- 工作项 ----------

_ITEM_SELECT = """
    SELECT w.*, p.name AS project_name,
           (SELECT COUNT(*) FROM attachments a WHERE a.work_item_id = w.id) AS attachment_count,
           cu.name AS creator_name, au.name AS assignee_name
    FROM work_items w
    JOIN projects p ON p.id = w.project_id
    LEFT JOIN users cu ON cu.id = w.creator_id
    LEFT JOIN users au ON au.id = w.assignee_id
"""


def _build_filter(project_id=None, types=None, priority=None, keyword=None,
                  only_open=False, assignee=None, project_ids=None):
    """assignee: None=不过滤；'unassigned'=未指派；int=指定成员。
    project_ids: 可见项目白名单，空列表=无可见项目。"""
    where, params = [], []
    if project_id is not None:
        where.append("w.project_id = ?")
        params.append(project_id)
    if project_ids is not None:
        if not project_ids:
            where.append("1 = 0")
        else:
            where.append(f"w.project_id IN ({','.join('?' * len(project_ids))})")
            params.extend(project_ids)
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
    if assignee == "unassigned":
        where.append("w.assignee_id IS NULL")
    elif assignee is not None:
        where.append("w.assignee_id = ?")
        params.append(assignee)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    return clause, params


def list_work_items(project_id=None, types=None, priority=None, keyword=None,
                    only_open=False, order="updated", assignee=None,
                    project_ids=None) -> list[WorkItem]:
    """查询工作项。order: updated=按更新时间倒序；deadline=按截止日期与优先级排序（仪表盘用）。"""
    clause, params = _build_filter(project_id, types, priority, keyword,
                                   only_open, assignee, project_ids)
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
                     deadline: Optional[str] = None,
                     creator_id: Optional[int] = None,
                     assignee_id: Optional[int] = None) -> WorkItem:
    conn = database.get_conn()
    now = _now()
    finished = now if status in COMPLETED_STATUSES else None
    started = now if status in DOING_STATUSES or status in COMPLETED_STATUSES else None
    cur = conn.execute(
        """INSERT INTO work_items
           (project_id, type, title, description, status, priority, deadline,
            creator_id, assignee_id,
            created_at, updated_at, finished_at, started_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (project_id, type_, title, description, status, priority, deadline,
         creator_id, assignee_id, now, now, finished, started),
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
                 occurred_on: Optional[str] = None,
                 actor_id: Optional[int] = None) -> None:
    conn = database.get_conn()
    conn.execute(
        """INSERT INTO activity_log(project_id, work_item_id, action, actor_id, occurred_on, created_at)
           VALUES (?,?,?,?,?,?)""",
        (project_id, work_item_id, action, actor_id, occurred_on or _today(), _now()),
    )
    conn.commit()


def activity_items_on(day: str, action: str,
                      project_ids: Optional[list[int]] = None) -> list[WorkItem]:
    """某日某动作对应的工作项列表（关联当前数据，已删除的自动忽略）。"""
    sql = (
        _ITEM_SELECT +
        " JOIN activity_log al ON al.work_item_id = w.id"
        " WHERE al.occurred_on=? AND al.action=?"
    )
    params: list = [day, action]
    if project_ids is not None:
        if not project_ids:
            return []
        sql += f" AND al.project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    sql += " ORDER BY al.created_at DESC"
    rows = database.get_conn().execute(sql, params).fetchall()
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
                             action: Optional[str] = None,
                             actor_id: Optional[int] = None,
                             project_ids: Optional[list[int]] = None) -> list:
    """日期范围内全部活动记录（按天倒序、天内时间倒序），含操作人姓名。"""
    sql = """
        SELECT al.occurred_on, al.action, al.created_at, al.work_item_id,
               w.title, w.type,
               p.name AS project_name, w.started_at, w.finished_at,
               u.name AS actor_name
        FROM activity_log al
        JOIN work_items w ON w.id = al.work_item_id
        JOIN projects p ON p.id = w.project_id
        LEFT JOIN users u ON u.id = al.actor_id
        WHERE al.occurred_on >= ? AND al.occurred_on <= ?
    """
    params: list = [start_day, end_day]
    if project_ids is not None:
        if not project_ids:
            return []
        sql += f" AND al.project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    if action:
        sql += " AND al.action = ?"
        params.append(action)
    if actor_id is not None:
        sql += " AND al.actor_id = ?"
        params.append(actor_id)
    sql += " ORDER BY al.occurred_on DESC, al.created_at DESC"
    return database.get_conn().execute(sql, params).fetchall()


def project_status_counts(project_ids: Optional[list[int]] = None) -> dict:
    """各项目按状态的工作项计数：{project_id: {status: count}}。"""
    sql = ("SELECT project_id, status, COUNT(*) c FROM work_items"
           " GROUP BY project_id, status")
    params: tuple = ()
    if project_ids is not None:
        if not project_ids:
            return {}
        sql = (f"SELECT project_id, status, COUNT(*) c FROM work_items"
               f" WHERE project_id IN ({','.join('?' * len(project_ids))})"
               f" GROUP BY project_id, status")
        params = tuple(project_ids)
    rows = database.get_conn().execute(sql, params).fetchall()
    out: dict = {}
    for r in rows:
        out.setdefault(r["project_id"], {})[r["status"]] = r["c"]
    return out


def daily_completed_counts(since_day: str,
                           project_ids: Optional[list[int]] = None) -> dict[str, int]:
    """since_day 起每天完成数量（统一完成口径）。"""
    sql = ("SELECT occurred_on, COUNT(DISTINCT work_item_id) AS cnt"
           " FROM activity_log WHERE action='completed' AND occurred_on>=?")
    params: list = [since_day]
    if project_ids is not None:
        if not project_ids:
            return {}
        sql += f" AND project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    sql += " GROUP BY occurred_on"
    rows = database.get_conn().execute(sql, params).fetchall()
    return {r["occurred_on"]: r["cnt"] for r in rows}


def count_completed_between(start_day: str, end_day: str,
                            project_ids: Optional[list[int]] = None) -> int:
    sql = ("SELECT COUNT(DISTINCT work_item_id) AS cnt FROM activity_log"
           " WHERE action='completed' AND occurred_on>=? AND occurred_on<=?")
    params: list = [start_day, end_day]
    if project_ids is not None:
        if not project_ids:
            return 0
        sql += f" AND project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    row = database.get_conn().execute(sql, params).fetchone()
    return row["cnt"] if row else 0


def day_summary(day: str, project_ids: Optional[list[int]] = None) -> list:
    """某日各项目开始/完成数量（仅含有动态的项目，已删除项自动忽略）。"""
    sql = """
        SELECT p.name AS project_name,
               COUNT(DISTINCT CASE WHEN al.action='started' THEN al.work_item_id END) AS started,
               COUNT(DISTINCT CASE WHEN al.action='completed' THEN al.work_item_id END) AS completed
        FROM activity_log al
        JOIN projects p ON p.id = al.project_id
        WHERE al.occurred_on = ? AND al.action IN ('started', 'completed')
    """
    params: list = [day]
    if project_ids is not None:
        if not project_ids:
            return []
        sql += f" AND al.project_id IN ({','.join('?' * len(project_ids))})"
        params.extend(project_ids)
    sql += " GROUP BY al.project_id, p.name ORDER BY started + completed DESC, p.name"
    return list(database.get_conn().execute(sql, params).fetchall())


# ---------- 统计（仪表盘） ----------

def dashboard_stats(current_user_id: Optional[int] = None,
                    project_ids: Optional[list[int]] = None) -> dict:
    """project_ids: 可见项目白名单，统计口径仅限可见项目。"""
    conn = database.get_conn()
    if project_ids is not None and not project_ids:
        return {"project_count": 0, "doing_count": 0, "week_completed": 0,
                "overdue_count": 0, "my_doing_count": 0, "my_overdue_count": 0}
    pid_clause, pid_params = "", ()
    if project_ids is not None:
        pid_clause = f" AND project_id IN ({','.join('?' * len(project_ids))})"
        pid_params = tuple(project_ids)
    # projects 表主键列是 id，过滤子句单独拼；其余表均为 project_id 外键列
    proj_clause = ""
    if project_ids is not None:
        proj_clause = f" AND id IN ({','.join('?' * len(project_ids))})"
    project_count = conn.execute(
        f"SELECT COUNT(*) c FROM projects WHERE 1=1{proj_clause}", pid_params
    ).fetchone()["c"]
    doing_marks = ",".join("?" * 2)
    doing_count = conn.execute(
        f"SELECT COUNT(*) c FROM work_items WHERE status IN ({doing_marks}){pid_clause}",
        ("doing", "fixing", *pid_params),
    ).fetchone()["c"]
    from datetime import date, timedelta
    today = date.today()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    week_completed = count_completed_between(week_start, today.isoformat(), project_ids)
    completed_marks = ",".join("?" * len(COMPLETED_STATUSES))
    overdue_count = conn.execute(
        f"""SELECT COUNT(*) c FROM work_items
            WHERE deadline IS NOT NULL AND deadline < ?
              AND status NOT IN ({completed_marks}){pid_clause}""",
        (_today(), *sorted(COMPLETED_STATUSES), *pid_params),
    ).fetchone()["c"]
    my_doing_count = my_overdue_count = 0
    if current_user_id is not None:
        my_doing_count = conn.execute(
            f"""SELECT COUNT(*) c FROM work_items
                WHERE assignee_id=? AND status IN ({doing_marks}){pid_clause}""",
            (current_user_id, "doing", "fixing", *pid_params),
        ).fetchone()["c"]
        my_overdue_count = conn.execute(
            f"""SELECT COUNT(*) c FROM work_items
                WHERE assignee_id=? AND deadline IS NOT NULL AND deadline < ?
                  AND status NOT IN ({completed_marks}){pid_clause}""",
            (current_user_id, _today(), *sorted(COMPLETED_STATUSES), *pid_params),
        ).fetchone()["c"]
    return {
        "project_count": project_count,
        "doing_count": doing_count,
        "week_completed": week_completed,
        "overdue_count": overdue_count,
        "my_doing_count": my_doing_count,
        "my_overdue_count": my_overdue_count,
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
        "SELECT `value` FROM settings WHERE `key`=?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    conn = database.get_conn()
    conn.execute(
        "INSERT INTO settings(`key`, `value`) VALUES (?,?) "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)",
        (key, value),
    )
    conn.commit()
