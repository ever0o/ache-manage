# -*- coding: utf-8 -*-
import pytest

from app import database


@pytest.fixture
def db(tmp_path):
    """每个测试用例使用独立的临时数据库。"""
    database.init(tmp_path / "test.db")
    yield
    database.close()
