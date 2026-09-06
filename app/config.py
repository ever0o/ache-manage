# -*- coding: utf-8 -*-
"""配置文件（config.ini）读取：数据库连接参数与首次启动管理员引导。

配置文件位置：
- 开发环境：项目根目录 config.ini
- 打包运行：与可执行文件同级目录 config.ini（安装后为 {app}\\config.ini）

刻意不使用 resource_path()：那会解析到 PyInstaller 的 _internal 只读目录，
用户无法编辑，且升级安装会被覆盖。
"""
from __future__ import annotations

import configparser
import sys
from pathlib import Path

CONFIG_NAME = "config.ini"
EXAMPLE_NAME = "config.example.ini"

# interpolation=None：密码含 % 时不做插值展开；
# inline_comment_prefixes 保持默认 None：值中的 ; # 不被当作行内注释截断
_PARSER_KWARGS = dict(interpolation=None)

_DEFAULT_CONTENT = """; ache-manager 配置文件
;
; 修改本文件后需重启软件生效。数据库连接信息只在此维护，软件内不再提供配置界面。
;
; 本内容为内置兜底模板（仅打包后脱离仓库运行时使用）；
; 仓库内的权威模板是 config.example.ini，修改配置项结构时请同步两边。

[database]
; MySQL 服务器地址，可填 IP 或域名
host = 127.0.0.1
; MySQL 端口
port = 3306
; 登录账号
user = root
; 登录密码；留空表示无密码
password =
; 数据库名；不存在时软件会自动创建
database = ache_manager

[bootstrap]
; 首次启动引导：仅当数据库中一个成员都没有时生效，自动创建下面这个管理员账号
enabled = true
username = admin
password = admin@123456
name = 系统管理员
title = 管理员
"""


class ConfigError(Exception):
    """配置文件缺失、解析失败或必填项缺失/非法。"""


def config_path() -> Path:
    """配置文件应处的位置（不保证已存在）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / CONFIG_NAME
    return Path(__file__).resolve().parent.parent / CONFIG_NAME


def ensure_config_file() -> Path:
    """配置文件不存在时生成一份：优先复制同目录的模板 config.example.ini，
    模板不在时（打包后脱离仓库运行）退回内置默认内容。

    config.ini 已被 .gitignore 忽略（含明文密码），因此全新克隆的仓库
    只有模板；安装环境则由 setup.iss 直接把模板写成 config.ini。

    安装到 Program Files 时可能因权限不足写失败，此处静默忽略，
    由调用方在读配置时给出包含完整路径的明确报错。
    """
    path = config_path()
    if path.exists():
        return path
    example = path.parent / EXAMPLE_NAME
    try:
        if example.exists():
            path.write_text(
                example.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            path.write_text(_DEFAULT_CONTENT, encoding="utf-8")
    except OSError:
        pass
    return path


def _read() -> configparser.ConfigParser:
    path = ensure_config_file()
    parser = configparser.ConfigParser(**_PARSER_KWARGS)
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError) as exc:
        raise ConfigError(f"配置文件格式错误（{path}）：{exc}")
    except OSError as exc:
        raise ConfigError(f"配置文件读取失败（{path}）：{exc}")
    return parser


def load_db_config() -> dict:
    """读取 [database] 段；必填项缺失时抛 ConfigError（含文件路径）。"""
    parser = _read()
    path = config_path()
    if not parser.has_section("database"):
        raise ConfigError(f"配置文件缺少 [database] 段：{path}")
    section = parser["database"]

    host = section.get("host", "").strip()
    user = section.get("user", "").strip()
    database_name = section.get("database", "").strip()
    missing = [label for label, value in
               (("host", host), ("user", user), ("database", database_name))
               if not value]
    if missing:
        raise ConfigError(
            f"配置文件 [database] 段缺少必填项：{'、'.join(missing)}（{path}）")

    raw_port = section.get("port", "3306").strip() or "3306"
    try:
        port = int(raw_port)
    except ValueError:
        raise ConfigError(f"配置文件 [database] 的 port 不是合法整数：{raw_port}（{path}）")

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": section.get("password", ""),
        "database": database_name,
    }


def load_bootstrap_config() -> dict:
    """读取 [bootstrap] 段；缺失或 enabled=false 时返回 enabled=False。"""
    parser = _read()
    if not parser.has_section("bootstrap"):
        return {"enabled": False}
    section = parser["bootstrap"]
    try:
        enabled = section.getboolean("enabled", fallback=False)
    except ValueError:
        enabled = False
    return {
        "enabled": bool(enabled),
        "username": section.get("username", "").strip(),
        "password": section.get("password", ""),
        "name": section.get("name", "").strip(),
        "title": section.get("title", "").strip(),
    }
