# -*- coding: utf-8 -*-
"""services 核心逻辑单元测试：状态流转、activity_log、finished_at、看板规则。"""
from __future__ import annotations

from datetime import date

import pytest

from app import repository, services
from app.services import BusinessError


def _make_project(name="项目A"):
    return services.create_project(name)


def _make_item(project, type_="task", title="测试项", **kwargs):
    return services.create_work_item(project.id, type_, title, **kwargs)


def _today() -> str:
    return date.today().isoformat()


# ---------- 项目 ----------

def test_create_project_requires_name(db):
    with pytest.raises(BusinessError):
        services.create_project("   ")


def test_delete_project_cascades_work_items(db):
    project = _make_project()
    _make_item(project)
    _make_item(project, type_="bug")
    services.delete_project(project.id)
    assert repository.list_projects() == []
    assert repository.list_work_items() == []


# ---------- 工作项创建 ----------

def test_create_work_item_defaults(db):
    project = _make_project()
    item = _make_item(project)
    assert item.status == "todo"
    assert item.priority == "medium"
    assert item.finished_at is None


def test_create_work_item_rejects_bad_status(db):
    project = _make_project()
    with pytest.raises(BusinessError):
        services.create_work_item(project.id, "task", "x", status="closed")


# ---------- 状态流转与 activity_log ----------

def _actions(item_id: int) -> list[str]:
    conn = repository.database.get_conn()
    rows = conn.execute(
        "SELECT action FROM activity_log WHERE work_item_id=? ORDER BY id",
        (item_id,),
    ).fetchall()
    return [r["action"] for r in rows]


def test_status_flow_records_started_and_completed(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    services.change_status(item.id, "done")
    assert _actions(item.id) == ["created", "started", "completed"]


def test_backward_flow_records_reopened(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    services.change_status(item.id, "done")
    services.change_status(item.id, "todo")
    assert _actions(item.id)[-1] == "reopened"


def test_illegal_transition_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    with pytest.raises(BusinessError):
        services.change_status(item.id, "closed")


def test_finished_at_set_and_cleared(db):
    project = _make_project()
    item = _make_item(project)
    assert item.finished_at is None
    item = services.change_status(item.id, "done")
    assert item.finished_at is not None
    item = services.change_status(item.id, "todo")
    assert item.finished_at is None


def test_bug_full_flow(db):
    project = _make_project()
    item = _make_item(project, type_="bug")
    for status in ("fixing", "resolved", "closed"):
        item = services.change_status(item.id, status)
    assert item.status == "closed"
    assert _actions(item.id) == ["created", "started", "completed", "updated"]


# ---------- 看板拖拽规则 ----------

def test_move_task_to_closed_column_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    with pytest.raises(BusinessError):
        services.move_item_to_column(item.id, "closed")


def test_move_requirement_to_closed_column_rejected(db):
    project = _make_project()
    item = _make_item(project, type_="requirement")
    with pytest.raises(BusinessError):
        services.move_item_to_column(item.id, "closed")


def test_move_bug_maps_column_to_status(db):
    project = _make_project()
    item = _make_item(project, type_="bug")
    item = services.move_item_to_column(item.id, "doing")
    assert item.status == "fixing"
    item = services.move_item_to_column(item.id, "done")
    assert item.status == "resolved"
    item = services.move_item_to_column(item.id, "closed")
    assert item.status == "closed"


def test_move_task_to_done_column(db):
    project = _make_project()
    item = _make_item(project, type_="task")
    item = services.move_item_to_column(item.id, "done")
    assert item.status == "done"


# ---------- 统计口径 ----------

def test_completed_counts_aggregation(db):
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    services.change_status(task.id, "done")
    services.change_status(bug.id, "fixing")
    services.change_status(bug.id, "resolved")
    counts = repository.daily_completed_counts(_today())
    assert counts.get(_today()) == 2
    assert repository.count_completed_between(_today(), _today()) == 2


def test_dashboard_stats(db):
    project = _make_project()
    item = _make_item(project)
    services.change_status(item.id, "doing")
    overdue = _make_item(project, title="超期项", deadline="2000-01-01")
    stats = repository.dashboard_stats()
    assert stats["project_count"] == 1
    assert stats["doing_count"] == 1
    assert stats["overdue_count"] == 1
    assert overdue.is_overdue


# ---------- 查询过滤 ----------

def test_list_work_items_filters(db):
    project = _make_project()
    _make_item(project, type_="requirement", title="需求甲")
    _make_item(project, type_="bug", title="缺陷乙")
    done = _make_item(project, type_="task", title="任务丙")
    services.change_status(done.id, "done")

    assert len(repository.list_work_items(types=["bug"])) == 1
    assert len(repository.list_work_items(keyword="甲")) == 1
    assert len(repository.list_work_items(only_open=True)) == 2
    assert len(repository.list_work_items(project_id=project.id)) == 3


# ---------- 用户与设置 ----------

def test_user_and_settings(db):
    assert repository.get_user() is None
    user = repository.create_user("张三", "工程师")
    assert repository.get_user().name == "张三"
    repository.update_user(user.id, "李四", "产品", "")
    assert repository.get_user().name == "李四"

    assert repository.get_setting("theme", "light") == "light"
    repository.set_setting("theme", "dark")
    assert repository.get_setting("theme") == "dark"
    repository.set_setting("theme", "light")
    assert repository.get_setting("theme") == "light"


# ---------- 编辑工作项 ----------

def test_update_work_item_changes_fields_and_status(db):
    project = _make_project()
    item = _make_item(project)
    updated = services.update_work_item(
        item.id, "新标题", "新描述", "urgent", "2099-01-01", "doing"
    )
    assert updated.title == "新标题"
    assert updated.priority == "urgent"
    assert updated.deadline == "2099-01-01"
    assert updated.status == "doing"
    assert "started" in _actions(item.id)
