# -*- coding: utf-8 -*-
"""数据库备份与恢复：每日自动备份（保留 7 份）+ 手动备份/恢复。"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from . import database

BACKUP_DIR = database.APP_DIR / "backups"
KEEP_COUNT = 7


def _backup_path(day: str) -> Path:
    return BACKUP_DIR / f"ache-{day}.db"


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def auto_backup() -> Path | None:
    """启动时调用：当日尚未备份则备份一次，仅保留最近 KEEP_COUNT 份。"""
    db = database.db_path()
    if db is None or not db.exists():
        return None
    target = _backup_path(_today())
    if not target.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db, target)
    _prune()
    return target


def manual_backup() -> Path:
    """手动备份：带时间戳命名，同样参与保留份数清理。"""
    db = database.db_path()
    if db is None or not db.exists():
        raise FileNotFoundError("数据库文件不存在")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"ache-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    shutil.copy2(db, target)
    _prune()
    return target


def list_backups() -> list[Path]:
    if not BACKUP_DIR.exists():
        return []
    return sorted(BACKUP_DIR.glob("ache-*.db"), reverse=True)


def restore(backup_path: str | Path) -> None:
    """恢复备份：覆盖当前数据库文件。调用方需重启应用。"""
    src = Path(backup_path)
    if not src.exists():
        raise FileNotFoundError(f"备份文件不存在: {src}")
    db = database.db_path()
    database.close()
    shutil.copy2(src, db)


def _prune() -> None:
    backups = list_backups()
    for old in backups[KEEP_COUNT:]:
        try:
            old.unlink()
        except OSError:
            pass
