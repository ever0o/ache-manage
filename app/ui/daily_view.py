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
SPAN_CELL_PAD = 28     # 单元格宽度余量：左右 padding + 加粗字体缓冲


def _fmt_point(value: str | None) -> str:
    """ISO 时间戳 → MM-DD HH:MM，如 2026-08-24T17:33:39 → 08-24 17:33。"""
    return value[5:16].replace("T", " ") if value else ""


def _span_cell(caption: str, value: str, kind: str) -> QLabel:
    """单个时间属性单元格：属性名与时间戳同行带底色，kind 区分开始/结束。"""
    label = QLabel(f"{caption} {value}")
    label.setObjectName("spanCell")
    label.setProperty("kind", kind)
    label.setAlignment(Qt.AlignCenter)
    return label


def _build_span(entry) -> QWidget | None:
    """开始/结束时间属性列：列宽按内容计算避免截断；仅一个时间时占满两列居中。"""
    started = _fmt_point(entry["started_at"])
    finished = _fmt_point(entry["finished_at"])
    if not started and not finished:
        return None
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    if started and finished:
        a = _span_cell("开始", started, "started")
        b = _span_cell("结束", finished, "finished")
        # 两列等宽对齐：取较宽内容 + 余量，保证时间戳完整显示
        fm = a.fontMetrics()
        width = max(fm.horizontalAdvance(a.text()),
                    fm.horizontalAdvance(b.text())) + SPAN_CELL_PAD
        a.setFixedWidth(width)
        b.setFixedWidth(width)
        row.addWidget(a)
        row.addWidget(b)
    else:
        caption, value, kind = (("开始", started, "started") if started
                                else ("结束", finished, "finished"))
        cell = _span_cell(caption, value, kind)
        width = cell.fontMetrics().horizontalAdvance(cell.text()) + SPAN_CELL_PAD
        cell.setFixedWidth(width * 2 + 8)   # 占满两列宽度并居中
        row.addWidget(cell)
    return wrap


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
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(10)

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

        # 同一工作项当天多次状态变更合并为一行，不再按状态拆分多行；
        # 开始/完成改用 started_at/finished_at 展示，不再显示动作标签
        rows: list[dict] = []
        by_id: dict[int, dict] = {}
        for e in entries:
            row = by_id.get(e["work_item_id"])
            if row is None:
                row = {"entry": e, "actions": [], "time": e["created_at"]}
                by_id[e["work_item_id"]] = row
                rows.append(row)
            else:
                row["time"] = e["created_at"]  # entries 时间倒序，最终为当天最早改动
            if (e["action"] not in ("started", "completed")
                    and e["action"] not in row["actions"]):
                row["actions"].append(e["action"])

        for row in rows[:MAX_ENTRIES_PER_DAY]:
            e = row["entry"]
            entry_row = QHBoxLayout()
            entry_row.setSpacing(6)
            time_label = QLabel((row["time"] or "")[11:16])
            time_label.setObjectName("timelineTime")
            entry_row.addWidget(time_label)
            for action in row["actions"]:
                tag = QLabel(ACTION_LABELS.get(action, action))
                tag.setObjectName("actionTag")
                tag.setProperty("action", action)
                entry_row.addWidget(tag)
            actor_name = e.get("actor_name")
            if actor_name:
                actor_label = QLabel(actor_name)
                actor_label.setObjectName("timelineMeta")
                entry_row.addWidget(actor_label)
            type_label = TYPE_LABELS.get(e["type"], e["type"])
            text = QLabel(f"[{e['project_name']}]（{type_label}）{e['title']}")
            text.setWordWrap(True)
            entry_row.addWidget(text, 1)
            span = _build_span(e)
            if span is not None:
                entry_row.addWidget(span)
            card_layout.addLayout(entry_row)
        if len(rows) > MAX_ENTRIES_PER_DAY:
            more = QLabel(f"…以及另外 {len(rows) - MAX_ENTRIES_PER_DAY} 个工作项")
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
        filter_row.addSpacing(12)
        filter_row.addWidget(QLabel("成员"))
        self._member_combo = QComboBox()
        self._member_combo.addItem("全部成员", "")
        self._member_combo.currentIndexChanged.connect(
            lambda _i: self.filter_changed.emit()
        )
        filter_row.addWidget(self._member_combo)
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

    def member_filter(self):
        """当前选中的成员 id；'' 表示全部。"""
        return self._member_combo.currentData()

    def set_members(self, members: list) -> None:
        selected = self._member_combo.currentData()
        self._member_combo.blockSignals(True)
        self._member_combo.clear()
        self._member_combo.addItem("全部成员", "")
        for user in members:
            self._member_combo.addItem(user.name, user.id)
        index = self._member_combo.findData(selected)
        self._member_combo.setCurrentIndex(max(index, 0))
        self._member_combo.blockSignals(False)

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
