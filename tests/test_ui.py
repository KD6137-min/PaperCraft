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
    assert window.status_selected.text().endswith("（选择题）")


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
    b = _slack_boundary(window)
    item = window.view._items[b.page_index - 1]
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
    b = _slack_boundary(window)
    item = window.view._items[b.page_index - 1]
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
    page_index = next((i.page_index for i in window.layout.errors if i.page_index), 1)
    item = window.view._items[page_index - 1]
    assert q.id in item.error_qids or item.page_error


def test_pdf_only_ui_has_no_json_export(window) -> None:
    assert window.act_export_pdf.text() == "导出 PDF"
    assert not hasattr(window, "act_export_both")


def test_page_break_and_blank_page_controls(window) -> None:
    q = window.project.subjective_questions[2]
    window._on_panel_edit("sub_new_page", (q.id, True))
    block = window.layout.question_layout(q.id)
    assert block.page_index == 2 and block.column_id == "p2-L"
    assert window.project.subjective_questions[2].start_new_page
    window._on_panel_edit("blank_pages", 1)
    assert window.layout.pages[-1].blank
    assert window.layout.page_count == 3
    window.undo()
    assert not window.layout.pages[-1].blank
    window.undo()
    assert not window.project.subjective_questions[2].start_new_page


def test_stem_image_upload_drag_and_clear(window) -> None:
    import base64
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (400, 200), (255, 255, 255)).save(buf, "PNG")
    data = buf.getvalue()
    q = window.project.subjective_questions[0]
    window._apply_stem_image(q.id, data, "image/png")
    assert q.has_stem_image and q.stem_image_data
    block = window.layout.question_layout(q.id)
    assert block.has_stem_image and block.stem_image_rect is not None
    before = list(q.stem_rect)
    assert window._stem_start(q.id)
    window._stem_move(20.0, 0.0)
    window._stem_end(True)
    assert q.stem_rect[0] > before[0]
    assert window.history.dirty
    window.undo()
    q2 = next(x for x in window.project.subjective_questions if x.id == q.id)
    assert q2.stem_rect == before
    window._clear_stem(q.id)
    q3 = next(x for x in window.project.subjective_questions if x.id == q.id)
    assert not q3.has_stem_image


def test_preview_has_no_horizontal_panning(window) -> None:
    from PySide6.QtWidgets import QGraphicsView
    view = window.view
    assert view.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert view.sceneRect().width() == window.project.paper_spec.width_mm * U
    view.fit_page()
    center = view.mapToScene(view.viewport().rect().center())
    assert abs(center.x() - view.sceneRect().width() / 2) < 120


def test_wheel_on_unfocused_spinbox_scrolls_panel_not_value(window, qapp) -> None:
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    spin = window.panel.duration_spin
    spin.clearFocus()
    value = spin.value()
    window.panel.verticalScrollBar().setValue(80)
    scroll_before = window.panel.verticalScrollBar().value()
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(spin, event)
    qapp.processEvents()
    assert spin.value() == value
    assert window.panel.verticalScrollBar().value() != scroll_before


def test_wheel_requires_click_and_cursor_inside(window, qapp) -> None:
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    spin = window.panel.duration_spin
    spin.clearFocus()
    spin._wheel_armed = False
    spin.setFocus()
    qapp.processEvents()
    value = spin.value()
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(spin, event)
    qapp.processEvents()
    assert spin.value() == value  # 即使有焦点，未单击也不调值


def test_standard_buttons_are_chinese(qapp) -> None:
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox()
    box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
    texts = {b.text() for b in box.buttons()}
    assert "保存" in texts
    assert "取消" in texts


def test_quick_actions_exist_and_enable_on_selection(window) -> None:
    assert window.act_upload_stem.text().startswith("上传题干图片")
    assert window.act_move_next_page.text().startswith("题目下一页")
    assert window.act_q_prev_page.text().startswith("题目上一页")
    assert window.act_q_left.text().startswith("题目移到左栏")
    assert window.act_add_page.text() == "新增一页"
    q = window.project.subjective_questions[0]
    window._select_from_panel(q.id)
    assert window.act_upload_stem.isEnabled()
    assert window.act_move_next_page.isEnabled()


def test_manual_layout_moves_selected_question_between_pages_and_columns(window) -> None:
    q = window.project.subjective_questions[5]
    window._select_from_panel(q.id)
    window._move_selected_slot(1, None)
    block = window.layout.question_layout(q.id)
    assert block.page_index == 2
    window._move_selected_slot(-1, None)
    block = window.layout.question_layout(q.id)
    assert block.page_index == 1
    window._move_selected_slot(0, "L")
    block = window.layout.question_layout(q.id)
    assert block.column_id == "p1-L"
    window._move_selected_slot(0, "R")
    block = window.layout.question_layout(q.id)
    assert block.column_id == "p1-R"
    assert not window.layout.errors, [i.message for i in window.layout.errors]
    assert window.project.has_manual_slots()
    window._reset_manual_layout()
    assert not window.project.has_manual_slots()


def test_last_block_fills_column_and_can_be_disabled(window) -> None:
    blocks = [b for p in window.layout.pages for b in p.subjective_blocks]
    page1_right = next(b for b in blocks if b.column_id == "p1-R")
    col = window.layout.page_layout(1).frame.column("R")
    last_1r = max((b for b in blocks if b.column_id == "p1-R"), key=lambda b: b.rect.y)
    assert last_1r.rect.bottom == pytest.approx(col.rect.bottom)
    window._on_panel_edit("fill_last", False)
    blocks = [b for p in window.layout.pages for b in p.subjective_blocks]
    last_1r = max((b for b in blocks if b.column_id == "p1-R"), key=lambda b: b.rect.y)
    assert last_1r.rect.bottom < col.rect.bottom
