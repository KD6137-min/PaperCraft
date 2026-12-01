from __future__ import annotations

import pytest

from app.layout import build_layout
from app.model.project import Project


@pytest.mark.parametrize("digits", [8, 11, 12, 16])
def test_student_id_matrix_counts_and_bounds(digits: int) -> None:
    project = Project.capacity_example(100)
    project.student_digits = digits
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    page = layout.pages[0]
    s = page.header.student
    assert s.digits == digits
    assert len(s.bubbles) == digits * 10
    assert len(s.handwrite_rects) == digits
    assert len(s.column_centers) == digits
    assert len(s.row_centers) == 10
    assert len(s.corner_marker_ids) == 4
    assert len(s.row_marker_ids) == 20
    assert len(s.marker_ids) == 24
    assert s.rect.right <= page.header.rect.right + 1e-6
    assert s.rect.bottom <= page.header.rect.bottom + 1e-6
    assert s.rect.x >= page.header.info_rect.right
    values = {(b.digit_index, b.value) for b in s.bubbles}
    assert len(values) == digits * 10
    for bubble in s.bubbles:
        assert abs(bubble.rect.w - 3.7) < 1e-6
        assert abs(bubble.rect.h - 2.3) < 1e-6
        assert s.rect.contains_point(*bubble.center)
    left = [m for m in page.markers if m.role == "student_id_row_anchor" and m.side == "left"]
    right = [m for m in page.markers if m.role == "student_id_row_anchor" and m.side == "right"]
    assert len(left) == len(right) == 10
    for l, r in zip(sorted(left, key=lambda m: m.rect.cy),
                    sorted(right, key=lambda m: m.rect.cy)):
        assert abs(l.rect.cy - r.rect.cy) < 1e-6


def test_student_id_too_wide_is_blocked() -> None:
    project = Project.capacity_example(100)
    project.student_digits = 16
    project.paper_spec.seal_width_mm = 90.0
    layout = build_layout(project)
    assert layout.errors
    assert any(i.code in {"student_id_too_wide", "objective_row_too_wide"}
               for i in layout.errors)


def test_student_id_matrix_width_formula() -> None:
    project = Project.capacity_example(100)
    for digits in (8, 11, 16):
        project.student_digits = digits
        layout = build_layout(project)
        s = layout.pages[0].header.student
        expected = digits * 5.5 + 2 * 5.0
        assert abs(s.rect.w - expected) < 1e-6


def test_handwrite_boxes_align_with_top_corner_markers() -> None:
    project = Project.capacity_example(100)
    layout = build_layout(project)
    page = layout.pages[0]
    s = page.header.student
    tops = [m.rect.y for m in page.markers
            if m.role == "student_id_corner_anchor" and m.rect.y < s.rect.y + 5]
    assert tops
    for rect in s.handwrite_rects:
        assert rect.y == pytest.approx(min(tops))
        assert rect.w == pytest.approx(rect.h)
        assert rect.w == pytest.approx(4.6)
    assert s.rect.h == pytest.approx(49.0)
