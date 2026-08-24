# -*- coding: utf-8 -*-
"""软件更新：GitHub Releases 版本检查、后台下载、静默安装。

检查与下载均在 QThread 中执行，不阻塞 UI；网络仅用标准库 urllib。
"""
from __future__ import annotations

import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QProcess, QThread, Signal

from .version import APP_VERSION, GITHUB_REPO

API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
TIMEOUT = 10
_HEADERS = {"User-Agent": "ache-manager", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    """更新检查/下载失败。"""


# ---------- 版本比较 ----------

def parse_version(text: str) -> tuple[int, ...]:
    """解析版本号为可比较元组：'v1.2.3-beta' → (1, 2, 3)；无法解析返回 (0,)。"""
    text = (text or "").strip().lstrip("vV")
    text = text.split("-", 1)[0].split("+", 1)[0]
    parts: list[int] = []
    for seg in text.split("."):
        if seg.isdigit():
            parts.append(int(seg))
        else:
            break
    return tuple(parts) if parts else (0,)


# ---------- GitHub Releases ----------

def parse_release(data: dict) -> dict:
    """规范化 Releases API 响应：{version, changelog, assets: {文件名: URL}}。"""
    tag = (data.get("tag_name") or "").strip()
    if not tag:
        raise UpdateError("更新服务未返回版本号")
    assets = {
        a["name"]: a["browser_download_url"]
        for a in data.get("assets", [])
        if a.get("name") and a.get("browser_download_url")
    }
    return {
        "version": tag.lstrip("vV"),
        "changelog": data.get("body") or "",
        "assets": assets,
    }


def fetch_latest_release() -> dict:
    """请求最新 Release 信息。失败抛 UpdateError。"""
    req = urllib.request.Request(API_URL, headers=_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise UpdateError(f"无法连接更新服务：{exc}") from exc
    return parse_release(data)


def pick_asset(assets: dict, platform: Optional[str] = None) -> Optional[str]:
    """按当前平台挑选安装包资产 URL；无匹配返回 None。"""
    platform = platform or sys.platform
    for name, url in assets.items():
        lower = name.lower()
        if platform == "win32" and lower.endswith(".exe") and "setup" in lower:
            return url
        if platform == "darwin" and lower.endswith(".dmg"):
            return url
    return None


def build_check_result(release: dict) -> dict:
    """对比版本并挑选资产：{has_update, version, changelog, download_url}。"""
    return {
        "has_update": parse_version(release["version"]) > parse_version(APP_VERSION),
        "version": release["version"],
        "changelog": release["changelog"],
        "download_url": pick_asset(release["assets"]),
    }


def check_update() -> dict:
    """检查更新（阻塞式，供后台线程调用）。"""
    return build_check_result(fetch_latest_release())


# ---------- 静默安装 ----------

def launch_installer(installer_path: str) -> None:
    """启动安装程序完成升级：Windows 静默安装，macOS 打开 dmg。"""
    if sys.platform == "win32":
        QProcess.startDetached(installer_path, ["/SILENT", "/NORESTART"])
    elif sys.platform == "darwin":
        QProcess.startDetached("open", [installer_path])


# ---------- 后台线程 ----------

class UpdateCheckWorker(QThread):
    """后台检查更新；结果含 error 键表示失败。"""

    finished_check = Signal(dict)

    def run(self) -> None:
        try:
            self.finished_check.emit(check_update())
        except UpdateError as exc:
            self.finished_check.emit({"error": str(exc)})


class DownloadWorker(QThread):
    """后台流式下载安装包到临时目录。"""

    progress = Signal(int)          # 0-100
    finished_download = Signal(str)  # 安装包本地路径
    failed = Signal(str)

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self._url = url
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        file_name = self._url.rsplit("/", 1)[-1].split("?")[0] or "ache-setup.exe"
        dest = Path(tempfile.gettempdir()) / file_name
        req = urllib.request.Request(self._url, headers=_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                with open(dest, "wb") as fh:
                    while True:
                        if self._cancelled:
                            break
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        if total:
                            self.progress.emit(min(99, done * 100 // total))
        except (urllib.error.URLError, OSError) as exc:
            dest.unlink(missing_ok=True)
            self.failed.emit(f"下载失败：{exc}")
            return
        if self._cancelled:
            dest.unlink(missing_ok=True)
            self.failed.emit("已取消下载")
            return
        self.progress.emit(100)
        self.finished_download.emit(str(dest))
