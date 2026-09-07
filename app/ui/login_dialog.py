# -*- coding: utf-8 -*-
"""登录对话框与密码设置对话框。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout,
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
    """登录窗口：填写用户名与密码登录。

    成员账号由管理员在「团队管理」中创建；全新团队库的管理员账号
    由 config.ini 的 [bootstrap] 段在首次启动时自动创建。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # R5：登录发生在 database.init() 之后，公司名可用（D12：连库失败路径除外）
        self.setWindowTitle(repository.app_title("登录"))
        self.setMinimumWidth(400)
        self._user_id: int | None = None

        layout = QVBoxLayout(self)
        tip = QLabel("请输入你的登录用户名和密码：")
        layout.addWidget(tip)

        form = QFormLayout()
        self._username_edit = QLineEdit()
        self._username_edit.setPlaceholderText("登录用户名")
        self._username_edit.returnPressed.connect(self._focus_password)
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.Password)
        self._password_edit.setPlaceholderText("登录密码")
        self._password_edit.returnPressed.connect(self._do_login)
        form.addRow("用户名", self._username_edit)
        form.addRow("密码", self._password_edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        login_btn = QPushButton("登录")
        login_btn.setObjectName("primaryButton")
        login_btn.setDefault(True)
        login_btn.clicked.connect(self._do_login)
        quit_btn = QPushButton("退出")
        quit_btn.clicked.connect(self.reject)
        row.addWidget(login_btn)
        row.addStretch(1)
        row.addWidget(quit_btn)
        layout.addLayout(row)

    # ---------- 内部 ----------

    def _focus_password(self) -> None:
        self._password_edit.setFocus()

    def _do_login(self) -> None:
        username = self._username_edit.text().strip()
        password = self._password_edit.text()
        if not username:
            QMessageBox.warning(self, "提示", "请输入用户名")
            return
        try:
            user = services.login(username, password)
        except services.PasswordNotSet:
            # 管理员新建的成员尚无密码：首次登录时由本人设置
            if not self._setup_first_password(username):
                return
            user = repository.find_user_by_username(username)
            if user is None:
                return
        except services.BusinessError as exc:
            QMessageBox.warning(self, "登录失败", str(exc))
            self._password_edit.clear()
            self._password_edit.setFocus()
            return

        # 引导创建的管理员首次登录必须改掉初始密码，取消则不放行
        if user.must_change_password and not self._force_change_password(user, password):
            return
        self._user_id = user.id
        self.accept()

    def _setup_first_password(self, username: str) -> bool:
        """账号尚无密码时引导本人设置；完成返回 True。"""
        user = repository.find_user_by_username(username)
        if user is None:
            return False
        dlg = PasswordDialog(f"为「{user.name}」设置登录密码", parent=self)
        if dlg.exec() != QDialog.Accepted:
            return False
        try:
            services.set_first_password(user.id, dlg.new_password())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return False
        return True

    def _force_change_password(self, user, old_password: str) -> bool:
        """强制修改初始密码；已登录验证过，无需重输原密码。"""
        QMessageBox.information(
            self, "首次登录",
            "当前使用的是配置文件中的初始密码，为保障团队数据安全，请先修改密码。")
        dlg = PasswordDialog(f"为「{user.name}」设置新登录密码", parent=self)
        if dlg.exec() != QDialog.Accepted:
            return False
        try:
            services.change_password(user.id, old_password, dlg.new_password())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return False
        return True

    # ---------- 对外 ----------

    def user_id(self) -> int | None:
        return self._user_id
