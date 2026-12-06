from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtWidgets import QDialog, QPushButton

from app.layout import build_layout
from app.model.project import Project
from app.ui.main_window import MainWindow
from app.ui.paper_view import BASE_SCALE, PageItem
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
    assert window.view.zoom_percent == 100
    assert abs(window.view.transform().m11() - BASE_SCALE) < 1e-9
    window.view.fit_page()
    assert 25 <= window.view.zoom_percent <= 200


def test_question_context_menu_moves_clicked_subjective_question(window, qapp) -> None:
    from PySide6.QtTest import QTest

    window.view.fit_page()
    block = window.layout.pages[0].subjective_blocks[0]
    pos = window.view.mapFromScene((block.rect.x + block.rect.w / 2) * U,
                                   (block.rect.y + block.rect.h / 2) * U)
    QTest.mouseClick(window.view.viewport(), Qt.LeftButton, pos=pos)
    menu = window._question_menu
    assert menu.isVisible()
    assert window.selected_qid == block.question_id
    assert menu.findChildren(QPushButton)

    next_page_button = next(b for b in menu.findChildren(QPushButton)
                            if "下一页" in b.text())
    next_page_button.click()
    qapp.processEvents()
    question = next(q for q in window.project.subjective_questions
                    if q.id == block.question_id)
    assert question.slot_page == 2
    menu.hide()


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
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QImage

    image_bytes = QByteArray()
    buf = QBuffer(image_bytes)
    buf.open(QIODevice.WriteOnly)
    image = QImage(400, 200, QImage.Format_RGB32)
    image.fill(0xffffffff)
    assert image.save(buf, "PNG")
    data = bytes(image_bytes)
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


@pytest.fixture()
def image_window(window, qapp):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QImage
    from app.model.question import SubjectiveQuestion

    q = SubjectiveQuestion("interactive-image", "calculation", 10, 50,
                           start_new_page=True)
    window.project = Project(target_total_score=10.0, subjective_questions=[q])
    window.history.reset(window.project.to_dict())
    window._relayout()
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.WriteOnly)
    image = QImage(400, 200, QImage.Format_RGB32)
    image.fill(0xffffffff)
    assert image.save(buffer, "PNG")
    window._apply_stem_image(q.id, bytes(raw))
    q.stem_rect = [35.0, 65.0, 40.0, 20.0]
    window._relayout()
    window.resize(1440, 899)
    qapp.processEvents()
    window.history.reset(window.project.to_dict())
    return window, q.id


def _image_point(window, qid, point="center"):
    block = window.layout.question_layout(qid)
    item = window.view._items[block.page_index - 1]
    image = block.stem_image_rect
    x, y = (image.cx, image.cy) if point == "center" else (image.right, image.bottom)
    scene = item.mapToScene(QPointF(x * U, y * U))
    window.view.centerOn(scene)
    return window.view.mapFromScene(scene)


@pytest.mark.parametrize("zoom", [50, 100, 200])
def test_real_image_drag_moves_both_axes_without_scrolling(image_window, qapp, zoom):
    from PySide6.QtTest import QTest

    window, qid = image_window
    view = window.view
    view.set_zoom_percent(zoom)
    pos = _image_point(window, qid)
    qapp.processEvents()
    scroll = view.verticalScrollBar().value()
    start = list(window.project.subjective_questions[0].stem_rect)
    pixels_per_mm = view.transform().m11() * U
    delta = QPoint(round(18 * pixels_per_mm), round(24 * pixels_per_mm))
    history = window.history.index
    QTest.mousePress(view.viewport(), Qt.LeftButton, pos=pos)
    assert window.stem_session is not None
    for step in range(1, 21):
        QTest.mouseMove(view.viewport(), pos + QPoint(round(delta.x() * step / 20),
                                                     round(delta.y() * step / 20)))
        qapp.processEvents()
        assert view.verticalScrollBar().value() == scroll
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, pos=pos + delta)
    qapp.processEvents()
    q = window.project.subjective_questions[0]
    assert q.stem_rect[:2] == pytest.approx(
        [start[0] + delta.x() / pixels_per_mm, start[1] + delta.y() / pixels_per_mm], abs=0.01)
    block = window.layout.question_layout(qid)
    assert block.stem_image_rect.y - block.rect.y == pytest.approx(q.stem_rect[1])
    assert view.verticalScrollBar().value() == scroll
    assert window.history.index == history + 1
    window.undo()
    assert window.project.subjective_questions[0].stem_rect == start


@pytest.mark.parametrize("zoom", [50, 100, 200])
def test_real_image_corner_resizes_and_undoes(image_window, qapp, zoom):
    from PySide6.QtTest import QTest

    window, qid = image_window
    view = window.view
    view.set_zoom_percent(zoom)
    pos = _image_point(window, qid, "se")
    qapp.processEvents()
    scroll = view.verticalScrollBar().value()
    original = list(window.project.subjective_questions[0].stem_rect)
    pixels_per_mm = view.transform().m11() * U
    delta = QPoint(round(16 * pixels_per_mm), round(8 * pixels_per_mm))
    history = window.history.index
    QTest.mousePress(view.viewport(), Qt.LeftButton, pos=pos)
    assert window.stem_session.resize_handle == "se"
    QTest.mouseMove(view.viewport(), pos + delta)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, pos=pos + delta)
    qapp.processEvents()
    changed = list(window.project.subjective_questions[0].stem_rect)
    assert changed[:2] == pytest.approx(original[:2])
    assert changed[2] > original[2] + 10
    assert changed[2] / changed[3] == pytest.approx(2, abs=0.001)
    assert view.verticalScrollBar().value() == scroll
    assert window.history.index == history + 1
    window.undo()
    assert window.project.subjective_questions[0].stem_rect == original
    window.redo()
    assert window.project.subjective_questions[0].stem_rect == changed


def test_image_resize_escape_and_width_input(image_window, qapp):
    from PySide6.QtTest import QTest

    window, qid = image_window
    pos = _image_point(window, qid, "se")
    original_hash = window.layout.layout_hash
    original = list(window.project.subjective_questions[0].stem_rect)
    scroll = window.view.verticalScrollBar().value()
    history = window.history.index
    QTest.mousePress(window.view.viewport(), Qt.LeftButton, pos=pos)
    QTest.mouseMove(window.view.viewport(), pos + QPoint(50, 25))
    QTest.keyClick(window.view, Qt.Key_Escape)
    QTest.mouseRelease(window.view.viewport(), Qt.LeftButton, pos=pos + QPoint(50, 25))
    assert window.layout.layout_hash == original_hash
    assert window.project.subjective_questions[0].stem_rect == original
    assert window.view.verticalScrollBar().value() == scroll
    assert window.history.index == history
    assert window.panel.stem_width_spin.isEnabled()
    window.panel.stem_width_spin.setValue(60)
    window.panel.stem_apply_button.click()
    qapp.processEvents()
    assert window.layout.question_layout(qid).stem_image_rect.w == pytest.approx(60)
    assert window.layout.question_layout(qid).stem_image_rect.h == pytest.approx(30)
    assert window.view.verticalScrollBar().value() == scroll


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
    assert block.column_id == "p1-R"  # 左栏会排在前一道题之前，移动被拒绝
    assert "题号顺序" in window.statusBar().currentMessage()
    window._move_selected_slot(0, "R")
    block = window.layout.question_layout(q.id)
    assert block.column_id == "p1-R"
    assert not window.layout.errors, [i.message for i in window.layout.errors]
    assert window.project.has_manual_slots()
    window._reset_manual_layout()
    assert not window.project.has_manual_slots()


def test_new_fill_question_anchors_after_fill_group_not_last_visual_block(window, monkeypatch) -> None:
    class FakeFillDialog:
        def __init__(self, parent):
            self.kind = "fill"
            self.category = "subjective"
            self.score = 2.0
            self.height_mm = 14.0

        def exec(self):
            return QDialog.Accepted

    window._select_from_panel(window.project.subjective_questions[0].id)
    window._move_selected_slot(1, None)
    assert window.project.has_manual_slots()
    before = [b for page in window.layout.pages for b in page.subjective_blocks]
    last_fill = next(b for b in reversed(before) if b.kind == "fill")
    last_visual = before[-1]
    assert last_fill.question_id != last_visual.question_id
    monkeypatch.setattr("app.ui.main_window.AddQuestionDialog", FakeFillDialog)
    window._add_question_dialog()
    added = window.project.subjective_questions[-1]
    assert (added.slot_page, added.slot_column) == (
        last_fill.page_index, "R" if last_fill.column_id.endswith("-R") else "L")


def test_manual_move_keeps_major_header_and_question_order(window) -> None:
    calc = [q for q in window.project.subjective_questions
            if q.kind == "calculation"]
    for q in calc:
        q.height_mm = 50.0
        q.slot_page = 2
        q.slot_column = "L"
    window.project.touch()
    window._relayout()

    window._select_from_panel(calc[3].id)
    window._move_selected_slot(0, "R")
    assert window.layout.question_layout(calc[3].id).column_id == "p2-R"
    headers = [h for p in window.layout.pages for h in p.section_headers
               if h.name == "计算题"]
    assert len(headers) == 1

    window._select_from_panel(calc[1].id)
    window._move_selected_slot(1, None)
    assert [window.layout.question_layout(q.id).column_id for q in calc] == [
        "p2-L", "p3-L", "p3-L", "p3-R"]
    assert not any(i.code == "numbering_order_manual" for i in window.layout.warnings)
    reopened = build_layout(Project.from_dict(window.project.to_dict()))
    assert reopened.layout_hash == window.layout.layout_hash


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
