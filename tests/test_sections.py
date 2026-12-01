from __future__ import annotations

from app.layout import build_layout
from app.model.project import Project


def test_major_sections_labels_minors_and_score_modes() -> None:
    project = Project.default()
    majors = project.major_sections()
    assert [m.major_label for m in majors] == ["一", "二", "三"]
    assert [m.name for m in majors] == ["选择题", "填空题", "计算题"]
    assert [m.score_mode for m in majors] == ["section", "section", "per_question"]
    assert [majors[1].minor_numbers[q.id] for q in project.subjective_questions[:5]] == [1, 2, 3, 4, 5]
    assert [majors[2].minor_numbers[q.id] for q in project.subjective_questions[5:]] == [1, 2, 3, 4]
    assert project.display_number(project.subjective_questions[0].id) == "二1"
    assert project.display_number(project.subjective_questions[5].id) == "三1"


def test_major_numbering_skips_absent_types_and_shifts_on_removal() -> None:
    project = Project.default()
    assert [m.major_label for m in project.major_sections()] == ["一", "二", "三"]
    project.subjective_questions = [q for q in project.subjective_questions if q.kind != "fill"]
    project.touch()
    majors = project.major_sections()
    assert [m.name for m in majors] == ["选择题", "计算题"]
    assert [m.major_label for m in majors] == ["一", "二"]
    project.set_objective_count("judge", 3)
    majors = project.major_sections()
    assert [m.name for m in majors] == ["选择题", "判断题", "计算题"]
    assert [m.major_label for m in majors] == ["一", "二", "三"]


def test_section_headers_and_minor_numbers_render_data() -> None:
    project = Project.default()
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    headers = [h for p in layout.pages for h in p.section_headers]
    assert [h.name for h in headers] == ["选择题", "填空题", "计算题"]
    assert headers[0].text.startswith("一、选择题（每题 1.5 分，共 30 分）")
    assert headers[1].text.startswith("二、填空题（请在答题卡上作答")
    assert headers[0].column_id == "p1-L"
    assert headers[1].column_id == "p1-R"
    assert headers[2].column_id == "p1-R"
    page = layout.pages[0]
    assert sorted(q.minor_number for q in page.objective_questions) == list(range(1, 21))
    fill = [b for b in page.subjective_blocks if b.major_label == "二"]
    assert [b.minor_number for b in fill] == [1, 2, 3, 4, 5]


def test_first_page_left_contains_only_objective_questions() -> None:
    for project in (Project.default(), Project.capacity_example(100)):
        layout = build_layout(project)
        page1 = layout.pages[0]
        assert all(q.column_id == "p1-L" for q in page1.objective_questions)
        assert not [b for p in layout.pages for b in p.subjective_blocks
                    if b.column_id == "p1-L"]
        if layout.pages:
            first = min((b for p in layout.pages for b in p.subjective_blocks),
                        key=lambda b: (b.page_index, 0 if b.column_id.endswith("-L") else 1,
                                       b.rect.y), default=None)
            if first:
                assert not (first.page_index == 1 and first.column_id == "p1-L")


def test_page_break_before_first_subjective_moves_header_to_new_page() -> None:
    project = Project.default()
    q = project.subjective_questions[0]
    q.start_new_page = True
    project.touch()
    layout = build_layout(project)
    block = layout.question_layout(q.id)
    assert block.page_index == 2 and block.column_id == "p2-L"
    headers = [h for h in layout.page_layout(2).section_headers if h.name == "填空题"]
    assert headers and headers[0].column_id == "p2-L"


def test_page_break_between_questions_and_blank_pages() -> None:
    project = Project.default()
    q = project.subjective_questions[2]
    q.start_new_page = True
    project.blank_pages = 2
    project.touch()
    layout = build_layout(project)
    assert not layout.errors, [i.message for i in layout.errors]
    block = layout.question_layout(q.id)
    assert block.page_index == 2 and block.column_id == "p2-L"
    # 该题所在大题题头仍留在第一组开始处，不在新页重复
    assert not [h for h in layout.page_layout(2).section_headers if h.name == "填空题"]
    assert layout.page_count >= 3
    assert layout.pages[-1].blank and layout.pages[-2].blank
    assert all(p.markers for p in layout.pages[-2:])


def test_objective_overflow_never_enters_right_column() -> None:
    project = Project.capacity_example(101)
    layout = build_layout(project)
    assert any(i.code == "objective_overflow" for i in layout.errors)
    assert all(q.column_id == "p1-L" for p in layout.pages for q in p.objective_questions)
