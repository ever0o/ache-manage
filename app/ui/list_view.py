# -*- coding: utf-8 -*-
"""列表视图：当前项目工作项的表格管理。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QMenu, QPushButton, QTableView,
    QVBoxLayout, QWidget,
)
from PySide6.QtGui import QStandardItem, QStandardItemModel

from ..models import (
    PRIORITY_LABELS, STATUS_LABELS, TYPE_LABELS, WorkItem,
)

COLUMNS = ["类型", "标题", "状态", "优先级", "负责人", "截止日期", "更新时间"]
ROLE_ITEM_ID = Qt.UserRole


class ListView(QWidget):
    edit_requested = Signal(int)
    delete_requested = Signal(int)
    bulk_edit_requested = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[WorkItem] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self._summary = QLabel("")
        bar.addWidget(self._summary)
        bar.addStretch(1)
        self._selection_label = QLabel("")
        bar.addWidget(self._selection_label)
        self._bulk_btn = QPushButton("批量修改")
        self._bulk_btn.setEnabled(False)
        self._bulk_btn.clicked.connect(
            lambda: self.bulk_edit_requested.emit(self.selected_item_ids())
        )
        bar.addWidget(self._bulk_btn)
        self._model = QStandardItemModel(0, len(COLUMNS))
        self._model.setHorizontalHeaderLabels(COLUMNS)
        self._table = QTableView()
        self._table.setModel(self._model)
        self._table.setSortingEnabled(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_double_click)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_context_menu)
        self._table.selectionModel().selectionChanged.connect(
            lambda *_args: self._refresh_selection()
        )
        layout.addLayout(bar)
        layout.addWidget(self._table, 1)

    # ---------- 数据 ----------

    def set_items(self, items: list[WorkItem]) -> None:
        self._items = items
        self._model.setRowCount(0)
        red = QBrush(QColor("#e53935"))
        for item in items:
            type_cell = QStandardItem(TYPE_LABELS.get(item.type, item.type))
            type_cell.setData(item.id, ROLE_ITEM_ID)
            row = [
                type_cell,
                QStandardItem(item.title),
                QStandardItem(STATUS_LABELS.get(item.status, item.status)),
                QStandardItem(PRIORITY_LABELS.get(item.priority, item.priority)),
                QStandardItem(item.assignee_name or "—"),
                QStandardItem(item.deadline or "—"),
                QStandardItem(item.updated_at.replace("T", " ")),
            ]
            if item.is_overdue:
                row[5].setForeground(red)
            for cell in row:
                cell.setEditable(False)
            self._model.appendRow(row)
        self._summary.setText(f"共 {len(items)} 个工作项")
        self._table.setColumnWidth(0, 60)
        self._table.setColumnWidth(1, 300)
        self._table.setColumnWidth(2, 80)
        self._table.setColumnWidth(3, 70)
        self._table.setColumnWidth(4, 80)
        self._table.setColumnWidth(5, 100)
        self._refresh_selection()

    def selected_item_ids(self) -> list[int]:
        """当前选中行的工作项 id 列表（多选）。"""
        ids: list[int] = []
        for index in self._table.selectionModel().selectedRows():
            item_id = self._model.item(index.row(), 0).data(ROLE_ITEM_ID)
            if item_id is not None:
                ids.append(item_id)
        return ids

    def _refresh_selection(self) -> None:
        count = len(self.selected_item_ids())
        self._bulk_btn.setEnabled(count > 0)
        self._selection_label.setText(f"已选 {count} 项" if count else "")

    def _selected_item_id(self) -> int | None:
        ids = self.selected_item_ids()
        return ids[0] if ids else None

    # ---------- 交互 ----------

    def _on_double_click(self, index) -> None:
        item_id = self._model.item(index.row(), 0).data(ROLE_ITEM_ID)
        if item_id:
            self.edit_requested.emit(item_id)

    def _on_context_menu(self, pos) -> None:
        ids = self.selected_item_ids()
        if not ids:
            return
        menu = QMenu(self)
        if len(ids) > 1:
            bulk_action = menu.addAction(f"批量修改所选项（{len(ids)}）")
            chosen = menu.exec(self._table.viewport().mapToGlobal(pos))
            if chosen == bulk_action:
                self.bulk_edit_requested.emit(ids)
            return
        edit_action = menu.addAction("编辑")
        delete_action = menu.addAction("删除")
        chosen = menu.exec(self._table.viewport().mapToGlobal(pos))
        if chosen == edit_action:
            self.edit_requested.emit(ids[0])
        elif chosen == delete_action:
            self.delete_requested.emit(ids[0])
