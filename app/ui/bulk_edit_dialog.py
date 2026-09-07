# -*- coding: utf-8 -*-
"""批量修改工作项对话框：状态（按看板列映射）、优先级、截止日期。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QMessageBox, QRadioButton, QVBoxLayout,
)

from ..models import (
    BOARD_COLUMNS, PRIORITY_LABELS, PRIORITY_ORDER, TYPE_LABELS, TYPE_ORDER,
    WorkItem,
)
from .. import auth, repository


class BulkEditDialog(QDialog):

    def __init__(self, items: list[WorkItem], parent=None):
        super().__init__(parent)
        self._items = items
        self._types = {item.type for item in items}
        self.setWindowTitle("批量修改工作项")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"已选择 {len(items)} 个工作项"))

        form = QFormLayout()

        self._type_combo = QComboBox()
        self._type_combo.addItem("不修改类型", "")
        for t in TYPE_ORDER:
            self._type_combo.addItem(TYPE_LABELS[t], t)
        self._type_combo.currentIndexChanged.connect(
            lambda _i: self._update_column_availability()
        )
        form.addRow("类型", self._type_combo)

        # 状态：按看板列选择，自动映射各类型的目标状态
        self._column_combo = QComboBox()
        self._column_combo.addItem("不修改状态", "")
        for key, title, _mapping in BOARD_COLUMNS:
            self._column_combo.addItem(f"移动到「{title}」", key)
        self._update_column_availability()
        form.addRow("状态", self._column_combo)

        self._priority_combo = QComboBox()
        self._priority_combo.addItem("不修改优先级", "")
        for p in PRIORITY_ORDER:
            self._priority_combo.addItem(PRIORITY_LABELS[p], p)
        form.addRow("优先级", self._priority_combo)

        # 指派人：不修改 / 设置为某成员 / 清除（名单按 6.3 隔离，R4 唯一入口）
        self._assignee_combo = QComboBox()
        self._assignee_combo.addItem("不修改指派人", "")
        self._assignee_combo.addItem("清除指派人", "clear")
        for user in auth.visible_users(auth.context()):
            self._assignee_combo.addItem(f"指派给 {user.name}", user.id)
        form.addRow("指派人", self._assignee_combo)

        # 截止日期：不修改 / 设置 / 清除
        deadline_row = QVBoxLayout()
        self._deadline_group = QButtonGroup(self)
        self._deadline_group.setExclusive(True)
        self._keep_radio = QRadioButton("不修改")
        self._keep_radio.setChecked(True)
        self._set_radio = QRadioButton("设置为")
        self._clear_radio = QRadioButton("清除截止日期")
        self._deadline_edit = QDateEdit()
        self._deadline_edit.setCalendarPopup(True)
        self._deadline_edit.setDisplayFormat("yyyy-MM-dd")
        self._deadline_edit.setEnabled(False)
        self._set_radio.toggled.connect(self._deadline_edit.setEnabled)
        self._deadline_group.addButton(self._keep_radio, 0)
        self._deadline_group.addButton(self._set_radio, 1)
        self._deadline_group.addButton(self._clear_radio, 2)
        set_row = QHBoxLayout()
        set_row.addWidget(self._set_radio)
        set_row.addWidget(self._deadline_edit)
        set_row.addStretch(1)
        deadline_row.addWidget(self._keep_radio)
        deadline_row.addLayout(set_row)
        deadline_row.addWidget(self._clear_radio)
        form.addRow("截止日期", deadline_row)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("修改")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_column_availability(self) -> None:
        """按生效类型（变更后的类型，未变更时为所选工作项的类型）启用/禁用目标列。"""
        new_type = self._type_combo.currentData()
        types = {new_type} if new_type else self._types
        disabled_key = None
        for index, (key, _title, mapping) in enumerate(BOARD_COLUMNS, start=1):
            combo_item = self._column_combo.model().item(index)
            flags = combo_item.flags()
            if any(mapping.get(t) is None for t in types):
                flags &= ~Qt.ItemFlag.ItemIsEnabled
                combo_item.setToolTip("该类型不允许移动到此列")
                if self._column_combo.currentData() == key:
                    disabled_key = key
            else:
                flags |= Qt.ItemFlag.ItemIsEnabled
                combo_item.setToolTip("")
            combo_item.setFlags(flags)
        # 当前选中的目标列被禁用时重置为「不修改状态」
        if disabled_key is not None:
            self._column_combo.setCurrentIndex(0)

    def _has_change(self) -> bool:
        return (
            bool(self._type_combo.currentData())
            or bool(self._column_combo.currentData())
            or bool(self._priority_combo.currentData())
            or self._assignee_combo.currentData() != ""
            or self._deadline_group.checkedId() in (1, 2)
        )

    def _validate_accept(self) -> None:
        if not self._has_change():
            QMessageBox.warning(self, "提示", "请至少选择一项要修改的内容")
            return
        self.accept()

    def get_data(self) -> dict:
        if self._set_radio.isChecked():
            deadline_mode, deadline = "set", self._deadline_edit.date().toString("yyyy-MM-dd")
        elif self._clear_radio.isChecked():
            deadline_mode, deadline = "clear", None
        else:
            deadline_mode, deadline = "keep", None
        assignee_value = self._assignee_combo.currentData()
        if assignee_value == "":
            assignee_mode, assignee_id = "keep", None
        elif assignee_value == "clear":
            assignee_mode, assignee_id = "clear", None
        else:
            assignee_mode, assignee_id = "set", assignee_value
        return {
            "type": self._type_combo.currentData() or None,
            "column": self._column_combo.currentData() or None,
            "priority": self._priority_combo.currentData() or None,
            "deadline_mode": deadline_mode,
            "deadline": deadline,
            "assignee_mode": assignee_mode,
            "assignee_id": assignee_id,
        }
