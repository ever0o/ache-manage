# -*- coding: utf-8 -*-
"""鉴权内核（计划书 6.1，P3）：权限点校验与数据可见性解析，供 service 层统一调用。

2.0.1 阶段的授权结果来自 permissions.py 的代码常量（计划书 6.2 第一阶段）；
2.0.3 起改为按团队角色查 role_permissions 表，本模块对外接口保持不变，
所有 require() 调用点无需改动。

设计要点：
- 校验下沉到 service 层而非界面层。界面隐藏按钮只是体验，不是边界（补 G1/G2）。
- require() 传 project_id 时同时校验数据归属，杜绝「按 id 直接操作他人项目」。
- AuthContext 构造时一次性查库并缓存，避免每步操作重复查询。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import database, permissions, repository
from .errors import BusinessError


class PermissionDenied(BusinessError):
    """无权限执行该操作，或无权访问目标数据。

    继承 BusinessError，故界面层既有的 `except services.BusinessError` 能正常
    捕获并提示，不会因新增鉴权而抛出未处理异常。
    """


#: 被拒提示文案。未列出的权限点用「无权执行「<显示名>」」兜底。
#: 管理员专属操作沿用 2.0.0 的原文案，避免用户感知到措辞变化。
_DENIED_TEXT = {
    "org.member.manage": "仅管理员可执行此操作",
    "org.platform_role.manage": "仅管理员可执行此操作",
    "project.members": "仅管理员可分配项目成员",
    "project.delete": "无权删除项目",
    "project.update": "无权编辑该项目",
}


@dataclass
class AuthContext:
    """一次操作的鉴权快照。

    visible_projects 为 None 表示不受限（平台/公司管理员 / 系统上下文），
    与 repository.visible_project_ids 的既有语义保持一致；
    team_id 为当前团队上下文（D5 切换器选定值），None 即「全部（我参与的）」。
    """

    user_id: Optional[int]
    is_platform_admin: bool
    granted: frozenset
    visible_projects: Optional[list]
    is_company_admin: bool = False
    team_id: Optional[int] = None
    # 当前团队上下文（team_id 非空时）中的团队管理员标记（D4 结构性能力），
    # 供界面判断按钮显隐；服务层校验以 repository.is_team_admin 为准。
    is_team_admin: bool = False

    def has(self, key: str) -> bool:
        """是否持有某权限点。"""
        return key in self.granted

    def can_access_project(self, project_id: int) -> bool:
        """是否有权访问某项目的数据。"""
        return self.visible_projects is None or project_id in self.visible_projects


def _member_granted(uid: int, tid: Optional[int]) -> frozenset:
    """普通成员的权限点集（6.2 第二阶段：按团队角色查 role_permissions）。

    - tid 指定具体团队：成员∈该团队且已分配角色 → 其团队角色的权限点
      （可为空集：管理员明确清空角色 = 剥夺权限，不兜底）；已不属于该团队
      或未分配角色 → MEMBER_DEFAULT 兜底（D15 静默降级，与 2.0.1 一致）；
    - tid 为 None（「全部（我参与的）」）：各所属团队角色权限点的并集；
      已分配过角色时并集可为空集，与指定团队上下文语义一致；
    - 未加入任何团队或从未分配角色：MEMBER_DEFAULT 兜底。
    """
    if tid is not None:
        member = repository.get_team_member(tid, uid)
        if member and member.role_id:
            return frozenset(repository.permission_keys_of_role(member.role_id))
        return permissions.MEMBER_DEFAULT
    role_ids = repository.role_ids_of_user(uid)
    if role_ids:
        return frozenset(repository.permission_keys_for_roles(role_ids))
    return permissions.MEMBER_DEFAULT


def context(user_id: Optional[int] = None,
            team_id: Optional[int] = None) -> AuthContext:
    """构造当前操作人的鉴权上下文；user_id 省略时取本机登录成员。

    team_id 省略时读本机团队切换器状态（D5）；services 层与主窗口重算可见性
    均走本函数，切换团队时只需写回本机状态并重建上下文（8.1：强制重建，
    不复用旧上下文）。

    无登录成员时为**系统上下文**（不受限），覆盖离线工具、bootstrap 与单元测试。
    真实界面路径不会到达该分支：main.py 中主窗口只在登录成功、current_user_id
    已写入之后才创建，故不构成交互式绕过。
    """
    uid = user_id if user_id is not None else database.current_user_id()
    if not uid:
        return AuthContext(None, True, permissions.all_keys(), None)
    tid = team_id if team_id is not None else database.current_team_id()
    platform_admin = repository.is_admin(uid)
    company_admin = repository.is_company_admin(uid)
    if platform_admin:
        granted = permissions.all_keys()
    elif company_admin:
        granted = permissions.COMPANY_ADMIN_DEFAULT
    else:
        # 6.2 第二阶段：普通成员按团队角色查 role_permissions（平台/公司
        # 管理员仍为硬编码结构性权限，不开放自定义，避免无人能管的死锁）
        granted = _member_granted(uid, tid)
    return AuthContext(
        uid, platform_admin, granted,
        repository.visible_project_ids(uid, tid),
        is_company_admin=company_admin, team_id=tid,
        is_team_admin=bool(tid) and repository.is_team_admin(uid, tid),
    )


def _denied(key: str) -> PermissionDenied:
    text = _DENIED_TEXT.get(key) or f"无权执行「{permissions.label_of(key)}」"
    return PermissionDenied(text)


def require(ctx: AuthContext, key: str, *, project_id: Optional[int] = None) -> None:
    """校验权限点；传 project_id 时同时校验该项目的数据归属（补 G2）。

    key 必须是 permissions.PERMISSIONS 中已定义的权限点，否则抛 KeyError——
    拼写错误属编程缺陷，应在开发期暴露，不能被 BusinessError 静默吞成「无权限」。
    """
    if key not in permissions.PERMISSIONS:
        raise KeyError(f"未定义的权限点: {key}")
    if not ctx.has(key):
        raise _denied(key)
    if project_id is not None:
        require_project_access(ctx, project_id)


def require_project_access(ctx: AuthContext, project_id: int) -> None:
    """校验调用者是否有权访问该项目（service 层纵深防御，不依赖界面过滤）。"""
    if not ctx.can_access_project(project_id):
        raise PermissionDenied("无权访问该项目")


def visible_project_ids(ctx: AuthContext) -> Optional[list]:
    """可见项目白名单；None 表示不受限。界面层据此过滤列表与统计。"""
    return ctx.visible_projects


def visible_users(ctx: AuthContext) -> list:
    """可见成员名单（6.3）：平台/公司管理员全部；其余为所属各团队成员的并集。

    2.0.4 起作为成员名单唯一入口（8.1：可见性过滤收敛到一处，禁止各视图
    自行拼装）：成员账号页签、指派下拉、每日进度筛选、项目成员勾选区等
    UI 名单一律经本函数获取。

    一个团队都不属于的成员（D11）得仅含自己的名单，保证指派/筛选下拉
    至少可用，不因空名单而无法表达「指派给自己」。
    """
    if ctx.is_platform_admin or ctx.is_company_admin:
        return repository.list_users()
    if not ctx.user_id:
        return []
    users = repository.list_team_member_users(
        repository.team_ids_of_user(ctx.user_id))
    if users:
        return users
    me = repository.get_user(ctx.user_id)
    return [me] if me else []


def can_view_module(ctx: AuthContext, module_key: str) -> bool:
    """导航项可见 ⟺ 该模块下至少有一个权限点被授予（计划书 5.4 推导规则 1）。

    2.0.4 接入导航重建；本版本先提供能力与测试覆盖。
    """
    return any(ctx.has(k) for k in permissions.keys_of_module(module_key))


def can_view_org_tab(ctx: AuthContext, tab_key: str) -> bool:
    """组织管理内某页签是否可见（计划书 5.4 推导规则 2）：

    页签可见 ⟺ 对应的 org.<tab>.view 权限点被授予。这解决了
    「合并模块会损失粒度」的冲突（1.4）——能看组织管理不代表能看全部页签。
    """
    return ctx.has(f"org.{tab_key}.view")
