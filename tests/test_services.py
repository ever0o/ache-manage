# -*- coding: utf-8 -*-
"""services 核心逻辑单元测试：状态流转、activity_log、started_at/finished_at、看板规则。"""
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
    assert _actions(item.id) == ["started", "completed"]


def test_timeline_only_records_status_changes(db):
    """时间轴仅记录状态修改：创建与非状态编辑均不写入 activity_log。"""
    project = _make_project()
    item = _make_item(project)
    assert _actions(item.id) == []
    services.update_work_item(
        item.id, "改标题", "改描述", "high", "2099-01-01", item.status
    )
    assert _actions(item.id) == []
    services.update_work_item(
        item.id, "改标题", "改描述", "high", "2099-01-01", "doing"
    )
    assert _actions(item.id) == ["started"]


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


def test_started_at_set_and_cleared(db):
    """拖入进行中记录开始时间；退回待处理清除；流向已完成时保留。"""
    project = _make_project()
    item = _make_item(project)
    assert item.started_at is None
    item = services.change_status(item.id, "doing")
    assert item.started_at is not None
    item = services.change_status(item.id, "done")
    assert item.started_at is not None and item.finished_at is not None

    item = services.change_status(item.id, "todo")
    assert item.started_at is None


def test_started_at_bug_flow(db):
    """Bug：open→fixing 记录开始时间，resolved/closed 后保留。"""
    project = _make_project()
    item = _make_item(project, type_="bug")
    assert item.started_at is None
    item = services.change_status(item.id, "fixing")
    assert item.started_at is not None
    item = services.change_status(item.id, "resolved")
    assert item.started_at is not None


def test_bug_full_flow(db):
    project = _make_project()
    item = _make_item(project, type_="bug")
    for status in ("fixing", "resolved", "closed"):
        item = services.change_status(item.id, status)
    assert item.status == "closed"
    assert _actions(item.id) == ["started", "completed", "updated"]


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

def test_day_summary_only_projects_with_activity(db):
    """当日总结：按项目统计开始/完成，无动态的项目不展示。"""
    a = _make_project("项目A")
    b = _make_project("项目B")
    t1 = _make_item(a, title="甲")
    t2 = _make_item(a, title="乙")
    services.change_status(t1.id, "doing")     # started
    services.change_status(t2.id, "doing")     # started
    services.change_status(t2.id, "done")      # completed
    _make_item(b, title="无动态")

    rows = repository.day_summary(_today())
    assert len(rows) == 1
    r = rows[0]
    assert r["project_name"] == "项目A"
    assert r["started"] == 2 and r["completed"] == 1
    assert repository.day_summary("2000-01-01") == []


# ---------- 每日心情 ----------

def test_mood_crud(db):
    assert repository.latest_mood() is None
    repository.create_mood("今天状态不错")
    m2 = repository.create_mood("有点累")
    assert repository.latest_mood().content == "有点累"
    assert [m.content for m in repository.list_moods()] == ["有点累", "今天状态不错"]
    repository.delete_mood(m2.id)
    assert repository.latest_mood().content == "今天状态不错"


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


# ---------- 批量修改 ----------

def test_bulk_update_priority_and_deadline(db):
    project = _make_project()
    a = _make_item(project, type_="task", title="甲")
    b = _make_item(project, type_="requirement", title="乙")
    modified, errors = services.bulk_update_items(
        [a.id, b.id], priority="urgent",
        deadline_mode="set", deadline="2099-12-31",
    )
    assert (modified, errors) == (2, [])
    for item in (repository.get_work_item(a.id), repository.get_work_item(b.id)):
        assert item.priority == "urgent"
        assert item.deadline == "2099-12-31"
    # 非状态修改不写入时间轴
    assert _actions(a.id) == [] and _actions(b.id) == []


def test_bulk_update_status_maps_by_type(db):
    """批量移到「已完成」列：任务→done，Bug→resolved，并记录状态变更。"""
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    modified, errors = services.bulk_update_items([task.id, bug.id], column_key="done")
    assert (modified, errors) == (2, [])
    assert repository.get_work_item(task.id).status == "done"
    assert repository.get_work_item(bug.id).status == "resolved"
    assert _actions(task.id) == ["completed"]
    assert _actions(bug.id) == ["completed"]


def test_bulk_update_closed_column_skips_non_bug(db):
    project = _make_project()
    task = _make_item(project, type_="task")
    bug = _make_item(project, type_="bug")
    modified, errors = services.bulk_update_items([task.id, bug.id], column_key="closed")
    assert modified == 1
    assert len(errors) == 1
    assert repository.get_work_item(task.id).status == "todo"
    assert repository.get_work_item(bug.id).status == "closed"


def test_bulk_update_clear_deadline(db):
    project = _make_project()
    item = _make_item(project, deadline="2099-01-01")
    modified, errors = services.bulk_update_items([item.id], deadline_mode="clear")
    assert (modified, errors) == (1, [])
    assert repository.get_work_item(item.id).deadline is None


def test_bulk_update_type_maps_status(db):
    """批量改类型：旧状态自动映射为新类型的对应状态。"""
    project = _make_project()
    task = _make_item(project, type_="task", status="doing")
    req_done = _make_item(project, type_="requirement", title="已完成需求",
                          status="done")
    modified, errors = services.bulk_update_items(
        [task.id, req_done.id], type_="bug"
    )
    assert (modified, errors) == (2, [])
    task_after = repository.get_work_item(task.id)
    assert task_after.type == "bug" and task_after.status == "fixing"
    req_after = repository.get_work_item(req_done.id)
    assert req_after.type == "bug" and req_after.status == "resolved"


def test_bulk_update_type_closed_bug_falls_back_to_done(db):
    """已关闭的 Bug 改为任务时回落到完成状态 done。"""
    project = _make_project()
    bug = _make_item(project, type_="bug", status="closed")
    modified, errors = services.bulk_update_items([bug.id], type_="task")
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(bug.id)
    assert after.type == "task" and after.status == "done"


def test_bulk_update_type_with_same_status_no_timeline(db):
    """需求→任务且映射后状态不变（done）：不写入时间轴。"""
    project = _make_project()
    req = _make_item(project, type_="requirement", status="done")
    modified, errors = services.bulk_update_items([req.id], type_="task")
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(req.id)
    assert after.type == "task" and after.status == "done"
    assert _actions(req.id) == []


def test_bulk_update_type_and_column_combined(db):
    """同时改类型与目标列：列映射基于变更后的类型。"""
    project = _make_project()
    bug = _make_item(project, type_="bug")  # open
    modified, errors = services.bulk_update_items(
        [bug.id], type_="task", column_key="done"
    )
    assert (modified, errors) == (1, [])
    after = repository.get_work_item(bug.id)
    assert after.type == "task" and after.status == "done"
