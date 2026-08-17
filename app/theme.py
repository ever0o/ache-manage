# -*- coding: utf-8 -*-
"""主题切换：亮色 / 暗色 QSS。"""
from __future__ import annotations

import sys

from . import resource_path

THEMES = {
    "light": resource_path("ui/styles.qss"),
    "dark": resource_path("ui/styles_dark.qss"),
}


def apply_theme(app, name: str) -> None:
    qss_path = THEMES.get(name, THEMES["light"])
    try:
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
    except OSError as exc:
        # 加载失败时明确报错，避免样式静默失效
        print(f"无法加载主题样式表 {qss_path}: {exc}", file=sys.stderr)
        app.setStyleSheet("")
