# -*- coding: utf-8 -*-
"""新建 / 编辑工作项对话框（含附件区）。"""
from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QTextEdit, QVBoxLayout,
)

from .. import attachments as attachments_mod
from .. import auth, repository
from ..models import (
    PRIORITY_LABELS, PRIORITY_ORDER, STATUS_LABELS, TYPE_LABELS, TYPE_ORDER,
    TYPE_STATUSES, WorkItem,
)


class WorkItemDialog(QDialog):
    """item 为 None 时为新建模式。"""

    def __init__(self, item: WorkItem | None = None, default_type: str = "requirement",
                 parent=None):
        super().__init__(parent)
        self._item = item
        self.setWindowTitle("编辑工作项" if item else "新建工作项")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._title_edit = QLineEdit(item.title if item else "")
        self._title_edit.setPlaceholderText("一句话描述")
        form.addRow("标题", self._title_edit)

        self._type_combo = QComboBox()
        for t in TYPE_ORDER:
            self._type_combo.addItem(TYPE_LABELS[t], t)
        self._type_combo.currentIndexChanged.connect(self._on_type_changed)
        form.addRow("类型", self._type_combo)

        self._status_combo = QComboBox()
        form.addRow("状态", self._status_combo)

        self._priority_combo = QComboBox()
        for p in PRIORITY_ORDER:
            self._priority_combo.addItem(PRIORITY_LABELS[p], p)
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

        self._desc_edit = QTextEdit()
        self._desc_edit.setPlaceholderText("详情描述（Markdown 纯文本）")
        self._desc_edit.setFixedHeight(120)
        form.addRow("详情", self._desc_edit)
        layout.addLayout(form)

        # 附件区：仅编辑已有工作项时可用
        attach_label = QLabel("附件")
        layout.addWidget(attach_label)
        self._attach_list = QListWidget()
        self._attach_list.setMaximumHeight(100)
        self._attach_list.itemDoubleClicked.connect(lambda *_: self._open_attachment())
        attach_btn_row = QHBoxLayout()
        add_btn = QPushButton("添加附件…")
        add_btn.clicked.connect(self._add_attachment)
        open_btn = QPushButton("打开")
        open_btn.clicked.connect(self._open_attachment)
        del_btn = QPushButton("删除")
        del_btn.clicked.connect(self._remove_attachment)
        attach_btn_row.addWidget(add_btn)
        attach_btn_row.addWidget(open_btn)
        attach_btn_row.addWidget(del_btn)
        attach_btn_row.addStretch(1)
        layout.addWidget(self._attach_list)
        layout.addLayout(attach_btn_row)
        if item is None:
            self._attach_list.setEnabled(False)
            add_btn.setEnabled(False)
            open_btn.setEnabled(False)
            del_btn.setEnabled(False)
            attach_label.setText("附件（保存后可添加）")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # 初始化取值
        if item:
            self._type_combo.setCurrentIndex(TYPE_ORDER.index(item.type))
            self._refresh_status_combo(item.status)
            self._priority_combo.setCurrentIndex(PRIORITY_ORDER.index(item.priority))
            if item.assignee_id is not None:
                index = self._assignee_combo.findData(item.assignee_id)
                if index >= 0:
                    self._assignee_combo.setCurrentIndex(index)
            if item.deadline:
                self._deadline_check.setChecked(True)
                self._deadline_edit.setDate(QDate.fromString(item.deadline, "yyyy-MM-dd"))
            self._desc_edit.setPlainText(item.description)
            self._refresh_attachments()
            if item.creator_name:
                creator_label = QLabel(f"创建人：{item.creator_name}")
                creator_label.setStyleSheet("color: #7a8794;")
                layout.insertWidget(layout.indexOf(buttons), creator_label)
        else:
            self._type_combo.setCurrentIndex(TYPE_ORDER.index(default_type))
            self._refresh_status_combo(None)

    # ---------- 联动 ----------

    def _current_type(self) -> str:
        return self._type_combo.currentData()

    def _on_type_changed(self) -> None:
        self._refresh_status_combo(None)

    def _refresh_status_combo(self, select_status: str | None) -> None:
        self._status_combo.blockSignals(True)
        self._status_combo.clear()
        statuses = TYPE_STATUSES[self._current_type()]
        for s in statuses:
            self._status_combo.addItem(STATUS_LABELS[s], s)
        if select_status in statuses:
            self._status_combo.setCurrentIndex(statuses.index(select_status))
        self._status_combo.blockSignals(False)

    # ---------- 附件 ----------

    def _refresh_attachments(self) -> None:
        self._attach_list.clear()
        if self._item is None:
            return
        self._attachments = repository.list_attachments(self._item.id)
        for att in self._attachments:
            size_kb = att.file_size / 1024
            self._attach_list.addItem(f"{att.file_name}（{size_kb:.0f} KB）")

    def _add_attachment(self) -> None:
        if self._item is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择附件")
        if not path:
            return
        try:
            attachments_mod.add_attachment(self._item.id, path)
        except (OSError, FileNotFoundError) as exc:
            QMessageBox.warning(self, "提示", f"附件添加失败：{exc}")
            return
        self._refresh_attachments()

    def _selected_attachment(self):
        row = self._attach_list.currentRow()
        if row < 0 or not hasattr(self, "_attachments"):
            return None
        return self._attachments[row] if row < len(self._attachments) else None

    def _open_attachment(self) -> None:
        att = self._selected_attachment()
        if att and not attachments_mod.open_attachment(att):
            QMessageBox.warning(self, "提示", "附件文件不存在")

    def _remove_attachment(self) -> None:
        att = self._selected_attachment()
        if att is None:
            return
        confirm = QMessageBox.question(self, "确认", f"删除附件 {att.file_name}？")
        if confirm == QMessageBox.Yes:
            attachments_mod.remove_attachment(att)
            self._refresh_attachments()

    # ---------- 校验与取值 ----------

    def _validate_accept(self) -> None:
        if not self._title_edit.text().strip():
            QMessageBox.warning(self, "提示", "标题不能为空")
            return
        self.accept()

    def get_data(self) -> dict:
        deadline = None
        if self._deadline_check.isChecked():
            deadline = self._deadline_edit.date().toString("yyyy-MM-dd")
        return {
            "type": self._current_type(),
            "title": self._title_edit.text().strip(),
            "status": self._status_combo.currentData(),
            "priority": self._priority_combo.currentData(),
            "assignee_id": self._assignee_combo.currentData(),
            "deadline": deadline,
            "description": self._desc_edit.toPlainText(),
        }
