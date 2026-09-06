# -*- coding: utf-8 -*-
"""MySQL 连接管理、建表与 schema 版本迁移（团队协作版）。

连接参数来源于 config.ini（开发环境为项目根目录，打包后为 exe 同级目录），
不再由界面维护；本机登录身份单独存 ~/.ache-manager/local_state.json。
桌面长驻应用需处理 MySQL wait_timeout 断连，每次执行前自动探活重连。
"""
from __future__ import annotations

import json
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
SCHEMA_VERSION = 4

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
                  "attachments", "moods", "settings", "project_members"):
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM roles WHERE is_admin = 0")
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
    conn.execute("DELETE FROM schema_version")
    conn.execute(
        "INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,)
    )
    conn.commit()
