# -*- coding: utf-8 -*-
"""MySQL 数据库连接配置对话框（首次启动 / 设置菜单入口）。"""
from __future__ import annotations

import pymysql

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QVBoxLayout,
)

from .. import database


class DBConfigDialog(QDialog):
    """填写并验证 MySQL 连接参数；保存后由调用方执行 database.init()。"""

    def __init__(self, reason: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("数据库连接配置")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        tip = QLabel(
            "团队协作版使用共享 MySQL 数据库：全体成员连接同一个库即可实时共享数据。"
            "请与团队管理员确认连接信息。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        if reason:
            err = QLabel(f"上次连接失败：{reason}")
            err.setWordWrap(True)
            err.setStyleSheet("color: #e53935;")
            layout.addWidget(err)

        cfg = database.load_config()
        form = QFormLayout()
        self._host_edit = QLineEdit(str(cfg.get("host", "")))
        self._host_edit.setPlaceholderText("如 192.168.1.10 或 db.team.local")
        self._port_edit = QLineEdit(str(cfg.get("port", 3306)))
        self._user_edit = QLineEdit(str(cfg.get("user", "")))
        self._password_edit = QLineEdit(str(cfg.get("password", "")))
        self._password_edit.setEchoMode(QLineEdit.Password)
        self._database_edit = QLineEdit(str(cfg.get("database", "")))
        self._database_edit.setPlaceholderText("如 ache_manager（不存在时自动创建）")
        form.addRow("主机地址", self._host_edit)
        form.addRow("端口", self._port_edit)
        form.addRow("用户名", self._user_edit)
        form.addRow("密码", self._password_edit)
        form.addRow("数据库名", self._database_edit)
        layout.addLayout(form)

        test_btn = QPushButton("测试连接")
        test_btn.clicked.connect(self._test_connection)
        layout.addWidget(test_btn)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存并连接")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ---------- 内部 ----------

    def _collect(self) -> dict:
        cfg = database.load_config()  # 保留 current_user_id 等本机设置
        try:
            port = int(self._port_edit.text().strip() or 3306)
        except ValueError:
            port = 3306
        cfg.update({
            "host": self._host_edit.text().strip(),
            "port": port,
            "user": self._user_edit.text().strip(),
            "password": self._password_edit.text(),
            "database": self._database_edit.text().strip(),
        })
        return cfg

    def _validate(self) -> bool:
        cfg = self._collect()
        if not cfg["host"] or not cfg["user"] or not cfg["database"]:
            QMessageBox.warning(self, "提示", "主机地址、用户名、数据库名不能为空")
            return False
        return True

    def _test_connection(self) -> None:
        if not self._validate():
            return
        cfg = self._collect()
        try:
            conn = pymysql.connect(
                host=cfg["host"], port=cfg["port"], user=cfg["user"],
                password=cfg["password"], database=cfg["database"],
                charset="utf8mb4", connect_timeout=10,
            )
            conn.close()
            QMessageBox.information(self, "测试连接", "连接成功")
        except pymysql.err.OperationalError as exc:
            code = exc.args[0] if exc.args else None
            if code == 1049:
                QMessageBox.information(
                    self, "测试连接",
                    "认证通过，数据库尚不存在（首次连接时将自动创建）")
            else:
                QMessageBox.warning(self, "测试连接", f"连接失败：{exc}")
        except pymysql.MySQLError as exc:
            QMessageBox.warning(self, "测试连接", f"连接失败：{exc}")

    def _validate_accept(self) -> None:
        if self._validate():
            self.accept()

    # ---------- 对外 ----------

    def get_config(self) -> dict:
        return self._collect()
