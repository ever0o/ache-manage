# -*- coding: utf-8 -*-
"""仪表盘：用户信息卡 + 统计概览 + 跨项目需求/任务/Bug 清单。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import repository
from ..models import (
    PRIORITY_LABELS, STATUS_LABELS, TYPE_LABELS, User, WorkItem,
)
from .heatmap_widget import HeatmapWidget

LIST_COLUMNS = ["所属项目", "类型", "标题", "负责人", "状态", "优先级", "截止日期"]


def format_day_summary(rows: list) -> str:
    """当日总结文本（tooltip 用）；rows 仅包含有动态的项目，无则返回空串。"""
    if not rows:
        return ""
    return "\n".join(
        f"{r['project_name']}：开始 {r['started']} 项，完成 {r['completed']} 项"
        for r in rows
    )


def make_avatar_pixmap(user: User | None, size: int = 64) -> QPixmap:
    """头像图片；未设置时以姓名首字生成圆形占位头像。"""
    if user and user.avatar_path and Path(user.avatar_path).exists():
        return QPixmap(user.avatar_path).scaled(
            size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
    letter = (user.name[:1] if user and user.name else "A").upper()
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#1e88e5"))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(0, 0, size, size)
    painter.setPen(QColor("white"))
    font = painter.font()
    font.setPixelSize(size // 2)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignCenter, letter)
    painter.end()
    return pix


class DashboardView(QWidget):
    edit_profile_requested = Signal()
    edit_item_requested = Signal(int)
    jump_project_requested = Signal(int)
    mine_filter_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[WorkItem] = []

        layout = QVBoxLayout(self)

        # ---------- 用户信息卡 ----------
        card = QFrame()
        card.setObjectName("userCard")
        card_layout = QHBoxLayout(card)
        # OPT-002：拉开内边距，统计项之间留出呼吸空间
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(12)

        self._avatar_label = QLabel()
        self._avatar_label.setFixedSize(64, 64)
        card_layout.addWidget(self._avatar_label)

        info = QVBoxLayout()
        self._name_label = QLabel("")
        self._name_label.setObjectName("userName")
        self._title_label = QLabel("")
        self._title_label.setObjectName("userTitle")
        info.addWidget(self._name_label)
        info.addWidget(self._title_label)
        card_layout.addLayout(info)

        # OPT-002：弹性空间将「编辑资料」按钮与文本拉开，不再拥挤
        card_layout.addStretch(1)
        edit_btn = QPushButton("编辑资料")
        edit_btn.clicked.connect(self.edit_profile_requested.emit)
        card_layout.addWidget(edit_btn, alignment=Qt.AlignTop)

        # 统计概览（OPT-002：每项封装为独立小卡片，字号加大）
        self._stat_labels: dict[str, QLabel] = {}
        for key, title in (("project_count", "项目总数"), ("doing_count", "进行中"),
                           ("week_completed", "本周完成"), ("overdue_count", "已超期"),
                           ("my_doing_count", "我的进行中"),
                           ("my_overdue_count", "我的超期")):
            box = QVBoxLayout()
            value = QLabel("0")
            value.setObjectName("statValue")
            value.setAlignment(Qt.AlignCenter)
            caption = QLabel(title)
            caption.setObjectName("statCaption")
            caption.setAlignment(Qt.AlignCenter)
            box.addWidget(value)
            box.addWidget(caption)
            wrap = QWidget()
            wrap.setObjectName("cardInner")
            # QSS 背景/边框需要显式开启 StyledBackground 才会绘制
            wrap.setAttribute(Qt.WA_StyledBackground, True)
            wrap.setLayout(box)
            card_layout.addWidget(wrap)
            self._stat_labels[key] = value

        layout.addWidget(card)

        # ---------- 跨项目工作项清单（需求/任务/Bug 统一列表） ----------
        items_box = QGroupBox("未完成工作项（跨项目）")
        items_layout = QVBoxLayout(items_box)
        items_toolbar = QHBoxLayout()
        self._items_count_label = QLabel("")
        items_toolbar.addWidget(self._items_count_label)
        items_toolbar.addSpacing(12)
        self._mine_check = QCheckBox("只看我的")
        # BUG-007：勾选状态写入 settings 表，重建视图（重启/刷新）后恢复
        self._mine_check.setChecked(
            repository.get_setting("dashboard.mine_only") == "1")
        self._mine_check.toggled.connect(self._on_mine_toggled)
        items_toolbar.addWidget(self._mine_check)
        items_toolbar.addStretch(1)
        self._jump_btn = QPushButton("打开选中项目")
        self._jump_btn.clicked.connect(self._jump_selected)
        # BUG-002：无选中行时置灰，避免空点击
        self._jump_btn.setEnabled(False)
        items_toolbar.addWidget(self._jump_btn)
        items_layout.addLayout(items_toolbar)
        self._table = QTableWidget(0, len(LIST_COLUMNS))
        self._table.setHorizontalHeaderLabels(LIST_COLUMNS)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setSelectionMode(QTableWidget.SingleSelection)
        self._table.doubleClicked.connect(
            lambda index: self._on_double_click(index.row())
        )
        # BUG-002：选中变化时联动按钮可用态（以实际选中集合为准，
        # currentRow 在清选后可能残留）
        self._table.itemSelectionChanged.connect(
            lambda: self._jump_btn.setEnabled(
                bool(self._table.selectedIndexes())))
        items_layout.addWidget(self._table)
        # BUG-005：无数据时在表格区域居中展示空态提示
        self._empty_label = QLabel("暂无未完成工作项", self._table.viewport())
        self._empty_label.setObjectName("emptyHint")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._empty_label.hide()
        self._table.viewport().installEventFilter(self)
        layout.addWidget(items_box, 1)

        # ---------- 完成热力图 ----------
        heat_box = QGroupBox("完成热力图（近 12 个月）")
        heat_layout = QVBoxLayout(heat_box)
        self._heatmap = HeatmapWidget()
        heat_layout.addWidget(self._heatmap)
        layout.addWidget(heat_box)

    # ---------- 数据 ----------

    def set_data(self, user: User | None, stats: dict,
                 items: list[WorkItem],
                 heatmap_counts: dict[str, int] | None = None) -> None:
        self._avatar_label.setPixmap(make_avatar_pixmap(user))
        if user:
            self._name_label.setText(user.name)
            self._title_label.setText(user.title or "未设置职位")
            # OPT-004：「使用起始」不再展示在首页卡片，移至编辑资料弹窗
        for key, label in self._stat_labels.items():
            label.setText(str(stats.get(key, 0)))

        self._items = items
        self._items_count_label.setText(
            f"共 {len(items)} 项，双击行可编辑工作项")
        self._table.setRowCount(0)
        for item in items:
            row = self._table.rowCount()
            self._table.insertRow(row)
            cells = [
                item.project_name,
                TYPE_LABELS.get(item.type, item.type),
                item.title,
                item.assignee_name or "—",
                STATUS_LABELS.get(item.status, item.status),
                PRIORITY_LABELS.get(item.priority, item.priority),
                item.deadline or "—",
            ]
            for col, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                if col == 0:
                    cell.setForeground(QColor("#1e88e5"))
                if col == 6 and item.is_overdue:
                    cell.setForeground(QColor("#e53935"))
                self._table.setItem(row, col, cell)
        self._table.setColumnWidth(0, 130)
        self._table.setColumnWidth(1, 60)
        self._table.setColumnWidth(2, 260)
        self._table.setColumnWidth(3, 80)
        self._table.setColumnWidth(4, 80)
        self._table.setColumnWidth(5, 70)
        # BUG-006：截止日期列默认宽度偏小导致日期文字挤压截断
        self._table.setColumnWidth(6, 100)

        self._heatmap.set_counts(heatmap_counts or {}, months=12)

        # BUG-002 兼初始化：清表后信号可能不触发，统一按当前选中态校准
        self._jump_btn.setEnabled(bool(self._table.selectedIndexes()))
        # BUG-005：空态提示随数据显隐
        self._empty_label.setGeometry(self._table.viewport().rect())
        self._empty_label.setVisible(not self._items)

    def set_summary_provider(self, provider) -> None:
        """转发给热力图：悬停时在 tooltip 展示当日各项目开始/完成总结。"""
        self._heatmap.set_summary_provider(provider)

    def mine_only(self) -> bool:
        return self._mine_check.isChecked()

    def _on_mine_toggled(self, checked: bool) -> None:
        """BUG-007：持久化勾选状态后通知主窗口刷新列表。"""
        repository.set_setting("dashboard.mine_only", "1" if checked else "0")
        self.mine_filter_changed.emit()

    def eventFilter(self, obj, event) -> bool:
        if obj is self._table.viewport() and event.type() == QEvent.Resize:
            self._empty_label.setGeometry(self._table.viewport().rect())
        return super().eventFilter(obj, event)

    # ---------- 交互 ----------

    def _on_double_click(self, row: int) -> None:
        if 0 <= row < len(self._items):
            self.edit_item_requested.emit(self._items[row].id)

    def _jump_selected(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._items):
            self.jump_project_requested.emit(self._items[row].project_id)
