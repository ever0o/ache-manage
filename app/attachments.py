# -*- coding: utf-8 -*-
"""附件管理：文件复制、打开、清理。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import database, repository
from .models import Attachment

ATTACH_DIR = database.APP_DIR / "attachments"


def _item_dir(work_item_id: int) -> Path:
    d = ATTACH_DIR / str(work_item_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def add_attachment(work_item_id: int, src_path: str | Path) -> Attachment:
    """复制文件到附件目录并写入数据库；同名文件自动追加序号。"""
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"文件不存在: {src}")
    target_dir = _item_dir(work_item_id)
    target = target_dir / src.name
    index = 1
    while target.exists():
        target = target_dir / f"{src.stem}({index}){src.suffix}"
        index += 1
    shutil.copy2(src, target)
    return repository.add_attachment(
        work_item_id, src.name, str(target), target.stat().st_size
    )


def remove_attachment(att: Attachment) -> None:
    try:
        Path(att.saved_path).unlink(missing_ok=True)
    except OSError:
        pass
    repository.delete_attachment_row(att.id)


def open_attachment(att: Attachment) -> bool:
    path = Path(att.saved_path)
    if not path.exists():
        return False
    os.startfile(str(path))  # Windows 下用系统默认程序打开
    return True


def cleanup_item_files(work_item_id: int) -> None:
    """删除工作项时级联清理附件目录。"""
    d = ATTACH_DIR / str(work_item_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
