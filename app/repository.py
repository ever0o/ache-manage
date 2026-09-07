# -*- coding: utf-8 -*-
"""数据访问层：所有 SQL 集中于此（MySQL 方言，? 占位符由 database 层自动转换）。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from . import database
from .models import (
    Attachment, COMPLETED_STATUSES, Company, DOING_STATUSES, Mood, Project,
    PRIORITY_ORDER, Role, Team, TeamMember, TeamRole, User, WorkItem,
)

PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITY_ORDER)}

_KEEP = object()  # 哨兵：未传入可选参数时不改动对应字段


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---------- 平台角色（管理员/公司管理员身份标识；团队角色见下 v6 区段） ----------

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


def is_company_admin(user_id: Optional[int]) -> bool:
    """指定成员是否拥有公司管理员角色（D3：users.role_id → roles.is_company_admin）。"""
    if not user_id:
        return False
    row = database.get_conn().execute(
        "SELECT 1 FROM users u JOIN roles r ON r.id = u.role_id "
        "WHERE u.id=? AND r.is_company_admin = 1 LIMIT 1",
        (user_id,),
    ).fetchone()
    return row is not None


def count_company_admins() -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM users u JOIN roles r ON r.id = u.role_id "
        "WHERE r.is_company_admin = 1"
    ).fetchone()
    return row["c"] if row else 0


# ---------- 公司档案（D1：全库唯一单行，id 恒为 1） ----------

_company_cache: Optional[Company] = None
_company_loaded = False


def get_company() -> Optional[Company]:
    """公司档案，带进程内缓存；公司信息被编辑后由 update_company 失效缓存。"""
    global _company_cache, _company_loaded
    if not _company_loaded:
        row = database.get_conn().execute(
            "SELECT * FROM companies WHERE id=1 LIMIT 1"
        ).fetchone()
        _company_cache = Company.from_row(row) if row else None
        _company_loaded = True
    return _company_cache


def invalidate_company_cache() -> None:
    """公司信息在库中被外部修改后（如恢复备份、导入工具）手动失效缓存。"""
    global _company_loaded
    _company_loaded = False


def update_company(name: str, description: str) -> None:
    """更新公司档案；不存在时兜底创建（手工清库后的极端场景）。"""
    conn = database.get_conn()
    now = _now()
    conn.execute(
        "INSERT INTO companies(id, name, description, created_at, updated_at) "
        "VALUES (1, ?, ?, ?, ?) "
        "ON DUPLICATE KEY UPDATE name=VALUES(name), description=VALUES(description), "
        "updated_at=VALUES(updated_at)",
        (name, description, now, now),
    )
    conn.commit()
    invalidate_company_cache()


def company_name() -> str:
    """公司名称（R5 统一入口，带缓存）：登录后各界面标题均由此取得。"""
    company = get_company()
    return (company.name if company else "").strip()


def app_title(suffix: str = "") -> str:
    """组合界面标题（R5）：app_title("登录") → "XX公司 - 登录"。

    公司名缺失时退化为 suffix 本身，避免出现「 - 登录」这类残缺标题；
    公司名称在连库成功后才可获得，连库失败路径必须保持通用文案（D12）。
    """
    name = company_name()
    if name and suffix:
        return f"{name} - {suffix}"
    return name or suffix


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


def list_team_member_users(team_ids: list[int]) -> list[User]:
    """多个团队成员的档案并集（成员列表按团队隔离，计划书 6.3）。"""
    if not team_ids:
        return []
    rows = database.get_conn().execute(
        _USER_SELECT
        + f" WHERE u.id IN (SELECT user_id FROM team_members "
        f"WHERE team_id IN ({','.join('?' * len(team_ids))})) ORDER BY u.id",
        tuple(team_ids),
    ).fetchall()
    return [User.from_row(r) for r in rows]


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


# ---------- 团队（公司下的组织单元，项目直接归属者） ----------

_TEAM_SELECT = """
    SELECT t.*,
           (SELECT COUNT(*) FROM team_members m WHERE m.team_id = t.id) AS member_count,
           (SELECT COUNT(*) FROM projects p WHERE p.team_id = t.id) AS project_count
    FROM teams t
"""


def list_teams() -> list[Team]:
    rows = database.get_conn().execute(
        _TEAM_SELECT + " ORDER BY t.id"
    ).fetchall()
    return [Team.from_row(r) for r in rows]


def list_teams_of_user(user_id: int) -> list[Team]:
    """成员加入的团队（普通成员的团队列表口径，计划书 6.3）。"""
    rows = database.get_conn().execute(
        _TEAM_SELECT + " JOIN team_members m ON m.team_id = t.id "
        "WHERE m.user_id = ? ORDER BY t.id",
        (user_id,),
    ).fetchall()
    return [Team.from_row(r) for r in rows]


def get_team(team_id: int) -> Optional[Team]:
    row = database.get_conn().execute(
        _TEAM_SELECT + " WHERE t.id=?", (team_id,)
    ).fetchone()
    return Team.from_row(row) if row else None


def create_team(name: str, description: str = "") -> Team:
    conn = database.get_conn()
    now = _now()
    cur = conn.execute(
        "INSERT INTO teams(name, description, created_at, updated_at) VALUES (?,?,?,?)",
        (name, description, now, now),
    )
    conn.commit()
    # D10：新团队随建随种三个内置团队角色（与 v6 迁移同源，计划书 10.1）
    database.seed_builtin_team_roles(cur.lastrowid)
    return get_team(cur.lastrowid)


def update_team(team_id: int, name: str, description: str) -> None:
    conn = database.get_conn()
    conn.execute(
        "UPDATE teams SET name=?, description=?, updated_at=? WHERE id=?",
        (name, description, _now(), team_id),
    )
    conn.commit()


def delete_team(team_id: int) -> None:
    """删除团队：项目经外键级联删除（连带工作项/项目成员/附件记录），
    activity_log 无 project 外键需手动清理；附件文件由 services 层清理。"""
    conn = database.get_conn()
    conn.execute(
        "DELETE FROM activity_log WHERE project_id IN "
        "(SELECT id FROM projects WHERE team_id=?)",
        (team_id,),
    )
    conn.execute("DELETE FROM teams WHERE id=?", (team_id,))
    conn.commit()


# ---------- 团队角色（R3：团队内自定义，D10 三个内置角色） ----------

_TEAM_ROLE_SELECT = """
    SELECT tr.*,
           (SELECT COUNT(*) FROM team_members tm WHERE tm.role_id = tr.id) AS member_count
    FROM team_roles tr
"""


def list_team_roles(team_id: int) -> list[TeamRole]:
    rows = database.get_conn().execute(
        _TEAM_ROLE_SELECT + " WHERE tr.team_id=? "
        "ORDER BY tr.is_team_admin DESC, tr.is_builtin DESC, tr.id",
        (team_id,),
    ).fetchall()
    return [TeamRole.from_row(r) for r in rows]


def get_team_role(role_id: int) -> Optional[TeamRole]:
    row = database.get_conn().execute(
        _TEAM_ROLE_SELECT + " WHERE tr.id=?", (role_id,)
    ).fetchone()
    return TeamRole.from_row(row) if row else None


def get_builtin_team_role(team_id: int, name: str) -> Optional[TeamRole]:
    """取团队内置角色（D10：团队管理员/团队成员/只读访客）。"""
    row = database.get_conn().execute(
        _TEAM_ROLE_SELECT
        + " WHERE tr.team_id=? AND tr.name=? AND tr.is_builtin=1 LIMIT 1",
        (team_id, name),
    ).fetchone()
    return TeamRole.from_row(row) if row else None


def create_team_role(team_id: int, name: str) -> TeamRole:
    """新建团队自定义角色；is_team_admin 仅内置团队管理员角色持有（D4）。"""
    conn = database.get_conn()
    cur = conn.execute(
        "INSERT INTO team_roles(team_id, name, is_team_admin, is_builtin, created_at) "
        "VALUES (?,? ,0,0,?)",
        (team_id, name, _now()),
    )
    conn.commit()
    return get_team_role(cur.lastrowid)


def rename_team_role(role_id: int, name: str) -> None:
    conn = database.get_conn()
    conn.execute("UPDATE team_roles SET name=? WHERE id=?", (name, role_id))
    conn.commit()


def delete_team_role(role_id: int) -> None:
    """删除团队角色；权限点经外键级联清除，成员 role_id 置空（auth 兜底默认集）。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM team_roles WHERE id=?", (role_id,))
    conn.commit()


def permission_keys_of_role(role_id: int) -> list[str]:
    rows = database.get_conn().execute(
        "SELECT permission_key FROM role_permissions WHERE role_id=? "
        "ORDER BY permission_key",
        (role_id,),
    ).fetchall()
    return [r["permission_key"] for r in rows]


def permission_keys_for_roles(role_ids: list[int]) -> list[str]:
    """多个角色的权限点并集（auth.context 计算跨团队 granted 用）。"""
    if not role_ids:
        return []
    rows = database.get_conn().execute(
        "SELECT DISTINCT permission_key FROM role_permissions "
        f"WHERE role_id IN ({','.join('?' * len(role_ids))})",
        tuple(role_ids),
    ).fetchall()
    return sorted(r["permission_key"] for r in rows)


def set_role_permissions(role_id: int, keys: list[str]) -> None:
    """全量替换角色权限点（D6：权限点只在代码中定义，DB 仅存授予关系）。"""
    conn = database.get_conn()
    conn.execute("DELETE FROM role_permissions WHERE role_id=?", (role_id,))
    for key in dict.fromkeys(keys):
        conn.execute(
            "INSERT INTO role_permissions(role_id, permission_key) VALUES (?,?)",
            (role_id, key),
        )
    conn.commit()


# ---------- 团队成员（人 × 团队 多对多，v6 起携带团队角色） ----------

_TEAM_MEMBER_SELECT = """
    SELECT tm.team_id, tm.user_id, tm.role_id, tm.joined_at,
           tr.name AS role_name, tr.is_team_admin
    FROM team_members tm
    LEFT JOIN team_roles tr ON tr.id = tm.role_id
"""


def list_team_member_ids(team_id: int) -> list[int]:
    rows = database.get_conn().execute(
        "SELECT user_id FROM team_members WHERE team_id=? ORDER BY user_id",
        (team_id,),
    ).fetchall()
    return [r["user_id"] for r in rows]


def set_team_members(team_id: int, user_ids: list[int],
                     role_ids: Optional[dict[int, int]] = None) -> None:
    """全量替换团队成员名单（2.0.3 起保留既有成员的角色与加入时间）。

    role_ids: {user_id: role_id} 可选指定角色；未指定者——既有成员保留原
    角色，新成员落到内置「团队成员」角色（role_id 缺失时由 auth 兜底）。
    角色归属校验由服务层负责（须属于同一团队，防跨团队指派）。
    """
    conn = database.get_conn()
    old = {
        r["user_id"]: r
        for r in conn.execute(
            "SELECT user_id, role_id, joined_at FROM team_members WHERE team_id=?",
            (team_id,),
        ).fetchall()
    }
    member_role = get_builtin_team_role(team_id, "团队成员")
    conn.execute("DELETE FROM team_members WHERE team_id=?", (team_id,))
    role_map = role_ids or {}
    for uid in dict.fromkeys(user_ids):
        rid = role_map.get(uid)
        if rid is None and uid in old:
            rid = old[uid]["role_id"]
        if rid is None and member_role:
            rid = member_role.id
        joined = old[uid]["joined_at"] if uid in old else _now()
        conn.execute(
            "INSERT IGNORE INTO team_members(team_id, user_id, role_id, joined_at) "
            "VALUES (?,?,?,?)",
            (team_id, uid, rid, joined),
        )
    conn.commit()


def get_team_member(team_id: int, user_id: int) -> Optional[TeamMember]:
    row = database.get_conn().execute(
        _TEAM_MEMBER_SELECT + " WHERE tm.team_id=? AND tm.user_id=? LIMIT 1",
        (team_id, user_id),
    ).fetchone()
    return TeamMember.from_row(row) if row else None


def team_members_detail(team_id: int) -> list[TeamMember]:
    """团队成员清单（含角色名与管理员标记，成员对话框展示用）。"""
    rows = database.get_conn().execute(
        _TEAM_MEMBER_SELECT + " WHERE tm.team_id=? ORDER BY tm.user_id",
        (team_id,),
    ).fetchall()
    return [TeamMember.from_row(r) for r in rows]


def set_member_role(team_id: int, user_id: int, role_id: Optional[int]) -> None:
    """单独调整某成员的团队角色（成员对话框下拉用）。"""
    conn = database.get_conn()
    conn.execute(
        "UPDATE team_members SET role_id=? WHERE team_id=? AND user_id=?",
        (role_id, team_id, user_id),
    )
    conn.commit()


def is_team_member(user_id: Optional[int], team_id: int) -> bool:
    if not user_id:
        return False
    row = database.get_conn().execute(
        "SELECT 1 FROM team_members WHERE team_id=? AND user_id=? LIMIT 1",
        (team_id, user_id),
    ).fetchone()
    return row is not None


def team_ids_of_user(user_id: int) -> list[int]:
    rows = database.get_conn().execute(
        "SELECT team_id FROM team_members WHERE user_id=? ORDER BY team_id",
        (user_id,),
    ).fetchall()
    return [r["team_id"] for r in rows]


def role_ids_of_user(user_id: int) -> list[int]:
    """成员在各团队的团队角色 id（跨团队 granted 并集的计算基础）。"""
    rows = database.get_conn().execute(
        "SELECT role_id FROM team_members WHERE user_id=? AND role_id IS NOT NULL",
        (user_id,),
    ).fetchall()
    return [r["role_id"] for r in rows]


def count_team_admins(team_id: int) -> int:
    """团队管理员人数（最后管理员保护的计数口径：按团队计）。"""
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM team_members tm "
        "JOIN team_roles tr ON tr.id = tm.role_id "
        "WHERE tm.team_id=? AND tr.is_team_admin=1",
        (team_id,),
    ).fetchone()
    return row["c"] if row else 0


def is_team_admin(user_id: Optional[int], team_id: int) -> bool:
    """成员是否具有指定团队的团队管理员角色（D4 结构性能力标识）。"""
    if not user_id:
        return False
    row = database.get_conn().execute(
        "SELECT 1 FROM team_members tm JOIN team_roles tr ON tr.id = tm.role_id "
        "WHERE tm.team_id=? AND tm.user_id=? AND tr.is_team_admin=1 LIMIT 1",
        (team_id, user_id),
    ).fetchone()
    return row is not None


# ---------- 项目 ----------

_PROJECT_SELECT = (
    "SELECT p.*, t.name AS team_name FROM projects p "
    "LEFT JOIN teams t ON t.id = p.team_id"
)


def list_projects(project_ids: Optional[list[int]] = None) -> list[Project]:
    """project_ids=None 不过滤；传空列表返回空（无可见项目）。"""
    sql = _PROJECT_SELECT
    params: tuple = ()
    if project_ids is not None:
        if not project_ids:
            return []
        sql += f" WHERE p.id IN ({','.join('?' * len(project_ids))})"
        params = tuple(project_ids)
    rows = database.get_conn().execute(sql + " ORDER BY p.id", params).fetchall()
    return [Project.from_row(r) for r in rows]


def get_project(project_id: int) -> Optional[Project]:
    row = database.get_conn().execute(
        _PROJECT_SELECT + " WHERE p.id=?", (project_id,)
    ).fetchone()
    return Project.from_row(row) if row else None


def count_work_items(project_id: int) -> int:
    row = database.get_conn().execute(
        "SELECT COUNT(*) c FROM work_items WHERE project_id=?", (project_id,)
    ).fetchone()
    return row["c"] if row else 0


def team_project_ids(team_id: int) -> list[int]:
    """某团队下的全部项目 id（可见性按团队收窄的基础集合）。"""
    rows = database.get_conn().execute(
        "SELECT id FROM projects WHERE team_id=? ORDER BY id", (team_id,)
    ).fetchall()
    return [r["id"] for r in rows]


def create_project(name: str, description: str = "",
                   team_id: Optional[int] = None) -> Project:
    conn = database.get_conn()
    now = _now()
    cur = conn.execute(
        "INSERT INTO projects(name, description, team_id, created_at, updated_at) "
        "VALUES (?,?,?,?,?)",
        (name, description, team_id, now, now),
    )
    conn.commit()
    return get_project(cur.lastrowid)


def update_project(project_id: int, name: str, description: str,
                   team_id=_KEEP) -> None:
    """更新项目档案；team_id 传 _KEEP 时保持归属不变（普通成员无权改归属）。"""
    conn = database.get_conn()
    sets = ["name=?", "description=?", "updated_at=?"]
    params: list = [name, description, _now()]
    if team_id is not _KEEP:
        sets.append("team_id=?")
        params.append(team_id)
    params.append(project_id)
    conn.execute(
        f"UPDATE projects SET {', '.join(sets)} WHERE id=?", tuple(params)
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

def visible_project_ids(user_id: Optional[int],
                        team_id: Optional[int] = None) -> Optional[list[int]]:
    """返回成员可见的项目 id 列表；None 表示不受限（平台/公司管理员、未登录态）。

    可见项目 = 所属团队的全部项目 ∪ 被直接授权的项目（D11，计划书 4.2），
    并按当前团队上下文（D5 切换器）收窄：
    - team_id 为 None（「全部（我参与的）」）：跨团队并集；
    - team_id 为具体团队：该团队项目 ∪ 直接授权项目；
    - 成员已不属于该团队（被移出或记忆的团队已删除）：仅直接授权项目，
      静默降级不报错（D15 回退的数据层配合，切换器负责写回本机状态）。
    """
    if not user_id or is_admin(user_id) or is_company_admin(user_id):
        # 管理员不受隔离限制；选定具体团队时仅作展示过滤
        return None if team_id is None else team_project_ids(team_id)
    rows = database.get_conn().execute(
        "SELECT project_id FROM project_members WHERE user_id=?", (user_id,)
    ).fetchall()
    direct = {r["project_id"] for r in rows}
    if team_id is None:
        team_pids: set[int] = set()
        for tid in team_ids_of_user(user_id):
            team_pids.update(team_project_ids(tid))
        return sorted(team_pids | direct)
    if not is_team_member(user_id, team_id):
        return sorted(direct)
    return sorted(direct | set(team_project_ids(team_id)))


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
    """仪表盘统计（BUG-003 口径固化，前端展示须与此一致）：

    - project_count: 可见项目总数（项目无状态概念，全部计入）
    - doing_count:   进行中 = 可见项目内 status∈{doing, fixing} 的工作项；
                     todo/open（待处理）不计入
    - week_completed: 本周一至今的完成数（activity_log completed 口径）
    - overdue_count: 已超期 = deadline<今天 且 status∉完成态 的工作项
    - my_doing/my_overdue: 同上口径，但负责人限定为当前成员

    project_ids: 可见项目白名单，统计口径仅限可见项目。
    """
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
