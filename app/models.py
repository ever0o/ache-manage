# -*- coding: utf-8 -*-
"""数据模型与业务常量定义。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ---------- 类型 / 优先级 / 状态常量 ----------

TYPE_LABELS = {"requirement": "需求", "task": "任务", "bug": "Bug"}
TYPE_ORDER = ["requirement", "task", "bug"]

PRIORITY_LABELS = {"urgent": "紧急", "high": "高", "medium": "中", "low": "低"}
PRIORITY_ORDER = ["urgent", "high", "medium", "low"]

STATUS_LABELS = {
    "todo": "待处理",
    "doing": "进行中",
    "done": "已完成",
    "open": "新建",
    "fixing": "修复中",
    "resolved": "已解决",
    "closed": "已关闭",
}

# 各类型允许的状态流（顺序即流转顺序）
TYPE_STATUSES = {
    "requirement": ["todo", "doing", "done"],
    "task": ["todo", "doing", "done"],
    "bug": ["open", "fixing", "resolved", "closed"],
}

DEFAULT_STATUS = {"requirement": "todo", "task": "todo", "bug": "open"}

# 统一"完成"统计口径
COMPLETED_STATUSES = {"done", "resolved", "closed"}
DOING_STATUSES = {"doing", "fixing"}
TODO_STATUSES = {"todo", "open"}

# ---------- 看板列定义 ----------
# 每项为 (列 key, 列标题, 各类型拖入该列后的目标状态)；None 表示该类型禁止拖入此列

BOARD_COLUMNS = [
    ("todo", "待处理", {"requirement": "todo", "task": "todo", "bug": "open"}),
    ("doing", "进行中", {"requirement": "doing", "task": "doing", "bug": "fixing"}),
    ("done", "已完成", {"requirement": "done", "task": "done", "bug": "resolved"}),
    ("closed", "已关闭", {"requirement": None, "task": None, "bug": "closed"}),
]

# 工作项当前状态 → 看板列 key
STATUS_TO_COLUMN = {
    "todo": "todo", "open": "todo",
    "doing": "doing", "fixing": "doing",
    "done": "done", "resolved": "done",
    "closed": "closed",
}


def column_status_map(column_key: str) -> dict:
    """返回看板列对应的 类型→目标状态 映射。"""
    for key, _title, mapping in BOARD_COLUMNS:
        if key == column_key:
            return mapping
    return {}


# ---------- 数据类 ----------

@dataclass
class Role:
    """平台角色：内置「管理员」（is_admin=True）不可删除，其余可自定义。

    is_company_admin（v5 新增，D3）：全局身份「公司管理员」，
    复用 roles 表而非新建关联表（D1 单公司下公司管理员是全局角色）。
    """
    id: int
    name: str
    is_admin: bool
    created_at: str
    is_company_admin: bool = False

    @classmethod
    def from_row(cls, row) -> "Role":
        keys = row.keys()
        return cls(row["id"], row["name"], bool(row["is_admin"]), row["created_at"],
                   is_company_admin=bool(row["is_company_admin"])
                   if "is_company_admin" in keys else False)


@dataclass
class User:
    id: int
    name: str
    title: str
    avatar_path: str
    created_at: str
    role_id: Optional[int] = None
    role_name: str = ""
    # 登录用户名（全库唯一）；旧数据迁移前可能为空
    username: str = ""
    # 为 True 时登录后必须先修改密码（首次引导创建的管理员账号）
    must_change_password: bool = False

    @classmethod
    def from_row(cls, row) -> "User":
        keys = row.keys()
        return cls(row["id"], row["name"], row["title"] or "",
                   row["avatar_path"] or "", row["created_at"],
                   role_id=row["role_id"] if "role_id" in keys else None,
                   role_name=row["role_name"] if "role_name" in keys and row["role_name"] else "",
                   username=row["username"] if "username" in keys and row["username"] else "",
                   must_change_password=bool(row["must_change_password"]) if "must_change_password" in keys else False)


@dataclass
class Company:
    """公司档案（D1：全库唯一单行，id 恒为 1）；名称供界面 title 等处显示（R5）。"""
    id: int
    name: str
    description: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row) -> "Company":
        return cls(row["id"], row["name"], row["description"] or "",
                   row["created_at"], row["updated_at"])


@dataclass
class Team:
    """团队：公司下的组织单元，项目的直接归属者（D13：单公司下不设 company_id）。"""
    id: int
    name: str
    description: str
    created_at: str
    updated_at: str
    member_count: int = 0
    project_count: int = 0

    @classmethod
    def from_row(cls, row) -> "Team":
        keys = row.keys()
        return cls(
            row["id"], row["name"], row["description"] or "",
            row["created_at"], row["updated_at"],
            member_count=row["member_count"] if "member_count" in keys else 0,
            project_count=row["project_count"] if "project_count" in keys else 0,
        )


@dataclass
class TeamRole:
    """团队角色（2.0.3，R3）：团队内自定义；权限点存 role_permissions。

    D10 三个内置角色（is_builtin=True）：团队管理员（is_team_admin=True）、
    团队成员、只读访客；内置角色不可删除、不可改名，权限点可调（受 D9 约束）。
    """
    id: int
    team_id: int
    name: str
    is_team_admin: bool = False
    is_builtin: bool = False
    created_at: str = ""
    member_count: int = 0

    @classmethod
    def from_row(cls, row) -> "TeamRole":
        keys = row.keys()
        return cls(
            row["id"], row["team_id"], row["name"],
            is_team_admin=bool(row["is_team_admin"]),
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
            member_count=row["member_count"] if "member_count" in keys else 0,
        )


@dataclass
class TeamMember:
    """团队成员记录（2.0.3 起带团队角色）：成员资格隐式授予团队项目可见性。"""
    team_id: int
    user_id: int
    role_id: Optional[int] = None
    role_name: str = ""
    is_team_admin: bool = False
    joined_at: str = ""

    @classmethod
    def from_row(cls, row) -> "TeamMember":
        keys = row.keys()
        return cls(
            row["team_id"], row["user_id"],
            role_id=row["role_id"] if "role_id" in keys else None,
            role_name=row["role_name"]
            if "role_name" in keys and row["role_name"] else "",
            is_team_admin=bool(row["is_team_admin"])
            if "is_team_admin" in keys else False,
            joined_at=row["joined_at"] if "joined_at" in keys else "",
        )


@dataclass
class Project:
    id: int
    name: str
    description: str
    created_at: str
    updated_at: str
    # 归属团队（v5 起；允许 NULL 但业务必填，迁移期回填后不再产生 NULL）
    team_id: Optional[int] = None
    team_name: str = ""

    @classmethod
    def from_row(cls, row) -> "Project":
        keys = row.keys()
        return cls(row["id"], row["name"], row["description"] or "",
                   row["created_at"], row["updated_at"],
                   team_id=row["team_id"] if "team_id" in keys else None,
                   team_name=row["team_name"]
                   if "team_name" in keys and row["team_name"] else "")


@dataclass
class WorkItem:
    id: int
    project_id: int
    type: str
    title: str
    description: str
    status: str
    priority: str
    deadline: Optional[str]
    created_at: str
    updated_at: str
    finished_at: Optional[str]
    started_at: Optional[str] = None
    project_name: str = ""
    attachment_count: int = 0
    creator_id: Optional[int] = None
    assignee_id: Optional[int] = None
    creator_name: str = ""
    assignee_name: str = ""

    @classmethod
    def from_row(cls, row) -> "WorkItem":
        keys = row.keys()
        return cls(
            id=row["id"],
            project_id=row["project_id"],
            type=row["type"],
            title=row["title"],
            description=row["description"] or "",
            status=row["status"],
            priority=row["priority"],
            deadline=row["deadline"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            finished_at=row["finished_at"],
            started_at=row["started_at"] if "started_at" in keys else None,
            project_name=row["project_name"] if "project_name" in keys else "",
            attachment_count=row["attachment_count"] if "attachment_count" in keys else 0,
            creator_id=row["creator_id"] if "creator_id" in keys else None,
            assignee_id=row["assignee_id"] if "assignee_id" in keys else None,
            creator_name=row["creator_name"] if "creator_name" in keys and row["creator_name"] else "",
            assignee_name=row["assignee_name"] if "assignee_name" in keys and row["assignee_name"] else "",
        )

    @property
    def is_completed(self) -> bool:
        return self.status in COMPLETED_STATUSES

    @property
    def is_overdue(self) -> bool:
        """是否超期：有截止日期、未完成且截止日期早于今天。"""
        if not self.deadline or self.is_completed:
            return False
        from datetime import date
        return self.deadline < date.today().isoformat()


@dataclass
class Attachment:
    id: int
    work_item_id: int
    file_name: str
    saved_path: str
    file_size: int
    created_at: str

    @classmethod
    def from_row(cls, row) -> "Attachment":
        return cls(row["id"], row["work_item_id"], row["file_name"],
                   row["saved_path"], row["file_size"], row["created_at"])


@dataclass
class Mood:
    """每日心情动态。"""
    id: int
    content: str
    created_at: str

    @classmethod
    def from_row(cls, row) -> "Mood":
        return cls(row["id"], row["content"], row["created_at"])
