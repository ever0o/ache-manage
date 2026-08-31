# -*- coding: utf-8 -*-
"""ache-manager 程序入口（团队协作版：MySQL 共享数据库）。"""
from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog

from app import backup, database, resource_path
from app.theme import apply_theme
from app.ui.db_dialog import DBConfigDialog
from app.ui.login_dialog import LoginDialog
from app.ui.main_window import MainWindow
from app.version import APP_VERSION

ICON_PATH = resource_path("assets/icon.ico")


def _connect_database() -> bool:
    """连接 MySQL；失败或未配置时弹出配置对话框，取消则返回 False。"""
    while True:
        try:
            database.init()
            return True
        except database.DatabaseUnavailable as exc:
            dlg = DBConfigDialog(reason=str(exc))
            if dlg.exec() != QDialog.Accepted:
                return False
            database.save_config(dlg.get_config())


def _login() -> bool:
    """登录：选择成员档案并验证密码；取消则返回 False。"""
    dlg = LoginDialog()
    if dlg.exec() != QDialog.Accepted:
        return False
    database.set_current_user_id(dlg.user_id())
    return True


def main() -> int:
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("ache-manager")
    qt_app.setApplicationVersion(APP_VERSION)
    if ICON_PATH.exists():
        qt_app.setWindowIcon(QIcon(str(ICON_PATH)))

    if not _connect_database():
        return 0

    backup.auto_backup()

    if not _login():
        return 0

    from app import repository
    apply_theme(qt_app, repository.get_setting("theme", "light"))

    window = MainWindow()
    window.show()
    return qt_app.exec()


if __name__ == "__main__":
    sys.exit(main())
