# -*- coding: utf-8 -*-
"""ache-manager 程序入口（团队协作版：MySQL 共享数据库 + 用户名密码登录）。

数据库连接信息只在 config.ini 中维护，软件内不提供配置界面；
连接失败时给出包含配置文件路径的明确提示后退出。
"""
from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app import backup, config, database, resource_path, services
from app.theme import apply_theme
from app.ui.login_dialog import LoginDialog
from app.ui.main_window import MainWindow
from app.version import APP_VERSION

ICON_PATH = resource_path("assets/icon.ico")


def _fatal(title: str, text: str) -> None:
    """阻断性错误提示：只显示信息，不提供任何在界面里改配置的入口。"""
    box = QMessageBox()
    box.setIcon(QMessageBox.Critical)
    box.setWindowTitle(title)
    box.setText(text)
    box.exec()


def _connect_database() -> bool:
    """按 config.ini 连接 MySQL；配置或连接有问题时提示后返回 False。"""
    try:
        database.init()
        return True
    except config.ConfigError as exc:
        _fatal("配置文件错误", f"{exc}\n\n请修正后重新启动软件。")
        return False
    except database.DatabaseUnavailable as exc:
        _fatal(
            "数据库连接失败",
            f"{exc}\n\n"
            f"请检查配置文件中的 [database] 段后重新启动：\n{config.config_path()}\n\n"
            "数据库连接信息只在该文件中维护，软件内不提供配置界面。",
        )
        return False


def _bootstrap() -> bool:
    """首次启动引导：团队库为空时按 config.ini [bootstrap] 自动创建管理员。"""
    try:
        admin = services.bootstrap_admin()
    except (services.BusinessError, config.ConfigError) as exc:
        _fatal(
            "初始管理员创建失败",
            f"{exc}\n\n请修正配置文件的 [bootstrap] 段：\n{config.config_path()}",
        )
        return False
    if admin is not None:
        QMessageBox.information(
            None, "首次启动",
            "检测到全新的团队数据库，已自动创建管理员账号：\n\n"
            f"　　登录用户名：{admin.username}\n"
            "　　初始密码：见配置文件 [bootstrap] 段的 password\n\n"
            "登录后会要求立即修改密码。",
        )
    return True


def _login() -> bool:
    """登录：填写用户名与密码；取消则返回 False。"""
    dlg = LoginDialog()
    if dlg.exec() != QDialog.Accepted:
        return False
    database.set_current_user_id(dlg.user_id())
    return True


def main() -> int:
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationVersion(APP_VERSION)
    if ICON_PATH.exists():
        qt_app.setWindowIcon(QIcon(str(ICON_PATH)))

    if not _connect_database():
        return 1
    # R5：应用名带公司名。setApplicationName 必须移到连库成功之后，
    # 否则拿不到公司名；连库失败路径保持通用文案（D12）。
    from app import repository
    qt_app.setApplicationName(repository.company_name() or "ache-manager")

    if not _bootstrap():
        return 1

    backup.auto_backup()
    apply_theme(qt_app, repository.get_setting("theme", "light"))

    # 登录 → 主窗口循环（2.0.4 测试反馈：支持退出登录换账户）。每轮一个
    # 事件循环；主窗口以「退出登录」方式结束时回到登录窗口，其余结束方式
    # （托盘退出、更新安装、登录取消）一律退出进程。
    while _login():
        window = MainWindow()
        window.show()
        qt_app.exec()
        if not window.logged_out:
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
