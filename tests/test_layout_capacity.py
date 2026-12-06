from __future__ import annotations

import math

import pytest

from app.layout import build_layout
from app.layout.types import LayoutResult
from app.model.project import Project


def marker_counts(layout: LayoutResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    for page in layout.pages:
        for m in page.markers:
            counts[m.role] = counts.get(m.role, 0) + 1
    return counts


@pytest.mark.parametrize("n", [0, 1, 5, 15, 16, 19, 20, 21, 39, 40, 41, 99, 100])
def test_objective_counts_and_marker_invariants(n: int) -> None:
    project = Project.capacity_example(n)
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    rows = math.ceil(n / 20)
    assert layout.counts["objective_questions"] == n
    assert layout.counts["objective_rows"] == rows
    assert layout.counts["objective_bubbles"] == 4 * n
    assert layout.counts["objective_question_anchors"] == 2 * n
    assert layout.counts["objective_row_anchors"] == 12 * rows
    q_ids = {q.question_id for p in layout.pages for q in p.objective_questions}
    assert len(q_ids) == n
    anchor_ids = [m.id for p in layout.pages for m in p.markers
                  if m.role == "objective_question_anchor"]
    assert len(anchor_ids) == len(set(anchor_ids)) == 2 * n
    if n == 0:
        assert all(not p.objective_rows and not p.objective_questions for p in layout.pages)
        assert not [m for p in layout.pages for m in p.markers
                    if m.role.startswith("objective")]


def test_capacity_100_first_page_left_column() -> None:
    project = Project.capacity_example(100)
    layout = build_layout(project)
    assert layout.page_count == 1
    page = layout.pages[0]
    left = page.frame.column("L")
    left_q = [q for q in page.objective_questions if q.column_id == left.column_id]
    assert len(left_q) == 100
    assert [q.number for q in left_q] == list(range(1, 101))
    rows = [r for r in page.objective_rows if r.column_id == left.column_id]
    assert len(rows) == 5
    assert all(abs(r.rect.w - 153.4) < 1e-6 for r in rows)
    assert rows[0].rect.y == 118.0
    assert rows[-1].rect.bottom == 233.0
    assert layout.counts["objective_bubbles"] == 400
    assert layout.counts["objective_question_anchors"] == 200
    assert layout.counts["objective_row_anchors"] == 60
    for q in page.objective_questions:
        for bubble in q.bubbles:
            assert abs(bubble.rect.w - 3.9) < 1e-6
            assert abs(bubble.rect.h - 2.3) < 1e-6
    # 右栏保持空闲，主观题可以接入
    assert not [b for b in page.subjective_blocks if b.column_id == left.column_id]
    # 学号矩阵与评分表保留且不重叠
    assert page.header is not None
    assert page.header.student.digits == 11
    assert len(page.header.student.bubbles) == 110
    assert page.header.student.rect.bottom <= page.header.rect.bottom


def test_objective_may_flow_to_right_column() -> None:
    project = Project.capacity_example(101)
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    assert layout.counts["objective_rows"] == 6
    row6 = [r for p in layout.pages for r in p.objective_rows if r.id == "row-06"]
    assert row6 and row6[0].column_id == "p1-R" and row6[0].rect.y == 16.0
    project = Project.capacity_example(200)
    layout = build_layout(project)
    assert not layout.errors
    assert layout.counts["objective_rows"] == 10


def test_default_project_is_20_choices_in_one_row() -> None:
    project = Project.default()
    layout = build_layout(project)
    assert project.objective_count == 20
    page = layout.pages[0]
    rows = page.objective_rows
    assert len(rows) == 1
    assert len(page.objective_questions) == 20
    assert rows[0].column_id == "p1-L"
    q = sorted(page.objective_questions, key=lambda x: x.minor_number)
    assert [x.minor_number for x in q] == list(range(1, 21))
    assert q[-1].question_rect.right <= page.frame.column("L").inner_rect.right + 1e-6


def test_15_to_16_to_15_marker_delta() -> None:
    base = Project.capacity_example(15)
    l15 = build_layout(base)
    base.set_objective_count("single", 16)
    l16 = build_layout(base)
    base.set_objective_count("single", 15)
    l15b = build_layout(base)
    assert l16.counts["objective_question_anchors"] - l15.counts["objective_question_anchors"] == 2
    assert l16.counts["objective_row_anchors"] == l15.counts["objective_row_anchors"]
    assert l16.counts["objective_bubbles"] - l15.counts["objective_bubbles"] == 4
    assert l15b.counts == l15.counts
    assert {m.id for p in l15.pages for m in p.markers} == \
           {m.id for p in l15b.pages for m in p.markers}


def test_20_to_21_to_20_second_row_fully_removed() -> None:
    project = Project.capacity_example(20)
    l20 = build_layout(project)
    project.set_objective_count("single", 21)
    l21 = build_layout(project)
    assert l21.counts["objective_question_anchors"] - l20.counts["objective_question_anchors"] == 2
    assert l21.counts["objective_row_anchors"] - l20.counts["objective_row_anchors"] == 12
    assert l21.counts["objective_rows"] == 2
    project.set_objective_count("single", 20)
    l20b = build_layout(project)
    row2 = [m for p in l20b.pages for m in p.markers if "-row-02-" in m.id]
    assert not row2
    assert l20b.counts == l20.counts


def test_mixed_objective_types_keep_own_rows_and_global_numbering() -> None:
    project = Project.capacity_example(0)
    project.objective_sections[0].question_ids = [f"q-s{i}" for i in range(3)]
    project.objective_sections[0].score_per_question = 1.0
    project.objective_sections[1].question_ids = [f"q-m{i}" for i in range(2)]
    project.objective_sections[1].score_per_question = 2.0
    project.objective_sections[2].question_ids = [f"q-j{i}" for i in range(2)]
    project.objective_sections[2].score_per_question = 1.0
    project.target_total_score = 3 + 4 + 2 + 5 * 2
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    rows = [r for p in layout.pages for r in p.objective_rows]
    assert len(rows) == 3
    assert [len(r.option_labels) for r in rows] == [4, 5, 2]
    assert [len(r.marker_ids) for r in rows] == [12, 14, 8]
    nums = sorted(q.number for p in layout.pages for q in p.objective_questions)
    assert nums == list(range(1, 8))
    # 判断题选项为 对/错
    judge = [q for p in layout.pages for q in p.objective_questions if q.kind == "judge"]
    assert {b.value for q in judge for b in q.bubbles} == {"对", "错"}
    # 每排高度按选项数计算：23 + 4*(k-4)
    assert [round(r.rect.h, 3) for r in rows] == [23.0, 27.0, 15.0]


def test_score_table_hidden_reclaims_vertical_space() -> None:
    project = Project.capacity_example(100)
    project.show_score_table = False
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    page = layout.pages[0]
    assert page.header.score_table_rect is None
    assert page.objective_rows[0].rect.y == 97.0
    assert len([q for q in page.objective_questions if q.column_id.endswith("-L")]) == 100


def test_narrow_paper_requires_fewer_columns() -> None:
    project = Project.capacity_example(20)
    project.paper_spec.width_mm = 320.0
    layout = build_layout(project)
    assert any(i.code == "objective_row_too_wide" for i in layout.errors)
    project.layout_options.rows_per_line = 15
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    assert layout.pages[0].objective_rows[0].rect.w == pytest.approx(117.6)


def test_no_objective_subjective_starts_after_header_or_right_column() -> None:
    project = Project.capacity_example(0)
    for i in range(3):
        project.add_subjective("short", 10.0, 45.0)
    project.target_total_score = 30.0
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    first = min((b for p in layout.pages for b in p.subjective_blocks),
                key=lambda b: b.number)
    # 第一道主观题必在右半页或以后；有填空题题头，第一块从 25 mm 开始
    assert first.column_id == "p1-R"
    assert first.rect.y == 25.0
    assert not [b for p in layout.pages for b in p.subjective_blocks if b.column_id == "p1-L"]
    # 首页左栏只有题头/评分表/标题，没有主观题
    assert not layout.pages[0].objective_rows
    project.layout_options.first_page_subjective_slack = False
    layout = build_layout(project)
    assert all(b.column_id != "p1-L" for p in layout.pages for b in p.subjective_blocks)


def test_fill_questions_start_in_first_page_right_and_continue_to_next_page() -> None:
    project = Project.capacity_example(0)
    for _ in range(8):
        project.add_subjective("fill", 2.0, 30.0)
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    blocks = [b for p in layout.pages for b in p.subjective_blocks]
    assert blocks[0].column_id == "p1-R"
    assert any(b.page_index >= 2 for b in blocks)
    assert not any(b.column_id == "p1-L" for b in blocks)


def test_too_small_paper_height_is_rejected() -> None:
    project = Project.capacity_example(20)
    project.paper_spec.height_mm = 120.0
    layout = build_layout(project)
    assert layout.errors
    assert any(i.code in {"header_vertical", "header_budget", "row_outside"}
               for i in layout.errors)
