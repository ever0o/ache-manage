# -*- coding: utf-8 -*-
"""ache-manager 程序入口。"""
from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog

from app import backup, database, repository, resource_path
from app.theme import apply_theme
from app.ui.main_window import MainWindow
from app.ui.user_dialog import UserDialog
from app.version import APP_VERSION

ICON_PATH = resource_path("assets/icon.ico")


def main() -> int:
    database.init()
    backup.auto_backup()

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("ache-manager")
    qt_app.setApplicationVersion(APP_VERSION)
    if ICON_PATH.exists():
        qt_app.setWindowIcon(QIcon(str(ICON_PATH)))
    apply_theme(qt_app, repository.get_setting("theme", "light"))

    # 首次启动：用户初始化向导
    if repository.get_user() is None:
        dlg = UserDialog(first_run=True)
        if dlg.exec() != QDialog.Accepted:
            return 0
        data = dlg.get_data()
        repository.create_user(data["name"], data["title"], data["avatar_path"])

    window = MainWindow()
    window.show()
    return qt_app.exec()


if __name__ == "__main__":
    sys.exit(main())
