# -*- coding: utf-8 -*-
"""列表视图：当前项目工作项的表格管理。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QMenu, QTableView, QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QStandardItem, QStandardItemModel

from ..models import (
    PRIORITY_LABELS, STATUS_LABELS, TYPE_LABELS, WorkItem,
)

COLUMNS = ["类型", "标题", "状态", "优先级", "截止日期", "更新时间"]
ROLE_ITEM_ID = Qt.UserRole


class ListView(QWidget):
    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[WorkItem] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._summary = QLabel("")
        self._model = QStandardItemModel(0, len(COLUMNS))
        self._model.setHorizontalHeaderLabels(COLUMNS)
        self._table = QTableView()
        self._table.setModel(self._model)
        self._table.setSortingEnabled(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_double_click)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self._summary)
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
                QStandardItem(item.deadline or "—"),
                QStandardItem(item.updated_at.replace("T", " ")),
            ]
            if item.is_overdue:
                row[4].setForeground(red)
            for cell in row:
                cell.setEditable(False)
            self._model.appendRow(row)
        self._summary.setText(f"共 {len(items)} 个工作项")
        self._table.setColumnWidth(0, 60)
        self._table.setColumnWidth(1, 300)
        self._table.setColumnWidth(2, 80)
        self._table.setColumnWidth(3, 70)
        self._table.setColumnWidth(4, 100)

    def _selected_item_id(self) -> int | None:
        indexes = self._table.selectionModel().selectedRows()
        if not indexes:
            return None
        return self._model.item(indexes[0].row(), 0).data(ROLE_ITEM_ID)

    # ---------- 交互 ----------

    def _on_double_click(self, index) -> None:
        item_id = self._model.item(index.row(), 0).data(ROLE_ITEM_ID)
        if item_id:
            self.edit_requested.emit(item_id)

    def _on_context_menu(self, pos) -> None:
        item_id = self._selected_item_id()
        if item_id is None:
            return
        menu = QMenu(self)
        edit_action = menu.addAction("编辑")
        delete_action = menu.addAction("删除")
        chosen = menu.exec(self._table.viewport().mapToGlobal(pos))
        if chosen == edit_action:
            self.edit_requested.emit(item_id)
        elif chosen == delete_action:
            self.delete_requested.emit(item_id)
