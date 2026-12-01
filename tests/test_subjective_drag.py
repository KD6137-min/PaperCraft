from __future__ import annotations

import pytest

from app.layout import build_layout
from app.model.project import Project
from app.ui.drag_handles import DragSession


def _default_layout(fill_last: bool = True):
    project = Project.default()
    project.course_name = "信号与系统 A"
    project.layout_options.fill_last_block = fill_last
    return project, build_layout(project)


def _slack_boundary(project, layout):
    heights = {q.id: q.height_mm for q in project.subjective_questions}
    mins = {q.id: q.min_height_mm for q in project.subjective_questions}
    for page in layout.pages:
        for b in page.boundaries:
            if b.drag_kind != "shared":
                continue
            if heights[b.above_question_id] - mins[b.above_question_id] >= 1.0 and \
                    heights[b.below_question_id] - mins[b.below_question_id] >= 1.0:
                return b
    raise AssertionError("no shared boundary with slack")


def test_shared_boundary_drag_transfers_height_and_moves_markers() -> None:
    project, layout = _default_layout()
    b = _slack_boundary(project, layout)
    above, below = b.above_question_id, b.below_question_id
    heights = {q.id: q.height_mm for q in project.subjective_questions}
    top_block = next(x for p in layout.pages for x in p.subjective_blocks if x.question_id == above)
    outer_top = top_block.rect.y
    bottom_block = next(x for p in layout.pages for x in p.subjective_blocks if x.question_id == below)
    outer_bottom = bottom_block.rect.bottom
    session = DragSession(project, layout, b.id)
    hi = session.bounds()[1]
    preview = session.preview(1000.0)
    assert preview is not None
    assert hi > 0
    assert preview.heights[above] == pytest.approx(heights[above] + hi)
    assert preview.heights[below] == pytest.approx(heights[below] - hi)
    new_b = preview.layout.boundary_layout(b.id)
    assert new_b is not None
    assert new_b.y == pytest.approx(b.y + hi)
    for mid in new_b.marker_ids:
        m = preview.layout.marker_index()[mid]
        expected = new_b.y + 2.75 if new_b.below_question_id else new_b.y - 2.75
        assert m.rect.cy == pytest.approx(expected)
    blocks = {x.question_id: x for p in preview.layout.pages for x in p.subjective_blocks}
    assert blocks[above].rect.y == pytest.approx(outer_top)
    assert blocks[above].rect.bottom == pytest.approx(b.y + hi)
    assert blocks[below].rect.bottom == pytest.approx(outer_bottom)
    # 作答 ROI 随题块一起更新
    assert blocks[above].answer_roi.bottom < blocks[above].rect.bottom
    assert blocks[below].answer_roi.y == pytest.approx(blocks[below].rect.y + 8.0)
    assert preview.text.startswith("上题")


def test_shared_boundary_clamped_at_minimum_height() -> None:
    project, layout = _default_layout()
    b = _slack_boundary(project, layout)
    heights = {q.id: q.height_mm for q in project.subjective_questions}
    session = DragSession(project, layout, b.id)
    preview = session.preview(-1000.0)
    assert preview is not None
    above = b.above_question_id
    below = b.below_question_id
    q = next(x for x in project.subjective_questions if x.id == above)
    assert preview.heights[above] == pytest.approx(q.min_height_mm)
    moved = heights[above] - q.min_height_mm
    assert preview.heights[below] == pytest.approx(heights[below] + moved)
    # 再次朝同一方向拖动不再产生新预览
    assert session.preview(-2000.0) is None


def test_last_bottom_boundary_drag_limited_by_column_bottom() -> None:
    project, layout = _default_layout(fill_last=False)
    b = next(x for p in layout.pages for x in p.boundaries
             if x.drag_kind == "last_bottom" and x.page_index == 1 and x.column_id.endswith("-R"))
    block = next(x for p in layout.pages for x in p.subjective_blocks
                 if x.question_id == b.above_question_id)
    session = DragSession(project, layout, b.id)
    preview = session.preview(200.0)
    assert preview is not None
    column = layout.page_layout(1).frame.column("R")
    assert block.rect.bottom + preview.delta_mm == pytest.approx(column.content_bottom)
    new_b = preview.layout.boundary_layout(b.id)
    assert new_b.y == pytest.approx(column.content_bottom)
    assert preview.layout.page_count == layout.page_count


def test_boundaries_shared_once_with_two_markers_each() -> None:
    project, layout = _default_layout()
    for page in layout.pages:
        for col in page.frame.columns:
            blocks = [b for b in page.subjective_blocks if b.column_id == col.column_id]
            if not blocks:
                continue
            boundaries = [b for b in page.boundaries if b.column_id == col.column_id]
            blocks_sorted = sorted(blocks, key=lambda b: b.rect.y)
            runs = 1 + sum(1 for a, b in zip(blocks_sorted, blocks_sorted[1:])
                           if abs(a.rect.bottom - b.rect.y) > 1e-6)
            assert len(boundaries) == len(blocks) + runs
            for b in boundaries:
                assert len(b.marker_ids) == 2
            shared = [b for b in boundaries if b.shared]
            assert len(shared) == len(blocks) - runs
            for b in shared:
                assert b.above_question_id in {x.question_id for x in blocks}
                assert b.below_question_id in {x.question_id for x in blocks}
    ids = [b.id for p in layout.pages for b in p.boundaries]
    assert len(ids) == len(set(ids))


def test_too_tall_block_is_rejected() -> None:
    project = Project.default()
    project.subjective_questions[0].height_mm = 300.0
    layout = build_layout(project)
    assert any(i.code == "subjective_block_too_tall" for i in layout.errors)


def test_no_trailing_blank_page() -> None:
    project = Project.default()
    layout = build_layout(project)
    for page in layout.pages[1:]:
        assert page.objective_rows or page.subjective_blocks
    # 删除最后一题后页数下降
    before = layout.page_count
    project.subjective_questions.pop()
    project.touch()
    after = build_layout(project)
    assert after.page_count <= before
    assert after.pages[-1].subjective_blocks or after.pages[-1].objective_rows


def test_too_small_subjective_block_is_rejected() -> None:
    project = Project.default()
    project.subjective_questions[0].height_mm = 10.0
    layout = build_layout(project)
    assert any(i.code in {"subjective_min_height", "answer_min_height"}
               for i in layout.errors)


def test_boundary_markers_are_inside_question_cells() -> None:
    project, layout = _default_layout()
    blocks = {b.question_id: b for p in layout.pages for b in p.subjective_blocks}
    for page in layout.pages:
        for b in page.boundaries:
            for mid in b.marker_ids:
                m = layout.marker_index()[mid]
                if b.below_question_id:
                    block = blocks[b.below_question_id]
                    assert m.rect.y >= b.y + 1.5 - 1e-6
                    assert m.rect.bottom <= block.rect.bottom + 1e-6
                else:
                    block = blocks[b.above_question_id]
                    assert m.rect.bottom <= b.y - 1.5 + 1e-6
                    assert m.rect.y >= block.rect.y - 1e-6
