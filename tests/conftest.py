# -*- coding: utf-8 -*-
import os

import pytest

from app import database


@pytest.fixture
def db(monkeypatch):
    """每个测试用例使用独立的测试库（自动建库，用例前清空数据）。

    可通过环境变量 TEST_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE 覆盖，
    默认连接本机 127.0.0.1 的 ache_manager_test。
    """
    config = {
        "host": os.environ.get("TEST_MYSQL_HOST", "127.0.0.1"),
        "port": int(os.environ.get("TEST_MYSQL_PORT", "3306")),
        "user": os.environ.get("TEST_MYSQL_USER", "root"),
        "password": os.environ.get("TEST_MYSQL_PASSWORD", ""),
        "database": os.environ.get("TEST_MYSQL_DATABASE", "ache_manager_test"),
    }
    database.init(config)
    database.reset_for_test()
    # 测试不读取真实本机配置（避免当前成员指向已清空的测试库）
    monkeypatch.setattr(database, "current_user_id", lambda: None)
    yield
    database.close()
