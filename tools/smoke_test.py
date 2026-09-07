# -*- coding: utf-8 -*-
"""离屏冒烟测试：验证所有视图可构建、切换与刷新（不弹窗）。

需要可达的 MySQL 测试库（连接参数读 TEST_MYSQL_* 环境变量，
与 pytest 一致，默认 127.0.0.1:3306 的 ache_manager_test）。
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app import config as app_config
from app import database

# 连接参数与 tests/conftest.py 同规则：TEST_MYSQL_* 环境变量 >
# 项目根 config.ini [database] 的 host/port/user/password > 本机默认值；
# 库名固定 ache_manager_test，避免清空正式业务数据。
try:
    _base = app_config.load_db_config()
except app_config.ConfigError:
    _base = {}
database.init({
    "host": os.environ.get("TEST_MYSQL_HOST") or _base.get("host", "127.0.0.1"),
    "port": int(os.environ.get("TEST_MYSQL_PORT") or _base.get("port", 3306)),
    "user": os.environ.get("TEST_MYSQL_USER") or _base.get("user", "root"),
    "password": os.environ.get("TEST_MYSQL_PASSWORD")
    if os.environ.get("TEST_MYSQL_PASSWORD") is not None
    else _base.get("password", ""),
    "database": os.environ.get("TEST_MYSQL_DATABASE") or "ache_manager_test",
})
database.reset_for_test()
database.current_user_id = lambda: None  # 冒烟测试不读真实本机配置

from app import repository, services  # noqa: E402

app = QApplication([])

from app.theme import apply_theme  # noqa: E402

apply_theme(app, "light")
repository.create_user("冒烟测试", "工程师")

from app.ui.main_window import MainWindow  # noqa: E402

win = MainWindow()
win._backup_timer.stop()   # 冒烟环境不触碰真实备份目录
win._backup_disabled = True
win.show()
app.processEvents()

# 造数据，强制走看板/列表/仪表盘/每日进度各渲染路径
_smoke_team = services.create_team("冒烟团队")   # 2.0.2 起项目必须归属团队
p = services.create_project("演示项目", team_id=_smoke_team.id)
task = services.create_work_item(p.id, "task", "任务一")
services.create_work_item(p.id, "bug", "缺陷一")
services.create_work_item(p.id, "requirement", "需求一", deadline="2000-01-01")
services.change_status(task.id, "doing")
services.change_status(task.id, "done")

win.refresh_projects_nav(select_id=p.id)
app.processEvents()
assert win._stack.currentIndex() == 3              # 项目页
assert win._content_stack.currentIndex() == 0      # 看板
win._list_btn.click()       # 项目管理栏切换到列表
app.processEvents()
assert win._content_stack.currentIndex() == 1 and win._project_view == "list"
win._board_btn.click()
app.processEvents()
assert win._content_stack.currentIndex() == 0

# 在仪表盘页点击视图切换：应自动进入第一个项目
win.navigate("dashboard")
app.processEvents()
win._list_btn.click()
app.processEvents()
assert win._current_nav == p.id and win._stack.currentIndex() == 3
assert win._content_stack.currentIndex() == 1

# 项目管理页
win._nav_list.setCurrentRow(2)
app.processEvents()
assert win._stack.currentIndex() == 2
win._projects_view.select_project(p.id)
assert win._projects_view.selected_project().id == p.id

# 回归：卡片网格重建不残留行 stretch（曾导致第三张卡片被拉高）
pv = win._projects_view
counts = repository.project_status_counts()
services.create_project("临时项目二", team_id=_smoke_team.id)
services.create_project("临时项目三", team_id=_smoke_team.id)
projects = repository.list_projects()
assert len(projects) == 3
pv.set_data(projects[:1], counts)          # 模拟只有 1 个项目时的布局
pv.set_data(projects, counts)              # 再重建 3 个项目
app.processEvents()
last_card_row = (len(projects) - 1) // 2
assert pv._grid.rowStretch(last_card_row) == 0      # 卡片行不被拉伸
assert pv._grid.rowStretch(last_card_row + 1) == 1  # 末尾空行吸收高度

# 导航 + 项目下拉切换
win._nav_list.setCurrentRow(1)   # 每日进度
app.processEvents()
assert win._stack.currentIndex() == 1
win._project_combo.setCurrentIndex(-1)
win._project_combo.setCurrentIndex(0)   # 通过下拉框进入项目
app.processEvents()
assert win._current_nav == p.id and win._stack.currentIndex() == 3

# 每日进度：范围/动作筛选
win.navigate("daily")
app.processEvents()
win._daily._range_combo.setCurrentIndex(0)   # 近 7 天
app.processEvents()
assert win._daily.range_days() == 7
win._daily._action_combo.setCurrentIndex(2)  # 仅完成
app.processEvents()
assert win._daily.action_filter() == "completed"
win._daily._action_combo.setCurrentIndex(0)
win._daily._range_combo.setCurrentIndex(1)
app.processEvents()

# 回归：时间轴同一工作项合并为一行（任务一 开始+完成 不再拆成两行），
# 行内展示开始/结束时间属性列，不再显示开始/完成动作标签
from PySide6.QtWidgets import QLabel as _QLabel
# 仅统计当前布局中的时间轴节点（排除 deleteLater 待回收的旧节点）
_tl = win._daily._timeline_layout
_nodes = [
    _tl.itemAt(i).widget() for i in range(_tl.count())
    if _tl.itemAt(i).widget() is not None
]
span_texts = [w.text() for n in _nodes for w in n.findChildren(_QLabel)]
assert any(t.startswith("开始 ") for t in span_texts)      # 开始时间属性列
assert any(t.startswith("结束 ") for t in span_texts)      # 结束时间属性列
from datetime import date as _d2
assert any(_d2.today().strftime("%m-%d") in t for t in span_texts)
assert sum(1 for t in span_texts if "任务一" in t) == 1
assert all(
    w.property("action") not in ("started", "completed")
    for n in _nodes for w in n.findChildren(_QLabel)
    if w.objectName() == "actionTag"
)

win.navigate("dashboard")   # 仪表盘（含热力图）
app.processEvents()

# 组织管理：成员账号页签按钮态随身份切换（TeamView 已迁入 OrgView，2.0.2）。
# 用临时替换模拟登录身份，不触碰真实本机配置。
win.navigate("org")
app.processEvents()
assert win._stack.currentIndex() == 4
_smoke_user = repository.list_users()[0]
_orig_current_user = database.current_user_id
database.current_user_id = lambda: _smoke_user.id
_members_tab = win._org._member_tab
try:
    _members_tab.refresh()                          # 按新身份重算按钮态
    assert not _members_tab._add_btn.isEnabled()    # 无角色成员不可管理
    try:
        services.create_member("不该成功")
        raise AssertionError("非管理员不应能新增成员")
    except services.BusinessError:
        pass
    _admin_role = repository.list_roles()[0]
    repository.update_user(_smoke_user.id, _smoke_user.name, _smoke_user.title,
                           _smoke_user.avatar_path, role_id=_admin_role.id)
    _members_tab.refresh()
    assert _members_tab._add_btn.isEnabled()        # 管理员可管理
finally:
    database.current_user_id = _orig_current_user
from app.ui.role_dialog import PlatformRolePanel  # noqa: E402
from app.ui.user_dialog import UserDialog  # noqa: E402
PlatformRolePanel(parent=win).deleteLater()
UserDialog(_smoke_user, with_role=True, parent=win).deleteLater()
app.processEvents()

# 登录与密码：登录/设密对话框可构建；重置密码入口在团队页存在
database.current_user_id = lambda: _smoke_user.id
try:
    from app.ui.login_dialog import LoginDialog, PasswordDialog  # noqa: E402
    _login_dlg = LoginDialog(parent=win)
    # 登录界面为“用户名 + 密码”输入，不再列举成员供选择
    assert _login_dlg._username_edit.text() == ""
    assert _login_dlg._password_edit.text() == ""
    assert not hasattr(_login_dlg, "_list")
    _login_dlg.deleteLater()
    PasswordDialog("修改密码", require_old=True, parent=win).deleteLater()
    assert _members_tab._pwd_btn.isEnabled()         # 管理员可重置密码
    # 可见性：未分配成员看不到演示项目，分配后可见；管理员不受限
    _newbie = repository.create_user("新成员")
    assert repository.visible_project_ids(_newbie.id) == []
    repository.set_project_members(p.id, [_smoke_user.id, _newbie.id])
    assert repository.visible_project_ids(_newbie.id) == [p.id]
    assert repository.visible_project_ids(_smoke_user.id) is None
finally:
    database.current_user_id = _orig_current_user
app.processEvents()

# 热力图悬停总结：provider 返回当日各项目开始/完成（无动态返回空串）
from datetime import date as _date
summary = win._dashboard._heatmap._summary_provider
text = summary(_date.today().isoformat())
assert "演示项目" in text and "开始" in text and "完成" in text
assert summary("2000-01-01") == ""

# 过滤与泳道分组
win._grouping_combo.setCurrentIndex(1)
app.processEvents()
win._search_edit.setText("任务")
app.processEvents()

# 导航列表不获取焦点（避免焦点框）
from PySide6.QtCore import Qt as _Qt
assert win._nav_list.focusPolicy() == _Qt.NoFocus

# 亮色下热力图空单元格应为浅色
heatmap = win._dashboard._heatmap
assert heatmap._empty_color().lightness() >= 128

# 暗色主题
apply_theme(app, "dark")
app.processEvents()
# 回归：热力图空单元格随暗色主题变深（不再有刺眼白格）
assert heatmap._empty_color().lightness() < 128

# 对话框构建验证（不弹出）
from app.ui.project_dialog import ProjectDialog  # noqa: E402
from app.ui.workitem_dialog import WorkItemDialog  # noqa: E402
from app.ui.bulk_item_dialog import BulkItemDialog  # noqa: E402
from app.ui.update_dialog import UpdateDialog  # noqa: E402

ProjectDialog(parent=win).deleteLater()
ProjectDialog(p, parent=win).deleteLater()
WorkItemDialog(parent=win).deleteLater()
WorkItemDialog(task, parent=win).deleteLater()
bulk = BulkItemDialog(parent=win)
bulk._titles_edit.setPlainText("批量一\n批量二\n\n批量三")
assert bulk._titles() == ["批量一", "批量二", "批量三"]
bulk.deleteLater()

# 软件更新：右上角用户菜单「检查更新」项存在，更新对话框可构建
assert win._update_action is not None and win._update_action.text() == "检查更新"
upd = UpdateDialog(
    {"version": "9.9.9", "changelog": "- 测试更新日志", "download_url": ""},
    parent=win)
assert "9.9.9" in upd.findChild(_QLabel).text()     # 标题展示新版本号
upd._confirm_btn.click()                             # 开发环境：提示不支持在线更新
app.processEvents()
assert "开发环境" in upd._status.text()
upd.deleteLater()
app.processEvents()

win._really_quit = True
print("SMOKE_OK")
