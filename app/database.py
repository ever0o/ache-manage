# -*- coding: utf-8 -*-
"""MySQL 连接管理、建表与 schema 版本迁移（团队协作版）。

连接参数来源于 config.ini（开发环境为项目根目录，打包后为 exe 同级目录），
不再由界面维护；本机登录身份单独存 ~/.ache-manager/local_state.json。
桌面长驻应用需处理 MySQL wait_timeout 断连，每次执行前自动探活重连。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pymysql
import pymysql.cursors

from .config import load_db_config

APP_DIR = Path.home() / ".ache-manager"
# 本机状态（当前登录成员 id）；与可分发的连接配置分离，避免多端互相覆盖
LOCAL_STATE_PATH = APP_DIR / "local_state.json"


class DatabaseUnavailable(Exception):
    """无法连接数据库（配置缺失、网络不通或认证失败）。"""


# MySQL 时代从 1 重新计版；新增迁移时递增，并在 MIGRATIONS 中追加脚本
SCHEMA_VERSION = 6

MIGRATIONS = {
    1: [
        """CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            title VARCHAR(100) DEFAULT '',
            avatar_path VARCHAR(500) DEFAULT '',
            created_at VARCHAR(32) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS projects (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            description TEXT,
            created_at VARCHAR(32) NOT NULL,
            updated_at VARCHAR(32) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS work_items (
            id INT AUTO_INCREMENT PRIMARY KEY,
            project_id INT NOT NULL,
            type VARCHAR(20) NOT NULL,
            title VARCHAR(500) NOT NULL,
            description TEXT,
            status VARCHAR(20) NOT NULL,
            priority VARCHAR(20) NOT NULL DEFAULT 'medium',
            deadline VARCHAR(10) NULL,
            creator_id INT NULL,
            assignee_id INT NULL,
            created_at VARCHAR(32) NOT NULL,
            updated_at VARCHAR(32) NOT NULL,
            finished_at VARCHAR(32) NULL,
            started_at VARCHAR(32) NULL,
            CONSTRAINT fk_items_project FOREIGN KEY (project_id)
                REFERENCES projects(id) ON DELETE CASCADE,
            CONSTRAINT fk_items_creator FOREIGN KEY (creator_id)
                REFERENCES users(id) ON DELETE SET NULL,
            CONSTRAINT fk_items_assignee FOREIGN KEY (assignee_id)
                REFERENCES users(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS activity_log (
            id INT AUTO_INCREMENT PRIMARY KEY,
            project_id INT NOT NULL,
            work_item_id INT NOT NULL,
            action VARCHAR(20) NOT NULL,
            actor_id INT NULL,
            occurred_on VARCHAR(10) NOT NULL,
            created_at VARCHAR(32) NOT NULL,
            CONSTRAINT fk_activity_actor FOREIGN KEY (actor_id)
                REFERENCES users(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS attachments (
            id INT AUTO_INCREMENT PRIMARY KEY,
            work_item_id INT NOT NULL,
            file_name VARCHAR(500) NOT NULL,
            saved_path VARCHAR(1000) NOT NULL,
            file_size INT NOT NULL DEFAULT 0,
            created_at VARCHAR(32) NOT NULL,
            CONSTRAINT fk_attachments_item FOREIGN KEY (work_item_id)
                REFERENCES work_items(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS moods (
            id INT AUTO_INCREMENT PRIMARY KEY,
            content TEXT NOT NULL,
            created_at VARCHAR(32) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS settings (
            `key` VARCHAR(100) PRIMARY KEY,
            `value` TEXT NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    ],
    2: [
        # 团队角色：内置「管理员」（is_admin=1，不可删除），其余角色界面自定义。
        # ALTER/UPDATE 不幂等，相关步骤放在 _apply_v2 中按 schema 探测执行。
        """CREATE TABLE IF NOT EXISTS roles (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            is_admin TINYINT NOT NULL DEFAULT 0,
            created_at VARCHAR(32) NOT NULL,
            UNIQUE KEY uk_roles_name (name)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        "INSERT INTO roles(name, is_admin, created_at) "
        "VALUES ('管理员', 1, '1970-01-01T00:00:00') "
        "ON DUPLICATE KEY UPDATE name = name",
    ],
    3: [
        # 登录鉴权：成员密码哈希（pbkdf2，格式 salt$hash，十六进制）；
        # ALTER 不幂等，实际执行放在 _apply_v3 中。
        # 项目授权：仅分配的项目对成员可见，管理员不受限；
        # 迁移时把既有成员全部分配到既有项目，避免升级后数据突然不可见。
        """CREATE TABLE IF NOT EXISTS project_members (
            project_id INT NOT NULL,
            user_id INT NOT NULL,
            PRIMARY KEY (project_id, user_id),
            CONSTRAINT fk_pm_project FOREIGN KEY (project_id)
                REFERENCES projects(id) ON DELETE CASCADE,
            CONSTRAINT fk_pm_user FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        "INSERT IGNORE INTO project_members(project_id, user_id) "
        "SELECT p.id, u.id FROM projects p CROSS JOIN users u",
    ],
    4: [
        # 登录改造：users 增加登录用户名（全库唯一）与首次强制改密标记。
        # ALTER/UPDATE 均不幂等，且既有成员的用户名需去重回填后才能建唯一索引，
        # 因此全部步骤放在 _apply_v4 中按 schema 探测执行。
    ],
    5: [
        # 组织架构（计划书 5.1，2.0.2）：公司档案 / 团队 / 团队成员。
        # D1 单公司：companies 用 CHECK (id = 1) 强制单行；D13：teams 不设 company_id。
        # id 不用 AUTO_INCREMENT：MySQL 8.0.16+ 禁止 CHECK 约束引用自增列（报错 3818），
        # 且公司行恒为 id=1、由业务显式写入，自增无意义。
        # team_members.role_id 在 v6 才接入 team_roles 外键，此处仅建列留空。
        # 回填与加列等非幂等步骤放在 _apply_v5 中按 schema 探测执行。
        """CREATE TABLE IF NOT EXISTS companies (
            id INT NOT NULL PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            description TEXT,
            created_at VARCHAR(32) NOT NULL,
            updated_at VARCHAR(32) NOT NULL,
            CONSTRAINT ck_companies_single CHECK (id = 1)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS teams (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            description TEXT,
            created_at VARCHAR(32) NOT NULL,
            updated_at VARCHAR(32) NOT NULL,
            UNIQUE KEY uk_teams_name (name)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS team_members (
            team_id INT NOT NULL,
            user_id INT NOT NULL,
            role_id INT NULL,
            joined_at VARCHAR(32) NOT NULL,
            PRIMARY KEY (team_id, user_id),
            CONSTRAINT fk_tm_team FOREIGN KEY (team_id)
                REFERENCES teams(id) ON DELETE CASCADE,
            CONSTRAINT fk_tm_user FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    ],
    6: [
        # 团队角色与授权（计划书 5.2，2.0.3）：R3 团队内自定义角色 + 权限点授予。
        # team_members.role_id（v5 已建列）在本版补外键；权限点只在代码中定义
        # （permissions.py），DB 仅存授予关系。内置角色回填、成员角色回填与
        # 默认授权等非幂等步骤在 _apply_v6 中按 schema 探测执行。
        """CREATE TABLE IF NOT EXISTS team_roles (
            id INT AUTO_INCREMENT PRIMARY KEY,
            team_id INT NOT NULL,
            name VARCHAR(100) NOT NULL,
            is_team_admin TINYINT NOT NULL DEFAULT 0,
            is_builtin TINYINT NOT NULL DEFAULT 0,
            created_at VARCHAR(32) NOT NULL,
            UNIQUE KEY uk_team_roles (team_id, name),
            CONSTRAINT fk_tr_team FOREIGN KEY (team_id)
                REFERENCES teams(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
        """CREATE TABLE IF NOT EXISTS role_permissions (
            role_id INT NOT NULL,
            permission_key VARCHAR(100) NOT NULL,
            PRIMARY KEY (role_id, permission_key),
            CONSTRAINT fk_rp_role FOREIGN KEY (role_id)
                REFERENCES team_roles(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    ],
}

_conn: "Connection | None" = None
_config: dict = {}


# ---------- 连接配置 ----------

def load_config() -> dict:
    """数据库连接参数，全部来自 config.ini；缺失或非法时抛 ConfigError。"""
    return load_db_config()


def _read_local_state() -> dict:
    try:
        return json.loads(LOCAL_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_local_state(state: dict) -> None:
    LOCAL_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def current_user_id() -> int | None:
    """本机使用者（团队成员）的 id，存于本机状态文件而非共享数据库。"""
    value = _read_local_state().get("current_user_id")
    return int(value) if value else None


def set_current_user_id(user_id: int | None) -> None:
    state = _read_local_state()
    state["current_user_id"] = user_id
    _write_local_state(state)


def current_team_id() -> int | None:
    """本机当前团队上下文（D5 团队切换器选定值），存本机状态文件。"""
    value = _read_local_state().get("current_team_id")
    return int(value) if value else None


def set_current_team_id(team_id: int | None) -> None:
    state = _read_local_state()
    state["current_team_id"] = team_id
    _write_local_state(state)


# ---------- 连接 ----------

class Connection:
    """兼容旧用法的轻量连接封装：? 占位符自动转换为 %s，执行前探活重连。"""

    def __init__(self, raw: pymysql.connections.Connection, cfg: dict):
        self._raw = raw
        self._cfg = cfg

    def _ensure_alive(self) -> None:
        """探活：连接已断开（如 wait_timeout）时用原配置重建。"""
        if not self._raw.open:
            self._raw = _connect_raw(self._cfg)
            return
        try:
            self._raw.ping(reconnect=False)
        except pymysql.MySQLError:
            self._raw = _connect_raw(self._cfg)

    def execute(self, sql: str, params=()):
        query = sql.replace("?", "%s")
        args = params if params else None
        self._ensure_alive()
        try:
            cursor = self._raw.cursor()
            cursor.execute(query, args)
            return cursor
        except pymysql.err.OperationalError:
            # 网络抖动或 wait_timeout 断连：重建连接后重试一次
            self._raw = _connect_raw(self._cfg)
            cursor = self._raw.cursor()
            cursor.execute(query, args)
            return cursor

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        try:
            self._raw.close()
        except pymysql.MySQLError:
            pass


def _connect_raw(cfg: dict, use_database: bool = True):
    kwargs = dict(
        host=cfg["host"],
        port=int(cfg["port"]),
        user=cfg["user"],
        password=cfg.get("password", ""),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )
    if use_database:
        kwargs["database"] = cfg["database"]
    return pymysql.connect(**kwargs)


def _ensure_database(cfg: dict) -> None:
    """目标库不存在时自动创建（首次部署免手工建库）。"""
    try:
        raw = _connect_raw(cfg, use_database=False)
    except pymysql.MySQLError as exc:
        raise DatabaseUnavailable(f"连接 MySQL 失败：{exc}")
    try:
        with raw.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{cfg['database']}` "
                f"DEFAULT CHARACTER SET utf8mb4"
            )
        raw.commit()
    finally:
        raw.close()


def init(config: dict | None = None) -> Connection:
    """初始化数据库连接（可重复调用：更换配置 / 测试切换库）。"""
    global _conn, _config
    close()
    # 显式传入（测试切换库）时直接使用，否则读取 config.ini
    cfg = dict(config) if config is not None else load_db_config()
    try:
        raw = _connect_raw(cfg)
    except pymysql.err.OperationalError as exc:
        code = exc.args[0] if exc.args else None
        if code == 1049:  # Unknown database：自动建库后重连
            _ensure_database(cfg)
            try:
                raw = _connect_raw(cfg)
            except pymysql.MySQLError as exc2:
                raise DatabaseUnavailable(f"连接 MySQL 失败：{exc2}")
        else:
            raise DatabaseUnavailable(f"连接 MySQL 失败：{exc}")
    except pymysql.MySQLError as exc:
        raise DatabaseUnavailable(f"连接 MySQL 失败：{exc}")
    _config = cfg
    _conn = Connection(raw, cfg)
    _migrate(_conn)
    return _conn


def get_conn() -> Connection:
    if _conn is None:
        return init()
    return _conn


def config() -> dict:
    return dict(_config or load_config())


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def reset_for_test() -> None:
    """测试用：清空全部业务表数据（保留表结构与内置管理员角色）。"""
    conn = get_conn()
    conn.execute("SET FOREIGN_KEY_CHECKS=0")
    for table in ("work_items", "projects", "users", "activity_log",
                  "attachments", "moods", "settings", "project_members",
                  "team_members", "team_roles", "role_permissions",
                  "teams", "companies"):
        conn.execute(f"DELETE FROM {table}")
    # 保留内置「管理员」与内置「公司管理员」两个角色，供鉴权用例直接取用
    conn.execute("DELETE FROM roles WHERE is_admin = 0 AND is_company_admin = 0")
    conn.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.commit()


# ---------- 迁移 ----------

def _ensure_index(conn: Connection, table: str, name: str, columns: str,
                  unique: bool = False) -> None:
    """索引不存在时创建（兼容不支持 CREATE INDEX IF NOT EXISTS 的 MySQL 版本）。"""
    row = conn.execute(
        "SELECT 1 FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = ? AND index_name = ? LIMIT 1",
        (table, name),
    ).fetchone()
    if not row:
        keyword = "CREATE UNIQUE INDEX" if unique else "CREATE INDEX"
        conn.execute(f"{keyword} {name} ON {table}({columns})")


def _has_column(conn: Connection, table: str, column: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ? LIMIT 1",
        (table, column),
    ).fetchone()
    return row is not None


def _has_foreign_key(conn: Connection, table: str, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE table_schema = DATABASE() AND table_name = ? "
        "AND constraint_name = ? AND constraint_type = 'FOREIGN KEY' LIMIT 1",
        (table, name),
    ).fetchone()
    return row is not None


def _apply_v2(conn: Connection) -> None:
    """v2 的非幂等步骤：users 增加 role 外键列，既有成员默认设为管理员。"""
    if not _has_column(conn, "users", "role_id"):
        conn.execute(
            "ALTER TABLE users ADD COLUMN role_id INT NULL, "
            "ADD CONSTRAINT fk_users_role FOREIGN KEY (role_id) "
            "REFERENCES roles(id) ON DELETE SET NULL"
        )
        conn.execute(
            "UPDATE users SET role_id = "
            "(SELECT id FROM roles WHERE is_admin = 1 LIMIT 1) "
            "WHERE role_id IS NULL"
        )


def _apply_v3(conn: Connection) -> None:
    """v3 的非幂等步骤：users 增加密码哈希列（探测后执行）。"""
    if not _has_column(conn, "users", "password_hash"):
        conn.execute("ALTER TABLE users ADD COLUMN password_hash VARCHAR(200) NULL")


def _unique_username(conn: Connection, base: str) -> str:
    """生成未被占用的登录用户名：以姓名为基底，重名时追加序号。"""
    base = (base or "").strip()[:90] or "user"
    candidate = base
    seq = 1
    while conn.execute(
            "SELECT 1 FROM users WHERE username = ? LIMIT 1", (candidate,)
    ).fetchone():
        seq += 1
        candidate = f"{base}{seq}"
    return candidate


def backfill_usernames(conn: Connection) -> int:
    """为尚无登录用户名的成员回填：以姓名为基底，重名追加序号。返回回填条数。

    除 v4 迁移外，tools/import_sqlite.py 导入旧数据后也需调用（导入发生在
    迁移之后，旧库无 username 列，不回填则这些成员无法登录）。
    """
    rows = conn.execute(
        "SELECT id, name FROM users WHERE username IS NULL OR username = '' "
        "ORDER BY id"
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE users SET username = ? WHERE id = ?",
            (_unique_username(conn, row["name"]), row["id"]),
        )
    if rows:
        conn.commit()
    return len(rows)


def _apply_v4(conn: Connection) -> None:
    """v4 的非幂等步骤：users 增加登录用户名（唯一）与首次强制改密标记。

    既有成员无用户名，先回填（重名自动追加序号）再建唯一索引，
    保证升级后所有人都能登录且不违反唯一约束。
    """
    if not _has_column(conn, "users", "username"):
        conn.execute("ALTER TABLE users ADD COLUMN username VARCHAR(100) NULL")
    if not _has_column(conn, "users", "must_change_password"):
        conn.execute(
            "ALTER TABLE users ADD COLUMN must_change_password "
            "TINYINT NOT NULL DEFAULT 0"
        )
    backfill_usernames(conn)
    _ensure_index(conn, "users", "uk_users_username", "username", unique=True)


def _migrate(conn: Connection) -> None:
    """按 schema_version 逐版本执行迁移脚本。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (version INT NOT NULL)"
    )
    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    current = row["version"] if row else 0
    if current < SCHEMA_VERSION:
        _pre_migration_backup()
    for version in range(current + 1, SCHEMA_VERSION + 1):
        for sql in MIGRATIONS[version]:
            conn.execute(sql)
        if version == 1:
            _ensure_index(conn, "work_items", "idx_work_items_project", "project_id")
            _ensure_index(conn, "work_items", "idx_work_items_assignee", "assignee_id")
            _ensure_index(conn, "activity_log", "idx_activity_date", "occurred_on")
            _ensure_index(conn, "attachments", "idx_attachments_item", "work_item_id")
        if version == 2:
            _apply_v2(conn)
            _ensure_index(conn, "users", "idx_users_role", "role_id")
        if version == 3:
            _apply_v3(conn)
        if version == 4:
            _apply_v4(conn)
        if version == 5:
            _apply_v5(conn)
        if version == 6:
            _apply_v6(conn)
    conn.execute("DELETE FROM schema_version")
    conn.execute(
        "INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,)
    )
    conn.commit()


def _pre_migration_backup() -> None:
    """执行迁移前自动备份一次（计划书 8.1）。

    备份属尽力而为的保险：mysqldump 缺失或失败时静默跳过，不能因备份环境
    问题阻断升级；日常每日备份由 main.py 启动时的 auto_backup 负责。
    """
    try:
        from . import backup  # 延迟导入，避免 database ↔ backup 循环依赖
        backup.manual_backup()
    except Exception:  # noqa: BLE001 - 任何备份异常都不应阻断迁移
        pass


def _apply_v5(conn: Connection) -> None:
    """v5 的非幂等步骤（计划书 5.5）：公司 / 团队 / 成员归属与公司管理员角色。

    顺序要点：先建默认公司与默认团队，再给 projects 加 team_id 并回填，
    最后回填 team_members——顺序颠倒会因外键约束失败。全部步骤按 schema
    探测，迁移中断后重跑可安全续行（与 v4 同一模式）。
    """
    now = datetime.now().isoformat(timespec="seconds")

    # 2. 默认公司（D1：全库唯一单行，id=1，CHECK 约束强制）
    if not conn.execute("SELECT 1 FROM companies LIMIT 1").fetchone():
        conn.execute(
            "INSERT INTO companies(id, name, description, created_at, updated_at) "
            "VALUES (1, ?, '', ?, ?)",
            ("我的公司", now, now),
        )

    # 3. 默认团队（仅当 teams 为空；名称后续可在组织管理里改）
    if not conn.execute("SELECT 1 FROM teams LIMIT 1").fetchone():
        conn.execute(
            "INSERT INTO teams(name, description, created_at, updated_at) "
            "VALUES (?, '', ?, ?)",
            ("默认团队", now, now),
        )
    default_team = conn.execute(
        "SELECT id FROM teams ORDER BY id LIMIT 1"
    ).fetchone()
    team_id = default_team["id"]

    # 4-5. 项目归属团队：team_id 允许 NULL 但业务必填，迁移期回填后不再产生 NULL
    if not _has_column(conn, "projects", "team_id"):
        conn.execute("ALTER TABLE projects ADD COLUMN team_id INT NULL")
    conn.execute(
        "UPDATE projects SET team_id = ? WHERE team_id IS NULL", (team_id,)
    )
    _ensure_index(conn, "projects", "idx_projects_team", "team_id")
    if not _has_foreign_key(conn, "projects", "fk_projects_team"):
        conn.execute(
            "ALTER TABLE projects ADD CONSTRAINT fk_projects_team "
            "FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE"
        )

    # 6. 全局角色扩展：承载「公司管理员」（D3，纯增量，不动 is_admin 语义）
    if not _has_column(conn, "roles", "is_company_admin"):
        conn.execute(
            "ALTER TABLE roles ADD COLUMN is_company_admin "
            "TINYINT NOT NULL DEFAULT 0"
        )

    # 7. 内置「公司管理员」全局角色（按 name 唯一键幂等）
    conn.execute(
        "INSERT INTO roles(name, is_admin, is_company_admin, created_at) "
        "VALUES ('公司管理员', 0, 1, '1970-01-01T00:00:00') "
        "ON DUPLICATE KEY UPDATE name = name"
    )

    # 8. 全部现有成员加入默认团队：升级后成员仍能看到既有项目（附录 A 承诺 1）
    conn.execute(
        "INSERT IGNORE INTO team_members(team_id, user_id, joined_at) "
        "SELECT ?, id, ? FROM users",
        (team_id, now),
    )

    # 9. 现有平台管理员追加公司管理员身份（升级后仍有人能维护公司与团队）
    conn.execute("UPDATE roles SET is_company_admin = 1 WHERE is_admin = 1")

    # 10. project_members 保留原样（D11：继续承担「项目直接授权」职责）


def _seed_builtin_team_roles(conn: Connection, team_id: int,
                             now: str | None = None) -> None:
    """为团队补齐 D10 三个内置团队角色（幂等：uk_team_roles 冲突时忽略）。

    「团队管理员」是唯一的 is_team_admin 角色且仅内置（服务层不开放自建
    管理员角色），保证迁移回填与权限判定可按该标记稳定定位。
    """
    if now is None:
        now = datetime.now().isoformat(timespec="seconds")
    for name, is_admin in (("团队管理员", 1), ("团队成员", 0), ("只读访客", 0)):
        conn.execute(
            "INSERT IGNORE INTO team_roles"
            "(team_id, name, is_team_admin, is_builtin, created_at) "
            "VALUES (?, ?, ?, 1, ?)",
            (team_id, name, is_admin, now),
        )


def _grant_builtin_role_permissions(conn: Connection) -> None:
    """为全部团队的内置角色授予默认权限点（D10/6.6；幂等，主键冲突忽略）。

    权限点唯一来源是 permissions.py：团队管理员=非 platform_only 全部
    （D9 规则 C 底线，platform_only 永不入团队角色）；团队成员=MEMBER_DEFAULT
    （对齐 2.0.1 保守偏离，project.members 不下放，见计划书 11.2 注）；
    只读访客=各模块 *.view。
    """
    from .permissions import MEMBER_DEFAULT, PERMISSIONS, platform_only_keys

    builtin_grants = (
        ("tr.is_team_admin = 1 AND tr.is_builtin = 1",
         sorted(set(PERMISSIONS) - platform_only_keys())),
        ("tr.is_team_admin = 0 AND tr.is_builtin = 1 AND tr.name = '团队成员'",
         sorted(MEMBER_DEFAULT)),
        ("tr.is_team_admin = 0 AND tr.is_builtin = 1 AND tr.name = '只读访客'",
         sorted(k for k in PERMISSIONS if k.endswith(".view"))),
    )
    for condition, keys in builtin_grants:
        for key in keys:
            conn.execute(
                "INSERT IGNORE INTO role_permissions(role_id, permission_key) "
                "SELECT tr.id, ? FROM team_roles tr WHERE " + condition,
                (key,),
            )


def seed_builtin_team_roles(team_id: int) -> None:
    """新建团队后补齐内置角色与默认授权（repository.create_team 调用）。

    与 _apply_v6 共用同一套 seed 逻辑，保证「v6 迁移的既有团队」与
    「运行时新建的团队」最终状态一致（计划书 10.1：两条路径 schema 一致）。
    """
    conn = get_conn()
    _seed_builtin_team_roles(conn, team_id)
    _grant_builtin_role_permissions(conn)
    conn.commit()


def _apply_v6(conn: Connection) -> None:
    """v6 的非幂等步骤（计划书 5.5）：内置团队角色、成员角色回填与默认授权。

    顺序要点：先为每个团队补齐三个内置角色（D10），再回填 team_members.role_id
    （引用角色 id），然后补外键，最后授予内置角色默认权限点——顺序颠倒会因
    外键约束失败。全部步骤按 schema 探测，迁移中断后重跑可安全续行。
    """
    now = datetime.now().isoformat(timespec="seconds")

    # 2. 每个现有团队补齐内置三角色（表由 MIGRATIONS[6] 建立）
    for row in conn.execute("SELECT id FROM teams").fetchall():
        _seed_builtin_team_roles(conn, row["id"], now=now)

    # 3. 回填 team_members.role_id：平台/公司管理员 → 团队管理员；其余 → 团队成员
    conn.execute(
        "UPDATE team_members tm "
        "JOIN users u ON u.id = tm.user_id "
        "JOIN roles r ON r.id = u.role_id "
        "  AND (r.is_admin = 1 OR r.is_company_admin = 1) "
        "JOIN team_roles tr ON tr.team_id = tm.team_id "
        "  AND tr.is_team_admin = 1 AND tr.is_builtin = 1 "
        "SET tm.role_id = tr.id WHERE tm.role_id IS NULL"
    )
    conn.execute(
        "UPDATE team_members tm "
        "JOIN team_roles tr ON tr.team_id = tm.team_id "
        "  AND tr.is_team_admin = 0 AND tr.is_builtin = 1 "
        "  AND tr.name = '团队成员' "
        "SET tm.role_id = tr.id WHERE tm.role_id IS NULL"
    )

    # 4. 补 team_members.role_id 外键（v5 建列时预留，探测式补齐）
    if not _has_foreign_key(conn, "team_members", "fk_tm_role"):
        conn.execute(
            "ALTER TABLE team_members ADD CONSTRAINT fk_tm_role "
            "FOREIGN KEY (role_id) REFERENCES team_roles(id) ON DELETE SET NULL"
        )

    # 5-7. 内置角色默认权限点授予（团队管理员=全部、团队成员=MEMBER_DEFAULT、
    # 只读访客=各模块 *.view）
    _grant_builtin_role_permissions(conn)
