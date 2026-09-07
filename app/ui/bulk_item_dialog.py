# -*- coding: utf-8 -*-
"""批量新增工作项对话框：多行标题，一行创建一个。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QMessageBox, QTextEdit, QVBoxLayout,
)

from ..models import (
    DEFAULT_STATUS, PRIORITY_LABELS, PRIORITY_ORDER, TYPE_LABELS, TYPE_ORDER,
)
from .. import auth, repository


class BulkItemDialog(QDialog):

    def __init__(self, default_type: str = "requirement", parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量新建工作项")
        self.setMinimumSize(520, 460)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        self._type_combo = QComboBox()
        for t in TYPE_ORDER:
            self._type_combo.addItem(TYPE_LABELS[t], t)
        self._type_combo.setCurrentIndex(TYPE_ORDER.index(default_type))
        form.addRow("类型", self._type_combo)

        self._priority_combo = QComboBox()
        for p in PRIORITY_ORDER:
            self._priority_combo.addItem(PRIORITY_LABELS[p], p)
        self._priority_combo.setCurrentIndex(PRIORITY_ORDER.index("medium"))
        form.addRow("优先级", self._priority_combo)

        self._assignee_combo = QComboBox()
        self._assignee_combo.addItem("未指派", None)
        # 指派名单按 6.3 隔离（R4 唯一入口）：普通成员仅见同团队成员
        for user in auth.visible_users(auth.context()):
            self._assignee_combo.addItem(user.name, user.id)
        form.addRow("指派人", self._assignee_combo)

        deadline_row = QHBoxLayout()
        self._deadline_check = QCheckBox("设置截止日期")
        self._deadline_edit = QDateEdit()
        self._deadline_edit.setCalendarPopup(True)
        self._deadline_edit.setDisplayFormat("yyyy-MM-dd")
        self._deadline_check.toggled.connect(self._deadline_edit.setEnabled)
        self._deadline_edit.setEnabled(False)
        deadline_row.addWidget(self._deadline_check)
        deadline_row.addWidget(self._deadline_edit)
        deadline_row.addStretch(1)
        form.addRow("截止日期", deadline_row)
        layout.addLayout(form)

        layout.addWidget(QLabel("标题列表（每行一个，空行自动忽略）"))
        self._titles_edit = QTextEdit()
        self._titles_edit.setPlaceholderText("例如：\n完成登录页原型\n修复看板拖拽问题\n整理需求文档")
        self._titles_edit.textChanged.connect(self._refresh_count)
        layout.addWidget(self._titles_edit, 1)

        self._count_label = QLabel("将创建 0 个工作项")
        layout.addWidget(self._count_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("创建")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _titles(self) -> list[str]:
        return [
            line.strip()
            for line in self._titles_edit.toPlainText().splitlines()
            if line.strip()
        ]

    def _refresh_count(self) -> None:
        self._count_label.setText(f"将创建 {len(self._titles())} 个工作项")

    def _validate_accept(self) -> None:
        if not self._titles():
            QMessageBox.warning(self, "提示", "请至少输入一个标题")
            return
        self.accept()

    def get_data(self) -> dict:
        deadline = None
        if self._deadline_check.isChecked():
            deadline = self._deadline_edit.date().toString("yyyy-MM-dd")
        type_ = self._type_combo.currentData()
        return {
            "type": type_,
            "status": DEFAULT_STATUS[type_],
            "priority": self._priority_combo.currentData(),
            "assignee_id": self._assignee_combo.currentData(),
            "deadline": deadline,
            "titles": self._titles(),
        }
