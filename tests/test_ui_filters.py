# -*- coding: utf-8 -*-
"""UI 层回归测试：项目页类型勾选筛选（离屏渲染）。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app import services


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def test_type_filter_checkbox_filters_list(qapp, db):
    from app.ui.main_window import MainWindow

    team = services.create_team("筛选团队")
    project = services.create_project("筛选测试", team_id=team.id)
    services.create_work_item(project.id, "requirement", "需求1")
    services.create_work_item(project.id, "task", "任务1")
    services.create_work_item(project.id, "bug", "Bug1")

    window = MainWindow()
    window._backup_disabled = True  # 避免测试触发真实备份
    try:
        window.navigate(project.id)
        assert window._list._model.rowCount() == 3

        window._type_checks["requirement"].setChecked(False)
        assert window._type_filters == {"task", "bug"}
        assert window._list._model.rowCount() == 2

        window._type_checks["task"].setChecked(False)
        assert window._list._model.rowCount() == 1

        window._type_checks["requirement"].setChecked(True)
        window._type_checks["task"].setChecked(True)
        assert window._list._model.rowCount() == 3
    finally:
        window.close()
