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


class HeatmapWidget(QWidget):
    """按周为列、周一~周日为行的热力图。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts: dict[str, int] = {}
        self._start: date = date.today()
        self._end: date = date.today()
        self._cells: list[tuple[date, QRect]] = []
        self.setMinimumHeight(7 * (CELL + GAP) + 24)

    def set_counts(self, counts: dict[str, int], months: int = 12) -> None:
        self._counts = counts
        self._end = date.today()
        start = self._end - timedelta(days=months * 31)
        # 对齐到周一
        self._start = start - timedelta(days=start.weekday())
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

        # 星期标签
        painter.setPen(QPen(QColor("#8a8f98")))
        day_names = ["一", "", "三", "", "五", "", "日"]
        for i, name in enumerate(day_names):
            if name:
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

        # 月份标签
        painter.setPen(QPen(QColor("#8a8f98")))
        last_month = None
        for d, rect in self._cells:
            if d.day <= 7 and d.month != last_month:
                last_month = d.month
                painter.drawText(rect.x(), 14, f"{d.month}月")
        painter.end()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        for d, rect in self._cells:
            if rect.contains(pos):
                count = self._counts.get(d.isoformat(), 0)
                QToolTip.showText(
                    self.mapToGlobal(rect.center()),
                    f"{d.isoformat()} 完成 {count} 项", self,
                )
                return
        QToolTip.hideText()
        super().mouseMoveEvent(event)
