# -*- coding: utf-8 -*-
"""完成热力图：仿 GitHub 贡献图的年历自绘控件。"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

# 颜色阶梯：0 与 1..4 档（空单元格颜色根据主题自适应）
COLOR_SCALE = ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"]
EMPTY_COLOR_DARK = "#161b22"
CELL = 13          # 单元格边长
GAP = 3            # 间隔
LEFT_LABEL_W = 30  # 左侧星期标签宽度


def months_ago_first(months: int, ref: date | None = None) -> date:
    """含当月共 months 个自然月窗口的起始月初。

    数据查询（main_window._refresh_dashboard）与热力图渲染共用同一窗口，
    保证窗口两端一致：X 轴恰好渲染 months 个不重复的月份标签（BUG-001）。
    """
    ref = ref or date.today()
    y, m = ref.year, ref.month
    for _ in range(months - 1):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return date(y, m, 1)


class HeatmapWidget(QWidget):
    """按周为列、周一~周日为行的热力图。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts: dict[str, int] = {}
        self._start: date = date.today()
        self._end: date = date.today()
        self._cells: list[tuple[date, QRect]] = []
        self._summary_provider = None
        self.setMinimumHeight(7 * (CELL + GAP) + 24)
        # 必须开启鼠标追踪，否则不按下鼠标时收不到 mouseMoveEvent，悬停提示不会触发
        self.setMouseTracking(True)

    def set_summary_provider(self, provider) -> None:
        """设置 日期→当日总结文本 的回调，返回空串表示当日无总结；
        悬停时在 tooltip 中追加展示。"""
        self._summary_provider = provider

    def set_counts(self, counts: dict[str, int], months: int = 12) -> None:
        self._counts = counts
        self._end = date.today()
        # 自然月窗口（BUG-001）：起始取 months 个月前的月初，再对齐周一保证
        # 每列完整一周。对齐最多前移 6 天（上月尾日期 day≥25，不会多出
        # 月份标签），窗口内恰含 months 个自然月。
        first = months_ago_first(months, self._end)
        self._start = first - timedelta(days=first.weekday())
        self._rebuild_cells()
        self.updateGeometry()
        self.update()

    def _rebuild_cells(self) -> None:
        self._cells = []
        d = self._start
        week = 0
        while d <= self._end:
            row = d.weekday()
            x = LEFT_LABEL_W + week * (CELL + GAP)
            y = 20 + row * (CELL + GAP)
            self._cells.append((d, QRect(x, y, CELL, CELL)))
            if row == 6:
                week += 1
            d += timedelta(days=1)

    def sizeHint(self) -> QSize:
        weeks = ((self._end - self._start).days // 7) + 2
        width = LEFT_LABEL_W + weeks * (CELL + GAP) + 4
        height = 20 + 7 * (CELL + GAP) + 4
        return QSize(width, height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _empty_color(self) -> QColor:
        """空单元格颜色：按窗口背景亮度区分亮/暗主题。"""
        if self.palette().window().color().lightness() < 128:
            return QColor(EMPTY_COLOR_DARK)
        return QColor(COLOR_SCALE[0])

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 星期标签（BUG-001：完整展示周一~周日）
        painter.setPen(QPen(QColor("#8a8f98")))
        day_names = ["一", "二", "三", "四", "五", "六", "日"]
        for i, name in enumerate(day_names):
            painter.drawText(
                QRect(0, 20 + i * (CELL + GAP), LEFT_LABEL_W - 4, CELL),
                Qt.AlignRight | Qt.AlignVCenter, name,
            )

        max_count = max(self._counts.values(), default=0)
        empty_color = self._empty_color()
        for d, rect in self._cells:
            count = self._counts.get(d.isoformat(), 0)
            if count <= 0:
                painter.fillRect(rect, empty_color)
                continue
            if max_count <= 4:
                color = COLOR_SCALE[count]
            else:
                level = min(4, 1 + int((count - 1) * 3 / (max_count - 1)))
                color = COLOR_SCALE[level]
            painter.fillRect(rect, QColor(color))

        # 月份标签（按自然月首列标注；对齐产生的上月尾 day>7 不标注）
        painter.setPen(QPen(QColor("#8a8f98")))
        last_month = None
        for d, rect in self._cells:
            key = (d.year, d.month)
            if d.day <= 7 and key != last_month:
                last_month = key
                painter.drawText(rect.x(), 14, f"{d.month}月")
        painter.end()

    def _cell_at(self, pos):
        for d, rect in self._cells:
            if rect.contains(pos):
                return d, rect
        return None

    def mouseMoveEvent(self, event) -> None:
        hit = self._cell_at(event.position().toPoint())
        if hit is None:
            QToolTip.hideText()
            super().mouseMoveEvent(event)
            return
        d, rect = hit
        day = d.isoformat()
        count = self._counts.get(day, 0)
        text = f"{day} 完成 {count} 项"
        if self._summary_provider is not None:
            detail = self._summary_provider(day)
            if detail:
                text += "\n" + detail
        QToolTip.showText(self.mapToGlobal(rect.center()), text, self)
