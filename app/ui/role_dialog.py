# -*- coding: utf-8 -*-
"""角色管理对话框：管理员新增 / 重命名 / 删除自定义角色。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QVBoxLayout,
)

from .. import repository, services


class RoleDialog(QDialog):
    """团队角色管理。内置「管理员」角色置顶显示且不可改名 / 删除。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("角色管理")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        tip = QLabel("管理员角色为内置角色，不可删除；其余角色可自由增删改。")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(lambda *_: self._update_buttons())
        layout.addWidget(self._list)

        # 新增角色
        add_row = QHBoxLayout()
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("输入新角色名，如：测试 / 前端开发")
        self._name_edit.returnPressed.connect(self._add_role)
        add_btn = QPushButton("新增角色")
        add_btn.clicked.connect(self._add_role)
        add_row.addWidget(self._name_edit)
        add_row.addWidget(add_btn)
        layout.addLayout(add_row)

        # 重命名 / 删除
        op_row = QHBoxLayout()
        self._rename_btn = QPushButton("重命名")
        self._rename_btn.clicked.connect(self._rename_role)
        self._delete_btn = QPushButton("删除角色")
        self._delete_btn.clicked.connect(self._delete_role)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        op_row.addWidget(self._rename_btn)
        op_row.addWidget(self._delete_btn)
        op_row.addStretch(1)
        op_row.addWidget(close_btn)
        layout.addLayout(op_row)

        self._reload()

    # ---------- 内部 ----------

    def _reload(self) -> None:
        self._roles = repository.list_roles()
        self._list.blockSignals(True)
        self._list.clear()
        for r in self._roles:
            suffix = "（内置）" if r.is_admin else ""
            members = repository.count_role_users(r.id)
            self._list.addItem(f"{r.name}{suffix}　{members} 名成员")
        self._list.blockSignals(False)
        if self._roles:
            self._list.setCurrentRow(0)
        self._update_buttons()

    def _update_buttons(self) -> None:
        row = self._list.currentRow()
        selected = self._roles[row] if 0 <= row < len(self._roles) else None
        editable = selected is not None and not selected.is_admin
        self._rename_btn.setEnabled(editable)
        self._delete_btn.setEnabled(editable)

    def _selected_role(self):
        row = self._list.currentRow()
        if 0 <= row < len(self._roles):
            return self._roles[row]
        return None

    def _add_role(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "请输入角色名")
            return
        try:
            services.create_role(name)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self._name_edit.clear()
        self._reload()

    def _rename_role(self) -> None:
        role = self._selected_role()
        if role is None or role.is_admin:
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(
            self, "重命名角色", "角色名：", text=role.name)
        if not ok:
            return
        try:
            services.rename_role(role.id, name.strip())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self._reload()

    def _delete_role(self) -> None:
        role = self._selected_role()
        if role is None or role.is_admin:
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除角色「{role.name}」？该角色下的成员将变为未设置角色。")
        if answer != QMessageBox.Yes:
            return
        try:
            services.delete_role(role.id)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self._reload()
