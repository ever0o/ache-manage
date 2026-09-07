# -*- coding: utf-8 -*-
"""services 核心逻辑单元测试：状态流转、activity_log、started_at/finished_at、看板规则。"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import database, repository, services
from app.services import BusinessError


def _default_team_id() -> int:
    """取或建一个测试团队（2.0.2 起项目必须归属团队，reset 后需懒建）。"""
    teams = repository.list_teams()
    if teams:
        return teams[0].id
    return services.create_team("测试团队").id


def _make_project(name="项目A", **kwargs):
    kwargs.setdefault("team_id", _default_team_id())
    return services.create_project(name, **kwargs)


def _make_item(project, type_="task", title="测试项", **kwargs):
    return services.create_work_item(project.id, type_, title, **kwargs)


def _today() -> str:
    return date.today().isoformat()


# ---------- 项目 ----------

def test_create_project_requires_name(db):
    with pytest.raises(BusinessError):
        services.create_project("   ")


def test_delete_project_cascades_work_items(db):
    project = _make_project()
    _make_item(project)
    _make_item(project, type_="bug")
    services.delete_project(project.id)
    assert repository.list_projects() == []
    assert repository.list_work_items() == []


# ---------- 工作项创建 ----------

def test_create_work_item_defaults(db):
    project = _make_project()
    item = _make_item(project)
    assert item.status == "todo"
    assert item.priority == "medium"
    assert item.finished_at is None


def test_create_work_item_rejects_bad_status(db):
    project = _make_project()
    with pytest.raises(BusinessError):
        services.create_work_item(project.id, "task", "x", status="closed")


# ---------- 仪表盘统计口径（BUG-003 固化） ----------

def test_dashboard_stats_scope(db):
    """固化仪表盘统计口径（repository.dashboard_stats）：

    - todo/open（待处理）不计入进行中，fixing 计入；
    - 超期 = deadline<今天 且未完成；
    - project_count 计入全部可见项目；白名单外不计。
    """
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    p = _make_project()
    _make_item(p, type_="task", title="待处理")                       # todo
    _make_item(p, type_="bug", title="新建")                          # open
    _make_item(p, type_="task", title="进行中", status="doing")
    _make_item(p, type_="bug", title="修复中", status="fixing")
    _make_item(p, type_="task", title="已完成", status="done")
    _make_item(p, type_="task", title="已超期", deadline=yesterday)   # 超期的 todo
    other = _make_project("其他项目")
    _make_item(other, type_="task", title="不可见进行中", status="doing")

    stats = repository.dashboard_stats(None, [p.id])
    assert stats["project_count"] == 1
    assert stats["doing_count"] == 2
    assert stats["overdue_count"] == 1
    # current_user_id=None 时「我的」口径为 0
    assert stats["my_doing_count"] == 0
    assert stats["my_overdue_count"] == 0


# ---------- 状态流转与 activity_log ----------

def _actions(item_id: int) -> list[str]:
    conn = repository.database.get_conn()
    rows = conn.execute(
        "SELECT action FROM activity_log WHERE work_item_id=? ORDER BY id",
        (item_id,),
    ).fetchall()
    return [r["action"] for r in rows]


def test_status_flow_records_started_and_completed(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    services.change_status(item.id, "done")
    assert _actions(item.id) == ["started", "completed"]


def test_timeline_only_records_status_changes(db):
    """时间轴仅记录状态修改：创建与非状态编辑均不写入 activity_log。"""
    project = _make_project()
    item = _make_item(project)
    assert _actions(item.id) == []
    services.update_work_item(
        item.id, "改标题", "改描述", "high", "2099-01-01", item.status
    )
    assert _actions(item.id) == []
    services.update_work_item(
        item.id, "改标题", "改描述", "high", "2099-01-01", "doing"
    )
    assert _actions(item.id) == ["started"]


def test_backward_flow_records_reopened(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    services.change_status(item.id, "done")
    services.change_status(item.id, "todo")
    assert _actions(item.id)[-1] == "reopened"


def test_illegal_transition_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    with pytest.raises(BusinessError):
        services.change_status(item.id, "closed")


def test_finished_at_set_and_cleared(db):
    project = _make_project()
    item = _make_item(project)
    assert item.finished_at is None
    item = services.change_status(item.id, "done")
    assert item.finished_at is not None
    item = services.change_status(item.id, "todo")
    assert item.finished_at is None


def test_started_at_set_and_cleared(db):
    """拖入进行中记录开始时间；退回待处理清除；流向已完成时保留。"""
    project = _make_project()
    item = _make_item(project)
    assert item.started_at is None
    item = services.change_status(item.id, "doing")
    assert item.started_at is not None
    item = services.change_status(item.id, "done")
    assert item.started_at is not None and item.finished_at is not None

    item = services.change_status(item.id, "todo")
    assert item.started_at is None


def test_started_at_bug_flow(db):
    """Bug：open→fixing 记录开始时间，resolved/closed 后保留。"""
    project = _make_project()
    item = _make_item(project, type_="bug")
    assert item.started_at is None
    item = services.change_status(item.id, "fixing")
    assert item.started_at is not None
    item = services.change_status(item.id, "resolved")
    assert item.started_at is not None


def test_bug_full_flow(db):
    project = _make_project()
    item = _make_item(project, type_="bug")
    for status in ("fixing", "resolved", "closed"):
        item = services.change_status(item.id, status)
    assert item.status == "closed"
    assert _actions(item.id) == ["started", "completed", "updated"]


# ---------- 看板拖拽规则 ----------

def test_move_task_to_closed_column_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    with pytest.raises(BusinessError):
        services.move_item_to_column(item.id, "closed")


def test_move_requirement_to_closed_column_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="requirement")
    with pytest.raises(BusinessError):
        services.move_item_to_column(item.id, "closed")


def test_move_bug_maps_column_to_status(db):
    project = _make_project()
    item = _make_item(project, type_="bug")
    item = services.move_item_to_column(item.id, "doing")
    assert item.status == "fixing"
    item = services.move_item_to_column(item.id, "done")
    assert item.status == "resolved"
    item = services.move_item_to_column(item.id, "closed")
    assert item.status == "closed"


def test_move_task_to_done_column(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    item = services.move_item_to_column(item.id, "done")
    assert item.status == "done"


# ---------- 统计口径 ----------

def test_day_summary_only_projects_with_activity(db):
    """当日总结：按项目统计开始/完成，无动态的项目不展示。"""
    a = _make_project("项目A")
    b = _make_project("项目B")
    t1 = _make_item(a, title="甲")
    t2 = _make_item(a, title="乙")
    services.change_status(t1.id, "doing")     # started
    services.change_status(t2.id, "doing")     # started
    services.change_status(t2.id, "done")      # completed
    _make_item(b, title="无动态")

    rows = repository.day_summary(_today())
    assert len(rows) == 1
    r = rows[0]
    assert r["project_name"] == "项目A"
    assert r["started"] == 2 and r["completed"] == 1
    assert repository.day_summary("2000-01-01") == []


# ---------- 每日心情 ----------

def test_mood_crud(db):
    assert repository.latest_mood() is None
    repository.create_mood("今天状态不错")
    m2 = repository.create_mood("有点累")
    assert repository.latest_mood().content == "有点累"
    assert [m.content for m in repository.list_moods()] == ["有点累", "今天状态不错"]
    repository.delete_mood(m2.id)
    assert repository.latest_mood().content == "今天状态不错"


def test_completed_counts_aggregation(db):
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    services.change_status(task.id, "done")
    services.change_status(bug.id, "fixing")
    services.change_status(bug.id, "resolved")
    counts = repository.daily_completed_counts(_today())
    assert counts.get(_today()) == 2
    assert repository.count_completed_between(_today(), _today()) == 2


def test_dashboard_stats(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    overdue = _make_item(project, title="超期项", deadline="2000-01-01")
    stats = repository.dashboard_stats()
    assert stats["project_count"] == 1
    assert stats["doing_count"] == 1
    assert stats["overdue_count"] == 1
    assert overdue.is_overdue


# ---------- 查询过滤 ----------

def test_list_work_items_filters(db):
    project = _make_project()
    _make_item(project, type_="requirement", title="需求甲")
    _make_item(project, type_="bug", title="缺陷乙")
    done = _make_item(project, type_="task", title="任务丙")
    services.change_status(done.id, "done")

    assert len(repository.list_work_items(types=["bug"])) == 1
    assert len(repository.list_work_items(keyword="甲")) == 1
    assert len(repository.list_work_items(only_open=True)) == 2
    assert len(repository.list_work_items(project_id=project.id)) == 3


# ---------- 用户与设置 ----------

def test_user_and_settings(db):
    assert repository.list_users() == []
    user = repository.create_user("张三", "工程师")
    assert repository.get_user(user.id).name == "张三"
    # 未显式指定登录用户名时以姓名兜底
    assert user.username == "张三"
    assert len(repository.list_users()) == 1
    repository.update_user(user.id, "李四", "产品", "")
    assert repository.get_user(user.id).name == "李四"
    # 登录用户名不随姓名变动，需显式修改
    assert repository.get_user(user.id).username == "张三"
    repository.update_user(user.id, "李四", "产品", "", username="lisi")
    assert repository.get_user(user.id).username == "lisi"
    assert repository.find_user_by_username("lisi").id == user.id

    assert repository.get_setting("theme", "light") == "light"
    repository.set_setting("theme", "dark")
    assert repository.get_setting("theme") == "dark"
    repository.set_setting("theme", "light")
    assert repository.get_setting("theme") == "light"


# ---------- 编辑工作项 ----------

def test_update_work_item_changes_fields_and_status(db):
    project = _make_project()
    item = _make_item(project)
    updated = services.update_work_item(
        item.id, "新标题", "新描述", "urgent", "2099-01-01", "doing"
    )
    assert updated.title == "新标题"
    assert updated.priority == "urgent"
    assert updated.deadline == "2099-01-01"
    assert updated.status == "doing"
    assert "started" in _actions(item.id)


# ---------- 批量修改 ----------

def test_bulk_update_priority_and_deadline(db):
    project = _make_project()
    a = _make_item(project, type_="task", title="甲")
    b = _make_item(project, type_="requirement", title="乙")
    modified, errors = services.bulk_update_items(
        [a.id, b.id], priority="urgent",
        deadline_mode="set", deadline="2099-12-31",
    )
    assert (modified, errors) == (2, [])
    for item in (repository.get_work_item(a.id), repository.get_work_item(b.id)):
        assert item.priority == "urgent"
        assert item.deadline == "2099-12-31"
    # 非状态修改不写入时间轴
    assert _actions(a.id) == [] and _actions(b.id) == []


def test_bulk_update_status_maps_by_type(db):
    """批量移到「已完成」列：任务→done，Bug→resolved，并记录状态变更。"""
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    modified, errors = services.bulk_update_items([task.id, bug.id], column_key="done")
    assert (modified, errors) == (2, [])
    assert repository.get_work_item(task.id).status == "done"
    assert repository.get_work_item(bug.id).status == "resolved"
    assert _actions(task.id) == ["completed"]
    assert _actions(bug.id) == ["completed"]


def test_bulk_update_closed_column_skips_non_bug(db):
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    modified, errors = services.bulk_update_items([task.id, bug.id], column_key="closed")
    assert modified == 1
    assert len(errors) == 1
    assert repository.get_work_item(task.id).status == "todo"
    assert repository.get_work_item(bug.id).status == "closed"


def test_bulk_update_clear_deadline(db):
    project = _make_project()
    item = _make_item(project, deadline="2099-01-01")
    modified, errors = services.bulk_update_items([item.id], deadline_mode="clear")
    assert (modified, errors) == (1, [])
    assert repository.get_work_item(item.id).deadline is None


def test_bulk_update_type_maps_status(db):
    """批量改类型：旧状态自动映射为新类型的对应状态。"""
    project = _make_project()
    task = _make_item(project, type_="task", status="doing")
    req_done = _make_item(project, type_="requirement", title="已完成需求",
                          status="done")
    modified, errors = services.bulk_update_items(
        [task.id, req_done.id], type_="bug"
    )
    assert (modified, errors) == (2, [])
    task_after = repository.get_work_item(task.id)
    assert task_after.type == "bug" and task_after.status == "fixing"
    req_after = repository.get_work_item(req_done.id)
    assert req_after.type == "bug" and req_after.status == "resolved"


def test_bulk_update_type_closed_bug_falls_back_to_done(db):
    """已关闭的 Bug 改为任务时回落到完成状态 done。"""
    project = _make_project()
    bug = _make_item(project, type_="bug", status="closed")
    modified, errors = services.bulk_update_items([bug.id], type_="task")
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(bug.id)
    assert after.type == "task" and after.status == "done"


def test_bulk_update_type_with_same_status_no_timeline(db):
    """需求→任务且映射后状态不变（done）：不写入时间轴。"""
    project = _make_project()
    req = _make_item(project, type_="requirement", status="done")
    modified, errors = services.bulk_update_items([req.id], type_="task")
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(req.id)
    assert after.type == "task" and after.status == "done"
    assert _actions(req.id) == []


def test_bulk_update_type_and_column_combined(db):
    """同时改类型与目标列：列映射基于变更后的类型。"""
    project = _make_project()
    bug = _make_item(project, type_="bug")  # open
    modified, errors = services.bulk_update_items(
        [bug.id], type_="task", column_key="done"
    )
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(bug.id)
    assert after.type == "task" and after.status == "done"


# ---------- 团队角色与管理员权限 ----------

def _login(monkeypatch, user_id):
    """模拟本机登录成员（不触碰真实配置文件）。"""
    monkeypatch.setattr(database, "current_user_id", lambda: user_id)


def test_roles_and_admin_permissions(db, monkeypatch):
    # v5 起保留内置「管理员」与内置「公司管理员」两个角色，供鉴权用例直接取用
    roles = repository.list_roles()
    assert len(roles) == 2
    admin_role = next(r for r in roles if r.is_admin)
    # 迁移第 9 步：既有平台管理员角色被追加公司管理员身份
    assert admin_role.is_company_admin

    # 普通成员（无角色）不能管理团队
    member = repository.create_user("张三")
    _login(monkeypatch, member.id)
    with pytest.raises(BusinessError):
        services.create_member("李四")
    with pytest.raises(BusinessError):
        services.create_role("测试")
    with pytest.raises(BusinessError):
        services.delete_member(member.id)

    # 指定为管理员后可管理：自定义角色 + 新增成员（重名角色拒绝）
    repository.update_user(member.id, "张三", "", "", role_id=admin_role.id)
    assert repository.is_admin(member.id)
    role = services.create_role("测试")
    with pytest.raises(BusinessError):
        services.create_role("测试")
    user2 = services.create_member("李四", "测试工程师", role_id=role.id)
    assert user2.role_name == "测试"

    # 内置管理员角色不可删除 / 重命名；有成员的角色不可删除；不能删除自己
    with pytest.raises(BusinessError):
        services.delete_role(admin_role.id)
    with pytest.raises(BusinessError):
        services.rename_role(admin_role.id, "总管")
    with pytest.raises(BusinessError):
        services.delete_role(role.id)
    with pytest.raises(BusinessError):
        services.delete_member(member.id)

    # 不能取消最后一名管理员的管理员角色；新增第二名管理员后可以
    with pytest.raises(BusinessError):
        services.update_member(member.id, "张三", "", "", role_id=role.id)
    services.update_member(user2.id, "李四", "", "", role_id=admin_role.id)
    services.update_member(member.id, "张三", "", "", role_id=role.id)
    assert not repository.is_admin(member.id)

    # 删除自己：仍是登录态拒绝；切换登录后可删除其他非最后管理员成员
    with pytest.raises(BusinessError):
        services.delete_member(member.id)
    _login(monkeypatch, user2.id)
    services.update_member(member.id, "张三", "", "", role_id=None)
    services.delete_member(member.id)
    assert repository.get_user(member.id) is None

    # 角色重命名与删除（无成员时）
    services.rename_role(role.id, "测试工程师")
    assert repository.get_role(role.id).name == "测试工程师"
    services.delete_role(role.id)
    # 仅剩两个内置角色：管理员 + 公司管理员
    assert len(repository.list_roles()) == 2


# ---------- 登录与密码 ----------

def test_login_and_password_flow(db, monkeypatch):
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id, username="admin")
    member = repository.create_user("成员", username="member")
    _login(monkeypatch, admin.id)

    # 未设置密码时登录抛 PasswordNotSet；首次设密码后生效，重复设置拒绝
    with pytest.raises(services.PasswordNotSet):
        services.login("member", "any")
    services.set_first_password(member.id, "secret1")
    with pytest.raises(BusinessError):
        services.set_first_password(member.id, "secret2")
    # 密码错误 / 用户名不存在：同一提示，不泄露账号是否存在
    with pytest.raises(BusinessError) as wrong_pwd:
        services.login("member", "wrong")
    with pytest.raises(BusinessError) as no_user:
        services.login("nobody", "wrong")
    assert str(wrong_pwd.value) == str(no_user.value)
    # 空用户名直接拒绝
    with pytest.raises(BusinessError):
        services.login("   ", "secret1")
    assert services.login("member", "secret1").id == member.id
    with pytest.raises(BusinessError):
        services.set_first_password(admin.id, "123")
    # 改密：旧密码错误拒绝，正确后可用新密码登录
    with pytest.raises(BusinessError):
        services.change_password(member.id, "wrong", "newpass1")
    services.change_password(member.id, "secret1", "newpass1")
    assert services.login("member", "newpass1").id == member.id
    # 管理员可重置他人密码；非管理员不行
    services.reset_password(member.id, "reset123")
    assert services.login("member", "reset123").id == member.id
    _login(monkeypatch, member.id)
    with pytest.raises(BusinessError):
        services.reset_password(admin.id, "hacked1")


def test_bootstrap_admin_creates_admin_once(db, monkeypatch):
    """全新团队库首次启动自动建管理员；已有成员时幂等不重复创建。"""
    monkeypatch.setattr(services.config, "load_bootstrap_config", lambda: {
        "enabled": True, "username": "admin", "password": "init@123",
        "name": "系统管理员", "title": "管理员",
    })
    admin = services.bootstrap_admin()
    assert admin is not None and admin.username == "admin"
    assert admin.name == "系统管理员"
    assert admin.must_change_password is True
    assert repository.is_admin(admin.id)
    # 库中已有成员：再次启动不重复创建
    assert services.bootstrap_admin() is None
    assert repository.count_users() == 1
    # 初始密码可登录；改密后强制改密标记被清除
    assert services.login("admin", "init@123").id == admin.id
    services.change_password(admin.id, "init@123", "newpass1")
    assert repository.get_user(admin.id).must_change_password is False
    assert services.login("admin", "newpass1").id == admin.id


def test_bootstrap_admin_skipped_when_disabled_or_misconfigured(db, monkeypatch):
    # 引导关闭时不动作
    monkeypatch.setattr(services.config, "load_bootstrap_config",
                        lambda: {"enabled": False})
    assert services.bootstrap_admin() is None
    assert repository.count_users() == 0
    # 初始密码过短时报错，不留下半个账号
    monkeypatch.setattr(services.config, "load_bootstrap_config", lambda: {
        "enabled": True, "username": "admin", "password": "123",
        "name": "", "title": "",
    })
    with pytest.raises(BusinessError):
        services.bootstrap_admin()
    assert repository.count_users() == 0


def test_login_username_must_be_unique(db, monkeypatch):
    """登录用户名全库唯一：新增/编辑成员时重名被拒绝。"""
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id, username="admin")
    _login(monkeypatch, admin.id)

    member = services.create_member("张三", "工程师", username="zhangsan")
    assert member.username == "zhangsan"
    # 新增时用户名与已有成员冲突
    with pytest.raises(BusinessError):
        services.create_member("张三丰", username="zhangsan")
    # 姓名可以重名，用户名不行
    services.create_member("张三", "另一个张三", username="zhangsan2")
    # 编辑时改成他人已占用的用户名被拒；改回自身当前值则允许
    with pytest.raises(BusinessError):
        services.update_member(member.id, "张三", "工程师", "", username="admin")
    services.update_member(member.id, "张三", "工程师", "", username="zhangsan")
    # 未显式指定用户名时以姓名兜底
    assert services.create_member("李四").username == "李四"
    # 空用户名被拒绝
    with pytest.raises(BusinessError):
        services.create_member("王五", username="   ")
    assert admin.username == "admin"


# ---------- 项目可见性（按分配授权） ----------

def test_project_visibility_by_assignment(db, monkeypatch):
    """可见性 = 所属团队全部项目 ∪ 直接授权项目（D11），各查询口径一致。"""
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id)
    member = repository.create_user("成员")

    team_a = services.create_team("团队A")
    team_b = services.create_team("团队B")
    _login(monkeypatch, admin.id)
    p1 = services.create_project("项目一", team_id=team_a.id)
    p2 = services.create_project("项目二", team_id=team_b.id)
    _make_item(p1, title="P1任务")
    _make_item(p2, title="P2任务")

    # 管理员不受限；未入团且未授权的成员看不到任何项目（各查询口径一致返回空）
    assert repository.visible_project_ids(admin.id) is None
    assert repository.visible_project_ids(member.id) == []
    assert repository.list_projects([]) == []
    assert repository.list_work_items(project_ids=[]) == []
    assert repository.dashboard_stats(member.id, [])["project_count"] == 0

    # 直接授权后可见且仅见被授权项目（项目列表与工作项同步过滤）
    services.update_project_members(p1.id, [admin.id, member.id])
    visible = repository.visible_project_ids(member.id)
    assert visible == [p1.id]
    assert [x.id for x in repository.list_projects(visible)] == [p1.id]
    titles = [i.title for i in repository.list_work_items(project_ids=visible)]
    assert titles == ["P1任务"]
    assert repository.dashboard_stats(member.id, visible)["project_count"] == 1

    # 加入 team_a 后隐式可见团队全部项目；team_b 的 p2 仍不可见（R2 数据隔离）
    services.set_team_members(team_a.id, [member.id])
    visible = repository.visible_project_ids(member.id)
    assert p1.id in visible and p2.id not in visible

    # 切换到 team_b 视角：非团队成员静默降级为直接授权集（D5/D15）
    assert repository.visible_project_ids(member.id, team_b.id) == [p1.id]
    assert p1.id in repository.visible_project_ids(member.id, team_a.id)

    # 非管理员不能改成员名单；只能在自己所属的团队下新建项目
    _login(monkeypatch, member.id)
    with pytest.raises(BusinessError):
        services.update_project_members(p2.id, [member.id])
    p3 = services.create_project("项目三", team_id=team_a.id)
    assert p3.id in repository.visible_project_ids(member.id)
    with pytest.raises(BusinessError):
        services.create_project("项目四", team_id=team_b.id)

    # 删除成员同时移除其项目分配；删除项目同时清理分配表
    _login(monkeypatch, admin.id)
    services.delete_member(member.id)
    assert repository.list_project_members(p1.id) == [admin.id]
    services.delete_project(p1.id)
    assert repository.list_project_members(p1.id) == []
