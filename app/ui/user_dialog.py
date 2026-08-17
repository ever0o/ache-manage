# -*- coding: utf-8 -*-
"""用户初始化向导 / 用户信息编辑对话框。"""
from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from .. import database
from ..models import User

AVATAR_DIR = database.APP_DIR / "avatars"


class UserDialog(QDialog):
    """首次启动的初始化向导，也用于后续编辑资料。"""

    def __init__(self, user: User | None = None, first_run: bool = False, parent=None):
        super().__init__(parent)
        self._user = user
        self._avatar_path = user.avatar_path if user else ""
        self.setWindowTitle("欢迎使用 ache-manager" if first_run else "编辑资料")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        if first_run:
            tip = QLabel("首次使用，请先初始化你的个人信息（仅保存在本机）。")
            tip.setWordWrap(True)
            layout.addWidget(tip)

        # 头像
        avatar_row = QHBoxLayout()
        self._avatar_label = QLabel()
        self._avatar_label.setFixedSize(72, 72)
        self._avatar_label.setAlignment(Qt.AlignCenter)
        self._avatar_label.setObjectName("avatarPreview")
        self._refresh_avatar_preview()
        choose_btn = QPushButton("选择头像…")
        choose_btn.clicked.connect(self._choose_avatar)
        avatar_row.addWidget(self._avatar_label)
        avatar_row.addWidget(choose_btn)
        avatar_row.addStretch(1)
        layout.addLayout(avatar_row)

        form = QFormLayout()
        self._name_edit = QLineEdit(user.name if user else "")
        self._name_edit.setPlaceholderText("必填")
        self._title_edit = QLineEdit(user.title if user else "")
        self._title_edit.setPlaceholderText("可选，如：产品经理 / 开发工程师")
        form.addRow("姓名 / 昵称", self._name_edit)
        form.addRow("职位 / 角色", self._title_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
            if not first_run else QDialogButtonBox.Ok
        )
        buttons.button(QDialogButtonBox.Ok).setText("完成")
        if not first_run:
            buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ---------- 内部 ----------

    def _choose_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择头像图片", "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if not path:
            return
        AVATAR_DIR.mkdir(parents=True, exist_ok=True)
        src = Path(path)
        target = AVATAR_DIR / f"avatar{src.suffix.lower()}"
        try:
            shutil.copy2(src, target)
        except OSError as exc:
            QMessageBox.warning(self, "提示", f"头像复制失败：{exc}")
            return
        self._avatar_path = str(target)
        self._refresh_avatar_preview()

    def _refresh_avatar_preview(self) -> None:
        if self._avatar_path and Path(self._avatar_path).exists():
            pix = QPixmap(self._avatar_path).scaled(
                72, 72, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            self._avatar_label.setPixmap(pix)
        else:
            self._avatar_label.setText("无头像")

    def _validate_accept(self) -> None:
        if not self._name_edit.text().strip():
            QMessageBox.warning(self, "提示", "姓名不能为空")
            return
        self.accept()

    # ---------- 对外 ----------

    def get_data(self) -> dict:
        return {
            "name": self._name_edit.text().strip(),
            "title": self._title_edit.text().strip(),
            "avatar_path": self._avatar_path,
        }
