# -*- coding: utf-8 -*-
"""成员账号视图（组织管理「成员账号」页签，7.2）：全局成员管理，仅管理员可增删改。

成员列表按 6.3 隔离（2.0.4 起走唯一入口 auth.visible_users）：平台/公司
管理员可见全部；其余成员仅见自己所属团队的成员并集。原「角色管理」按钮
已迁至组织管理「角色权限」页签（D14 分区）。
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import auth, database, repository, services
from .login_dialog import PasswordDialog
from .user_dialog import UserDialog


class TeamView(QWidget):
    """成员账号管理：管理员可增删改成员，普通成员只读（列表按 6.3 隔离）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        bar = QFrame()
        bar.setObjectName("projectBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(8, 6, 8, 6)

        self._hint = QLabel()
        self._hint.setObjectName("subtleLabel")
        bar_layout.addWidget(self._hint)
        bar_layout.addStretch(1)

        self._add_btn = QPushButton("新增成员")
        self._add_btn.setObjectName("primaryButton")
        self._add_btn.clicked.connect(self._add_member)
        self._edit_btn = QPushButton("编辑成员")
        self._edit_btn.clicked.connect(self._edit_member)
        self._delete_btn = QPushButton("删除成员")
        self._delete_btn.clicked.connect(self._delete_member)
        self._pwd_btn = QPushButton("重置密码")
        self._pwd_btn.clicked.connect(self._reset_password)
        for btn in (self._add_btn, self._edit_btn, self._delete_btn, self._pwd_btn):
            bar_layout.addWidget(btn)
        layout.addWidget(bar)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["姓名", "登录用户名", "职位", "角色", "加入时间"])
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self._table.itemDoubleClicked.connect(lambda *_: self._edit_member())
        layout.addWidget(self._table, 1)

        self._users: list = []

    # ---------- 对外 ----------

    def refresh(self) -> None:
        # 按权限点分权（6.4）：org.member.manage 管成员；平台角色管理已迁至
        # 组织管理「角色权限」页签（D14 分区）。
        ctx = auth.context()
        member_manage = ctx.has("org.member.manage")
        for btn in (self._add_btn, self._edit_btn, self._delete_btn, self._pwd_btn):
            btn.setEnabled(member_manage)
        if member_manage:
            self._hint.setText("管理员可新增、编辑、删除成员；角色管理见「角色权限」页签。")
        else:
            self._hint.setText("您没有成员账号管理权限，仅可查看成员名单。")
        self._users = auth.visible_users(ctx)
        self._fill_table()

    def _fill_table(self) -> None:
        """填充成员表格（含「（我）」标记、平台角色与加入时间列）。"""
        current_id = database.current_user_id()
        self._table.setRowCount(len(self._users))
        for row, user in enumerate(self._users):
            name = user.name + ("（我）" if user.id == current_id else "")
            self._table.setItem(row, 0, QTableWidgetItem(name))
            self._table.setItem(row, 1, QTableWidgetItem(user.username or "—"))
            self._table.setItem(row, 2, QTableWidgetItem(user.title))
            self._table.setItem(row, 3, QTableWidgetItem(user.role_name or "—"))
            self._table.setItem(row, 4, QTableWidgetItem(user.created_at[:10]))
        if self._users:
            self._table.selectRow(0)

    # ---------- 内部 ----------

    def _selected_user(self):
        row = self._table.currentRow()
        if 0 <= row < len(self._users):
            return self._users[row]
        return None

    def _add_member(self) -> None:
        dlg = UserDialog(with_role=True, parent=self)
        dlg.setWindowTitle("新增成员")
        if dlg.exec() != UserDialog.Accepted:
            return
        data = dlg.get_data()
        try:
            services.create_member(
                data["name"], data["title"], data["avatar_path"],
                role_id=data.get("role_id"), username=data.get("username"),
            )
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _edit_member(self) -> None:
        user = self._selected_user()
        if user is None:
            QMessageBox.information(self, "提示", "请先选择一个成员")
            return
        dlg = UserDialog(user, with_role=True, parent=self)
        dlg.setWindowTitle("编辑成员")
        if dlg.exec() != UserDialog.Accepted:
            return
        data = dlg.get_data()
        try:
            services.update_member(
                user.id, data["name"], data["title"], data["avatar_path"],
                role_id=data.get("role_id"),
                username=data.get("username", repository._KEEP),
            )
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _delete_member(self) -> None:
        user = self._selected_user()
        if user is None:
            QMessageBox.information(self, "提示", "请先选择一个成员")
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除成员「{user.name}」的档案？其创建/指派/操作记录会保留但不再显示姓名。")
        if answer != QMessageBox.Yes:
            return
        try:
            services.delete_member(user.id)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.refresh()

    def _reset_password(self) -> None:
        """管理员重置选中成员的登录密码。"""
        user = self._selected_user()
        if user is None:
            QMessageBox.information(self, "提示", "请先选择一个成员")
            return
        dlg = PasswordDialog(f"重置「{user.name}」的登录密码", parent=self)
        if dlg.exec() != PasswordDialog.Accepted:
            return
        try:
            services.reset_password(user.id, dlg.new_password())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        QMessageBox.information(self, "重置密码", "密码已重置，请告知该成员新密码")
