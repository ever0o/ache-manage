# -*- coding: utf-8 -*-
"""数据库备份与恢复：mysqldump 每日自动备份（保留 7 份）+ 手动备份/恢复。

本机需安装 MySQL 客户端工具（mysqldump / mysql）；未检测到时
自动备份静默跳过，手动备份给出提示（备份职责移交数据库管理员）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from . import database

BACKUP_DIR = database.APP_DIR / "backups"
KEEP_COUNT = 7


def _backup_path(day: str) -> Path:
    return BACKUP_DIR / f"ache-{day}.sql"


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def dump_available() -> bool:
    return shutil.which("mysqldump") is not None


def _dump(target: Path) -> None:
    """mysqldump 导出当前库到 .sql 文件；失败抛 OSError。"""
    cfg = database.load_config()
    env = dict(os.environ, MYSQL_PWD=str(cfg.get("password", "")))
    cmd = [
        "mysqldump",
        "-h", str(cfg["host"]),
        "-P", str(cfg["port"]),
        "-u", str(cfg["user"]),
        "--single-transaction",
        str(cfg["database"]),
    ]
    with open(target, "w", encoding="utf-8") as fh:
        try:
            result = subprocess.run(cmd, stdout=fh, env=env, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OSError(f"mysqldump 执行失败：{exc}")
    if result.returncode != 0:
        raise OSError("mysqldump 执行失败（返回码非零）")


def auto_backup() -> Path | None:
    """启动时调用：当日尚未备份则备份一次，仅保留最近 KEEP_COUNT 份。"""
    if not dump_available():
        return None
    target = _backup_path(_today())
    if not target.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        _dump(target)
    _prune()
    return target


def manual_backup() -> Path:
    """手动备份：带时间戳命名，同样参与保留份数清理。"""
    if not dump_available():
        raise FileNotFoundError(
            "未检测到 mysqldump 工具，无法备份；请联系数据库管理员统一备份"
        )
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"ache-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sql"
    _dump(target)
    _prune()
    return target


def list_backups() -> list[Path]:
    if not BACKUP_DIR.exists():
        return []
    return sorted(BACKUP_DIR.glob("ache-*.sql"), reverse=True)


def restore(backup_path: str | Path) -> None:
    """恢复备份：用 mysql 客户端把 .sql 导入当前库。调用方需重启应用。"""
    src = Path(backup_path)
    if not src.exists():
        raise FileNotFoundError(f"备份文件不存在: {src}")
    if shutil.which("mysql") is None:
        raise FileNotFoundError("未检测到 mysql 客户端工具，无法恢复备份")
    cfg = database.load_config()
    env = dict(os.environ, MYSQL_PWD=str(cfg.get("password", "")))
    cmd = [
        "mysql",
        "-h", str(cfg["host"]),
        "-P", str(cfg["port"]),
        "-u", str(cfg["user"]),
        str(cfg["database"]),
    ]
    database.close()
    with open(src, "r", encoding="utf-8") as fh:
        try:
            result = subprocess.run(cmd, stdin=fh, env=env, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OSError(f"备份恢复失败：{exc}")
    if result.returncode != 0:
        raise OSError("备份恢复失败（返回码非零）")


def _prune() -> None:
    backups = list_backups()
    for old in backups[KEEP_COUNT:]:
        try:
            old.unlink()
        except OSError:
            pass
