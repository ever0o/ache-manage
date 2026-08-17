# -*- coding: utf-8 -*-
"""新建 / 编辑项目对话框。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QMessageBox,
    QTextEdit, QVBoxLayout,
)

from ..models import Project


class ProjectDialog(QDialog):

    def __init__(self, project: Project | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑项目" if project else "新建项目")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._name_edit = QLineEdit(project.name if project else "")
        self._name_edit.setPlaceholderText("如：ache-manager 开发")
        self._desc_edit = QTextEdit()
        self._desc_edit.setPlaceholderText("可选：项目简介")
        if project:
            self._desc_edit.setPlainText(project.description)
        self._desc_edit.setFixedHeight(90)
        form.addRow("项目名", self._name_edit)
        form.addRow("简介", self._desc_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_accept(self) -> None:
        if not self._name_edit.text().strip():
            QMessageBox.warning(self, "提示", "项目名不能为空")
            return
        self.accept()

    def get_data(self) -> dict:
        return {
            "name": self._name_edit.text().strip(),
            "description": self._desc_edit.toPlainText().strip(),
        }
