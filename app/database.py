# -*- coding: utf-8 -*-
"""SQLite 连接管理、建表与 schema 版本迁移。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

APP_DIR = Path.home() / ".ache-manager"
DEFAULT_DB_PATH = APP_DIR / "ache.db"

# 当前数据库结构版本；新增迁移时递增，并在 MIGRATIONS 中追加脚本
SCHEMA_VERSION = 3

MIGRATIONS = {
    1: [
        """CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            title TEXT DEFAULT '',
            avatar_path TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS work_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            status TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'medium',
            deadline TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            finished_at TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            work_item_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            occurred_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_item_id INTEGER NOT NULL REFERENCES work_items(id) ON DELETE CASCADE,
            file_name TEXT NOT NULL,
            saved_path TEXT NOT NULL,
            file_size INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_work_items_project ON work_items(project_id)",
        "CREATE INDEX IF NOT EXISTS idx_activity_date ON activity_log(occurred_on)",
        "CREATE INDEX IF NOT EXISTS idx_attachments_item ON attachments(work_item_id)",
    ],
    2: [
        """CREATE TABLE IF NOT EXISTS moods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
    ],
    3: [
        "ALTER TABLE work_items ADD COLUMN started_at TEXT",
    ],
}

_conn: sqlite3.Connection | None = None
_db_path: Path | None = None


def init(db_path: Path | str | None = None) -> sqlite3.Connection:
    """初始化数据库连接（可重复调用，用于测试切换路径）。"""
    global _conn, _db_path
    if _conn is not None:
        _conn.close()
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _db_path = path
    _conn = sqlite3.connect(str(path))
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA foreign_keys = ON")
    _migrate(_conn)
    return _conn


def get_conn() -> sqlite3.Connection:
    if _conn is None:
        return init()
    return _conn


def db_path() -> Path | None:
    return _db_path


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def _migrate(conn: sqlite3.Connection) -> None:
    """按 schema_version 逐版本执行迁移脚本。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"
    )
    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    current = row["version"] if row else 0
    for version in range(current + 1, SCHEMA_VERSION + 1):
        for sql in MIGRATIONS[version]:
            conn.execute(sql)
        if current == 0 and version == 1 and row is None:
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))
        else:
            conn.execute("UPDATE schema_version SET version = ?", (version,))
    conn.commit()
