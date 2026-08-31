# -*- coding: utf-8 -*-
"""泳道看板：列=状态、行=泳道分组，卡片可跨列拖拽变更状态。"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
    QScrollArea, QVBoxLayout, QWidget,
)

from ..models import (
    BOARD_COLUMNS, PRIORITY_LABELS, PRIORITY_ORDER, STATUS_LABELS,
    STATUS_TO_COLUMN, TYPE_LABELS, TYPE_ORDER, WorkItem, column_status_map,
)

MIME_TYPE = "application/x-ache-item"

PRIORITY_COLORS = {
    "urgent": "#e53935",
    "high": "#fb8c00",
    "medium": "#1e88e5",
    "low": "#43a047",
}
TYPE_COLORS = {
    "requirement": "#1e88e5",
    "task": "#43a047",
    "bug": "#e53935",
}

GROUPING_LANES = {
    "type": [(t, TYPE_LABELS[t]) for t in TYPE_ORDER],
    "priority": [(p, PRIORITY_LABELS[p]) for p in PRIORITY_ORDER],
    "none": [("all", "全部工作项")],
}


def _lane_of(item: WorkItem, grouping: str) -> str:
    if grouping == "type":
        return item.type
    if grouping == "priority":
        return item.priority
    return "all"


class CardWidget(QFrame):
    """看板卡片：支持拖拽、双击编辑、右键菜单。"""

    def __init__(self, item: WorkItem, board: "BoardView"):
        super().__init__()
        self._item = item
        self._board = board
        self._press_pos: QPoint | None = None
        self.setObjectName("card")
        color = PRIORITY_COLORS.get(item.priority, "#9e9e9e")
        self.setStyleSheet(f"#card {{ border-left: 4px solid {color}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)

        title = QLabel(item.title)
        title.setWordWrap(True)
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        meta = QHBoxLayout()
        meta.setSpacing(6)
        type_label = QLabel(TYPE_LABELS.get(item.type, item.type))
        type_label.setStyleSheet(
            f"color: {TYPE_COLORS.get(item.type, '#666')}; font-weight: bold;"
        )
        meta.addWidget(type_label)
        status_label = QLabel(STATUS_LABELS.get(item.status, item.status))
        status_label.setObjectName("cardMeta")
        meta.addWidget(status_label)
        if item.deadline:
            deadline_label = QLabel(item.deadline)
            deadline_label.setObjectName("cardMeta")
            if item.is_overdue:
                deadline_label.setStyleSheet("color: #e53935; font-weight: bold;")
            meta.addWidget(deadline_label)
        if item.assignee_name:
            assignee_label = QLabel(f"@{item.assignee_name}")
            assignee_label.setObjectName("cardMeta")
            meta.addWidget(assignee_label)
        if item.attachment_count:
            clip = QLabel(f"附件 {item.attachment_count}")
            clip.setObjectName("cardMeta")
            meta.addWidget(clip)
        meta.addStretch(1)
        layout.addLayout(meta)

        self.setToolTip(item.description[:300] if item.description else "")

    # ---------- 拖拽 ----------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (self._press_pos is not None
                and (event.position().toPoint() - self._press_pos).manhattanLength() > 10):
            self._start_drag()
            self._press_pos = None
        super().mouseMoveEvent(event)

    def _start_drag(self) -> None:
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_TYPE, QByteArray(str(self._item.id).encode()))
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.exec(Qt.MoveAction)

    # ---------- 交互 ----------

    def mouseDoubleClickEvent(self, event) -> None:
        self._board.edit_requested.emit(self._item.id)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        edit_action = menu.addAction("编辑")
        delete_action = menu.addAction("删除")
        chosen = menu.exec(event.globalPos())
        if chosen == edit_action:
            self._board.edit_requested.emit(self._item.id)
        elif chosen == delete_action:
            self._board.delete_requested.emit(self._item.id)


class DropCell(QWidget):
    """某泳道 × 某状态列的放置区。"""

    dropped = Signal(int, str)  # item_id, column_key

    def __init__(self, column_key: str, board: "BoardView"):
        super().__init__()
        self._column_key = column_key
        self._board = board
        self.setObjectName("dropCell")
        self.setMinimumHeight(64)
        self.setAcceptDrops(True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(6)
        self._layout.addStretch(1)

    def add_card(self, card: CardWidget) -> None:
        self._layout.insertWidget(self._layout.count() - 1, card)

    def clear_cards(self) -> None:
        while self._layout.count() > 1:
            child = self._layout.takeAt(0)
            widget = child.widget()
            if widget:
                widget.deleteLater()

    # ---------- 拖放 ----------

    def _drag_item_id(self, event) -> int | None:
        mime = event.mimeData()
        if not mime.hasFormat(MIME_TYPE):
            return None
        try:
            return int(bytes(mime.data(MIME_TYPE)).decode())
        except ValueError:
            return None

    def dragEnterEvent(self, event) -> None:
        item_id = self._drag_item_id(event)
        if item_id is not None and self._board.can_drop(item_id, self._column_key):
            event.acceptProposedAction()
            self.setProperty("dragOver", True)
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(MIME_TYPE):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        item_id = self._drag_item_id(event)
        if item_id is not None:
            event.acceptProposedAction()
            self.dropped.emit(item_id, self._column_key)


class BoardView(QWidget):
    """泳道看板主体。"""

    item_moved = Signal(int, str)      # item_id, 目标状态
    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[WorkItem] = []
        self._items_by_id: dict[int, WorkItem] = {}
        self._grouping = "type"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._canvas = QWidget()
        self._grid = QGridLayout(self._canvas)
        self._grid.setSpacing(8)
        self._scroll.setWidget(self._canvas)
        outer.addWidget(self._scroll)

    # ---------- 对外 ----------

    def set_grouping(self, grouping: str) -> None:
        if grouping in GROUPING_LANES and grouping != self._grouping:
            self._grouping = grouping
            self._rebuild()

    def set_items(self, items: list[WorkItem]) -> None:
        self._items = items
        self._items_by_id = {i.id: i for i in items}
        self._rebuild()

    def can_drop(self, item_id: int, column_key: str) -> bool:
        """需求/任务禁止拖入已关闭列；其余列均可（允许向后拖）。"""
        item = self._items_by_id.get(item_id)
        if item is None:
            return False
        target = column_status_map(column_key).get(item.type)
        return target is not None

    # ---------- 构建 ----------

    def _rebuild(self) -> None:
        # 清空网格
        while self._grid.count():
            child = self._grid.takeAt(0)
            widget = child.widget()
            if widget:
                widget.deleteLater()

        lanes = GROUPING_LANES[self._grouping]

        # 表头行：列标题 + 数量
        self._grid.addWidget(QLabel(""), 0, 0)
        for col_idx, (key, title, _mapping) in enumerate(BOARD_COLUMNS, start=1):
            self._grid.addWidget(self._build_header(key, title), 0, col_idx)
            self._grid.setColumnStretch(col_idx, 1)

        # 泳道行
        for lane_idx, (lane_key, lane_title) in enumerate(lanes, start=1):
            label = QLabel(lane_title)
            label.setObjectName("laneLabel")
            label.setMinimumWidth(80)
            label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            self._grid.addWidget(label, lane_idx, 0)
            for col_idx, (key, _title, _mapping) in enumerate(BOARD_COLUMNS, start=1):
                cell = DropCell(key, self)
                cell.dropped.connect(self._on_dropped)
                for item in self._items:
                    if (_lane_of(item, self._grouping) == lane_key
                            and STATUS_TO_COLUMN.get(item.status) == key):
                        cell.add_card(CardWidget(item, self))
                self._grid.addWidget(cell, lane_idx, col_idx)
            self._grid.setRowStretch(lane_idx, 1)

    def _build_header(self, column_key: str, title: str) -> QWidget:
        header = QWidget()
        header.setObjectName("columnHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(6, 4, 6, 4)
        label = QLabel(title)
        label.setObjectName("columnTitle")
        count = sum(
            1 for i in self._items
            if STATUS_TO_COLUMN.get(i.status) == column_key
        )
        count_label = QLabel(str(count))
        count_label.setObjectName("columnCount")
        layout.addWidget(label)
        layout.addWidget(count_label)
        layout.addStretch(1)
        return header

    # ---------- 拖放处理 ----------

    def _on_dropped(self, item_id: int, column_key: str) -> None:
        item = self._items_by_id.get(item_id)
        if item is None:
            return
        target = column_status_map(column_key).get(item.type)
        if target is None or target == item.status:
            return
        self.item_moved.emit(item_id, target)
