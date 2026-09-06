# -*- coding: utf-8 -*-
"""业务异常基类。

独立成模块，使鉴权层（auth.py）能与业务层（services.py）共用同一套异常而不产生
循环导入：services 重新导出这两个类，故既有的 `services.BusinessError`、
`from app.services import BusinessError` 引用全部保持有效，界面层无需改动。
"""
from __future__ import annotations


class BusinessError(ValueError):
    """业务规则错误（如非法状态流转、无权限）。"""


class PasswordNotSet(Exception):
    """成员尚未设置密码（首次登录需先设密码）。"""
