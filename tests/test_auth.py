# -*- coding: utf-8 -*-
"""鉴权内核测试：权限点契约、AuthContext 解析、越权拦截（补 G1/G2/G3）。

对应计划书 10.1 中标注 2.0.1 的三条用例：普通成员调 delete_project 被拒（G1）、
成员操作未授权项目的工作项被拒（G2）、管理员改动授权后当前会话重算可见性（G3）。

2.0.2 起项目必须归属团队：可见性 = 所属团队全部项目 ∪ 直接授权（D11），
本文件的用例按「两团队隔离」模型改写：未授权 = 项目不在成员所属团队且无直接授权。
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from app import auth, database, errors, permissions, repository, services


def _login(monkeypatch, user_id):
    """模拟本机登录成员（不触碰真实配置文件）。"""
    monkeypatch.setattr(database, "current_user_id", lambda: user_id)


def _admin_and_member():
    """建一名平台管理员与一名普通成员（无角色），返回 (admin, member)。"""
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id)
    member = repository.create_user("成员")
    return admin, member


def _team(name, members=()):
    """建团队并分配成员（未登录系统上下文下直接调用服务层）。"""
    team = services.create_team(name)
    if members:
        services.set_team_members(team.id, list(members))
    return team


# ---------- 权限点定义契约 ----------

def test_permissions_cover_every_module():
    """每个权限点必须归属已定义模块，否则导航可见性推导会漏项。"""
    all_keys = permissions.all_keys()
    assert all_keys == frozenset(permissions.PERMISSIONS)
    for key, (_label, module, _platform_only) in permissions.PERMISSIONS.items():
        assert module in permissions.MODULES, key

    # 各模块权限点互斥，且并集等于全集
    per_module = {m: permissions.keys_of_module(m) for m in permissions.MODULES}
    assert sum(len(v) for v in per_module.values()) == len(all_keys)
    assert set().union(*per_module.values()) == all_keys
    assert permissions.platform_only_keys() <= all_keys


def test_member_default_only_tightens_never_loosens():
    """普通成员默认集 = 除 org.*、project.delete、project.members 外的全部权限点。

    project.members 在 2.0.0 即管理员专属（原 _require_admin），按 D10 字面下放会
    构成放宽，与 D8「只收紧不放宽」矛盾，故保守排除（差异记入计划书 11.2）。
    """
    default = permissions.MEMBER_DEFAULT
    assert not any(k.startswith("org.") for k in default)
    assert "project.delete" not in default
    assert "project.members" not in default
    # 日常协作能力保留，避免收紧过度
    assert {"project.view", "project.create", "project.update",
            "item.view", "item.create", "item.update",
            "item.delete", "item.move"} <= default


def test_label_of_falls_back_to_key():
    assert permissions.label_of("project.delete") == "删除项目"
    assert permissions.label_of("no.such.key") == "no.such.key"


# ---------- AuthContext 解析 ----------

def test_context_without_login_is_unrestricted_system_scope(db, monkeypatch):
    """未登录态 = 系统上下文，覆盖离线工具、bootstrap 与单元测试。

    真实界面路径不可达：main.py 中主窗口只在登录成功、current_user_id 已写入之后
    才创建，故不构成交互式绕过。
    """
    monkeypatch.setattr(database, "current_user_id", lambda: None)
    ctx = auth.context()
    assert ctx.user_id is None and ctx.is_platform_admin
    assert ctx.granted == permissions.all_keys()
    assert ctx.visible_projects is None
    auth.require(ctx, "org.member.manage")  # 未抛异常即通过


def test_context_resolves_admin_and_member(db, monkeypatch):
    admin, member = _admin_and_member()
    team_a = _team("团队A", members=[member.id])
    team_b = _team("团队B")
    _login(monkeypatch, admin.id)
    p1 = services.create_project("项目一", team_id=team_a.id)
    p2 = services.create_project("项目二", team_id=team_b.id)

    admin_ctx = auth.context(admin.id)
    assert admin_ctx.is_platform_admin
    assert admin_ctx.granted == permissions.all_keys()
    assert admin_ctx.visible_projects is None  # None = 不受限
    assert admin_ctx.can_access_project(p2.id)

    member_ctx = auth.context(member.id)
    assert not member_ctx.is_platform_admin
    assert member_ctx.granted == permissions.MEMBER_DEFAULT
    # 团队成员隐式可见本团队项目（D11），看不到其他团队项目
    assert member_ctx.visible_projects == [p1.id]
    assert member_ctx.can_access_project(p1.id)
    assert not member_ctx.can_access_project(p2.id)

    # 显式团队上下文按该团队收窄；不属于的团队静默降级为直接授权（D15）
    assert auth.context(member.id, team_id=team_a.id).visible_projects == [p1.id]
    assert auth.context(member.id, team_id=team_b.id).visible_projects == []


def test_require_rejects_undefined_permission_key(db, monkeypatch):
    """拼错的权限点属编程缺陷，须抛 KeyError，不能被当成「无权限」静默吞掉。"""
    monkeypatch.setattr(database, "current_user_id", lambda: None)
    with pytest.raises(KeyError):
        auth.require(auth.context(), "project.destroy")  # 故意拼错，勿修正


def test_can_view_module_derived_from_granted_keys(db, monkeypatch):
    """导航项可见 ⟺ 该模块下至少持有一个权限点（计划书 5.4 推导规则 1）。"""
    admin, member = _admin_and_member()
    assert all(auth.can_view_module(auth.context(admin.id), m)
               for m in permissions.MODULES)

    member_ctx = auth.context(member.id)
    assert auth.can_view_module(member_ctx, "dashboard")
    assert auth.can_view_module(member_ctx, "projects")
    assert not auth.can_view_module(member_ctx, "org")


def test_permission_denied_is_business_error_and_reexported():
    """界面层既有的 `except services.BusinessError` 必须能捕获鉴权异常。

    异常基类抽到 errors.py 是为解开 auth ↔ services 的循环导入；services 重新导出
    后既有引用全部保持有效。
    """
    assert issubclass(auth.PermissionDenied, services.BusinessError)
    assert services.BusinessError is errors.BusinessError
    assert services.PasswordNotSet is errors.PasswordNotSet


# ---------- G1：项目增删改鉴权 ----------

def test_g1_project_write_operations_are_authorized(db, monkeypatch):
    """拦截落在 service 层，不依赖界面是否给按钮。

    团队成员按 D10 与 6.4「项目 CRUD 按权限点」持有 project.create / project.update，
    故可编辑**自己参与的**项目（团队内或被直接授权）；但无 project.delete 与
    project.members，且对未参与的项目连改名都被拒。2.0.0 是任何成员能改删任何项目，
    后者才是本次收紧的部分。
    """
    admin, member = _admin_and_member()
    team = _team("本团队", members=[admin.id, member.id])
    other = _team("其他团队")
    _login(monkeypatch, admin.id)
    joined = services.create_project("参与的项目", team_id=team.id)
    foreign = services.create_project("未参与的项目", team_id=other.id)
    services.update_project_members(joined.id, [admin.id, member.id])

    _login(monkeypatch, member.id)
    # 删除与成员分配：即使是自己参与的项目也不行（权限点未授予）
    with pytest.raises(auth.PermissionDenied):
        services.delete_project(joined.id)
    with pytest.raises(auth.PermissionDenied):
        services.update_project_members(joined.id, [member.id])
    # 未参与的项目：改名与删除均被拒（数据归属校验）
    with pytest.raises(auth.PermissionDenied):
        services.update_project(foreign.id, "越权改名", "")
    with pytest.raises(auth.PermissionDenied):
        services.delete_project(foreign.id)

    # 越权调用未落库
    assert repository.get_project(joined.id).name == "参与的项目"
    assert repository.get_project(foreign.id).name == "未参与的项目"
    assert repository.list_project_members(joined.id) == [admin.id, member.id]

    # 参与的项目可改名（project.update 在默认集内）
    services.update_project(joined.id, "改名", "")
    assert repository.get_project(joined.id).name == "改名"

    # 管理员不受限，收紧未误伤
    _login(monkeypatch, admin.id)
    services.delete_project(joined.id)
    assert [p.id for p in repository.list_projects()] == [foreign.id]


def test_g1_member_can_create_project_and_sees_it(db, monkeypatch):
    """project.create 保留给普通成员（D10），但只能建到自己所属的团队（6.3）；
    创建人自动成为项目成员，项目随即经团队可见。"""
    _admin, member = _admin_and_member()
    other = _team("他人团队")
    team = _team("我的团队", members=[member.id])
    _login(monkeypatch, member.id)
    with pytest.raises(services.BusinessError):
        services.create_project("越权团队的项目", team_id=other.id)
    project = services.create_project("自建项目", team_id=team.id)
    assert member.id in repository.list_project_members(project.id)
    assert project.id in repository.visible_project_ids(member.id)


# ---------- G2：工作项跨项目越权 ----------

def test_g2_member_blocked_from_unauthorized_project_items(db, monkeypatch):
    """按 id 直接操作未授权项目的工作项一律被拒（原过滤只在 UI 层）。"""
    admin, member = _admin_and_member()
    team_a = _team("团队A", members=[member.id])
    team_b = _team("团队B")
    _login(monkeypatch, admin.id)
    p1 = services.create_project("项目一", team_id=team_a.id)
    p2 = services.create_project("项目二", team_id=team_b.id)
    foreign = services.create_work_item(p2.id, "task", "他人项目的任务")
    own = services.create_work_item(p1.id, "task", "自己项目的任务")

    _login(monkeypatch, member.id)
    with pytest.raises(auth.PermissionDenied):
        services.create_work_item(p2.id, "task", "越权新建")
    with pytest.raises(auth.PermissionDenied):
        services.update_work_item(foreign.id, "改标题", "", "medium", None, "todo")
    with pytest.raises(auth.PermissionDenied):
        services.change_status(foreign.id, "doing")
    with pytest.raises(auth.PermissionDenied):
        services.move_item_to_column(foreign.id, "doing")
    with pytest.raises(auth.PermissionDenied):
        services.delete_work_item(foreign.id)

    untouched = repository.get_work_item(foreign.id)
    assert untouched.title == "他人项目的任务" and untouched.status == "todo"
    assert untouched.priority == "medium"

    # 授权项目内照常可操作，避免收紧过度
    services.update_work_item(own.id, "改标题", "", "high", None, "todo")
    assert repository.get_work_item(own.id).title == "改标题"
    services.move_item_to_column(own.id, "doing")
    assert repository.get_work_item(own.id).status == "doing"
    services.delete_work_item(own.id)
    assert repository.get_work_item(own.id) is None


def test_g2_move_only_grant_is_not_blocked_by_status_auth(db, monkeypatch):
    """回归：拖拽流转只校验 item.move，不得被 item.update 二次拦截。

    若 move_item_to_column 转调 change_status，会造成「只有拖拽权限的成员无法拖拽」；
    2.0.3 的自定义团队角色会真实出现该权限组合。
    """
    admin, member = _admin_and_member()
    team = _team("团队A", members=[admin.id, member.id])
    _login(monkeypatch, admin.id)
    project = services.create_project("项目一", team_id=team.id)
    services.update_project_members(project.id, [admin.id, member.id])
    item = services.create_work_item(project.id, "task", "任务")

    move_only = auth.AuthContext(
        user_id=member.id, is_platform_admin=False,
        granted=frozenset({"item.view", "item.move"}),
        visible_projects=[project.id],
    )
    monkeypatch.setattr(services, "_ctx", lambda: move_only)
    services.move_item_to_column(item.id, "doing")
    assert repository.get_work_item(item.id).status == "doing"
    # 同一上下文下直接改状态仍被拒（未授予 item.update）
    with pytest.raises(auth.PermissionDenied):
        services.change_status(item.id, "done")


def test_g2_bulk_update_skips_unauthorized_items_only(db, monkeypatch):
    """批量修改逐项校验：越权项计入跳过原因，不让整批失败。"""
    admin, member = _admin_and_member()
    team_a = _team("团队A", members=[member.id])
    team_b = _team("团队B")
    _login(monkeypatch, admin.id)
    p1 = services.create_project("项目一", team_id=team_a.id)
    p2 = services.create_project("项目二", team_id=team_b.id)
    own = services.create_work_item(p1.id, "task", "自己的任务")
    foreign = services.create_work_item(p2.id, "task", "他人的任务")

    _login(monkeypatch, member.id)
    modified, errs = services.bulk_update_items([own.id, foreign.id], priority="high")
    assert modified == 1
    assert len(errs) == 1 and "他人的任务" in errs[0]
    assert repository.get_work_item(own.id).priority == "high"
    assert repository.get_work_item(foreign.id).priority == "medium"


def test_bulk_type_change_validates_status_against_new_type(db, monkeypatch):
    """批量改类型后须按新类型校验状态：task/todo → bug/open。

    沿用调用方的旧对象会用旧类型校验新状态，误报「非法状态流转」。
    """
    admin, member = _admin_and_member()
    team = _team("团队A", members=[admin.id, member.id])
    _login(monkeypatch, admin.id)
    project = services.create_project("项目一", team_id=team.id)
    services.update_project_members(project.id, [admin.id, member.id])
    item = services.create_work_item(project.id, "task", "任务")

    _login(monkeypatch, member.id)
    modified, errs = services.bulk_update_items([item.id], column_key="todo", type_="bug")
    assert modified == 1 and errs == []
    updated = repository.get_work_item(item.id)
    assert updated.type == "bug" and updated.status == "open"


# ---------- G3：授权变更后重算可见性 ----------

def test_g3_visibility_recomputed_after_external_grant_change(db, monkeypatch):
    """授权在别处被改动后，当前会话重算白名单并退出已越权的项目页。"""
    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow

    admin, member = _admin_and_member()
    # member 不属于任何团队，仅靠直接授权可见 p1（D11 直接授权路径不受团队影响）
    team = _team("团队A", members=[admin.id])
    _login(monkeypatch, admin.id)
    p1 = services.create_project("项目一", team_id=team.id)
    services.update_project_members(p1.id, [admin.id, member.id])

    _login(monkeypatch, member.id)
    QApplication.instance() or QApplication([])
    window = MainWindow()
    window._backup_disabled = True  # 避免测试触发真实备份
    try:
        assert window._visible == [p1.id]
        window.navigate(p1.id)
        assert window._current_nav == p1.id

        # 管理员在其他会话撤销授权（直接改库，模拟「别处改动」）
        repository.set_project_members(p1.id, [admin.id])

        # 同一窗口再次进入该项目：白名单重算，自动退回项目管理页
        window.navigate(p1.id)
        assert window._visible == []
        assert window._current_nav == "projects"
    finally:
        window.close()


# ---------- 6.3：可见成员名单（auth.visible_users，R4 唯一入口） ----------

def test_visible_users_isolated_by_team(db, monkeypatch):
    """普通成员仅见所属各团队成员的并集；管理员全量；无团队成员仅含自己（D11）。

    成员账号页签、指派下拉、每日进度筛选、项目成员勾选区均以此为唯一名单，
    隔离只需验证本函数（8.1：可见性收敛到一处）。
    """
    admin, member = _admin_and_member()
    outsider = repository.create_user("无关成员")
    _team("团队A", members=[admin.id, member.id])
    _team("团队B", members=[outsider.id])

    # 普通成员：本团队并集，看不到其他团队成员
    assert {u.name for u in auth.visible_users(auth.context(member.id))} \
        == {"管理员", "成员"}

    # 团队切换器不改变名单语义：始终是全部所属团队的成员并集
    _login(monkeypatch, member.id)
    assert {u.name for u in auth.visible_users(auth.context())} \
        == {"管理员", "成员"}

    # 平台管理员：全量
    assert {u.name for u in auth.visible_users(auth.context(admin.id))} \
        == {"管理员", "成员", "无关成员"}

    # 一个团队都不属于（D11）：仅含自己，指派/筛选下拉至少可用
    loner = repository.create_user("独行者")
    assert [u.name for u in auth.visible_users(auth.context(loner.id))] \
        == ["独行者"]

    # 公司管理员同样全量（6.3：单公司即全公司）
    company_role = next(
        r for r in repository.list_roles() if getattr(r, "is_company_admin", False))
    company_admin = repository.create_user("公司管理员", role_id=company_role.id)
    assert {u.name for u in auth.visible_users(auth.context(company_admin.id))} \
        == {"管理员", "成员", "无关成员", "独行者", "公司管理员"}
