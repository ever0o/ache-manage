# -*- coding: utf-8 -*-
"""平台角色管理面板（D14）：组织管理「角色权限」页签的平台角色区。

2.0.1/2.0.2 时代这里是 RoleDialog 独立对话框（由 team_view 的「角色管理」按钮
唤起）；2.0.3 起角色管理迁入组织管理第四页签「角色权限」，同页签内上下分区
（D14）——上区为本团队角色（org_view.RoleTab），下区为本面板（平台角色），
平台角色区仅平台管理员可见。
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from .. import repository, services


class PlatformRolePanel(QWidget):
    """平台角色（roles 表）管理：内置管理员角色不可删，其余可自由增删改。

    平台角色是全局身份（is_admin / is_company_admin 标记的载体），与团队角色
    （team_roles 表）分属两套对象，权限点分别为 org.platform_role.manage 与
    org.role.manage（5.4 分权注）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        tip = QLabel("平台角色为全局身份标识（管理员 / 公司管理员的来源），仅平台管理员可管理；"
                     "团队内的角色请在上方「团队角色区」维护。")
        tip.setObjectName("cardMeta")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(lambda *_: self._update_buttons())
        layout.addWidget(self._list, 1)

        # 新增角色
        add_row = QHBoxLayout()
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("输入新角色名，如：测试 / 前端开发")
        self._name_edit.returnPressed.connect(self._add_role)
        add_btn = QPushButton("新增角色")
        add_btn.clicked.connect(self._add_role)
        add_row.addWidget(self._name_edit, 1)
        add_row.addWidget(add_btn)
        layout.addLayout(add_row)

        # 重命名 / 删除
        op_row = QHBoxLayout()
        self._rename_btn = QPushButton("重命名")
        self._rename_btn.clicked.connect(self._rename_role)
        self._delete_btn = QPushButton("删除角色")
        self._delete_btn.clicked.connect(self._delete_role)
        op_row.addWidget(self._rename_btn)
        op_row.addWidget(self._delete_btn)
        op_row.addStretch(1)
        layout.addLayout(op_row)

        self._roles: list = []
        self.reload()

    # ---------- 对外 ----------

    def reload(self) -> None:
        self._roles = repository.list_roles()
        self._list.blockSignals(True)
        self._list.clear()
        for r in self._roles:
            suffix = "（内置，不可删除）" if r.is_admin else ""
            members = repository.count_role_users(r.id)
            self._list.addItem(f"{r.name}{suffix}　{members} 名成员")
        self._list.blockSignals(False)
        if self._roles:
            self._list.setCurrentRow(0)
        self._update_buttons()

    # ---------- 内部 ----------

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
        self.reload()

    def _rename_role(self) -> None:
        role = self._selected_role()
        if role is None or role.is_admin:
            return
        name, ok = QInputDialog.getText(
            self, "重命名角色", "角色名：", text=role.name)
        if not ok:
            return
        try:
            services.rename_role(role.id, name.strip())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.reload()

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
        self.reload()
