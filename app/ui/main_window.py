# -*- coding: utf-8 -*-
"""主窗口：左侧导航 + 右侧多视图 + 托盘提醒 + 主题/备份。"""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QStyle, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget,
    QListWidget,
)

from .. import auth, backup, database, notifier, permissions, repository, resource_path, services, updater
from ..models import PRIORITY_LABELS, PRIORITY_ORDER, TYPE_LABELS, TYPE_ORDER
from ..theme import apply_theme
from ..version import APP_VERSION
from .board_view import BoardView
from .bulk_edit_dialog import BulkEditDialog
from .bulk_item_dialog import BulkItemDialog
from .daily_view import DailyView
from .dashboard_view import DashboardView, format_day_summary, make_avatar_pixmap
from .heatmap_widget import months_ago_first
from .list_view import ListView
from .login_dialog import PasswordDialog
from .org_view import OrgView
from .project_dialog import ProjectDialog
from .projects_view import ProjectsView
from .update_dialog import UpdateDialog
from .user_dialog import UserDialog
from .workitem_dialog import WorkItemDialog

ICON_PATH = resource_path("assets/icon.ico")


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        # R5/缺陷清单 OPT-003：标题仅展示公司名（去掉「- 项目管理」后缀，
        # 公司名变更后由 _apply_company_title 即时刷新）
        self.setWindowTitle(repository.company_name() or "ache-manager")
        self.resize(1200, 760)
        # OPT-001：状态栏不再显示内容（当前成员移至右上角用户菜单）
        self.statusBar().hide()
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        # 状态
        self._current_nav: str | int = "dashboard"
        self._project_view = "board"
        self._projects: list = []
        self._type_filters = set(TYPE_ORDER)
        self._priority_filter = ""
        self._assignee_filter = ""  # ""=全部 "mine"=我的 "unassigned"=未指派 int=指定成员
        self._keyword = ""
        self._notified: set[tuple[int, str]] = set()
        self._really_quit = False
        # 退出登录标记：由 main() 检查，决定回到登录窗口还是结束进程
        self._logged_out = False
        self._latest_release: dict | None = None
        self._check_worker: updater.UpdateCheckWorker | None = None

        # 鉴权上下文与可见项目白名单（None=不受限）。补 G3：不再只在构造时算一次，
        # 页面切换、从托盘唤回、定时提醒前均重算，使其他会话的授权改动能被感知。
        # 2.0.2：白名单随团队上下文（D5 切换器）收窄，重算逻辑不变。
        self._auth: auth.AuthContext | None = None
        self._visible: list[int] | None = None
        # R4：导航模块 key 列表（row→key 映射的 key 侧），由 rebuild_nav 维护
        self._nav_keys: list[str] = []

        self._build_central()
        self._build_tray()
        # 先按本机记忆回退团队上下文（D15），再重算白名单，避免启动时读到失效团队
        self._rebuild_team_switcher()
        self._refresh_visibility()

        # 定时提醒：启动时 + 每小时
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._check_due_items)
        self._timer.start(3600 * 1000)
        QTimer.singleShot(1500, self._check_due_items)

        # 定时备份：启动后 + 每小时检查当日是否已备份
        self._backup_timer = QTimer(self)
        self._backup_timer.timeout.connect(self._auto_backup_scheduled)
        self._backup_timer.start(3600 * 1000)
        QTimer.singleShot(3000, self._auto_backup_scheduled)

        # 启动 3 秒后静默检查一次软件更新
        QTimer.singleShot(3000, lambda: self._check_update(manual=False))

        self.refresh_projects_nav()
        self._load_assignee_options()
        # 成员名单按 6.3 隔离（R4 唯一入口 auth.visible_users）
        self._daily.set_members(auth.visible_users(self._auth))
        self._update_user_menu()
        self.navigate("dashboard")

    # ================= 界面构建 =================

    def _build_project_bar(self, page_layout: QVBoxLayout) -> None:
        """项目管理栏：项目选择 + 视图切换 + 新建（第一行），筛选（第二行）。"""
        bar = QFrame()
        bar.setObjectName("projectBar")
        bar_layout = QVBoxLayout(bar)
        bar_layout.setContentsMargins(4, 4, 4, 4)
        bar_layout.setSpacing(6)

        # 第一行：项目选择、视图切换、新建工作项
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("项目"))
        self._project_combo = QComboBox()
        self._project_combo.setMinimumWidth(180)
        self._project_combo.currentIndexChanged.connect(self._on_project_combo_changed)
        row1.addWidget(self._project_combo)
        row1.addSpacing(12)
        row1.addWidget(QLabel("视图"))
        self._view_btn_group = QButtonGroup(self)
        self._view_btn_group.setExclusive(True)
        self._board_btn = QPushButton("看板")
        self._board_btn.setCheckable(True)
        self._board_btn.setChecked(True)
        self._list_btn = QPushButton("列表")
        self._list_btn.setCheckable(True)
        self._view_btn_group.addButton(self._board_btn, 0)
        self._view_btn_group.addButton(self._list_btn, 1)
        self._view_btn_group.idClicked.connect(self._on_view_mode_changed)
        row1.addWidget(self._board_btn)
        row1.addWidget(self._list_btn)
        row1.addStretch(1)
        new_btn = QPushButton("新建工作项")
        new_btn.setObjectName("primaryButton")
        new_btn.clicked.connect(lambda: self._new_item())
        row1.addWidget(new_btn)
        bulk_btn = QPushButton("批量新建")
        bulk_btn.clicked.connect(self._bulk_new_item)
        row1.addWidget(bulk_btn)
        bar_layout.addLayout(row1)

        # 第二行：筛选条件 + 泳道分组
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("筛选"))
        self._type_checks: dict[str, QCheckBox] = {}
        for t in TYPE_ORDER:
            check = QCheckBox(TYPE_LABELS[t])
            check.setChecked(True)
            check.toggled.connect(self._on_filter_changed)
            row2.addWidget(check)
            self._type_checks[t] = check
        row2.addSpacing(8)
        row2.addWidget(QLabel("优先级"))
        self._priority_combo = QComboBox()
        self._priority_combo.addItem("全部", "")
        for p in PRIORITY_ORDER:
            self._priority_combo.addItem(PRIORITY_LABELS[p], p)
        self._priority_combo.currentIndexChanged.connect(self._on_filter_changed)
        row2.addWidget(self._priority_combo)
        row2.addSpacing(8)
        row2.addWidget(QLabel("负责人"))
        self._assignee_combo = QComboBox()
        self._assignee_combo.currentIndexChanged.connect(self._on_filter_changed)
        row2.addWidget(self._assignee_combo)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("搜索标题 / 详情")
        self._search_edit.setFixedWidth(180)
        self._search_edit.textChanged.connect(self._on_filter_changed)
        row2.addWidget(self._search_edit)
        row2.addSpacing(8)
        row2.addWidget(QLabel("泳道"))
        self._grouping_combo = QComboBox()
        self._grouping_combo.addItem("按类型", "type")
        self._grouping_combo.addItem("按优先级", "priority")
        self._grouping_combo.addItem("不分组", "none")
        self._grouping_combo.currentIndexChanged.connect(self._on_grouping_changed)
        row2.addWidget(self._grouping_combo)
        row2.addStretch(1)
        bar_layout.addLayout(row2)

        page_layout.addWidget(bar)

    def _build_central(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(6, 6, 6, 6)

        # ---------- 左侧导航 ----------
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(230)
        side = QVBoxLayout(sidebar)

        # 团队切换器（D5）：选定具体团队后项目/看板/列表/每日进度全部限定该团队
        side.addWidget(QLabel("当前团队"))
        self._team_combo = QComboBox()
        self._team_combo.currentIndexChanged.connect(self._on_team_switched)
        side.addWidget(self._team_combo)
        side.addSpacing(8)

        side.addWidget(QLabel("导航"))
        self._nav_list = QListWidget()
        self._nav_list.setObjectName("navList")
        # 不获取焦点，避免 Windows 风格绘制刺眼的焦点框
        self._nav_list.setFocusPolicy(Qt.NoFocus)
        # R4：导航项由 rebuild_nav 按权限动态填充，此处只建壳；
        # 行号不与页面对应，点击经 _nav_keys 映射到模块 key
        self._resize_nav_to_content()
        self._nav_list.currentRowChanged.connect(self._on_nav_changed)
        side.addWidget(self._nav_list)

        side.addStretch(1)
        # OPT-001：工具按钮收拢到右上角用户菜单，侧栏底部仅保留退出登录
        self._logout_btn = QPushButton("退出登录")
        self._logout_btn.clicked.connect(self._logout)
        side.addWidget(self._logout_btn)

        root.addWidget(sidebar)

        # ---------- 右侧视图（顶栏：右上角用户菜单 OPT-001 + 视图栈） ----------
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        topbar = QHBoxLayout()
        topbar.setContentsMargins(8, 6, 12, 6)
        topbar.addStretch(1)
        self._user_btn = QToolButton()
        self._user_btn.setObjectName("userMenuBtn")
        self._user_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._user_btn.setPopupMode(QToolButton.InstantPopup)
        self._user_menu = QMenu(self._user_btn)
        self._theme_action = self._user_menu.addAction(
            "切换暗色", self._toggle_theme)
        self._user_menu.addAction("修改密码", self._change_password)
        self._update_action = self._user_menu.addAction(
            "检查更新", self._on_update_clicked)
        self._user_btn.setMenu(self._user_menu)
        topbar.addWidget(self._user_btn)
        right_layout.addLayout(topbar)
        root.addWidget(right, 1)

        # ---------- 右侧视图 ----------
        self._stack = QStackedWidget()
        self._dashboard = DashboardView()
        self._daily = DailyView()
        self._projects_view = ProjectsView()
        self._org = OrgView()

        # 项目页：顶部项目管理栏 + 下方看板/列表
        project_page = QWidget()
        page_layout = QVBoxLayout(project_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(6)
        self._build_project_bar(page_layout)
        self._content_stack = QStackedWidget()
        self._board = BoardView()
        self._list = ListView()
        self._content_stack.addWidget(self._board)   # 0 看板
        self._content_stack.addWidget(self._list)    # 1 列表
        page_layout.addWidget(self._content_stack, 1)

        self._stack.addWidget(self._dashboard)      # 0
        self._stack.addWidget(self._daily)          # 1
        self._stack.addWidget(self._projects_view)  # 2
        self._stack.addWidget(project_page)         # 3
        self._stack.addWidget(self._org)            # 4 组织管理
        # R4 兜底（7.1 配套要点 3）：无任何模块权限的成员不白屏，显示占位页。
        # dashboard.view 对全部内置角色默认授予，该页仅在权限被极端裁剪时出现。
        placeholder = QLabel("当前成员没有任何可见模块权限，请联系管理员开通。")
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setWordWrap(True)
        placeholder.setStyleSheet("color: #7a8794; padding: 48px;")
        self._stack.addWidget(placeholder)          # 5 占位页
        right_layout.addWidget(self._stack, 1)
        self.setCentralWidget(central)

        # 页面 key → widget（7.1 配套要点 1）：导航项动态增删，页面顺序固定，
        # 两套索引必须解耦；页面 key 与模块 key 一致（permissions.MODULES）
        self._project_page = project_page
        self._pages: dict[str, QWidget] = {
            "dashboard": self._dashboard,
            "daily": self._daily,
            "projects": self._projects_view,
            "org": self._org,
            "placeholder": placeholder,
        }

        # 信号连接
        self._dashboard.edit_profile_requested.connect(self._edit_profile)
        self._dashboard.edit_item_requested.connect(self._edit_item)
        self._dashboard.jump_project_requested.connect(self.jump_to_project)
        self._dashboard.mine_filter_changed.connect(self._refresh_dashboard)
        # 热力图悬停提示：当日各项目开始/完成总结（无动态的项目不展示）
        self._dashboard.set_summary_provider(
            lambda day: format_day_summary(
                repository.day_summary(day, self._visible))
        )
        self._daily.filter_changed.connect(self._on_daily_filter_changed)
        self._board.item_moved.connect(self._on_item_moved)
        self._board.edit_requested.connect(self._edit_item)
        self._board.delete_requested.connect(self._delete_item)
        self._list.edit_requested.connect(self._edit_item)
        self._list.delete_requested.connect(self._delete_item)
        self._list.bulk_edit_requested.connect(self._bulk_edit_items)
        self._projects_view.open_requested.connect(self.jump_to_project)
        self._projects_view.create_requested.connect(self._new_project)
        self._projects_view.edit_requested.connect(self._edit_project)
        self._projects_view.delete_requested.connect(self._delete_project)
        # 公司名称变更后即时刷新主窗口与托盘标题（R5，无需重启）
        self._org.company_updated.connect(self._apply_company_title)

    def _build_tray(self) -> None:
        self._tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.windowIcon() if ICON_PATH.exists() else self.style().standardIcon(
            QStyle.StandardPixmap.SP_ComputerIcon
        )
        self._tray = QSystemTrayIcon(icon, self)
        menu = QMenu()
        show_action = menu.addAction("显示主窗口")
        show_action.triggered.connect(self._show_window)
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self._quit)
        self._tray.setContextMenu(menu)
        self._tray.setToolTip(repository.company_name() or "ache-manager")
        self._tray.activated.connect(
            lambda reason: self._show_window()
            if reason == QSystemTrayIcon.Trigger else None
        )
        self._tray.show()

    # ================= 导航与刷新 =================

    def navigate(self, nav: str | int) -> None:
        # 补 G3：进入任何页面前重算鉴权上下文（含团队上下文，D5）；
        # 模块可见性一并重算（R4），授权变更后导航随权限收窄/放宽
        self._refresh_visibility()
        if isinstance(nav, int) and self._visible is not None and nav not in self._visible:
            # 已失去该项目的访问权（授权被改或团队上下文切换），退回项目管理页
            nav = "projects"
        if isinstance(nav, str) and nav != "placeholder" and nav not in self._nav_keys:
            # 模块权限收窄（授权被改或团队切换）：退回首个可用模块或占位页
            nav = self._nav_keys[0] if self._nav_keys else "placeholder"
        self._current_nav = nav
        # 页面按 key 查 widget（7.1 配套要点 1），与导航行号彻底解耦
        if isinstance(nav, int):
            self._stack.setCurrentWidget(self._project_page)
            self._content_stack.setCurrentIndex(
                0 if self._project_view == "board" else 1
            )
            self._sync_project_combo()
        else:
            self._stack.setCurrentWidget(self._pages[nav])
        self._sync_nav_selection()
        self.refresh_current()

    def rebuild_nav(self, ctx: auth.AuthContext | None = None) -> None:
        """按权限重建导航项（R4，7.1）：数据驱动 + row→key 映射，杜绝行号错位。

        模块 key 与显示名均以 permissions.MODULES 为唯一来源；页面 key 与
        模块 key 一致，navigate 经 self._pages 查 widget。
        """
        if ctx is None:
            ctx = self._auth or auth.context()
        self._nav_keys = [
            key for key in permissions.MODULES
            if auth.can_view_module(ctx, key)
        ]
        self._nav_list.blockSignals(True)
        self._nav_list.clear()
        for key in self._nav_keys:
            self._nav_list.addItem(permissions.MODULES[key])
        self._resize_nav_to_content()
        # 保持当前导航：仍在权限集内则原位保持；项目页不高亮任何模块
        current = self._current_nav if isinstance(self._current_nav, str) else None
        if current in self._nav_keys:
            row = self._nav_keys.index(current)
        elif isinstance(self._current_nav, int):
            row = -1
        elif self._nav_keys:
            row = 0
        else:
            row = -1
        self._nav_list.setCurrentRow(row)
        self._nav_list.blockSignals(False)
        if current is not None and current not in self._nav_keys:
            # 当前模块已不可见（授权被改/启动即无权限）：转移首个可用模块或占位页
            self.navigate(self._nav_keys[0] if self._nav_keys else "placeholder")

    def _resize_nav_to_content(self) -> None:
        """导航高度刚好容纳全部导航项（7.1 配套要点 2），每次 rebuild_nav 后调用。

        QListWidget 默认垂直方向 Expanding，窗口被压矮时会被布局压缩，
        从而出现纵向滚动条；固定高度后永不出现。
        """
        self._nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._nav_list.setFixedHeight(
            sum(self._nav_list.sizeHintForRow(i)
                for i in range(self._nav_list.count()))
            + 2 * self._nav_list.frameWidth() + 2
        )

    def refresh_current(self) -> None:
        nav = self._current_nav
        if nav == "dashboard":
            self._refresh_dashboard()
        elif nav == "daily":
            self._refresh_daily()
        elif nav == "projects":
            self._refresh_projects()
        elif nav == "org":
            self._refresh_org()
        elif nav == "placeholder":
            return  # 占位页无数据可刷（7.1 兜底）
        else:
            items = repository.list_work_items(
                project_id=nav,
                types=sorted(self._type_filters) or None,
                priority=self._priority_filter or None,
                keyword=self._keyword or None,
                assignee=self._assignee_param(),
            )
            self._board.set_items(items)
            self._list.set_items(items)

    def _assignee_param(self):
        """负责人过滤下拉框值 → repository 查询参数。"""
        value = self._assignee_filter
        if value in ("", None):
            return None
        if value == "mine":
            return database.current_user_id()
        return value  # "unassigned" 或成员 id

    def _refresh_dashboard(self) -> None:
        assignee = None
        if self._dashboard.mine_only():
            assignee = database.current_user_id()
        items = repository.list_work_items(
            only_open=True, order="deadline", assignee=assignee,
            project_ids=self._visible)
        # BUG-001：数据查询窗口与热力图渲染窗口共用自然月起点
        since = months_ago_first(12).isoformat()
        heatmap_counts = repository.daily_completed_counts(since, self._visible)
        self._dashboard.set_data(
            repository.get_current_user(),
            repository.dashboard_stats(database.current_user_id(), self._visible),
            items, heatmap_counts,
        )

    def _refresh_projects(self) -> None:
        projects = repository.list_projects(self._visible)
        self._projects_view.set_data(
            projects, repository.project_status_counts(self._visible))

    def _refresh_org(self) -> None:
        self._org.refresh()
        # 成员名单变化后同步负责人过滤与每日进度成员筛选（6.3 隔离名单）
        self._load_assignee_options()
        self._daily.set_members(auth.visible_users(self._auth))

    def _refresh_daily(self) -> None:
        end = date.today()
        start = end - timedelta(days=self._daily.range_days() - 1)
        entries = repository.activity_entries_between(
            start.isoformat(), end.isoformat(),
            self._daily.action_filter() or None,
            actor_id=self._daily.member_filter() or None,
            project_ids=self._visible,
        )
        self._daily.set_data(entries)

    def refresh_projects_nav(self, select_id: int | None = None) -> None:
        """重建项目选择下拉框（仅含当前成员可见的项目）。"""
        self._projects = repository.list_projects(self._visible)
        self._project_combo.blockSignals(True)
        self._project_combo.clear()
        for p in self._projects:
            self._project_combo.addItem(p.name, p.id)
        self._project_combo.blockSignals(False)
        if select_id is not None:
            self.navigate(select_id)
        else:
            self._sync_project_combo()
            self._sync_nav_selection()

    def _sync_project_combo(self) -> None:
        self._project_combo.blockSignals(True)
        index = -1
        if isinstance(self._current_nav, int):
            index = next(
                (i for i, p in enumerate(self._projects)
                 if p.id == self._current_nav),
                -1,
            )
        self._project_combo.setCurrentIndex(index)
        self._project_combo.blockSignals(False)

    def _sync_nav_selection(self) -> None:
        current = self._current_nav if isinstance(self._current_nav, str) else None
        row = self._nav_keys.index(current) if current in self._nav_keys else -1
        self._nav_list.blockSignals(True)
        self._nav_list.setCurrentRow(row)
        self._nav_list.blockSignals(False)

    def jump_to_project(self, project_id: int) -> None:
        self.navigate(project_id)

    # ================= 事件处理 =================

    def _on_nav_changed(self, row: int) -> None:
        # row→key 映射（7.1）：导航项按权限动态增删后，行号不再与页面一一对应
        if 0 <= row < len(self._nav_keys):
            self.navigate(self._nav_keys[row])

    # ---------- 团队切换器（D5 / D15） ----------

    def _rebuild_team_switcher(self) -> None:
        """重建团队切换器：管理员列全部团队，普通成员仅列自己加入的团队。

        记忆的团队已被删除或自己已被移出时，静默回退到「全部（我参与的）」
        并写回本机状态，不弹错误框（D15）；一个团队都不属于时仅剩「全部」项。
        """
        ctx = auth.context()
        if ctx.is_platform_admin or ctx.is_company_admin:
            teams = repository.list_teams()
        else:
            user = repository.get_current_user()
            teams = repository.list_teams_of_user(user.id) if user else []
        remembered = database.current_team_id()
        if remembered is not None and not any(t.id == remembered for t in teams):
            remembered = None
            database.set_current_team_id(None)
        self._team_combo.blockSignals(True)
        self._team_combo.clear()
        self._team_combo.addItem("★ 全部（我参与的）", None)
        for team in teams:
            self._team_combo.addItem(team.name, team.id)
        self._team_combo.setCurrentIndex(max(self._team_combo.findData(remembered), 0))
        self._team_combo.blockSignals(False)

    def _on_team_switched(self, index: int) -> None:
        if index < 0:
            return
        # 切换团队 = 切换数据上下文：写回本机状态后强制重建鉴权上下文（8.1），
        # 不复用旧白名单，杜绝切换后越权残留。重走 navigate：项目越权退回、
        # 模块权限随团队角色收窄（如新团队无组织权限）均在 navigate 内统一处理。
        database.set_current_team_id(self._team_combo.itemData(index))
        self.refresh_projects_nav()
        self.navigate(self._current_nav)

    def _apply_company_title(self) -> None:
        """公司名称变更后即时刷新主窗口与托盘标题（R5/OPT-003，无需重启）。"""
        self.setWindowTitle(repository.company_name() or "ache-manager")
        if self._tray is not None:
            self._tray.setToolTip(repository.company_name() or "ache-manager")

    def _on_project_combo_changed(self, index: int) -> None:
        if index < 0:
            return
        project_id = self._project_combo.itemData(index)
        if project_id is not None:
            self.navigate(project_id)

    def _on_daily_filter_changed(self) -> None:
        if self._current_nav == "daily":
            self._refresh_daily()

    def _on_view_mode_changed(self, button_id: int) -> None:
        self._project_view = "board" if button_id == 0 else "list"
        if isinstance(self._current_nav, int):
            self._content_stack.setCurrentIndex(button_id)
            self.refresh_current()
            return
        # 当前未在项目页：自动进入第一个项目，保证切换始终生效
        if self._projects:
            self.navigate(self._projects[0].id)
        else:
            QMessageBox.information(self, "提示", "请先新建一个项目")

    def _on_filter_changed(self, *_args) -> None:
        self._type_filters = {
            t for t, check in self._type_checks.items() if check.isChecked()
        }
        self._priority_filter = self._priority_combo.currentData()
        self._assignee_filter = self._assignee_combo.currentData()
        self._keyword = self._search_edit.text().strip()
        if isinstance(self._current_nav, int):
            self.refresh_current()

    def _load_assignee_options(self) -> None:
        """重建负责人过滤下拉框（保留当前选择；名单按 6.3 隔离）。"""
        selected = self._assignee_filter
        self._assignee_combo.blockSignals(True)
        self._assignee_combo.clear()
        self._assignee_combo.addItem("全部", "")
        self._assignee_combo.addItem("我的", "mine")
        self._assignee_combo.addItem("未指派", "unassigned")
        for user in auth.visible_users(self._auth):
            self._assignee_combo.addItem(user.name, user.id)
        index = self._assignee_combo.findData(selected)
        self._assignee_combo.setCurrentIndex(max(index, 0))
        self._assignee_combo.blockSignals(False)

    def _on_grouping_changed(self, _index: int) -> None:
        self._board.set_grouping(self._grouping_combo.currentData())

    # ---------- 项目 ----------

    def _new_project(self) -> None:
        dlg = ProjectDialog(parent=self)
        if dlg.exec() == ProjectDialog.Accepted:
            data = dlg.get_data()
            try:
                project = services.create_project(
                    data["name"], data["description"], team_id=data.get("team_id"))
            except services.BusinessError as exc:
                QMessageBox.warning(self, "提示", str(exc))
                return
            member_ids = dlg.member_ids()
            if member_ids is not None:
                try:
                    services.update_project_members(project.id, member_ids)
                except services.BusinessError as exc:
                    QMessageBox.warning(self, "提示", str(exc))
            self._refresh_visibility()
            self.refresh_projects_nav()
            self.navigate("projects")
            self._projects_view.select_project(project.id)

    def _current_project(self):
        if isinstance(self._current_nav, int):
            return repository.get_project(self._current_nav)
        return None

    def _edit_project(self) -> None:
        project = self._projects_view.selected_project()
        if project is None:
            project = self._current_project()
        if project is None:
            QMessageBox.information(self, "提示", "请先在项目管理页选择一个项目")
            return
        dlg = ProjectDialog(project, self)
        if dlg.exec() == ProjectDialog.Accepted:
            data = dlg.get_data()
            try:
                # team_id 仅在对话框启用团队选择（管理员）时返回，否则保持原归属
                services.update_project(
                    project.id, data["name"], data["description"],
                    team_id=data.get("team_id", repository._KEEP))
            except services.BusinessError as exc:
                QMessageBox.warning(self, "提示", str(exc))
            member_ids = dlg.member_ids()
            if member_ids is not None:
                try:
                    services.update_project_members(project.id, member_ids)
                except services.BusinessError as exc:
                    QMessageBox.warning(self, "提示", str(exc))
            self._refresh_visibility()
            self.refresh_projects_nav()
            self.refresh_current()

    def _delete_project(self) -> None:
        project = self._projects_view.selected_project()
        if project is None:
            project = self._current_project()
        if project is None:
            QMessageBox.information(self, "提示", "请先在项目管理页选择一个项目")
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除项目「{project.name}」将同时删除其下所有工作项与附件，确定？",
        )
        if answer == QMessageBox.Yes:
            services.delete_project(project.id)
            self._refresh_visibility()
            self.refresh_projects_nav()
            self.navigate("projects")

    # ---------- 工作项 ----------

    def _new_item(self) -> None:
        project_id = self._current_nav if isinstance(self._current_nav, int) else None
        if project_id is None:
            project = self._current_project()
            if project is None:
                QMessageBox.information(self, "提示", "请先创建并选择一个项目")
                return
            project_id = project.id
        dlg = WorkItemDialog(parent=self)
        if dlg.exec() == WorkItemDialog.Accepted:
            data = dlg.get_data()
            services.create_work_item(
                project_id, data["type"], data["title"], data["description"],
                status=data["status"], priority=data["priority"],
                deadline=data["deadline"], assignee_id=data["assignee_id"],
            )
            self.refresh_current()

    def _bulk_new_item(self) -> None:
        project_id = self._current_nav if isinstance(self._current_nav, int) else None
        if project_id is None:
            QMessageBox.information(self, "提示", "请先选择一个项目")
            return
        dlg = BulkItemDialog(parent=self)
        if dlg.exec() == BulkItemDialog.Accepted:
            data = dlg.get_data()
            for title in data["titles"]:
                services.create_work_item(
                    project_id, data["type"], title,
                    status=data["status"], priority=data["priority"],
                    deadline=data["deadline"], assignee_id=data["assignee_id"],
                )
            self.refresh_current()

    def _edit_item(self, item_id: int) -> None:
        item = repository.get_work_item(item_id)
        if item is None:
            return
        dlg = WorkItemDialog(item, parent=self)
        if dlg.exec() == WorkItemDialog.Accepted:
            data = dlg.get_data()
            try:
                services.update_work_item(
                    item_id, data["title"], data["description"],
                    data["priority"], data["deadline"], data["status"],
                    assignee_id=data["assignee_id"],
                )
            except services.BusinessError as exc:
                QMessageBox.warning(self, "提示", str(exc))
            self.refresh_current()

    def _bulk_edit_items(self, item_ids: list[int]) -> None:
        items = [repository.get_work_item(i) for i in item_ids]
        items = [i for i in items if i is not None]
        if not items:
            return
        dlg = BulkEditDialog(items, parent=self)
        if dlg.exec() != BulkEditDialog.Accepted:
            return
        data = dlg.get_data()
        try:
            modified, errors = services.bulk_update_items(
                [i.id for i in items],
                column_key=data["column"],
                priority=data["priority"],
                deadline_mode=data["deadline_mode"],
                deadline=data["deadline"],
                type_=data["type"],
                assignee_mode=data["assignee_mode"],
                assignee_id=data["assignee_id"],
            )
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        message = f"已修改 {modified} 个工作项"
        if errors:
            message += "，跳过 " + str(len(errors)) + " 项：\n" + "\n".join(errors[:10])
            QMessageBox.warning(self, "批量修改", message)
        else:
            QMessageBox.information(self, "批量修改", message)
        self.refresh_current()

    def _delete_item(self, item_id: int) -> None:
        item = repository.get_work_item(item_id)
        if item is None:
            return
        answer = QMessageBox.question(self, "确认删除", f"删除工作项「{item.title}」？")
        if answer == QMessageBox.Yes:
            services.delete_work_item(item_id)
            self.refresh_current()

    def _on_item_moved(self, item_id: int, target_status: str) -> None:
        try:
            services.change_status(item_id, target_status)
        except services.BusinessError as exc:
            QMessageBox.warning(self, "无法移动", str(exc))
        self.refresh_current()

    # ---------- 用户 ----------

    def _edit_profile(self) -> None:
        user = repository.get_current_user()
        if user is None:
            return
        dlg = UserDialog(user, first_run=False, parent=self)
        if dlg.exec() == UserDialog.Accepted:
            data = dlg.get_data()
            repository.update_user(user.id, data["name"], data["title"],
                                   data["avatar_path"])
            self._load_assignee_options()
            self._daily.set_members(auth.visible_users(self._auth))
            self._update_user_menu()
            self.refresh_current()

    # ---------- 可见性 ----------

    def _refresh_visibility(self) -> None:
        """重算鉴权上下文与可见项目白名单（补 G3）。

        2.0.0 仅在项目成员变动后由调用方显式触发；授权也可能由管理员在其他会话
        中改动，故现在同样在页面切换、从托盘唤回、定时提醒前重算。走 auth 而非直接
        调 repository，是为 2.0.2 叠加团队维度时只改 auth 一处。

        2.0.4：模块可见性（R4）一并重算——授权变更后导航随权限收窄/放宽；
        集合未变时不重建，避免选中态闪烁。
        """
        self._auth = auth.context()
        self._visible = auth.visible_project_ids(self._auth)
        keys = [
            key for key in permissions.MODULES
            if auth.can_view_module(self._auth, key)
        ]
        if keys != self._nav_keys:
            self.rebuild_nav(self._auth)

    def _change_password(self) -> None:
        dlg = PasswordDialog("修改密码", require_old=True, parent=self)
        if dlg.exec() != PasswordDialog.Accepted:
            return
        try:
            services.change_password(
                database.current_user_id(), dlg.old_password(), dlg.new_password())
        except services.BusinessError as exc:
            QMessageBox.warning(self, "提示", str(exc))
            return
        QMessageBox.information(self, "修改密码", "密码修改成功")

    def _update_user_menu(self) -> None:
        """右上角用户菜单按钮显示当前成员（OPT-001，状态栏已停用）。"""
        user = repository.get_current_user()
        if user:
            self._user_btn.setText(user.name)
            self._user_btn.setIcon(QIcon(make_avatar_pixmap(user, 32)))

    # ---------- 主题 ----------

    def _toggle_theme(self) -> None:
        current = repository.get_setting("theme", "light")
        new_theme = "dark" if current == "light" else "light"
        repository.set_setting("theme", new_theme)
        apply_theme(QApplication.instance(), new_theme)
        self._update_theme_button()

    def _update_theme_button(self) -> None:
        current = repository.get_setting("theme", "light")
        self._theme_action.setText(
            "切换暗色" if current == "light" else "切换亮色")

    # ---------- 备份 ----------

    def _auto_backup_scheduled(self) -> None:
        """定时自动备份：当日尚未备份则备份一次（静默失败）。"""
        if getattr(self, "_backup_disabled", False):
            return
        try:
            backup.auto_backup()
        except OSError:
            pass

    # ---------- 软件更新 ----------

    def _on_update_clicked(self) -> None:
        # 已有新版缓存：直接展示更新内容；否则先检查
        if self._latest_release is not None:
            self._show_update_dialog(self._latest_release)
        else:
            self._check_update(manual=True)

    def _check_update(self, manual: bool) -> None:
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        if manual:
            self._update_action.setText("正在检查…")
            self._update_action.setEnabled(False)
        self._check_worker = updater.UpdateCheckWorker(self)
        self._check_worker.finished_check.connect(
            lambda result: self._on_update_checked(result, manual)
        )
        self._check_worker.start()

    def _on_update_checked(self, result: dict, manual: bool) -> None:
        self._update_action.setEnabled(True)
        self._update_action.setText("检查更新")
        if "error" in result:
            if manual:
                QMessageBox.warning(self, "检查更新失败", result["error"])
            return
        repository.set_setting("last_update_check", date.today().isoformat())
        if not result["has_update"]:
            self._latest_release = None
            if manual:
                QMessageBox.information(
                    self, "软件更新", f"当前 v{APP_VERSION} 已是最新版本")
            return
        self._latest_release = result
        # 发现新版本：按钮切换为提示态（跳过版本不自动提示）
        if repository.get_setting("skip_version") != result["version"]:
            self._update_action.setText(f"发现新版本 v{result['version']}")
        # 手动检查直接弹出更新内容与确认；自动检查仅提示
        if manual:
            self._show_update_dialog(result)

    def _show_update_dialog(self, info: dict) -> None:
        dlg = UpdateDialog(info, parent=self)
        dlg.install_requested.connect(self._install_update)
        if dlg.exec() == UpdateDialog.SKIP_CODE:
            repository.set_setting("skip_version", info["version"])
            self._latest_release = None
            self._update_btn.setText("检查更新")

    def _install_update(self, installer_path: str) -> None:
        """下载完成：静默启动安装程序并退出应用，安装完成后自动重启。"""
        updater.launch_installer(installer_path)
        self._really_quit = True
        database.close()
        QApplication.quit()

    # ---------- 提醒 ----------

    def _check_due_items(self) -> None:
        if self._tray is None:
            return
        # 补 G3：按最新白名单推送，避免提醒已失去访问权的项目
        self._refresh_visibility()
        due_today, overdue = notifier.find_due_items(project_ids=self._visible)
        today = date.today().isoformat()
        messages = []
        for item in due_today:
            key = (item.id, today)
            if key not in self._notified:
                self._notified.add(key)
                messages.append(f"[今日到期] [{item.project_name}] {item.title}")
        for item in overdue:
            key = (item.id, today)
            if key not in self._notified:
                self._notified.add(key)
                messages.append(f"[已超期 {item.deadline}] [{item.project_name}] {item.title}")
        if messages:
            body = "\n".join(messages[:10])
            if len(messages) > 10:
                body += f"\n…等 {len(messages)} 项"
            self._tray.showMessage("截止日期提醒", body, QSystemTrayIcon.Warning, 8000)

    # ---------- 窗口行为 ----------

    @property
    def logged_out(self) -> bool:
        """本轮主窗口是否以「退出登录」方式结束（供 main() 循环判断）。"""
        return self._logged_out

    def _logout(self) -> None:
        """退出当前账户：清除本机登录态与团队记忆后回到登录窗口。

        团队切换器记忆一并清除，避免下一账户继承上一账户的团队上下文。
        """
        answer = QMessageBox.question(self, "退出登录", "确定退出当前账户？")
        if answer != QMessageBox.Yes:
            return
        self._logged_out = True
        self._really_quit = True   # 关闭窗口时不隐藏到托盘
        database.set_current_user_id(None)
        database.set_current_team_id(None)
        if self._tray is not None:
            self._tray.hide()
        self.close()
        QApplication.quit()        # 结束本轮事件循环，由 main() 重新走登录

    def _show_window(self) -> None:
        # 补 G3：从托盘唤回时经 navigate 重算可见性并刷新当前页（已越权的项目会自动退回）
        self.navigate(self._current_nav)
        self.showNormal()
        self.activateWindow()

    def _quit(self) -> None:
        self._really_quit = True
        QApplication.quit()

    def closeEvent(self, event) -> None:
        # 关闭按钮 = 隐藏到托盘，保证提醒常驻；托盘不可用时直接退出
        if self._really_quit or self._tray is None:
            event.accept()
            return
        event.ignore()
        self.hide()
        self._tray.showMessage(
            "ache-manager", "应用已最小化到托盘，截止日期提醒仍会按时推送。",
            QSystemTrayIcon.Information, 3000,
        )
