# -*- coding: utf-8 -*-
"""组织架构测试（2.0.2/2.0.3，计划书 10.2）：v5/v6 迁移、团队隔离与切换、公司档案。

2.0.2 新增模型：companies（单行）/ teams / team_members / roles.is_company_admin；
可见性 = 所属团队全部项目 ∪ 直接授权项目（D11），并按当前团队上下文收窄（D5），
上下文失效时静默降级（D15）。

2.0.3 新增：团队角色（team_roles/role_permissions），权限来源切到库内授予关系
（6.2 第二阶段）；D10 内置角色保护、D9 防提权 A+C、最后管理员保护（按团队计数）。"""
from __future__ import annotations

import pytest
from pymysql.err import IntegrityError, OperationalError

from app import auth, database, permissions, repository, services
from app.services import BusinessError


def _login(monkeypatch, user_id):
    """模拟本机登录成员（不触碰真实配置文件）。"""
    monkeypatch.setattr(database, "current_user_id", lambda: user_id)


def _admin_and_member():
    """建一名平台管理员与一名普通成员（无角色），返回 (admin, member)。"""
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id)
    member = repository.create_user("成员")
    return admin, member


def _company_admin():
    """以内置「公司管理员」角色建一名公司管理员（非平台管理员）。"""
    role = next(r for r in repository.list_roles()
                if r.is_company_admin and not r.is_admin)
    return repository.create_user("公司管理员", role_id=role.id)


# ---------- v5 迁移（计划书 5.5） ----------

def test_v5_migration_backfills_and_is_idempotent(db):
    """重放 _apply_v5：默认公司/团队、全成员入默认团队、管理员追加公司管理员身份；
    重放两次不产生重复数据（探测式步骤幂等，中断重跑安全）。"""
    conn = database.get_conn()
    database.reset_for_test()
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id)
    member = repository.create_user("成员")

    # 模拟升级：在已有数据上重放 v5 迁移步骤
    database._apply_v5(conn)
    conn.commit()

    # 默认公司唯一单行（D1：id 恒为 1）
    company = repository.get_company()
    assert company.id == 1 and company.name == "我的公司"
    # 默认团队唯一，全部既有成员自动加入（附录 A 承诺 1：升级后仍能看到既有项目）
    teams = repository.list_teams()
    assert [t.name for t in teams] == ["默认团队"]
    assert set(repository.list_team_member_ids(teams[0].id)) == \
        {admin.id, member.id}
    # 迁移第 7/9 步：内置公司管理员角色存在；平台管理员被追加公司管理员身份
    company_role = next(r for r in repository.list_roles()
                        if r.name == "公司管理员")
    assert company_role.is_company_admin and not company_role.is_admin
    assert repository.get_role(admin_role.id).is_company_admin

    # 重放幂等：不重复建公司/团队/成员关系/角色
    database._apply_v5(conn)
    conn.commit()
    assert repository.get_company().id == 1
    assert len(repository.list_teams()) == 1
    assert len(repository.list_team_member_ids(teams[0].id)) == 2
    assert len(repository.list_roles()) == 2


def test_companies_single_row_enforced_by_check(db):
    """D1：companies CHECK (id = 1)——第二行公司被数据库层拒绝（MySQL 8.0.16+）。"""
    conn = database.get_conn()
    # pymysql 将 CHECK 违反（错误码 3819）映射为 OperationalError 而非 IntegrityError
    with pytest.raises(OperationalError):
        conn.execute(
            "INSERT INTO companies(id, name, description, created_at, updated_at) "
            "VALUES (2, '第二家公司', '', '', '')"
        )
        conn.commit()


def test_team_name_unique_in_database(db):
    """teams 唯一键（uk_teams_name）：services 层拦截为主，库层唯一键兜底。"""
    services.create_team("研发部")
    with pytest.raises(BusinessError):
        services.create_team("研发部")
    # 绕过 services 直接插库同样被唯一键拒绝
    conn = database.get_conn()
    with pytest.raises(IntegrityError):
        conn.execute(
            "INSERT INTO teams(name, description, created_at, updated_at) "
            "VALUES ('研发部', '', '', '')"
        )
        conn.commit()


def test_create_project_rejects_nonexistent_team(db):
    """项目归属校验（6.3）：归属不存在的团队被 services 层拦截。"""
    with pytest.raises(BusinessError):
        services.create_project("项目", team_id=9999)


# ---------- 团队隔离与切换上下文（计划书 6.3 / 10.2） ----------

def test_team_isolation_and_switch_context(db, monkeypatch):
    """团队维度可见性（R2/D11/D5）：团队隐式可见 + 直接授权叠加 + 切换收窄。"""
    admin, member = _admin_and_member()
    team_a = services.create_team("团队A")
    team_b = services.create_team("团队B")
    services.set_team_members(team_a.id, [member.id])
    _login(monkeypatch, admin.id)
    p_a1 = services.create_project("团队A项目一", team_id=team_a.id)
    p_a2 = services.create_project("团队A项目二", team_id=team_a.id)
    p_b = services.create_project("团队B项目", team_id=team_b.id)

    # 团队成员隐式可见本团队全部项目，看不到其他团队项目
    assert repository.visible_project_ids(member.id) == [p_a1.id, p_a2.id]

    # 跨团队直接授权后叠加可见（D11：团队 ∪ 直接授权）
    services.update_project_members(p_b.id, [member.id])
    assert sorted(repository.visible_project_ids(member.id)) == \
        sorted([p_a1.id, p_a2.id, p_b.id])

    # 切换到团队A：团队项目 ∪ 直接授权（被明确授权的项目不因切换丢失）
    assert sorted(repository.visible_project_ids(member.id, team_a.id)) == \
        sorted([p_a1.id, p_a2.id, p_b.id])
    # 切换到团队B：非成员静默降级为直接授权集，团队A 的项目不可见（D5/D15）
    assert repository.visible_project_ids(member.id, team_b.id) == [p_b.id]

    # 管理员不受隔离限制；选定团队时仅作展示过滤
    assert repository.visible_project_ids(admin.id) is None
    assert repository.visible_project_ids(admin.id, team_b.id) == [p_b.id]


def test_member_cannot_create_project_in_foreign_team(db, monkeypatch):
    """6.3：普通成员只能在所属团队下新建项目；管理员/公司管理员不受限。"""
    admin, member = _admin_and_member()
    my_team = services.create_team("我的团队")
    services.set_team_members(my_team.id, [member.id])
    other = services.create_team("他人团队")

    _login(monkeypatch, member.id)
    with pytest.raises(BusinessError):
        services.create_project("越权团队的项目", team_id=other.id)
    project = services.create_project("自建项目", team_id=my_team.id)
    assert project.team_id == my_team.id
    assert member.id in repository.list_project_members(project.id)
    assert project.id in repository.visible_project_ids(member.id)


def test_stale_team_context_falls_back_silently(db, monkeypatch):
    """D15：被移出团队 / 团队被删除后，团队上下文静默降级，不报错。"""
    admin, member = _admin_and_member()
    team = services.create_team("临时团队")
    services.set_team_members(team.id, [member.id])
    _login(monkeypatch, admin.id)
    p_team = services.create_project("团队项目", team_id=team.id)
    p_direct = services.create_project("直接授权项目", team_id=team.id)
    services.update_project_members(p_direct.id, [member.id])

    # 正常状态：团队上下文可见团队全部项目
    assert sorted(repository.visible_project_ids(member.id, team.id)) == \
        sorted([p_team.id, p_direct.id])

    # 被移出团队：团队上下文降级为直接授权项目，静默不报错（D15 数据层配合）
    services.set_team_members(team.id, [])
    assert repository.visible_project_ids(member.id, team.id) == [p_direct.id]

    # 团队被删除：项目级联删除；再次查询不再抛错
    services.delete_team(team.id)
    assert repository.get_project(p_team.id) is None
    assert repository.visible_project_ids(member.id, team.id) == []


def test_member_team_listing_scope(db):
    """6.3：普通成员的团队口径 = 自己加入的团队；全库口径列出全部。"""
    admin, member = _admin_and_member()
    team_a = services.create_team("团队A")
    team_b = services.create_team("团队B")
    services.set_team_members(team_a.id, [member.id])

    assert [t.id for t in repository.list_teams_of_user(member.id)] == \
        [team_a.id]
    assert {t.id for t in repository.list_teams()} == {team_a.id, team_b.id}
    # 团队聚合口径（成员数/项目数）与明细一致
    assert repository.get_team(team_a.id).member_count == 1
    assert repository.get_team(team_a.id).project_count == 0


# ---------- 公司档案与公司管理员（D1/D3/D4，R5） ----------

def test_company_update_and_title(db, monkeypatch):
    """公司档案编辑（R5）：名称即时反映到 app_title；空名/超长被拒。"""
    admin, member = _admin_and_member()
    _login(monkeypatch, admin.id)

    services.update_company("星尘科技", "专注交付")
    assert repository.company_name() == "星尘科技"
    assert repository.app_title("登录") == "星尘科技 - 登录"
    assert repository.app_title() == "星尘科技"

    with pytest.raises(BusinessError):
        services.update_company("   ", "")
    with pytest.raises(BusinessError):
        services.update_company("长" * 201, "")
    # 无 org.company.edit 权限的普通成员不可编辑，名称未被改动
    _login(monkeypatch, member.id)
    with pytest.raises(BusinessError):
        services.update_company("越权改名", "")
    assert repository.company_name() == "星尘科技"


def test_company_admin_capability_boundary(db, monkeypatch):
    """6.4：公司管理员可管公司与团队，不可管成员账号与平台角色（D3/D4）。"""
    company_admin = _company_admin()

    ctx = auth.context(company_admin.id)
    assert ctx.is_company_admin and not ctx.is_platform_admin
    assert ctx.granted == permissions.COMPANY_ADMIN_DEFAULT
    assert {"org.company.view", "org.company.edit", "org.team.view",
            "org.team.manage", "org.member.view"} <= ctx.granted
    assert not ctx.granted & {"org.member.manage", "org.platform_role.manage"}
    # 项目能力比 MEMBER_DEFAULT 宽（可删项目 / 分配项目成员）
    assert {"project.delete", "project.members"} <= ctx.granted
    # 公司管理员不受项目隔离限制
    assert repository.visible_project_ids(company_admin.id) is None

    _login(monkeypatch, company_admin.id)
    team = services.create_team("公司管理员建的团队")
    services.set_team_members(team.id, [company_admin.id])
    project = services.create_project("项目", team_id=team.id)
    services.delete_team(team.id)
    assert repository.get_project(project.id) is None

    # 平台管理员专属能力被拒
    with pytest.raises(BusinessError):
        services.create_member("新人")
    with pytest.raises(BusinessError):
        services.create_role("自定义角色")


def test_org_tab_visibility_by_permission(db):
    """组织页签权限映射（D2/7.2）：can_view_org_tab 按 org.*.view 判定。"""
    admin, member = _admin_and_member()
    admin_ctx = auth.context(admin.id)
    assert all(auth.can_view_org_tab(admin_ctx, k)
               for k in ("company", "team", "member"))

    member_ctx = auth.context(member.id)
    assert not any(auth.can_view_org_tab(member_ctx, k)
                   for k in ("company", "team", "member"))

    # 公司管理员可见公司信息/团队/成员查看页签，但无成员管理权
    company_ctx = auth.context(_company_admin().id)
    assert all(auth.can_view_org_tab(company_ctx, k)
               for k in ("company", "team", "member"))
    assert "org.member.manage" not in company_ctx.granted


# ---------- 界面（D5/D15 切换器与组织页签，离屏） ----------

def test_team_switcher_silently_drops_stale_remembered_team(db, monkeypatch):
    """D15：本机记忆的团队已不存在时，切换器静默回退「全部」并清空记忆。"""
    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow

    admin, _member = _admin_and_member()
    team = services.create_team("将被删除的团队")
    stale_team_id = team.id
    services.delete_team(stale_team_id)
    _login(monkeypatch, admin.id)

    # 记忆值指向已删除的团队；写入被记录而不触碰真实 local_state.json
    set_calls = []
    monkeypatch.setattr(database, "current_team_id", lambda: stale_team_id)
    monkeypatch.setattr(
        database, "set_current_team_id", lambda v: set_calls.append(v))

    QApplication.instance() or QApplication([])
    window = MainWindow()
    window._backup_disabled = True  # 避免测试触发真实备份
    try:
        # 失效记忆被静默清空（D15），切换器仅剩「全部（我参与的）」
        assert set_calls[-1] is None
        assert window._team_combo.count() == 1
        assert window._team_combo.itemData(0) is None
    finally:
        window.close()


def test_org_view_tabs_hidden_without_permission(db, monkeypatch):
    """OrgView 页签按权限显隐（7.2）：无权限成员看到占位提示而非白屏。"""
    from PySide6.QtWidgets import QApplication

    from app.ui.org_view import OrgView

    admin, member = _admin_and_member()
    _login(monkeypatch, member.id)
    QApplication.instance() or QApplication([])
    view = OrgView()
    view.refresh()
    tabs = view._tabs
    assert not any(tabs.isTabVisible(i) for i in range(tabs.count()))
    assert not tabs.isVisibleTo(view)
    assert view._placeholder.isVisibleTo(view)

    # 管理员三页签全部可见
    _login(monkeypatch, admin.id)
    view.refresh()
    assert tabs.isVisibleTo(view)
    assert all(tabs.isTabVisible(i) for i in range(tabs.count()))


# ---------- v6 迁移与团队角色（2.0.3，计划书 5.2/5.5/10.1） ----------

def test_v6_migration_seeds_builtin_roles_and_permissions(db):
    """重放 _apply_v6（计划书 5.5）：三内置角色、默认授权、成员角色回填、幂等。"""
    conn = database.get_conn()
    database.reset_for_test()
    admin_role = next(r for r in repository.list_roles() if r.is_admin)
    admin = repository.create_user("管理员", role_id=admin_role.id)
    member = repository.create_user("成员")

    # 模拟 v5→v6 升级：团队与成员关系先于 v6 存在（不经 create_team，
    # 避开运行时 seed，让迁移自身负责补齐内置角色）
    now = "2026-01-01T00:00:00"
    conn.execute(
        "INSERT INTO teams(name, description, created_at, updated_at) "
        "VALUES ('升级前团队', '', ?, ?)", (now, now))
    team_id = conn.execute("SELECT id FROM teams LIMIT 1").fetchone()["id"]
    for uid in (admin.id, member.id):
        conn.execute(
            "INSERT INTO team_members(team_id, user_id, joined_at) VALUES (?,?,?)",
            (team_id, uid, now))
    conn.commit()
    assert repository.list_team_roles(team_id) == []  # v6 之前无团队角色

    database._apply_v6(conn)
    conn.commit()

    # 步骤 2：每个团队三个内置角色（D10）
    roles = {r.name: r for r in repository.list_team_roles(team_id)}
    assert set(roles) == {"团队管理员", "团队成员", "只读访客"}
    assert roles["团队管理员"].is_team_admin and roles["团队管理员"].is_builtin
    assert all(r.is_builtin for r in roles.values())

    # 步骤 5-7：内置角色默认授权（管理员=非 platform_only 全部；
    # 团队成员=MEMBER_DEFAULT；只读访客=各模块 *.view）
    assert set(repository.permission_keys_of_role(roles["团队管理员"].id)) \
        == set(permissions.TEAM_ADMIN_DEFAULT)
    assert set(repository.permission_keys_of_role(roles["团队成员"].id)) \
        == set(permissions.MEMBER_DEFAULT)
    assert set(repository.permission_keys_of_role(roles["只读访客"].id)) \
        == {k for k in permissions.PERMISSIONS if k.endswith(".view")}

    # 步骤 3：成员角色回填（管理员→团队管理员；普通成员→团队成员）
    assert repository.is_team_admin(admin.id, team_id)
    assert not repository.is_team_admin(member.id, team_id)
    assert repository.get_team_member(team_id, member.id).role_id \
        == roles["团队成员"].id

    # 步骤 4：外键补齐生效——删除角色后成员 role_id 置空（fk_tm_role）
    extra = repository.create_team_role(team_id, "临时角色")
    repository.set_member_role(team_id, member.id, extra.id)
    conn.execute("DELETE FROM team_roles WHERE id=?", (extra.id,))
    conn.commit()
    assert repository.get_team_member(team_id, member.id).role_id is None

    # 重放幂等：不重复建角色/授权/回填（探测式步骤，中断重跑安全）
    database._apply_v6(conn)
    conn.commit()
    assert len(repository.list_team_roles(team_id)) == 3
    assert len(repository.permission_keys_of_role(roles["团队管理员"].id)) \
        == len(permissions.TEAM_ADMIN_DEFAULT)


def test_builtin_team_roles_protected(db, monkeypatch):
    """D10/6.6：内置角色不可删、不可改名；自建角色可全生命周期管理；
    内置角色的权限点集可调整（受 D9 约束）。"""
    admin, _member = _admin_and_member()
    _login(monkeypatch, admin.id)
    team = services.create_team("研发部")
    custom = services.create_team_role(team.id, "外包")

    builtin = repository.get_builtin_team_role(team.id, "团队成员")
    with pytest.raises(BusinessError):
        services.rename_team_role(builtin.id, "新名字")
    with pytest.raises(BusinessError):
        services.delete_team_role(builtin.id)
    # 自建角色可改名；同团队重名被拒
    services.rename_team_role(custom.id, "外包改")
    assert repository.get_team_role(custom.id).name == "外包改"
    with pytest.raises(BusinessError):
        services.create_team_role(team.id, "外包改")
    services.delete_team_role(custom.id)
    assert repository.get_team_role(custom.id) is None

    # 内置「团队成员」权限点可调（6.6：仅保护删除与改名）
    keys = sorted(permissions.MEMBER_DEFAULT | {"project.members"})
    services.set_team_role_permissions(builtin.id, keys)
    assert set(repository.permission_keys_of_role(builtin.id)) == set(keys)


def test_last_team_admin_protected_per_team(db, monkeypatch):
    """6.6：不能取消该团队最后一名团队管理员；保护按团队分别计数，
    其他团队无管理员不被误判。"""
    admin, member_a = _admin_and_member()
    member_b = repository.create_user("成员B")
    _login(monkeypatch, admin.id)
    team_a = services.create_team("团队A")
    team_b = services.create_team("团队B")
    builtin_admin = repository.get_builtin_team_role(team_a.id, "团队管理员")
    builtin_member = repository.get_builtin_team_role(team_a.id, "团队成员")

    # member_a 成为团队A唯一团队管理员（平台管理员指派，允许）
    services.set_team_members(
        team_a.id, [member_a.id], {member_a.id: builtin_admin.id})
    assert repository.count_team_admins(team_a.id) == 1

    # 撤销唯一管理员：移出名单或改为普通角色均被拒
    with pytest.raises(BusinessError):
        services.set_team_members(team_a.id, [])
    with pytest.raises(BusinessError):
        services.set_team_members(
            team_a.id, [member_a.id], {member_a.id: builtin_member.id})

    # 加入第二名管理员后即可撤销前者（新名单仍保有管理员）
    services.set_team_members(
        team_a.id, [member_a.id, member_b.id],
        {member_a.id: builtin_admin.id, member_b.id: builtin_admin.id})
    services.set_team_members(
        team_a.id, [member_b.id], {member_b.id: builtin_admin.id})
    assert repository.count_team_admins(team_a.id) == 1

    # 团队B（无任何管理员）清空名单不受保护影响（跨团队不误判）
    services.set_team_members(team_b.id, [])


def test_team_admin_manages_own_team_only(db, monkeypatch):
    """6.4 能力矩阵：团队管理员可分配本团队成员，但不能指派/撤销管理员身份
    （D9），也不能管理其他团队。"""
    admin, zhang = _admin_and_member()
    li = repository.create_user("李四")
    _login(monkeypatch, admin.id)
    team = services.create_team("交付部")
    other = services.create_team("其他部")
    admin_role = repository.get_builtin_team_role(team.id, "团队管理员")
    services.set_team_members(team.id, [zhang.id], {zhang.id: admin_role.id})
    assert repository.is_team_admin(zhang.id, team.id)

    _login(monkeypatch, zhang.id)
    # 本团队：可新增成员（未指定角色者落内置「团队成员」）
    services.set_team_members(team.id, [zhang.id, li.id])
    assert set(repository.list_team_member_ids(team.id)) == {zhang.id, li.id}
    assert repository.get_team_member(team.id, li.id).role_name == "团队成员"

    # D9：不能把成员升为团队管理员，也不能撤销自己的管理员身份
    with pytest.raises(BusinessError):
        services.set_team_members(
            team.id, [zhang.id, li.id],
            {li.id: admin_role.id})
    with pytest.raises(BusinessError):
        services.set_team_members(
            team.id, [zhang.id],
            {zhang.id: repository.get_builtin_team_role(team.id, "团队成员").id})

    # 跨团队：非本团队管理员被拒（结构性能力不随角色权限点外溢）
    with pytest.raises(auth.PermissionDenied):
        services.set_team_members(other.id, [li.id])


def test_d9_c_platform_only_never_granted_to_team_roles(db, monkeypatch):
    """D9 规则 C（服务端复校）：platform_only 永不进团队角色，对平台管理员
    同样生效；未定义权限点抛 KeyError（编程缺陷不被静默吞掉）。"""
    admin, _member = _admin_and_member()
    _login(monkeypatch, admin.id)
    team = services.create_team("团队")
    builtin = repository.get_builtin_team_role(team.id, "团队成员")

    ok = sorted(permissions.MEMBER_DEFAULT)
    services.set_team_role_permissions(builtin.id, ok)
    for banned in ("org.member.manage", "org.team.manage", "org.company.edit"):
        with pytest.raises(BusinessError):
            services.set_team_role_permissions(
                builtin.id, sorted(permissions.MEMBER_DEFAULT | {banned}))
    # 拒绝后未落库
    assert set(repository.permission_keys_of_role(builtin.id)) == set(ok)
    with pytest.raises(KeyError):
        services.set_team_role_permissions(builtin.id, ["item.blast"])


def test_d9_a_admin_cannot_grant_beyond_own_set(db, monkeypatch):
    """D9 规则 A：团队管理员授出的权限点 ⊆ 自身持有集合（服务端复校）。

    先由平台管理员裁剪内置「团队管理员」角色的权限点（去掉 item.create），
    再验证该团队的团队管理员不能把 item.create 授给其他角色。豁免判定用
    结构性身份而非 ctx.has("org.role.manage")（内置管理员角色默认集含它，
    据此豁免会构成提权通道）。"""
    admin, zhang = _admin_and_member()
    _login(monkeypatch, admin.id)
    team = services.create_team("团队")
    admin_role = repository.get_builtin_team_role(team.id, "团队管理员")
    custom = services.create_team_role(team.id, "开发")

    # 裁剪内置管理员角色的权限点（平台管理员不受 A 约束）
    trimmed = sorted(permissions.TEAM_ADMIN_DEFAULT - {"item.create"})
    services.set_team_role_permissions(admin_role.id, trimmed)
    services.set_team_members(team.id, [zhang.id], {zhang.id: admin_role.id})

    # 张三（团队管理员）的 granted = 被裁剪后的角色权限集（权限来源已切库）
    ctx = auth.context(zhang.id, team_id=team.id)
    assert ctx.granted == frozenset(trimmed)
    assert "item.create" not in ctx.granted

    # A：不能授出自身未持有的 item.create
    _login(monkeypatch, zhang.id)
    with pytest.raises(BusinessError):
        services.set_team_role_permissions(
            custom.id, sorted({"item.view", "item.create"}))
    # 自身持有的集合可正常授出
    services.set_team_role_permissions(
        custom.id, sorted({"item.view", "item.update"}))
    assert set(repository.permission_keys_of_role(custom.id)) == \
        {"item.view", "item.update"}


def test_member_granted_resolves_from_team_roles(db, monkeypatch):
    """10.1 权限来源切换（6.2 第二阶段）：granted 按当前团队角色解析。

    张三 ∈ A1（内置团队管理员）、∈ A2（自建「开发」角色仅 item.view/item.create）：
    指定团队上下文取该团队角色集；「全部」上下文取跨团队并集；不属于的
    团队 / 无团队静默兜底 MEMBER_DEFAULT（D15，与 2.0.1 行为一致零回归）。"""
    admin, zhang = _admin_and_member()
    _login(monkeypatch, admin.id)
    team_a1 = services.create_team("A1")
    team_a2 = services.create_team("A2")
    other = services.create_team("未加入的团队")
    dev_role = services.create_team_role(team_a2.id, "开发")
    services.set_team_role_permissions(
        dev_role.id, sorted({"item.view", "item.create"}))
    services.set_team_members(
        team_a1.id, [zhang.id],
        {zhang.id: repository.get_builtin_team_role(
            team_a1.id, "团队管理员").id})
    services.set_team_members(team_a2.id, [zhang.id], {zhang.id: dev_role.id})

    # 指定团队上下文：按该团队角色
    ctx_a1 = auth.context(zhang.id, team_id=team_a1.id)
    assert ctx_a1.granted == permissions.TEAM_ADMIN_DEFAULT
    assert ctx_a1.is_team_admin
    ctx_a2 = auth.context(zhang.id, team_id=team_a2.id)
    assert ctx_a2.granted == frozenset({"item.view", "item.create"})
    assert not ctx_a2.is_team_admin

    # 「全部」上下文：跨团队并集（管理员角色集覆盖开发角色集）
    assert auth.context(zhang.id).granted \
        == permissions.TEAM_ADMIN_DEFAULT | {"item.view", "item.create"}

    # 失效团队 / 无团队：MEMBER_DEFAULT 兜底（静默降级）
    assert auth.context(zhang.id, team_id=other.id).granted \
        == permissions.MEMBER_DEFAULT

    # 权限切换回归（D5）：切换到 A2 上下文后仅持开发角色集——建项目被拒（G1）
    _login(monkeypatch, zhang.id)
    monkeypatch.setattr(database, "current_team_id", lambda: team_a2.id)
    with pytest.raises(auth.PermissionDenied):
        services.create_project("A2 的项目", team_id=team_a2.id)
    # 切回 A1 上下文（团队管理员持 project.create）可建
    monkeypatch.setattr(database, "current_team_id", lambda: team_a1.id)
    project = services.create_project("A1 的项目", team_id=team_a1.id)
    assert project.team_id == team_a1.id


def test_role_tab_platform_section_hidden_for_company_admin(db, monkeypatch):
    """D14：角色权限页签内平台角色区仅平台管理员可见；公司管理员可见
    团队角色区但看不到平台角色区。"""
    from PySide6.QtWidgets import QApplication

    from app.ui.org_view import OrgView

    company_admin = _company_admin()
    _login(monkeypatch, company_admin.id)
    QApplication.instance() or QApplication([])
    view = OrgView()
    view.refresh()
    tabs = view._tabs
    try:
        # role 页签对公司管理员可见（org.role.view ∈ COMPANY_ADMIN_DEFAULT）
        assert tabs.isTabVisible(tabs.indexOf(view._role_tab))
        # D14：平台角色区整块隐藏
        assert not view._role_tab._platform_panel.isVisibleTo(view._role_tab)
    finally:
        view.close()

    # 平台管理员可见平台角色区
    admin, _member = _admin_and_member()
    _login(monkeypatch, admin.id)
    view.refresh()
    try:
        assert view._role_tab._platform_panel.isVisibleTo(view._role_tab)
    finally:
        view.close()
