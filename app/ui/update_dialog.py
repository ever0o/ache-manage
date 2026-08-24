# -*- coding: utf-8 -*-
"""更新对话框：展示更新内容并确认，随后后台静默下载。"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QVBoxLayout,
)

from .. import updater
from ..version import APP_VERSION, is_frozen


class UpdateDialog(QDialog):
    """确认阶段展示更新日志；确认后切换为下载进度。

    exec() 返回 SKIP_CODE 表示用户选择跳过此版本；
    下载完成时发出 install_requested（安装包路径）。
    """

    SKIP_CODE = 2

    install_requested = Signal(str)

    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("软件更新")
        self.setMinimumWidth(480)
        self._info = info
        self._worker: updater.DownloadWorker | None = None

        layout = QVBoxLayout(self)

        title = QLabel(f"发现新版本 v{info['version']}（当前版本 v{APP_VERSION}）")
        title.setObjectName("timelineTitle")
        layout.addWidget(title)
        layout.addWidget(QLabel("更新内容："))

        log = QPlainTextEdit()
        log.setReadOnly(True)
        log.setPlainText(info.get("changelog") or "（无更新说明）")
        log.setMinimumHeight(160)
        layout.addWidget(log)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)
        self._status = QLabel("")
        layout.addWidget(self._status)

        row = QHBoxLayout()
        row.addStretch(1)
        self._confirm_btn = QPushButton("确认更新")
        self._confirm_btn.setObjectName("primaryButton")
        self._confirm_btn.clicked.connect(self._start_download)
        self._skip_btn = QPushButton("跳过此版本")
        self._skip_btn.clicked.connect(lambda: self.done(self.SKIP_CODE))
        self._cancel_btn = QPushButton("取消")
        self._cancel_btn.clicked.connect(self._on_cancel)
        row.addWidget(self._confirm_btn)
        row.addWidget(self._skip_btn)
        row.addWidget(self._cancel_btn)
        layout.addLayout(row)

    # ---------- 下载 ----------

    def _start_download(self) -> None:
        if not is_frozen():
            self._status.setText("开发环境不支持在线更新，请安装正式版后再试")
            return
        if not self._info.get("download_url"):
            self._status.setText("该版本未提供对应平台的安装包，请到发布页手动下载")
            return
        self._confirm_btn.setEnabled(False)
        self._skip_btn.setEnabled(False)
        self._cancel_btn.setText("取消下载")
        self._progress.setVisible(True)
        self._status.setText("正在后台下载新版本…")

        self._worker = updater.DownloadWorker(self._info["download_url"], self)
        self._worker.progress.connect(self._progress.setValue)
        self._worker.finished_download.connect(self._on_downloaded)
        self._worker.failed.connect(self._on_download_failed)
        self._worker.start()

    def _on_downloaded(self, path: str) -> None:
        self._progress.setValue(100)
        self._status.setText("下载完成，即将退出并安装…")
        self.install_requested.emit(path)
        self.accept()

    def _on_download_failed(self, message: str) -> None:
        self._progress.setVisible(False)
        self._status.setText(message)
        self._confirm_btn.setEnabled(True)
        self._skip_btn.setEnabled(True)
        self._cancel_btn.setText("取消")
        self._worker = None

    def _on_cancel(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._status.setText("正在取消下载…")
            self._cancel_btn.setEnabled(False)
        else:
            self.reject()

    def reject(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        super().reject()
