# -*- coding: utf-8 -*-
"""导航权限管控测试（R4，2.0.4）：row→key 映射、模块可见性、页签可见性、占位页。

对应计划书 10.2 标注 2.0.4 的用例：
- 导航隐藏「每日进度」后点击剩余各项，每项打开正确页面（row→key 映射）；
- 成员无任何 org.* 权限点，「组织管理」导航项不出现；
- 成员仅有 org.team.view，组织管理可见但只显示「团队」页签；
- 成员无任何模块权限，不白屏，显示占位页。

全部离屏渲染（QT_QPA_PLATFORM=offscreen），数据库指向 ache_manager_test。
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app import database, repository, services


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _login_as(monkeypatch, user_id) -> None:
    """模拟本机登录成员（团队上下文为「全部」，与切换器默认一致）。"""
    monkeypatch.setattr(database, "current_user_id", lambda: user_id)
    monkeypatch.setattr(database, "current_team_id", lambda: None)


def _member_with_role(monkeypatch, keys, team_name="导航团队"):
    """建团队 + 仅授予指定权限点的自定义团队角色 + 挂到新成员，返回 (成员, 角色)。

    服务层在系统上下文（db fixture 未登录态）下调用，等同管理员操作，
    不受 D9 规则 A 约束——各测试借此对权限集做精确布点。
    """
    team = services.create_team(team_name)
    role = services.create_team_role(team.id, "受限角色")
    services.set_team_role_permissions(role.id, sorted(keys))
    user = repository.create_user("导航员")
    services.set_team_members(team.id, [user.id], {user.id: role.id})
    _login_as(monkeypatch, user.id)
    return user, role


def test_nav_row_to_key_mapping(qapp, db, monkeypatch):
    """导航隐藏「每日进度」后点击剩余各项：每项打开正确页面（row→key 映射）。"""
    from app.ui.main_window import MainWindow

    _member_with_role(
        monkeypatch, {"dashboard.view", "project.view", "org.team.view"})
    window = MainWindow()
    window._backup_disabled = True  # 避免测试触发真实备份
    try:
        assert window._nav_keys == ["dashboard", "projects", "org"]
        assert [window._nav_list.item(i).text()
                for i in range(window._nav_list.count())] \
            == ["仪表盘", "项目管理", "组织管理"]

        # 逐行点击：行号必须经 _nav_keys 映射到正确模块（旧实现按行号硬编码，
        # 隐藏中间项后 row 1 会错误地打开每日进度页）
        window._nav_list.setCurrentRow(-1)
        for row, (key, widget) in enumerate([
            ("dashboard", window._dashboard),
            ("projects", window._projects_view),
            ("org", window._org),
        ]):
            window._nav_list.setCurrentRow(row)
            assert window._current_nav == key
            assert window._stack.currentWidget() is widget
    finally:
        window.close()


def test_org_nav_hidden_without_org_permission(qapp, db, monkeypatch):
    """成员无任何 org.* 权限点：「组织管理」导航项不出现。"""
    from app.ui.main_window import MainWindow

    _member_with_role(
        monkeypatch, {"dashboard.view", "daily.view", "project.view"})
    window = MainWindow()
    window._backup_disabled = True
    try:
        assert window._nav_keys == ["dashboard", "daily", "projects"]
        assert "组织管理" not in [
            window._nav_list.item(i).text()
            for i in range(window._nav_list.count())
        ]
        # 直连组织管理也会被权限收窄逻辑退回首个可用模块
        window.navigate("org")
        assert window._current_nav == "dashboard"
    finally:
        window.close()


def test_org_tab_limited_with_team_view_only(qapp, db, monkeypatch):
    """成员仅有 org.team.view：组织管理可见，但只显示「团队」页签。"""
    from app.ui.main_window import MainWindow

    _member_with_role(monkeypatch, {"dashboard.view", "org.team.view"})
    window = MainWindow()
    window._backup_disabled = True
    try:
        window.navigate("org")
        tabs = window._org._tabs
        visible = [tabs.tabText(i) for i in range(tabs.count())
                   if tabs.isTabVisible(i)]
        assert visible == ["团队"]
    finally:
        window.close()


def test_placeholder_when_no_module_permission(qapp, db, monkeypatch):
    """成员无任何模块权限：不白屏，显示占位页；强行 navigate 也回占位页。"""
    from app.ui.main_window import MainWindow

    # 自定义角色被清空成空集 = 明确剥夺全部权限（R4 起空集不再兜底默认集）
    _member_with_role(monkeypatch, set())
    window = MainWindow()
    window._backup_disabled = True
    try:
        assert window._nav_keys == []
        assert window._nav_list.count() == 0
        assert window._stack.currentWidget() is window._pages["placeholder"]
        window.navigate("dashboard")  # 直连可用模块也会被收窄逻辑送回占位页
        assert window._current_nav == "placeholder"
    finally:
        window.close()


def test_nav_rebuilds_on_grant_change(qapp, db, monkeypatch):
    """授权变更后导航动态放宽/收窄（G3 的导航延伸）；
    收窄后停留在已不可见模块会被退回首个可用模块。"""
    from app.ui.main_window import MainWindow

    _user, role = _member_with_role(
        monkeypatch, {"dashboard.view", "org.team.view"})
    window = MainWindow()
    window._backup_disabled = True
    try:
        window.navigate("org")
        assert window._current_nav == "org"

        # 管理员在别处收回 org 权限（直改库，模拟其他会话的授权变更）
        repository.set_role_permissions(role.id, ["dashboard.view"])
        window.navigate("dashboard")  # 触发重算
        assert window._nav_keys == ["dashboard"]
        window.navigate("org")
        assert window._current_nav == "dashboard"  # 已不可见，退回

        # 放宽：重新授予后导航恢复
        repository.set_role_permissions(
            role.id, ["dashboard.view", "org.team.view"])
        window.navigate("dashboard")
        assert window._nav_keys == ["dashboard", "org"]
        window.navigate("org")
        assert window._current_nav == "org"
    finally:
        window.close()


def test_role_tab_perm_tree_renders_in_team_context(qapp, db, monkeypatch):
    """团队上下文下打开「角色权限」页签：权限树渲染与勾选回填不崩。

    回归：QTreeWidgetItem.setCheckState 曾漏传列号，仅在选定团队
    （ctx.team_id 非空 → _build_perm_tree 全路径）时触发，页签级
    可见性测试与冒烟均未覆盖该路径，实机点击才暴露。
    """
    from PySide6.QtCore import Qt

    from app import permissions
    from app.ui.org_view import OrgView

    team = services.create_team("角色树团队")
    role = services.create_team_role(team.id, "角色树角色")
    user = repository.create_user("角色树成员")
    services.set_team_members(team.id, [user.id], {user.id: role.id})
    monkeypatch.setattr(database, "current_user_id", lambda: user.id)
    monkeypatch.setattr(database, "current_team_id", lambda: team.id)

    org = OrgView()
    org._role_tab.refresh()  # 崩溃回归点：建树 + 选中首角色回填
    tree = org._role_tab._perm_tree
    assert tree.topLevelItemCount() == 4  # 四个模块分组（platform_only 已跳过）
    roles = repository.list_team_roles(team.id)

    def _checked() -> set:
        return {k for k, item in org._role_tab._perm_items.items()
                if item.checkState(0) == Qt.Checked}

    def _select(role_id: int) -> None:
        org._role_tab._role_list.setCurrentRow(
            next(i for i, r in enumerate(roles) if r.id == role_id))

    # 首行选中内置「团队管理员」：回填其默认集（全部非 platform_only 权限点）
    _select(next(r.id for r in roles if r.is_team_admin))
    assert _checked() == set(permissions.TEAM_ADMIN_DEFAULT)

    # 选中新角色：无授权 → 全部未勾选
    _select(role.id)
    assert _checked() == set()

    # 授予后重新渲染：对应权限点勾选回填
    repository.set_role_permissions(role.id, ["dashboard.view", "item.view"])
    org._role_tab.refresh()
    roles = repository.list_team_roles(team.id)  # refresh 后重建行序
    _select(role.id)
    assert _checked() == {"dashboard.view", "item.view"}


def test_no_database_info_exposed_in_ui(qapp, db, monkeypatch):
    """状态栏不展示数据库连接信息（安全：不泄露服务器地址与库名）；
    当前成员由右上角用户菜单承载（OPT-001）。"""
    from app.ui.main_window import MainWindow

    _member_with_role(
        monkeypatch, {"dashboard.view", "daily.view", "project.view"})
    window = MainWindow()
    window._backup_disabled = True
    try:
        text = window.statusBar().currentMessage()
        cfg = database.config()
        assert cfg["host"] not in text
        assert cfg["database"] not in text
        # OPT-001：右上角用户菜单显示成员姓名，含三项工具；侧栏底部仅留退出登录
        user = repository.get_current_user()
        assert user.name in window._user_btn.text()
        labels = [action.text() for action in window._user_menu.actions()]
        assert labels == ["切换暗色", "修改密码", "检查更新"]
        assert window._logout_btn.text() == "退出登录"
    finally:
        window.close()


def test_heatmap_month_window(qapp):
    """BUG-001：热力图窗口为自然月，X 轴恰好 12 个不重复月份标签。"""
    from datetime import date as _date, timedelta as _td

    from app.ui.heatmap_widget import HeatmapWidget, months_ago_first

    # 跨年边界：1 月往前 11 个月 = 上年 2 月；同年边界不变
    assert months_ago_first(12, _date(2026, 1, 15)) == _date(2025, 2, 1)
    assert months_ago_first(12, _date(2026, 9, 7)) == _date(2025, 10, 1)

    w = HeatmapWidget()
    w.set_counts({}, months=12)
    first = months_ago_first(12)
    # 对齐周一后起点在起始月初前 0~6 天内（上月尾 day≥25，不会多出月份标签）
    assert first - _td(days=6) <= w._start <= first
    assert w._start.weekday() == 0
    assert w._start < w._end


def _dashboard_team_id() -> int:
    teams = repository.list_teams()
    return teams[0].id if teams else services.create_team("仪表盘团队").id


def _today_str() -> str:
    from datetime import date
    return date.today().isoformat()


def test_dashboard_jump_button_selection_state(qapp, db):
    """BUG-002：未选中行时「打开选中项目」置灰，选中后可用；
    BUG-006：截止日期列默认宽度足够展示标准日期。"""
    from app.ui.dashboard_view import DashboardView

    project = services.create_project("仪表盘项目", team_id=_dashboard_team_id())
    services.create_work_item(project.id, "task", "待办一", deadline=_today_str())
    view = DashboardView()
    try:
        view.set_data(None, {}, repository.list_work_items())
        assert not view._jump_btn.isEnabled()
        view._table.selectRow(0)
        assert view._jump_btn.isEnabled()
        view._table.clearSelection()
        assert not view._jump_btn.isEnabled()
        assert view._table.columnWidth(6) == 100
    finally:
        view.deleteLater()


def test_dashboard_empty_hint(qapp, db):
    """BUG-005：无未完成工作项时显示空态提示，有数据时隐藏。"""
    from app.ui.dashboard_view import DashboardView

    view = DashboardView()
    try:
        view.set_data(None, {}, [])
        assert view._empty_label.isVisibleTo(view._table)
        project = services.create_project("仪表盘项目", team_id=_dashboard_team_id())
        services.create_work_item(project.id, "task", "待办一")
        view.set_data(None, {}, repository.list_work_items())
        assert not view._empty_label.isVisibleTo(view._table)
    finally:
        view.deleteLater()


def test_dashboard_mine_only_persisted(qapp, db):
    """BUG-007：「只看我的」勾选状态写入 settings，重建视图后恢复。"""
    from app.ui.dashboard_view import DashboardView

    view = DashboardView()
    try:
        assert not view.mine_only()
        view._mine_check.setChecked(True)  # 触发持久化
        assert repository.get_setting("dashboard.mine_only") == "1"
    finally:
        view.deleteLater()

    view2 = DashboardView()
    try:
        assert view2.mine_only()
        view2._mine_check.setChecked(False)
        assert repository.get_setting("dashboard.mine_only") == "0"
    finally:
        view2.deleteLater()


def test_start_date_moved_into_user_dialog(qapp, db):
    """OPT-004：「使用起始」从仪表盘卡片移除，改由编辑资料弹窗只读展示。"""
    from PySide6.QtWidgets import QLabel

    from app.ui.dashboard_view import DashboardView
    from app.ui.user_dialog import UserDialog

    user = repository.create_user("起始成员")
    dlg = UserDialog(user, first_run=False)
    try:
        texts = [lb.text() for lb in dlg.findChildren(QLabel)]
        assert user.created_at[:10] in texts
    finally:
        dlg.deleteLater()

    view = DashboardView()
    try:
        view.set_data(user, {}, [])
        card_texts = [lb.text() for lb in view.findChildren(QLabel)]
        assert user.created_at[:10] not in card_texts
    finally:
        view.deleteLater()


def test_logout_clears_local_session(qapp, db, monkeypatch):
    """退出登录：确认后清除本机登录态与团队记忆，并标记 logged_out
    （由 main() 的登录循环回到登录窗口）。"""
    from PySide6.QtWidgets import QMessageBox

    from app.ui.main_window import MainWindow

    _member_with_role(monkeypatch, {"dashboard.view"})
    cleared: dict[str, object] = {}
    monkeypatch.setattr(
        database, "set_current_user_id",
        lambda v: cleared.__setitem__("user", v))
    monkeypatch.setattr(
        database, "set_current_team_id",
        lambda v: cleared.__setitem__("team", v))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    window = MainWindow()
    window._backup_disabled = True
    try:
        assert not window.logged_out
        window._logout()
        assert window.logged_out
        assert cleared == {"user": None, "team": None}
        assert window.isHidden()
    finally:
        window.close()


def test_logout_cancelled_keeps_session(qapp, db, monkeypatch):
    """确认框选否：不标记登出、不动本机登录态。"""
    from PySide6.QtWidgets import QMessageBox

    from app.ui.main_window import MainWindow

    _member_with_role(monkeypatch, {"dashboard.view"})
    cleared: dict[str, object] = {}
    monkeypatch.setattr(
        database, "set_current_user_id",
        lambda v: cleared.__setitem__("user", v))
    monkeypatch.setattr(
        database, "set_current_team_id",
        lambda v: cleared.__setitem__("team", v))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.No)

    window = MainWindow()
    window._backup_disabled = True
    try:
        window._logout()
        assert not window.logged_out
        assert cleared == {}
    finally:
        window.close()
