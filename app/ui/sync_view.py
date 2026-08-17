# -*- coding: utf-8 -*-
"""同步管理页：维护 Git 同步配置，执行快照导出/导入与拉取/推送。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

from .. import sync


class SyncView(QWidget):
    """导航栏「同步管理」页面。"""

    data_changed = Signal()  # 合并导入导致数据变化后触发

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        heading = QLabel("同步管理")
        heading.setObjectName("pageHeading")
        layout.addWidget(heading)
        tip = QLabel(
            "数据以 JSON 快照形式通过 Git 同步：在多台设备上配置同一个私有远程仓库，"
            "通过「提交并推送」上传本机改动、「拉取并合并」吸收其他设备的改动。"
        )
        tip.setWordWrap(True)
        tip.setObjectName("pageTip")
        layout.addWidget(tip)

        layout.addWidget(self._build_config_group())
        layout.addWidget(self._build_ops_group())
        layout.addWidget(self._build_log_group(), 1)

        self._cfg = sync.load_config()
        self._fill_ui()
        self.refresh_status()

    # ---------- 构建 ----------

    def _build_config_group(self) -> QGroupBox:
        group = QGroupBox("同步配置")
        form = QFormLayout(group)
        form.setLabelAlignment(Qt.AlignRight)

        dir_row = QHBoxLayout()
        self._repo_dir_edit = QLineEdit()
        self._repo_dir_edit.setPlaceholderText("本地同步仓库目录")
        browse_btn = QPushButton("浏览…")
        browse_btn.clicked.connect(self._browse_dir)
        dir_row.addWidget(self._repo_dir_edit, 1)
        dir_row.addWidget(browse_btn)
        form.addRow("本地同步目录", dir_row)

        self._remote_edit = QLineEdit()
        self._remote_edit.setPlaceholderText(
            "git@github.com:user/repo.git 或 https://…（建议使用私有仓库）")
        form.addRow("远程仓库地址", self._remote_edit)

        self._branch_edit = QLineEdit("main")
        form.addRow("分支", self._branch_edit)

        self._user_name_edit = QLineEdit()
        form.addRow("提交身份（姓名）", self._user_name_edit)
        self._user_email_edit = QLineEdit()
        form.addRow("提交身份（邮箱）", self._user_email_edit)

        save_btn = QPushButton("保存配置")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self._save_cfg)
        form.addRow("", save_btn)
        return group

    def _build_ops_group(self) -> QGroupBox:
        group = QGroupBox("同步操作")
        layout = QVBoxLayout(group)

        btn_row = QHBoxLayout()
        self._init_btn = QPushButton("初始化仓库")
        self._init_btn.clicked.connect(self._on_init_repo)
        self._down_btn = QPushButton("拉取并合并")
        self._down_btn.clicked.connect(self._on_sync_down)
        self._up_btn = QPushButton("提交并推送")
        self._up_btn.setObjectName("primaryButton")
        self._up_btn.clicked.connect(self._on_sync_up)
        self._export_btn = QPushButton("仅导出快照")
        self._export_btn.clicked.connect(self._on_export)
        self._import_btn = QPushButton("仅导入快照")
        self._import_btn.clicked.connect(self._on_import)
        for btn in (self._init_btn, self._down_btn, self._up_btn,
                    self._export_btn, self._import_btn):
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self._status_label = QLabel("")
        self._status_label.setObjectName("syncStatus")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)
        return group

    def _build_log_group(self) -> QGroupBox:
        group = QGroupBox("运行日志")
        layout = QVBoxLayout(group)
        self._log_edit = QTextEdit()
        self._log_edit.setReadOnly(True)
        self._log_edit.setObjectName("syncLog")
        layout.addWidget(self._log_edit)
        return group

    # ---------- 配置读写 ----------

    def _fill_ui(self) -> None:
        cfg = self._cfg
        self._repo_dir_edit.setText(cfg.get("repo_dir", ""))
        self._remote_edit.setText(cfg.get("remote_url", ""))
        self._branch_edit.setText(cfg.get("branch") or "main")
        self._user_name_edit.setText(cfg.get("user_name", ""))
        self._user_email_edit.setText(cfg.get("user_email", ""))

    def _collect_cfg(self) -> dict:
        self._cfg.update({
            "repo_dir": self._repo_dir_edit.text().strip(),
            "remote_url": self._remote_edit.text().strip(),
            "branch": self._branch_edit.text().strip() or "main",
            "user_name": self._user_name_edit.text().strip(),
            "user_email": self._user_email_edit.text().strip(),
        })
        return self._cfg

    def _save_cfg(self) -> None:
        sync.save_config(self._collect_cfg())
        self._log("配置已保存")
        self.refresh_status()

    def _browse_dir(self) -> None:
        start = self._repo_dir_edit.text().strip() or str(sync.database.APP_DIR)
        chosen = QFileDialog.getExistingDirectory(self, "选择同步目录", start)
        if chosen:
            self._repo_dir_edit.setText(chosen)

    # ---------- 操作 ----------

    def _check_git(self) -> bool:
        if not sync.git_available():
            self._log("未检测到 git 命令，请先安装 Git 并确保在 PATH 中")
            return False
        return True

    def _on_init_repo(self) -> None:
        if not self._check_git():
            return
        cfg = self._collect_cfg()
        sync.save_config(cfg)
        err = sync.init_repo(cfg)
        self._log(f"仓库初始化{'' if not err else '失败'}：{err or '完成'}")
        self.refresh_status()

    def _on_sync_down(self) -> None:
        if not self._check_git():
            return
        cfg = self._collect_cfg()
        sync.save_config(cfg)
        if not sync.repo_initialized(cfg):
            self._log("请先初始化本地同步仓库")
            return
        logs, changed = sync.sync_down(cfg)
        self._log("\n".join(logs) + ("\n本机数据已更新" if changed else "\n本机数据无变化"))
        sync.save_config(cfg)
        self.refresh_status()
        if changed:
            self.data_changed.emit()

    def _on_sync_up(self) -> None:
        if not self._check_git():
            return
        cfg = self._collect_cfg()
        sync.save_config(cfg)
        if not sync.repo_initialized(cfg):
            self._log("请先初始化本地同步仓库")
            return
        logs = sync.sync_up(cfg)
        self._log("\n".join(logs))
        sync.save_config(cfg)
        self.refresh_status()

    def _on_export(self) -> None:
        if not self._check_git():
            return
        cfg = self._collect_cfg()
        sync.save_config(cfg)
        if not sync.repo_initialized(cfg):
            self._log("请先初始化本地同步仓库")
            return
        err = sync.export_snapshot(cfg)
        self._log(f"[快照] {err or '已提交'}")

    def _on_import(self) -> None:
        cfg = self._collect_cfg()
        err, stats = sync.import_snapshot(cfg)
        if err:
            self._log(f"[导入] {err}")
            return
        changed = False
        lines = []
        for table, desc in stats.items():
            lines.append(f"[导入] {table}: {desc}")
            if "跳过" not in desc and not desc.startswith("新增 0，更新 0"):
                changed = True
        self._log("\n".join(lines) + ("\n本机数据已更新" if changed else "\n本机数据无变化"))
        if changed:
            self.data_changed.emit()

    # ---------- 展示 ----------

    def _log(self, text: str) -> None:
        self._log_edit.append(text)

    def refresh_status(self) -> None:
        cfg = self._cfg
        parts = []
        if not sync.git_available():
            parts.append("⚠ 未检测到 git")
        elif sync.repo_initialized(cfg):
            parts.append("本地仓库已初始化")
        else:
            parts.append("本地仓库未初始化")
        parts.append("已配置远程仓库" if cfg.get("remote_url") else "未配置远程仓库")
        parts.append(f"上次同步：{cfg.get('last_sync_at') or '从未'}")
        self._status_label.setText("  |  ".join(parts))
