# -*- coding: utf-8 -*-
import os

import pytest

from app import config as app_config
from app import database, repository


def _test_db_config() -> dict:
    """测试库连接参数：环境变量 TEST_MYSQL_* 优先，其次复用项目根 config.ini
    [database] 段的 host/port/user/password，最后退回本机 3306 默认值。

    库名固定为 ache_manager_test（除非显式设 TEST_MYSQL_DATABASE），
    避免回退到 config.ini 的正式库名导致测试清空业务数据。
    """
    try:
        base = app_config.load_db_config()
    except app_config.ConfigError:
        base = {}  # config.ini 缺失/未填时不阻塞，用默认值给出明确连库报错
    return {
        "host": os.environ.get("TEST_MYSQL_HOST")
        or base.get("host", "127.0.0.1"),
        "port": int(os.environ.get("TEST_MYSQL_PORT")
                    or base.get("port", 3306)),
        "user": os.environ.get("TEST_MYSQL_USER") or base.get("user", "root"),
        "password": os.environ.get("TEST_MYSQL_PASSWORD")
        if os.environ.get("TEST_MYSQL_PASSWORD") is not None
        else base.get("password", ""),
        "database": os.environ.get("TEST_MYSQL_DATABASE")
        or "ache_manager_test",
    }


@pytest.fixture
def db(monkeypatch):
    """每个测试用例使用独立的测试库（自动建库，用例前清空数据）。

    连接参数取值优先级见 _test_db_config：环境变量 TEST_MYSQL_HOST/PORT/
    USER/PASSWORD/DATABASE > 项目根 config.ini [database] > 本机默认值。
    """
    database.init(_test_db_config())
    database.reset_for_test()
    # 清掉 repository 模块级缓存（如公司档案），避免用例间串扰
    repository.invalidate_company_cache()
    # 测试不读取真实本机配置（避免当前成员/团队指向已清空的测试库，
    # 或读到开发者本机 local_state.json 的记忆值）
    monkeypatch.setattr(database, "current_user_id", lambda: None)
    monkeypatch.setattr(database, "current_team_id", lambda: None)
    yield
    database.close()
