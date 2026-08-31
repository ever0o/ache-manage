# -*- coding: utf-8 -*-
"""应用版本号与运行环境信息（版本号单一来源）。

发版时需同步修改：pyproject.toml、installer/setup.iss 的 MyAppVersion、
scripts/build_macos.sh 的 VERSION。
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_VERSION = "2.1.0"

# GitHub 仓库（owner/repo），应用内更新检查与下载基于该仓库的 Releases
GITHUB_REPO = "ever0o/ache-manage"


def is_frozen() -> bool:
    """是否为打包后的正式程序（PyInstaller）。"""
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """程序所在目录（打包后为可执行文件目录）。"""
    if is_frozen():
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent
