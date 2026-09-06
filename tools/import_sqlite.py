# -*- coding: utf-8 -*-
"""一次性迁移工具：把 1.x 版本本地 SQLite 数据导入团队共享的 MySQL。

用法（先在项目根目录的 config.ini 里配好 MySQL 连接信息）：
    python tools/import_sqlite.py                  # 默认读取 ~/.ache-manager/ache.db
    python tools/import_sqlite.py --sqlite 旧库.db
    python tools/import_sqlite.py --as-user 张三   # 旧数据的创建人/操作人记为该成员

说明：
- 保留原自增 id，项目/工作项/附件/日志的外键关系原样迁移；
- 幂等：目标库中已存在的 id 会跳过，可重复执行；
- 旧库无 username 列，导入后自动为成员回填登录用户名（取姓名，重名追加序号）；
- 附件文件会复制到本机共享附件目录并重写路径，文件缺失则仅迁移记录。
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, database  # noqa: E402
from app.attachments import ATTACH_DIR  # noqa: E402

# 按外键依赖顺序迁移
TABLES = ["users", "projects", "work_items", "activity_log", "attachments", "moods"]

# 旧表列 -> 新表列（仅保留两者都有的列）
EXTRA_DEFAULTS = {
    "work_items": {"creator_id": None, "assignee_id": None},
    "activity_log": {"actor_id": None},
}


def _rows(sqlite_conn: sqlite3.Connection, table: str) -> list[dict]:
    sqlite_conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in sqlite_conn.execute(f"SELECT * FROM {table}")]
    except sqlite3.OperationalError:
        return []


def _existing_ids(conn, table: str) -> set[int]:
    cursor = conn.execute(f"SELECT id FROM {table}")
    return {row["id"] for row in cursor.fetchall()}


def _columns(conn, table: str) -> list[str]:
    cursor = conn.execute(f"DESCRIBE {table}")
    return [row["Field"] for row in cursor.fetchall()]


def _migrate_attachments_files(conn, sqlite_conn: sqlite3.Connection) -> int:
    """把旧附件文件复制到共享附件目录并修正 saved_path。"""
    copied = 0
    for row in _rows(sqlite_conn, "attachments"):
        src = Path(row["saved_path"])
        target_dir = ATTACH_DIR / str(row["work_item_id"])
        target = target_dir / src.name
        if src.is_file():
            target_dir.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(src, target)
                copied += 1
        conn.execute(
            "UPDATE attachments SET saved_path = ? WHERE id = ?",
            (str(target), row["id"]),
        )
    conn.commit()
    return copied


def main() -> None:
    parser = argparse.ArgumentParser(description="SQLite 数据导入 MySQL")
    parser.add_argument(
        "--sqlite",
        default=str(database.APP_DIR / "ache.db"),
        help="旧 SQLite 库路径（默认 ~/.ache-manager/ache.db）",
    )
    parser.add_argument(
        "--as-user", default="", help="把旧数据的创建人/操作人记为指定成员姓名"
    )
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite)
    if not sqlite_path.is_file():
        print(f"[错误] 找不到 SQLite 文件：{sqlite_path}")
        sys.exit(1)

    sqlite_conn = sqlite3.connect(sqlite_path)
    try:
        conn = database.init()
    except config.ConfigError as exc:
        print(f"[错误] {exc}")
        sys.exit(1)
    except database.DatabaseUnavailable as exc:
        print(f"[错误] {exc}")
        sys.exit(1)

    # 旧数据的归属成员
    actor_id: int | None = None
    if args.as_user:
        row = conn.execute(
            "SELECT id FROM users WHERE name = ? LIMIT 1", (args.as_user,)
        ).fetchone()
        if not row:
            print(f"[错误] MySQL 中不存在成员：{args.as_user}，请先在应用中新建")
            sys.exit(1)
        actor_id = row["id"]

    total = 0
    for table in TABLES:
        src_rows = _rows(sqlite_conn, table)
        if not src_rows:
            continue
        target_cols = set(_columns(conn, table))
        existing = _existing_ids(conn, table)
        defaults = dict(EXTRA_DEFAULTS.get(table, {}))
        if actor_id is not None:
            if table == "work_items":
                defaults.update(creator_id=actor_id, assignee_id=actor_id)
            elif table == "activity_log":
                defaults["actor_id"] = actor_id

        inserted = 0
        for row in src_rows:
            if row["id"] in existing:
                continue
            data = {k: v for k, v in row.items() if k in target_cols}
            data.update({k: v for k, v in defaults.items() if k in target_cols})
            cols = ", ".join(f"`{k}`" for k in data)
            marks = ", ".join(["%s"] * len(data))
            conn.execute(
                f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(data.values())
            )
            inserted += 1
        conn.commit()
        total += inserted
        print(f"  {table}: 新增 {inserted} 条（源共 {len(src_rows)} 条）")

    # 旧库无 username 列，导入的成员需回填登录用户名，否则无法登录
    filled = database.backfill_usernames(conn)
    if filled:
        print(f"  users: 为 {filled} 名成员回填登录用户名")

    # settings 表结构为 key-value，单独合并
    for row in _rows(sqlite_conn, "settings"):
        conn.execute(
            "INSERT INTO settings(`key`, `value`) VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)",
            (row["key"], row["value"]),
        )
    conn.commit()

    copied = _migrate_attachments_files(conn, sqlite_conn)
    print(f"迁移完成：共导入 {total} 条记录，附件文件复制 {copied} 个。")
    sqlite_conn.close()


if __name__ == "__main__":
    main()
