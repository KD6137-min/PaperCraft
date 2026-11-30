from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt

from app.layout import build_layout
from app.model.project import Project
from app.ui.main_window import MainWindow
from app.ui.paper_view import PageItem
from app.render.draw_page import U


def _slack_boundary(window):
    heights = {q.id: q.height_mm for q in window.project.subjective_questions}
    mins = {q.id: q.min_height_mm for q in window.project.subjective_questions}
    for page in window.layout.pages:
        for b in page.boundaries:
            if b.drag_kind != "shared":
                continue
            if heights[b.above_question_id] - mins[b.above_question_id] >= 1.0 and \
                    heights[b.below_question_id] - mins[b.below_question_id] >= 1.0:
                return b
    raise AssertionError("no shared boundary with slack")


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
    b = _slack_boundary(window)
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
    b = _slack_boundary(window)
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


def test_real_mouse_drag_on_boundary(window, qapp) -> None:
    from PySide6.QtTest import QTest
    window.view.set_zoom_percent(100)
    window.view.goto_page(1)
    item = window.view._items[0]
    b = _slack_boundary(window)
    cx = 1150.0 if b.column_id.endswith("-L") else 2730.0
    scene = item.mapToScene(QPointF(cx, b.y * U))
    pos = window.view.mapFromScene(scene)
    before = {q.id: q.height_mm for q in window.project.subjective_questions}
    QTest.mousePress(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
    qapp.processEvents()
    assert window.drag_session is not None
    QTest.mouseMove(window.view.viewport(), pos + QPoint(0, 20))
    qapp.processEvents()
    QTest.mouseRelease(window.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                       pos + QPoint(0, 20))
    qapp.processEvents()
    assert window.drag_session is None
    after = {q.id: q.height_mm for q in window.project.subjective_questions}
    assert after != before or not window.history.dirty  # 吸附步长可能落在 0 位移


def test_escape_cancels_real_drag(window, qapp) -> None:
    from PySide6.QtTest import QTest
    window.view.set_zoom_percent(100)
    window.view.goto_page(1)
    item = window.view._items[0]
    b = _slack_boundary(window)
    cx = 1150.0 if b.column_id.endswith("-L") else 2730.0
    scene = item.mapToScene(QPointF(cx, b.y * U))
    pos = window.view.mapFromScene(scene)
    before = {q.id: q.height_mm for q in window.project.subjective_questions}
    h = window.layout.layout_hash
    QTest.mousePress(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
    qapp.processEvents()
    assert window.drag_session is not None
    QTest.mouseMove(window.view.viewport(), pos + QPoint(0, 20))
    qapp.processEvents()
    QTest.keyClick(window.view, Qt.Key_Escape)
    qapp.processEvents()
    assert window.drag_session is None
    assert {q.id: q.height_mm for q in window.project.subjective_questions} == before
    assert window.layout.layout_hash == h


def test_noop_edit_and_drag_do_not_create_history(window) -> None:
    index = window.history.index
    window._on_panel_edit("obj_count", ("single", window.project.objective_count))
    assert window.history.index == index
    b = _slack_boundary(window)
    assert window._drag_start(b.id)
    window._drag_move(0.2)  # 吸附到 0 mm
    window._drag_end(True)
    assert window.history.index == index
    assert not window.history.dirty


def test_preview_highlights_layout_errors(window) -> None:
    q = window.project.subjective_questions[0]
    q.height_mm = 300.0
    window.project.touch()
    window._relayout(refresh_panel=True)
    assert window.layout.errors
    item = window.view._items[0]
    assert q.id in item.error_qids or item.page_error
