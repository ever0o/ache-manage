# -*- coding: utf-8 -*-
"""新建 / 编辑项目对话框；管理员可在此分配项目成员（仅被分配者可见项目）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QTextEdit, QVBoxLayout,
)

from .. import database, repository
from ..models import Project


class ProjectDialog(QDialog):

    def __init__(self, project: Project | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑项目" if project else "新建项目")
        self.setMinimumWidth(420)
        self._is_admin = repository.is_admin(database.current_user_id())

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

        # 项目成员分配（仅管理员可见此区域）：
        # 未勾选的成员看不到该项目及其工作项；管理员不受此限制。
        self._member_list: QListWidget | None = None
        if self._is_admin:
            assigned = set(
                repository.list_project_members(project.id) if project else []
            )
            hint = QLabel("项目成员（仅被分配的成员能看到该项目及其工作项）")
            hint.setObjectName("cardMeta")
            layout.addWidget(hint)
            self._member_list = QListWidget()
            self._member_list.setFixedHeight(110)
            current_id = database.current_user_id()
            for user in repository.list_users():
                item = QListWidgetItem(
                    user.name + ("（我）" if user.id == current_id else ""))
                item.setData(Qt.UserRole, user.id)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                # 编辑时按已分配勾选；新建时默认勾选当前成员
                checked = user.id in assigned or (
                    project is None and user.id == current_id)
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
                self._member_list.addItem(item)
            layout.addWidget(self._member_list)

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

    def member_ids(self) -> list[int] | None:
        """管理员返回勾选的成员 id 列表；非管理员返回 None（不改动名单）。"""
        if self._member_list is None:
            return None
        return [
            self._member_list.item(i).data(Qt.UserRole)
            for i in range(self._member_list.count())
            if self._member_list.item(i).checkState() == Qt.Checked
        ]
