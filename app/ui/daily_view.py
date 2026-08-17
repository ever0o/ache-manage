# -*- coding: utf-8 -*-
"""每日进度视图：范围/动作筛选 + 统计卡片 + 按天聚合的活动时间轴。"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QScrollArea,
    QVBoxLayout, QWidget,
)

from ..models import TYPE_LABELS

ACTION_LABELS = {
    "started": "开始",
    "completed": "完成",
    "reopened": "重开",
    "updated": "更新",
}
ACTION_COLORS = {
    "started": "#3b82f6",
    "completed": "#22c55e",
    "reopened": "#f59e0b",
    "updated": "#94a3b8",
}
RANGES = [("近 7 天", 7), ("近 30 天", 30), ("近 90 天", 90)]
ACTION_FILTERS = [("全部动作", ""), ("仅开始", "started"), ("仅完成", "completed"),
                  ("仅重开", "reopened"), ("仅更新", "updated")]
WEEKDAYS = "一二三四五六日"
MAX_ENTRIES_PER_DAY = 30


class _TimelineDot(QWidget):
    """时间轴节点：竖向连线 + 彩色圆点。"""

    def __init__(self, color: str, is_first: bool, is_last: bool, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._is_first = is_first
        self._is_last = is_last
        self.setFixedWidth(20)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        mid_x = self.width() // 2
        line_pen = self.palette().color(QPalette.Mid)
        painter.setPen(line_pen)
        if not self._is_first:
            painter.drawLine(mid_x, 0, mid_x, 16)
        if not self._is_last:
            painter.drawLine(mid_x, 26, mid_x, self.height())
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(mid_x - 5, 11, 10, 10)


class _DayNode(QFrame):
    """时间轴单日节点：一天一个节点，聚合当天的全部改动。"""

    def __init__(self, day: str, entries: list, is_first: bool, is_last: bool,
                 parent=None):
        super().__init__(parent)
        self.setObjectName("timelineEntry")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)

        # 左侧日期
        date_col = QVBoxLayout()
        d = date.fromisoformat(day)
        md_label = QLabel(d.strftime("%m-%d"))
        md_label.setObjectName("timelineDay")
        md_label.setAlignment(Qt.AlignRight)
        weekday_label = QLabel(f"周{WEEKDAYS[d.weekday()]}")
        weekday_label.setObjectName("timelineTime")
        weekday_label.setAlignment(Qt.AlignRight)
        date_col.addWidget(md_label)
        date_col.addWidget(weekday_label)
        wrap = QWidget()
        wrap.setLayout(date_col)
        wrap.setFixedWidth(56)
        layout.addWidget(wrap)

        # 节点圆点：有完成项显示绿色，否则蓝色
        has_completed = any(e["action"] == "completed" for e in entries)
        color = ACTION_COLORS["completed" if has_completed else "started"]
        layout.addWidget(_TimelineDot(color, is_first, is_last))

        # 当天改动卡片
        card = QFrame()
        card.setObjectName("timelineCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 6, 10, 6)
        card_layout.setSpacing(4)

        counts = {"started": 0, "completed": 0, "reopened": 0, "updated": 0}
        for e in entries:
            if e["action"] in counts:
                counts[e["action"]] += 1
        head_row = QHBoxLayout()
        day_label = QLabel(day)
        day_label.setObjectName("timelineTitle")
        head_row.addWidget(day_label)
        head_row.addStretch(1)
        summary = QLabel(
            f"改动 {len(entries)} 条 · 开始 {counts['started']} · 完成 {counts['completed']}"
            f" · 重开 {counts['reopened']} · 更新 {counts['updated']}"
        )
        summary.setObjectName("timelineMeta")
        head_row.addWidget(summary)
        card_layout.addLayout(head_row)

        for e in entries[:MAX_ENTRIES_PER_DAY]:
            entry_row = QHBoxLayout()
            entry_row.setSpacing(6)
            time_label = QLabel((e["created_at"] or "")[11:16])
            time_label.setObjectName("timelineTime")
            tag = QLabel(ACTION_LABELS.get(e["action"], e["action"]))
            tag.setObjectName("actionTag")
            tag.setProperty("action", e["action"])
            type_label = TYPE_LABELS.get(e["type"], e["type"])
            text = QLabel(f"[{e['project_name']}]（{type_label}）{e['title']}")
            text.setWordWrap(True)
            entry_row.addWidget(time_label)
            entry_row.addWidget(tag)
            entry_row.addWidget(text, 1)
            card_layout.addLayout(entry_row)
        if len(entries) > MAX_ENTRIES_PER_DAY:
            more = QLabel(f"…以及另外 {len(entries) - MAX_ENTRIES_PER_DAY} 条改动")
            more.setObjectName("timelineMeta")
            card_layout.addWidget(more)

        layout.addWidget(card, 1)


class DailyView(QWidget):

    filter_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)

        # ---------- 筛选 ----------
        filter_box = QGroupBox("筛选")
        filter_row = QHBoxLayout(filter_box)
        filter_row.addWidget(QLabel("范围"))
        self._range_combo = QComboBox()
        for label, days in RANGES:
            self._range_combo.addItem(label, days)
        self._range_combo.setCurrentIndex(1)  # 默认近 30 天
        self._range_combo.currentIndexChanged.connect(
            lambda _i: self.filter_changed.emit()
        )
        filter_row.addWidget(self._range_combo)
        filter_row.addSpacing(12)
        filter_row.addWidget(QLabel("动作"))
        self._action_combo = QComboBox()
        for label, action in ACTION_FILTERS:
            self._action_combo.addItem(label, action)
        self._action_combo.currentIndexChanged.connect(
            lambda _i: self.filter_changed.emit()
        )
        filter_row.addWidget(self._action_combo)
        filter_row.addStretch(1)
        self._summary_label = QLabel("")
        filter_row.addWidget(self._summary_label)
        layout.addWidget(filter_box)

        # ---------- 统计卡片 ----------
        stats_row = QHBoxLayout()
        self._stat_labels: dict[str, QLabel] = {}
        for key, caption in (("started", "开始"), ("completed", "完成"),
                             ("reopened", "重开"), ("updated", "更新")):
            card = QFrame()
            card.setObjectName("statCard")
            box = QVBoxLayout(card)
            value = QLabel("0")
            value.setObjectName("statValue")
            value.setAlignment(Qt.AlignCenter)
            label = QLabel(caption)
            label.setObjectName("statCaption")
            label.setAlignment(Qt.AlignCenter)
            box.addWidget(value)
            box.addWidget(label)
            stats_row.addWidget(card, 1)
            self._stat_labels[key] = value
        layout.addLayout(stats_row)

        # ---------- 活动时间轴 ----------
        timeline_box = QGroupBox("活动时间轴（每个节点为一天的改动）")
        timeline_layout = QVBoxLayout(timeline_box)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._timeline_container = QWidget()
        self._timeline_layout = QVBoxLayout(self._timeline_container)
        self._timeline_layout.setContentsMargins(0, 4, 0, 4)
        self._timeline_layout.setSpacing(0)
        self._scroll.setWidget(self._timeline_container)
        timeline_layout.addWidget(self._scroll)
        layout.addWidget(timeline_box, 1)

    # ---------- 筛选条件 ----------

    def range_days(self) -> int:
        return self._range_combo.currentData()

    def action_filter(self) -> str:
        return self._action_combo.currentData()

    # ---------- 数据 ----------

    def set_data(self, entries: list) -> None:
        # 统计卡片
        counts = {"started": 0, "completed": 0, "reopened": 0, "updated": 0}
        for row in entries:
            if row["action"] in counts:
                counts[row["action"]] += 1
        for key, label in self._stat_labels.items():
            label.setText(str(counts[key]))
        self._summary_label.setText(f"范围内改动共 {len(entries)} 条")

        # 按天分组（entries 已按天倒序）
        groups: dict[str, list] = {}
        order: list[str] = []
        for row in entries:
            day = row["occurred_on"]
            if day not in groups:
                groups[day] = []
                order.append(day)
            groups[day].append(row)

        while self._timeline_layout.count():
            child = self._timeline_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()
        if not order:
            empty = QLabel("所选范围内没有任何活动记录")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color: #7a8794; padding: 24px;")
            self._timeline_layout.addWidget(empty)
        for i, day in enumerate(order):
            node = _DayNode(day, groups[day], is_first=(i == 0),
                            is_last=(i == len(order) - 1))
            self._timeline_layout.addWidget(node)
        self._timeline_layout.addStretch(1)
