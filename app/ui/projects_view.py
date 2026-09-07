# -*- coding: utf-8 -*-
"""项目管理页：项目卡片（统计 + 完成进度），点击选中、双击打开看板。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from ..models import COMPLETED_STATUSES, DOING_STATUSES, Project

GRID_COLUMNS = 2


class _ProjectCard(QFrame):
    """单个项目卡片：名称、描述、工作项统计、完成进度条。"""

    clicked = Signal(int)
    double_clicked = Signal(int)

    def __init__(self, project: Project, stats: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("projectCard")
        self.setProperty("selected", False)
        self._project_id = project.id
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # 名称 + 创建日期
        head = QHBoxLayout()
        name = QLabel(project.name)
        name.setObjectName("projectCardName")
        head.addWidget(name)
        head.addStretch(1)
        created = QLabel(f"创建于 {project.created_at[:10]}")
        created.setObjectName("cardMeta")
        head.addWidget(created)
        layout.addLayout(head)

        desc = QLabel(project.description or "暂无描述")
        desc.setObjectName("projectCardDesc")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # 归属团队（R1：项目层级展示；多团队场景下便于区分）
        if project.team_name:
            team = QLabel(f"团队：{project.team_name}")
            team.setObjectName("cardMeta")
            layout.addWidget(team)

        # 工作项统计
        total = sum(stats.values())
        doing = sum(c for s, c in stats.items() if s in DOING_STATUSES)
        done = sum(c for s, c in stats.items() if s in COMPLETED_STATUSES)
        todo = total - doing - done
        stats_row = QHBoxLayout()
        for text, color in ((f"共 {total} 项", "#7a8794"), (f"待办 {todo}", "#7a8794"),
                            (f"进行中 {doing}", "#3b82f6"), (f"已完成 {done}", "#22c55e")):
            label = QLabel(text)
            label.setObjectName("projectCardStat")
            label.setStyleSheet(f"color: {color}; font-weight: bold;")
            stats_row.addWidget(label)
            stats_row.addSpacing(10)
        stats_row.addStretch(1)
        layout.addLayout(stats_row)

        # 完成进度条
        bar_row = QHBoxLayout()
        bar = QProgressBar()
        bar.setRange(0, 100)
        percent = round(done * 100 / total) if total else 0
        bar.setValue(percent)
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        pct = QLabel(f"完成 {percent}%")
        pct.setObjectName("cardMeta")
        bar_row.addWidget(bar, 1)
        bar_row.addWidget(pct)
        layout.addLayout(bar_row)

        # 打开按钮
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        open_btn = QPushButton("打开看板")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda: self.double_clicked.emit(self._project_id))
        btn_row.addWidget(open_btn)
        layout.addLayout(btn_row)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self._project_id)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.double_clicked.emit(self._project_id)
        super().mouseDoubleClickEvent(event)


class ProjectsView(QWidget):

    open_requested = Signal(int)
    create_requested = Signal()
    edit_requested = Signal()
    delete_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._projects: list[Project] = []
        self._cards: dict[int, _ProjectCard] = {}
        self._selected_id: int | None = None

        layout = QVBoxLayout(self)

        # 操作行
        top_row = QHBoxLayout()
        title = QLabel("项目管理")
        title.setObjectName("pageHeading")
        top_row.addWidget(title)
        self._count_label = QLabel("")
        self._count_label.setObjectName("cardMeta")
        top_row.addWidget(self._count_label)
        top_row.addStretch(1)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self.edit_requested.emit)
        delete_btn = QPushButton("删除")
        delete_btn.clicked.connect(self.delete_requested.emit)
        create_btn = QPushButton("新建项目")
        create_btn.setObjectName("primaryButton")
        create_btn.clicked.connect(self.create_requested.emit)
        for btn in (edit_btn, delete_btn, create_btn):
            top_row.addWidget(btn)
        layout.addLayout(top_row)

        hint = QLabel("提示：单击卡片选中（供编辑/删除），双击卡片或点「打开看板」进入项目")
        hint.setObjectName("cardMeta")
        layout.addWidget(hint)

        # 卡片区
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._grid_container = QWidget()
        self._grid = QGridLayout(self._grid_container)
        self._grid.setSpacing(10)
        self._grid.setContentsMargins(0, 4, 0, 4)
        self._scroll.setWidget(self._grid_container)
        layout.addWidget(self._scroll, 1)

    # ---------- 数据 ----------

    def set_data(self, projects: list[Project],
                 status_counts: dict[int, dict]) -> None:
        self._projects = projects
        self._cards = {}
        # 清空网格重建
        while self._grid.count():
            child = self._grid.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()
        # 重置历史行 stretch，避免残留 stretch 拉高后续卡片
        for r in range(self._grid.rowCount()):
            self._grid.setRowStretch(r, 0)
        # 两列等宽
        for c in range(GRID_COLUMNS):
            self._grid.setColumnStretch(c, 1)

        self._count_label.setText(f"共 {len(projects)} 个项目")
        if not projects:
            empty = QLabel("还没有项目，点击右上角「新建项目」开始")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color: #7a8794; padding: 48px;")
            self._grid.addWidget(empty, 0, 0, 1, GRID_COLUMNS)
            return

        for i, p in enumerate(projects):
            card = _ProjectCard(p, status_counts.get(p.id, {}))
            card.clicked.connect(self._select)
            card.double_clicked.connect(self.open_requested.emit)
            self._grid.addWidget(card, i // GRID_COLUMNS, i % GRID_COLUMNS)
            self._cards[p.id] = card
        # 末尾空白行吸收多余高度，卡片行保持自然高度
        last_row = (len(projects) - 1) // GRID_COLUMNS
        self._grid.setRowStretch(last_row + 1, 1)

        # 保持/初始化选中
        if self._selected_id not in self._cards:
            self._selected_id = projects[0].id if projects else None
        self._refresh_selected()

    def selected_project(self) -> Project | None:
        for p in self._projects:
            if p.id == self._selected_id:
                return p
        return None

    def select_project(self, project_id: int) -> None:
        self._select(project_id)

    # ---------- 交互 ----------

    def _select(self, project_id: int) -> None:
        self._selected_id = project_id
        self._refresh_selected()

    def _refresh_selected(self) -> None:
        for pid, card in self._cards.items():
            card.set_selected(pid == self._selected_id)
