# -*- coding: utf-8 -*-
"""登录对话框与密码设置对话框。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QVBoxLayout,
)

from .. import repository, services


class PasswordDialog(QDialog):
    """设置 / 修改密码。require_old=True 时先验证原密码（本人改密）。"""

    def __init__(self, title: str, require_old: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(360)
        self._require_old = require_old

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._old_edit: QLineEdit | None = None
        if require_old:
            self._old_edit = QLineEdit()
            self._old_edit.setEchoMode(QLineEdit.Password)
            form.addRow("原密码", self._old_edit)
        self._new_edit = QLineEdit()
        self._new_edit.setEchoMode(QLineEdit.Password)
        self._new_edit.setPlaceholderText("至少 6 位")
        self._confirm_edit = QLineEdit()
        self._confirm_edit.setEchoMode(QLineEdit.Password)
        form.addRow("新密码", self._new_edit)
        form.addRow("确认新密码", self._confirm_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self) -> None:
        new = self._new_edit.text()
        if new != self._confirm_edit.text():
            QMessageBox.warning(self, "提示", "两次输入的新密码不一致")
            return
        try:
            services._check_password_strength(new)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        self.accept()

    def old_password(self) -> str:
        return self._old_edit.text() if self._old_edit else ""

    def new_password(self) -> str:
        return self._new_edit.text()


class LoginDialog(QDialog):
    """登录窗口：选择成员 + 输入密码；无成员时进入首次初始化流程。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("登录 - ache-manager")
        self.setMinimumWidth(420)
        self._members = repository.list_users()
        self._user_id: int | None = None

        layout = QVBoxLayout(self)
        if self._members:
            self._build_login_form(layout)
        else:
            self._build_first_setup_form(layout)

    # ---------- 界面 ----------

    def _build_login_form(self, layout: QVBoxLayout) -> None:
        tip = QLabel("请选择你的成员档案并输入密码：")
        layout.addWidget(tip)
        self._list = QListWidget()
        for m in self._members:
            text = f"{m.name}（{m.title}）" if m.title else m.name
            if m.role_name:
                text += f"　[{m.role_name}]"
            self._list.addItem(text)
        self._list.setCurrentRow(0)
        self._list.itemDoubleClicked.connect(lambda *_: self._do_login())
        layout.addWidget(self._list)

        form = QFormLayout()
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.Password)
        self._password_edit.returnPressed.connect(self._do_login)
        form.addRow("密码", self._password_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        login_btn = QPushButton("登录")
        login_btn.setObjectName("primaryButton")
        login_btn.clicked.connect(self._do_login)
        quit_btn = QPushButton("退出")
        quit_btn.clicked.connect(self.reject)
        row.addWidget(login_btn)
        row.addStretch(1)
        row.addWidget(quit_btn)
        layout.addLayout(row)

    def _build_first_setup_form(self, layout: QVBoxLayout) -> None:
        tip = QLabel(
            "团队数据库中还没有成员。请创建你的档案并设置登录密码"
            "（第一位成员自动成为管理员）。")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        form = QFormLayout()
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("必填")
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("可选，如：产品经理 / 开发工程师")
        self._first_pwd = QLineEdit()
        self._first_pwd.setEchoMode(QLineEdit.Password)
        self._first_pwd.setPlaceholderText("至少 6 位")
        self._first_pwd2 = QLineEdit()
        self._first_pwd2.setEchoMode(QLineEdit.Password)
        form.addRow("姓名 / 昵称", self._name_edit)
        form.addRow("职位", self._title_edit)
        form.addRow("登录密码", self._first_pwd)
        form.addRow("确认密码", self._first_pwd2)
        layout.addLayout(form)

        row = QHBoxLayout()
        create_btn = QPushButton("创建并登录")
        create_btn.setObjectName("primaryButton")
        create_btn.clicked.connect(self._do_first_setup)
        quit_btn = QPushButton("退出")
        quit_btn.clicked.connect(self.reject)
        row.addWidget(create_btn)
        row.addStretch(1)
        row.addWidget(quit_btn)
        layout.addLayout(row)

    # ---------- 动作 ----------

    def _selected_member(self):
        row = self._list.currentRow()
        if 0 <= row < len(self._members):
            return self._members[row]
        return None

    def _do_login(self) -> None:
        member = self._selected_member()
        if member is None:
            QMessageBox.warning(self, "提示", "请先选择一个成员")
            return
        try:
            services.login(member.id, self._password_edit.text())
        except services.PasswordNotSet:
            # 旧版本迁移来的成员尚无密码：首次登录时设置
            dlg = PasswordDialog(f"为「{member.name}」设置登录密码", parent=self)
            if dlg.exec() != QDialog.Accepted:
                return
            services.set_first_password(member.id, dlg.new_password())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "登录失败", str(exc))
            return
        self._user_id = member.id
        self.accept()

    def _do_first_setup(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "姓名不能为空")
            return
        if self._first_pwd.text() != self._first_pwd2.text():
            QMessageBox.warning(self, "提示", "两次输入的密码不一致")
            return
        try:
            services._check_password_strength(self._first_pwd.text())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        # 第一位成员自动授予管理员角色（与 main.py 逻辑一致）
        admin_role = next((r for r in repository.list_roles() if r.is_admin), None)
        user = repository.create_user(
            name, self._title_edit.text().strip(), "",
            role_id=admin_role.id if admin_role else None)
        repository.set_password(user.id, services.hash_password(self._first_pwd.text()))
        self._user_id = user.id
        self.accept()

    # ---------- 对外 ----------

    def user_id(self) -> int | None:
        return self._user_id
