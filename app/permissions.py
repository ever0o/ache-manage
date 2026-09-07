# -*- coding: utf-8 -*-
"""权限点定义（计划书 5.4，D6：代码为唯一来源）。

权限点只在本模块定义，数据库仅存「授予关系」（2.0.3 起的 role_permissions 表）。
每个权限点对应 service 层的一处 require() 调用，属程序逻辑的一部分；若也入库，
就需代码与数据双向同步，极易失配。

platform_only 标记（D9 规则 C）：该权限点永不开放给团队角色，授权界面不渲染，
service 层写入授予关系前亦须复校，不得只依赖前端隐藏。
"""
from __future__ import annotations

# 模块 key → 导航显示名（R4 的管控单位；D2：组织管理为单一模块）
MODULES: dict[str, str] = {
    "dashboard": "仪表盘",
    "daily": "每日进度",
    "projects": "项目管理",
    "org": "组织管理",
}

# 权限点 key → (显示名, 所属模块, platform_only)
PERMISSIONS: dict[str, tuple[str, str, bool]] = {
    # 仪表盘 / 每日进度
    "dashboard.view":           ("查看仪表盘",   "dashboard", False),
    "daily.view":               ("查看每日进度", "daily",     False),
    # 项目管理（project.* 三项补 G1，item.* 四项补 G2）
    "project.view":             ("查看项目",     "projects",  False),
    "project.create":           ("新建项目",     "projects",  False),
    "project.update":           ("编辑项目",     "projects",  False),
    "project.delete":           ("删除项目",     "projects",  False),
    "project.members":          ("分配项目成员", "projects",  False),
    "item.view":                ("查看工作项",   "projects",  False),
    "item.create":              ("新建工作项",   "projects",  False),
    "item.update":              ("编辑工作项",   "projects",  False),
    "item.delete":              ("删除工作项",   "projects",  False),
    "item.move":                ("看板拖拽流转", "projects",  False),
    # 组织管理（D2：单模块四页签，页签级权限点）
    "org.company.view":         ("查看公司信息", "org", False),
    "org.company.edit":         ("编辑公司信息", "org", True),
    "org.team.view":            ("查看团队",     "org", False),
    "org.team.manage":          ("管理团队",     "org", True),
    "org.member.view":          ("查看成员账号", "org", False),
    "org.member.manage":        ("管理成员账号", "org", True),
    "org.role.view":            ("查看角色权限", "org", False),
    "org.role.manage":          ("管理团队角色", "org", False),
    # 平台角色（现 roles 表）与团队角色（2.0.3 的 team_roles 表）必须分权：
    # 若共用 org.role.manage，团队管理员将能创建全局角色，构成越级。
    "org.platform_role.manage": ("管理平台角色", "org", True),
}


def all_keys() -> frozenset:
    """全部权限点。平台管理员与系统上下文持有，属结构性权限，不开放自定义。"""
    return frozenset(PERMISSIONS)


def platform_only_keys() -> frozenset:
    """永不开放给团队角色的权限点（D9 规则 C）。"""
    return frozenset(k for k, v in PERMISSIONS.items() if v[2])


def keys_of_module(module_key: str) -> frozenset:
    """某模块下的全部权限点，用于推导导航项可见性。"""
    return frozenset(k for k, v in PERMISSIONS.items() if v[1] == module_key)


def label_of(key: str) -> str:
    """权限点显示名，用于组织被拒提示文案。"""
    return PERMISSIONS[key][0] if key in PERMISSIONS else key


# ---------- 2.0.1 阶段的默认授权策略（计划书 6.2 第一阶段） ----------
# 2.0.3 起改为按团队角色查 role_permissions 表，以下常量降级为内置角色的默认值，
# 届时所有 require() 调用点无需改动。

#: 普通成员默认集。对齐 D10「团队成员」内置角色（除 org.* 与 project.delete），
#: 但额外排除 project.members：该操作在 2.0.0 即管理员专属（原 _require_admin），
#: 2.0.1 的原则是只收紧不放宽，故不随 D10 一并下放。此差异已记入计划书 11.2。
MEMBER_DEFAULT: frozenset = frozenset(
    k for k in PERMISSIONS
    if not k.startswith("org.") and k not in ("project.delete", "project.members")
)

#: 公司管理员默认集（D3，6.4 能力矩阵）：维护公司档案、管理全公司团队与项目、
#: 工作项操作、跨团队可见；但不能管理全局成员账号与平台角色（平台管理员专属）。
#: 与平台管理员一样属结构性权限，硬编码在此不开放自定义，避免没人能管公司的死锁。
COMPANY_ADMIN_DEFAULT: frozenset = frozenset(
    k for k in PERMISSIONS
    if k not in ("org.member.manage", "org.platform_role.manage")
)


# ---------- 内置团队角色的默认授权（D10，2.0.3 起生效） ----------
# 2.0.3 起普通成员的权限来自 role_permissions 表（按团队角色，6.2 第二阶段），
# 以下集合是 v6 迁移为内置角色写入 role_permissions 的默认值；代码仍是唯一
# 权威来源，内置角色被调整后以库内授予关系为准。

#: 内置「团队管理员」：非 platform_only 全部权限点（D9 规则 C 底线）。
#: is_team_admin 结构性能力（成员分配、角色授权）由服务层单独校验，
#: 不依赖本集合；权限点集仅驱动导航与页签可见性。
TEAM_ADMIN_DEFAULT: frozenset = frozenset(
    set(PERMISSIONS) - platform_only_keys()
)

#: 内置「团队成员」：与 MEMBER_DEFAULT 一致。D10 字面集含 project.members，
#: 按 11.2 注保守排除（只收紧不放宽），下放与否留待后续决策。
TEAM_MEMBER_DEFAULT: frozenset = MEMBER_DEFAULT

#: 内置「只读访客」：各模块 *.view（D10）。
TEAM_GUEST_DEFAULT: frozenset = frozenset(
    k for k in PERMISSIONS if k.endswith(".view")
)


def assert_known_keys(keys) -> None:
    """校验权限点 key 均已定义：拼错的 key 属编程缺陷，不能被静默吞掉
    （与 require() 对未定义 key 抛 KeyError 的同一立场）。"""
    for key in keys:
        PERMISSIONS[key]  # 未定义时抛 KeyError
