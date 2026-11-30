from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt

from app.layout import build_layout
from app.model.project import Project
from app.ui.main_window import MainWindow
from app.ui.paper_view import PageItem
from app.render.draw_page import U


@pytest.fixture()
def window(qapp):
    w = MainWindow()
    w.resize(1440, 900)
    w.show()
    qapp.processEvents()
    yield w
    w.history.mark_saved()
    w.close()
    qapp.processEvents()


def test_window_builds_with_panel_and_preview(window) -> None:
    assert window.layout.page_count == 2
    assert window.panel.table.rowCount() == 9
    assert window.panel.school_edit.text() == "中国民航飞行学院试卷"
    assert window.view.layout is window.layout
    assert "共 2 页" in window.status_pages.text()
    assert "100" in window.status_score.text()
    window.view.fit_page()
    assert 25 <= window.view.zoom_percent <= 200


def test_zoom_selection_and_debug_do_not_change_geometry(window) -> None:
    h = window.layout.layout_hash
    for percent in (25, 100, 200):
        window.view.set_zoom_percent(percent)
        window.view.set_selected({window.project.subjective_questions[0].id})
        window.view.set_debug(True)
        window.view.set_debug(False)
    assert window.layout.layout_hash == h
    assert build_layout(window.project).layout_hash == h


def test_selection_two_way_sync(window) -> None:
    q = window.project.subjective_questions[1]
    window._select_from_panel(q.id)
    assert window.selected_qid == q.id
    assert q.id in window.view._selected_ids
    assert window.status_selected.text().startswith("当前题：")
    # 预览 -> 面板
    q2 = window.project.objective_questions()[0][2]
    window.view.questionSelected.emit(q2)
    assert window.selected_qid == q2
    assert window.status_selected.text().endswith("（客观题）")


def test_drag_shared_boundary_updates_model_and_undo(window) -> None:
    layout = window.layout
    b = next(x for p in layout.pages for x in p.boundaries
             if x.drag_kind == "shared" and x.page_index == 1 and x.column_id.endswith("-L"))
    before = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert window._drag_start(b.id)
    window._drag_move(3.0)
    window._drag_move(3.0)
    assert window.drag_session is not None
    window._drag_end(True)
    after = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert after[b.above_question_id] == pytest.approx(before[b.above_question_id] + 3.0)
    assert after[b.below_question_id] == pytest.approx(before[b.below_question_id] - 3.0)
    assert not window.layout.errors
    assert window.history.dirty
    window.undo()
    undone = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert undone == before
    window.redo()
    redone = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert redone[b.above_question_id] == pytest.approx(after[b.above_question_id])


def test_drag_cancel_restores_layout(window) -> None:
    layout = window.layout
    h_before = layout.layout_hash
    b = next(x for p in layout.pages for x in p.boundaries if x.drag_kind == "shared")
    heights = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert window._drag_start(b.id)
    window._drag_move(-2.0)
    window._drag_end(False)
    assert window.layout.layout_hash == h_before
    assert {q.id: q.height_mm for q in window.project.subjective_questions} == heights


def test_objective_count_edit_undo_redo(window) -> None:
    initial = window.project.objective_count
    assert window.layout.counts["objective_rows"] == 1
    window._on_panel_edit("obj_count", ("single", 21))
    assert window.layout.counts["objective_rows"] == 2
    assert window.project.objective_count == 21
    window.undo()
    assert window.project.objective_count == initial
    window.redo()
    assert window.project.objective_count == 21


def test_scene_to_mm_mapping_is_zoom_independent(window) -> None:
    item: PageItem = window.view._items[0]
    for percent in (25, 100, 200):
        window.view.set_zoom_percent(percent)
        scene = item.mapToScene(QPointF(123.4 * U, 56.7 * U))
        x, y = window.view._local_mm(item, scene)
        assert x == pytest.approx(123.4, abs=1e-6)
        assert y == pytest.approx(56.7, abs=1e-6)
    # 10 mm 场景位移在任何缩放下都对应 10 mm
    for percent in (25, 100, 200):
        window.view.set_zoom_percent(percent)
        a = window.view.mapToScene(window.view.viewport().rect().center())
        b = QPointF(a.x(), a.y() + 100.0)  # 100 单位 = 10 mm
        assert (b.y() - a.y()) / U == pytest.approx(10.0)


def test_panel_refresh_keeps_table_and_selection(window) -> None:
    q = window.project.subjective_questions[3]
    window._select_from_panel(q.id)
    window.panel.refresh(window.project)
    assert window.panel.table.rowCount() == 9
    assert window.panel._row_question_id(window.panel._current_row()) == q.id
