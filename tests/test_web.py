"""Browser edition: real HTTP requests, file compatibility and PDF geometry."""
from __future__ import annotations

import base64
import importlib
import json
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import fitz
import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from app.layout.engine import build_layout
from app.export.export_service import export_pdf_only
from app.model.project import Project
from app.storage.project_io import load_project
from web.server import create_server, export_project_pdf, parse_project, process_request, render_project


def image_data() -> str:
    image = QImage(120, 60, QImage.Format_RGB32)
    image.fill(0xFFFF0000)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


def test_project_preview_and_desktop_roundtrip(qapp, tmp_path):
    data = Project.default().to_dict()
    data["course_name"] = "在线版测试课程"
    data["subjective_questions"][-1]["stem_image"] = {
        "data": image_data(), "mime": "image/png", "rect": [12, 12, 40, 20],
    }
    result = render_project(data)
    assert result["summary"]["page_count"] == 3
    assert result["summary"]["errors"] == []
    assert result["project"]["subjective_questions"][-1]["stem_image"]["data"]
    path = tmp_path / "roundtrip.jypaper"
    path.write_text(json.dumps(result["project"], ensure_ascii=False), encoding="utf-8")
    desktop = load_project(path)
    assert [q.id for q in desktop.subjective_questions] == [q["id"] for q in result["project"]["subjective_questions"]]
    page = result["pages"][-1]
    block = page["layout"]["subjective_blocks"][-1]
    rect = block["stem_image_rect"]
    assert page["image"].startswith("data:image/svg+xml;base64,")
    svg = base64.b64decode(page["image"].split(",", 1)[1])
    root = ET.fromstring(svg)
    assert root.findall(".//{http://www.w3.org/2000/svg}path")
    assert not root.findall(".//{http://www.w3.org/2000/svg}image")
    vector = QSvgRenderer(svg)
    assert vector.isValid()
    png = QImage(round(364*3.5), round(257*3.5), QImage.Format_RGB32)
    png.fill(0xFFFFFFFF)
    painter = QPainter(png)
    vector.render(painter)
    painter.end()
    # Preview's base page omits the raster image; browser paints a movable layer.
    pixel = png.pixelColor(round((rect["x"] + rect["w"] / 2) * 3.5), round((rect["y"] + rect["h"] / 2) * 3.5))
    assert pixel.green() > 240
    with fitz.open(stream=export_project_pdf(result["project"], True), filetype="pdf") as pdf:
        assert len(pdf) == 3
        assert pdf[0].rect.width * 25.4 / 72 == pytest.approx(364, abs=.01)
        assert pdf[0].rect.height * 25.4 / 72 == pytest.approx(257, abs=.01)
        assert pdf[-1].get_images()
        assert "在线版测试课程" in pdf[0].get_text()


def test_web_page_geometry_matches_visible_paper_edges(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    page = build_web_layout(project).pages[0]
    frame = page.frame.frame_rect
    # Measured relative to the white sheet, not the screenshot canvas.
    assert frame.x / page.frame.width_mm == pytest.approx(.126, abs=.004)
    assert (page.frame.width_mm-frame.right) / page.frame.width_mm == pytest.approx(.042, abs=.003)
    assert frame.y / page.frame.height_mm == pytest.approx(.078, abs=.006)
    assert page.frame.divider_x / page.frame.width_mm == pytest.approx(.542, abs=.002)
    assert page.frame.seal_line_x / page.frame.width_mm == pytest.approx(.099, abs=.002)
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype="pdf") as pdf:
        title = pdf[0].search_for(project.school_name)[0]
        mm = 72 / 25.4
        assert title.x0/mm + title.width/(2*mm) == pytest.approx(frame.cx, abs=.3)
        assert title.y0/mm + title.height/(2*mm) == pytest.approx(15, abs=.6)
    old_file = project.to_dict()
    old_file["paper_spec"]["objective_slot_width_mm"] = 6.5
    assert parse_project(old_file).paper_spec.objective_slot_width_mm == 6.2
    old_file["paper_spec"]["seal_width_mm"] = 50
    assert parse_project(old_file).paper_spec.seal_width_mm == 50


def test_web_auto_layout_uses_one_column_per_nonfill_question(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    result = build_web_layout(project)
    blocks = [result.question_layout(q.id) for q in project.subjective_questions]
    assert {(b.page_index, b.column_id) for b in blocks[:5]} == {(1, "p1-R")}
    assert [(b.page_index, b.column_id) for b in blocks[5:]] == [
        (1, "p1-R"), (2, "p2-L"), (2, "p2-R"), (3, "p3-L")]
    assert blocks[-1].continuation_page_index == 3
    assert blocks[-1].continuation_column_id == "p3-R"
    assert not result.errors


def test_web_auto_layout_skips_short_remainder_after_fill(qapp):
    from web.layout import build_layout as build_web_layout
    data = Project.default().to_dict()
    for question in data["subjective_questions"][:5]:
        question["height_mm"] = 28
    project = parse_project(data)
    result = build_web_layout(project)
    first_nonfill = result.question_layout(project.subjective_questions[5].id)
    assert (first_nonfill.page_index, first_nonfill.column_id) == (2, "p2-L")
    assert not result.errors


def test_web_auto_layout_places_nonfill_questions_separately_without_fill(qapp):
    from web.layout import build_layout as build_web_layout
    data = Project.default().to_dict()
    data["subjective_questions"] = data["subjective_questions"][5:7]
    project = parse_project(data)
    result = build_web_layout(project)
    assert [(result.question_layout(q.id).page_index,
             result.question_layout(q.id).column_id) for q in project.subjective_questions] == [
        (1, "p1-R"), (2, "p2-L")]
    assert not result.errors


def test_continuation_growth_reflows_two_following_questions(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:9]
    for question in project.subjective_questions:
        question.height_mm = 50
        question.slot_page, question.slot_column = 1, "R"
    continued, third, fourth = project.subjective_questions[1:]
    continued.height_mm = 116
    project.continuation_settings = {continued.id: {
        "primary_height_mm": 50, "continuation_height_mm": 66,
    }}
    first = build_web_layout(project)
    first_third = first.question_layout(third.id)
    first_fourth = first.question_layout(fourth.id)
    project.continuation_settings[continued.id]["continuation_height_mm"] = 116
    middle = build_web_layout(project)
    assert not middle.errors
    assert middle.question_layout(third.id).rect.y > first_third.rect.y
    assert middle.question_layout(fourth.id).rect.y > first_fourth.rect.y
    assert middle.question_layout(fourth.id).rect.h < first_fourth.rect.h
    assert fourth.height_mm == 50  # Only spare visible space was compressed.
    project.continuation_settings[continued.id]["continuation_height_mm"] = 166
    last = build_web_layout(project)
    assert not last.errors
    assert last.question_layout(fourth.id).column_id.endswith("-R")
    project.continuation_settings[continued.id].update(
        primary_height_mm=40, pin_to_bottom=False, continuation_height_mm=66,
    )
    project.fixed_height_ids.add(continued.id)
    free_end = build_web_layout(project)
    primary = free_end.question_layout(continued.id)
    assert primary.rect.bottom == pytest.approx(free_end.pages[0].frame.column("R").rect.bottom)


def test_question_start_gap_is_ignored_so_questions_remain_contiguous(qapp):
    from web.layout import build_layout as build_web_layout
    data = Project.default().to_dict()
    data["subjective_questions"][6]["web_start_gap_mm"] = 20
    project = parse_project(data)
    project.subjective_questions = project.subjective_questions[5:8]
    for question in project.subjective_questions:
        question.height_mm = 50
        question.slot_page, question.slot_column = 1, "R"
    first, second, _ = project.subjective_questions
    layout = build_web_layout(project)
    assert layout.question_layout(first.id).rect.bottom == pytest.approx(
        layout.question_layout(second.id).rect.y)
    assert "web_start_gap_mm" not in project.to_dict()["subjective_questions"][1]


def test_previous_page_shared_edge_reflows_and_tail_can_be_removed(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    auto = build_web_layout(project)
    for question in project.subjective_questions:
        block = auto.question_layout(question.id)
        question.slot_page = block.page_index
        question.slot_column = block.column_id[-1]
    third, fourth = project.subjective_questions[-2:]
    third.height_mm = 170
    fourth.height_mm = 70
    fourth.slot_page, fourth.slot_column = 2, "R"
    project.fixed_height_ids.add(third.id)
    project.continuation_settings[fourth.id] = {
        "primary_height_mm": 50, "continuation_height_mm": 20, "pin_to_bottom": False,
    }
    for height, expected_page in ((170, 2), (150, 2), (180, 3), (150, 2)):
        third.height_mm = height
        layout = build_web_layout(project)
        a, b = layout.question_layout(third.id), layout.question_layout(fourth.id)
        assert not layout.errors
        assert b.page_index == expected_page
        if expected_page == 2:
            assert a.rect.bottom == pytest.approx(b.rect.y)
            assert b.rect.bottom == pytest.approx(layout.pages[1].frame.column("R").rect.bottom)
        else:
            assert a.rect.bottom == pytest.approx(layout.pages[1].frame.column("R").rect.bottom)
            assert b.continuation_page_index == 3  # Only the ordinary empty-right extension remains.
    third.height_mm = 170
    fourth.height_mm = 50
    project.continuation_settings.pop(fourth.id)
    project.fixed_height_ids.add(fourth.id)
    project.primary_end_ids.add(fourth.id)
    closed = build_web_layout(project)
    assert len(closed.pages) == 2
    assert closed.question_layout(fourth.id).continuation_rect is None
    assert len(build_web_layout(parse_project(project.to_dict())).pages) == 2


def test_continuation_fills_tail_when_following_question_overflows(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    first, following = project.subjective_questions
    first.height_mm, following.height_mm = 230, 70
    first.slot_page, first.slot_column = 1, "R"
    following.slot_page, following.slot_column = 2, "L"
    project.continuation_settings[first.id] = {
        "primary_height_mm": 50, "continuation_height_mm": 180, "pin_to_bottom": False,
    }
    layout = build_web_layout(project)
    assert not layout.errors
    assert layout.question_layout(following.id).column_id == 'p2-R'
    assert layout.question_layout(first.id).continuation_rect.bottom == pytest.approx(
        layout.pages[1].frame.column('L').rect.bottom)


def test_continued_answer_has_no_gap_after_left_right_moves(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    auto = build_web_layout(project)
    for question in project.subjective_questions:
        block = auto.question_layout(question.id)
        question.slot_page, question.slot_column = block.page_index, block.column_id[-1]
    third, fourth = project.subjective_questions[-2:]
    third.height_mm = 60
    fourth.slot_page, fourth.slot_column = 2, "R"
    project.continuation_settings[fourth.id] = {
        "primary_height_mm": 50, "continuation_height_mm": 20, "pin_to_bottom": False,
    }
    for side in ("L", "R"):
        third.slot_column = side
        layout = build_web_layout(project)
        b = layout.question_layout(fourth.id)
        assert not layout.errors
        assert b.rect.bottom == pytest.approx(layout.pages[1].frame.column("R").rect.bottom)
        if side == "R":
            assert layout.question_layout(third.id).rect.bottom == pytest.approx(b.rect.y)


def test_left_question_always_uses_empty_right_column(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    left, next_page = project.subjective_questions
    left.height_mm = next_page.height_mm = 50
    left.slot_page, left.slot_column = 1, "L"
    next_page.slot_page, next_page.slot_column = 2, "L"
    layout = build_web_layout(project)
    assert not layout.errors
    block = layout.question_layout(left.id)
    assert block.continuation_page_index == 1
    assert block.continuation_column_id == "p1-R"
    legacy = project.to_dict()
    legacy["subjective_questions"][0]["web_no_auto_extend"] = True
    reopened = parse_project(legacy)
    assert build_web_layout(reopened).question_layout(left.id).continuation_rect is not None
    assert "web_no_auto_extend" not in reopened.to_dict()["subjective_questions"][0]


def test_fixed_left_question_still_uses_right_column_after_next_question_moves(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    left, moved = project.subjective_questions
    left.height_mm = moved.height_mm = 50
    left.slot_page, left.slot_column = 1, "L"
    moved.slot_page, moved.slot_column = 2, "L"
    project.fixed_height_ids.add(left.id)
    layout = build_web_layout(project)
    block = layout.question_layout(left.id)
    assert block.rect.bottom == pytest.approx(layout.pages[0].frame.column("L").rect.bottom)
    assert block.continuation_column_id == "p1-R"
    assert block.continuation_rect.bottom == pytest.approx(
        layout.pages[0].frame.column("R").rect.bottom)


@pytest.mark.parametrize("manual", [False, True])
def test_question_taller_than_one_column_flows_without_height_error(qapp, manual):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:6]
    question = project.subjective_questions[0]
    question.height_mm = 230
    question.slot_page, question.slot_column = (1, "R") if manual else (None, None)
    layout = build_web_layout(project)
    block = layout.question_layout(question.id)
    assert not layout.errors
    assert block.continuation_rect is not None
    assert block.rect.bottom == pytest.approx(
        layout.pages[0].frame.column("R").rect.bottom)


def test_pinned_question_without_predecessor_starts_at_column_top(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:6]
    current = project.subjective_questions[0]
    current.height_mm = 100
    current.slot_page, current.slot_column = 1, "R"
    initial_y = build_web_layout(project).question_layout(current.id).rect.y
    project.continuation_settings = {current.id: {
        "primary_height_mm": 50, "continuation_height_mm": 50,
        "pin_to_bottom": True,
    }}
    project.fixed_height_ids.add(current.id)
    layout = build_web_layout(project)
    assert layout.question_layout(current.id).rect.y == pytest.approx(
        initial_y)


def test_pinned_question_after_left_column_uses_previous_question_for_gap(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    previous, current = project.subjective_questions
    previous.height_mm = 50
    previous.slot_page, previous.slot_column = 1, "L"
    current.height_mm = 100
    current.slot_page, current.slot_column = 1, "R"
    project.continuation_settings = {current.id: {
        "primary_height_mm": 50, "continuation_height_mm": 50,
        "pin_to_bottom": True,
    }}
    project.fixed_height_ids.add(current.id)
    layout = build_web_layout(project)
    assert not layout.errors
    left = layout.question_layout(previous.id)
    right = layout.question_layout(current.id)
    assert left.rect.bottom == pytest.approx(layout.pages[0].frame.column("L").rect.bottom)
    assert left.continuation_rect.y == pytest.approx(
        layout.pages[0].frame.column("R").content_top)
    assert left.continuation_rect.bottom == pytest.approx(right.rect.y)
    assert right.rect.bottom == pytest.approx(
        layout.pages[0].frame.column("R").rect.bottom)


def test_cancel_continuation_restores_full_column_without_a_strip(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    current, following = project.subjective_questions
    current.height_mm = 100
    current.slot_page, current.slot_column = 1, "R"
    following.height_mm = 50
    following.slot_page, following.slot_column = 2, "L"
    project.continuation_settings = {current.id: {
        "primary_height_mm": 50, "continuation_height_mm": 50,
        "pin_to_bottom": True,
    }}
    project.fixed_height_ids.add(current.id)
    split = build_web_layout(project)
    assert split.question_layout(current.id).continuation_rect is not None
    project.continuation_settings.clear()
    project.fixed_height_ids.clear()
    current.height_mm = 50
    restored = build_web_layout(project)
    assert not restored.errors
    block = restored.question_layout(current.id)
    assert block.continuation_rect is None
    assert block.rect.bottom == pytest.approx(restored.pages[0].frame.frame_rect.bottom)


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(student_id=[]),
    lambda p: p.update(target_total_score=float("inf")),
    lambda p: p["paper_spec"].update(objective_group_size=0),
    lambda p: p["subjective_questions"][0].update(slot_page=100000),
    lambda p: p["subjective_questions"][0].update(id=p["subjective_questions"][1]["id"]),
    lambda p: p["subjective_questions"][0].update(stem_image={"data":"not an image"}),
    lambda p: p["subjective_questions"][0].update(stem_image={"rect":[1,2,"inf",20]}),
])
def test_bad_projects_return_actionable_errors(qapp, mutate):
    data = Project.default().to_dict()
    mutate(data)
    status, response = process_request("/api/render", data)
    assert status == 400
    assert response["error"]


def test_pdf_validation_is_enforced(qapp):
    data = Project.default().to_dict()
    data["subjective_questions"][-1]["height_mm"] = 1000
    assert render_project(data)["summary"]["errors"]  # Invalid work remains previewable.
    assert process_request("/api/pdf", data, True)[0] == 422
    data = Project.default().to_dict()
    data["target_total_score"] = 150
    assert process_request("/api/pdf", data)[0] == 409
    assert process_request("/api/pdf", data, True)[0] == 200


def test_seal_fields_and_underlines_read_correctly_after_clockwise_rotation(qapp):
    project = Project.default()
    from web.layout import build_layout as build_web_layout
    layout = build_web_layout(parse_project(project.to_dict()))
    mm = 72 / 25.4
    line_x = (layout.pages[0].frame.seal_line_x - 11 + 1.8) * mm
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype="pdf") as pdf:
        page = pdf[0]
        fields = {}
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"])
                if text in ("学号", "姓名", "班级", "考试日期"):
                    fields[text] = fitz.Rect(line["bbox"])
                    assert line["dir"][1] == pytest.approx(-1)
        writing_lines = []
        for path in page.get_drawings():
            for segment in path["items"]:
                if segment[0] != "l":
                    continue
                a, b = segment[1:3]
                if abs(a.x-line_x) < .2 and abs(b.x-line_x) < .2 and abs(a.y-b.y) > 20*mm:
                    writing_lines.append((a,b))
        assert len(fields) == len(writing_lines) == 4
        page.set_rotation(90)
        rotated_fields = sorted(
            [(box * page.rotation_matrix, label) for label, box in fields.items()], key=lambda item: item[0].x0)
        assert [label for box,label in rotated_fields] == ["考试日期", "班级", "姓名", "学号"]
        rotated_lines = sorted([(a*page.rotation_matrix,b*page.rotation_matrix) for a,b in writing_lines], key=lambda pair:min(pair[0].x,pair[1].x))
        for (box, _), (a,b) in zip(rotated_fields,rotated_lines):
            assert a.y == pytest.approx(b.y, abs=.1)
            assert min(a.x,b.x) > box.x1
            assert a.y > (box.y0 + box.y1)/2
        assert "考试日期" not in pdf[1].get_text()
        assert [label for label, box in sorted(fields.items(), key=lambda pair: pair[1].y0)] == ["学号", "姓名", "班级", "考试日期"]


def test_web_score_table_uses_dots_without_changing_desktop(qapp, tmp_path, monkeypatch):
    renderer = importlib.import_module("app.render.draw_page")
    original_text = renderer._text
    labels = []

    def record_text(painter, x, y, text, *args, **kwargs):
        labels.append(text)
        return original_text(painter, x, y, text, *args, **kwargs)

    project = Project.default()
    data = project.to_dict()
    with monkeypatch.context() as patch:
        patch.setattr(renderer, "_text", record_text)
        rendered = render_project(data)
    assert {"三.1", "三.2", "三.3", "三.4"}.issubset(labels)
    assert "三1" not in labels
    assert rendered["project"] == parse_project(data).to_dict()
    assert project.to_dict() == data
    with fitz.open(stream=export_project_pdf(data, True), filetype="pdf") as pdf:
        text = "".join(page.get_text() for page in pdf)
        assert all(f"三.{n}" in text for n in range(1, 5))
        assert "三、计算题" in text
        assert "三.、" not in text
    desktop_pdf = tmp_path / "desktop.pdf"
    export_pdf_only(build_layout(project), desktop_pdf, allow_warnings=True)
    with fitz.open(desktop_pdf) as pdf:
        desktop_text = "".join(page.get_text() for page in pdf)
        assert "三1" in desktop_text
        assert "三.1" not in desktop_text


def test_manual_move_has_one_heading_and_monotonic_numbers(qapp):
    project = Project.default()
    project.materialize_slots_from_layout(build_layout(project))
    calculations = [q for q in project.subjective_questions if q.kind == "calculation"]
    calculations[-1].slot_column = "R"
    result = render_project(project.to_dict())
    headings = [h for p in result["pages"] for h in p["layout"]["section_headers"] if h["name"] == "计算题"]
    assert len(headings) == 1
    blocks = [b for p in result["pages"] for b in p["layout"]["subjective_blocks"] if b["kind"] == "calculation"]
    assert [b["minor_number"] for b in blocks] == [1,2,3,4]
    assert blocks[-1]["column_id"].endswith("-R")


@pytest.fixture(scope="module")
def http_server():
    server = create_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    server.renderer.shutdown(wait=True)
    thread.join()


def post(url, payload, **headers):
    return urlopen(Request(url, data=json.dumps(payload).encode(), headers={"Content-Type":"application/json", **headers}), timeout=30)


def test_web_defaults_and_existing_projects(qapp):
    from web.model import WebProject

    project = WebProject.default()
    assert project.course_name == ""
    assert [(section.kind, len(section.question_ids)) for section in project.objective_sections
            if section.question_ids] == [("single", 20)]
    assert [(kind, len(questions)) for kind, questions in project.subjective_groups()] == [
        ("fill", 5), ("short", 4)]
    result = render_project(project.to_dict())
    assert result["summary"]["page_count"] == 3
    assert result["summary"]["counts"]["total_score"] == 100
    assert result["summary"]["errors"] == []
    # Web defaults must not rewrite imported projects or the desktop template.
    existing = Project.default().to_dict()
    existing["course_name"] = "已有课程"
    reopened = WebProject.from_dict(existing)
    assert reopened.course_name == "已有课程"
    assert reopened.subjective_questions[-1].kind == "calculation"
    assert Project.default().subjective_questions[-1].kind == "calculation"


def test_real_http_and_independent_editors(http_server):
    with urlopen(http_server + "/") as response:
        html = response.read().decode('utf-8')
        assert 'type="module"' in html
        assert '<title>答题卡生成器</title>' in html
        assert '供学生作答的空白答题卡生成器' in html
        assert '答题卡抬头' in html
        assert '试卷' not in html
        assert response.headers["X-Content-Type-Options"] == "nosniff"
    with urlopen(http_server + "/api/default") as response:
        default = json.load(response)["project"]
    assert default["course_name"] == ""
    assert [q["kind"] for q in default["subjective_questions"]] == ["fill"] * 5 + ["short"] * 4
    def render_teacher(name):
        data = json.loads(json.dumps(default))
        data["course_name"] = name
        with post(http_server + "/api/render", data) as response:
            return json.load(response)["project"]["course_name"]
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(render_teacher, ["教师甲", "教师乙"])) == ["教师甲", "教师乙"]
    with post(http_server + "/api/pdf", default, **{"X-Allow-Warnings":"1"}) as response:
        assert response.headers["Content-Type"] == "application/pdf"
        assert response.read().startswith(b"%PDF")
    # Experimental Word export stays on its own branch, not in the main app.
    with pytest.raises(HTTPError) as error:
        post(http_server + "/api/docx", default)
    assert error.value.code == 404
    with pytest.raises(HTTPError) as error:
        post(http_server + "/api/render", [])
    assert error.value.code == 400
    with urlopen(http_server + "/health") as response:
        assert json.load(response) == {"status":"ok"}


def test_web_consecutive_majors_survive_manual_slots_and_roundtrip(qapp):
    data = Project.default().to_dict()
    questions = data["subjective_questions"]
    questions.insert(1, {**questions[-1], "id": "inserted-short", "kind": "short", "slot_page": 1, "slot_column": "R"})
    for question in questions:
        question["slot_page"], question["slot_column"] = 1, "R"
    web_project = parse_project(data)
    assert [kind for kind, _ in web_project.subjective_groups()] == ["fill", "short", "fill", "calculation"]
    assert web_project.display_number(questions[2]["id"]) == "四.1"
    layout = render_project(data)
    assert [q["id"] for q in layout["project"]["subjective_questions"]] == [q["id"] for q in questions]
    headers = [header for page in layout["pages"] for header in page["layout"]["section_headers"]]
    assert len([header for header in headers if header["name"] == "填空题"]) == 2
    with fitz.open(stream=export_project_pdf(data, True), filetype="pdf") as pdf:
        text = " ".join(page.get_text() for page in pdf)
        assert "四、填空题" in text


def test_web_header_group_gaps_and_odd_student_columns(qapp):
    from web.layout import build_layout as build_web_layout
    original = Project.default()
    project = parse_project(original.to_dict())
    layout = build_web_layout(project)
    assert not [issue for issue in layout.issues if issue.severity == "error"]
    header = layout.pages[0].header
    assert header.score_table_rect.y - header.student.rect.bottom == pytest.approx(2)
    assert build_layout(original).pages[0].header.score_table_rect.y - header.score_table_rect.y == pytest.approx(4)
    questions = layout.pages[0].objective_questions
    assert len(questions) == 20
    normal_gap = questions[1].number_center[0] - questions[0].number_center[0]
    group_gap = questions[5].number_center[0] - questions[4].number_center[0]
    assert group_gap - normal_gap == pytest.approx(3.6)
    assert questions[0].bubbles[0].rect.w == original.paper_spec.objective_bubble_w_mm
    assert parse_project(project.to_dict()).to_dict() == project.to_dict()
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype="pdf") as pdf:
        assert not pdf[0].get_images()  # Background bands remain vector shapes.
        bands = [path for path in pdf[0].get_drawings() if path["fill"] and all(abs(v-235/255)<.003 for v in path["fill"])]
        assert len(bands) == (project.student_digits + 1)//2
        mm = 72/25.4
        for band, index in zip(sorted(bands, key=lambda b:b["rect"].x0), range(0,project.student_digits,2)):
            expected_x = header.student.rect.x + project.paper_spec.student_region_band_mm + index * header.student.column_pitch_mm
            assert band["rect"].x0 == pytest.approx(expected_x*mm, abs=.1)
            assert band["rect"].y0 == pytest.approx((header.student.rect.y + project.paper_spec.student_handwrite_h_mm)*mm, abs=.1)
            assert band["rect"].height == pytest.approx(10*header.student.row_pitch_mm*mm, abs=.1)


def test_web_info_instructions_appear_once_in_bordered_box(qapp):
    project = parse_project(Project.default().to_dict())
    result = render_project(project.to_dict())
    assert all("请在答题卡上作答" not in heading["text"]
               for page in result["pages"] for heading in page["layout"]["section_headers"])
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype="pdf") as pdf:
        first = pdf[0]
        text = " ".join(page.get_text() for page in pdf)
        assert text.count("请在答题卡上作答") == 1
        assert text.count("请用2B铅笔填涂") == 1
        info = first.get_text()
        assert "答题请将答案写至对应答题框内" in info
        from web.layout import build_layout as build_web_layout
        rect = build_web_layout(project).pages[0].header.info_rect
        mm = 72 / 25.4
        assert any(abs(path["rect"].x0-(rect.x+1)*mm)<.2
                   and abs(path["rect"].y0-(rect.y+29.5)*mm)<.2
                   and abs(path["rect"].width-(rect.w-2)*mm)<.2
                   for path in first.get_drawings())


def test_previous_page_can_take_start_of_tall_question_with_continuation(qapp):
    from web.layout import build_layout as build_web_layout
    project = parse_project(Project.default().to_dict())
    original = build_web_layout(project)
    for question in project.subjective_questions:
        block = original.question_layout(question.id)
        question.slot_page = block.page_index
        question.slot_column = block.column_id[-1]
    calculation = project.subjective_questions[5:]
    calculation[0].height_mm = 50
    calculation[1].height_mm = 116
    for question in calculation[1:]:
        question.slot_page, question.slot_column = 2, 'L'
    before = build_web_layout(project)
    assert before.question_layout(calculation[1].id).page_index == 2
    assert not before.errors

    calculation[1].slot_page, calculation[1].slot_column = 1, 'R'
    after = build_web_layout(project)
    moved = after.question_layout(calculation[1].id)
    following = after.question_layout(calculation[2].id)
    assert not after.errors
    assert moved.page_index == 1 and moved.column_id.endswith('-R')
    assert moved.rect.bottom == after.pages[0].frame.column('R').rect.bottom
    assert moved.continuation_page_index == 2
    assert moved.continuation_rect.bottom == following.rect.y
    assert moved.continuation_column_id.endswith('-L')
    assert after.counts['subjective_questions'] == len(project.subjective_questions)
    assert len({m.id for page in after.pages for m in page.markers}) == after.counts['markers_total']
    assert calculation[1].height_mm == 116
    assert build_web_layout(parse_project(project.to_dict())).layout_hash == after.layout_hash
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype='pdf') as pdf:
        text = ' '.join(page.get_text() for page in pdf)
        assert text.count('第2题（15分）') == 1
        assert '第2题（续）' not in text
        assert len(pdf) == 2



def test_web_fixed_twenty_per_row_and_reclaimable_page_end_space(qapp):
    from web.layout import build_layout as build_web_layout
    data = Project.default().to_dict()
    data["layout_options"]["rows_per_line"] = 5
    project = parse_project(data)
    assert project.layout_options.rows_per_line == 20
    project.subjective_questions = project.subjective_questions[5:8]
    for question, height, page, column in zip(project.subjective_questions, (50,60,60), (1,2,2), ("R","L","R")):
        question.height_mm = height
        question.slot_page, question.slot_column = page, column
    first, incoming, final = project.subjective_questions
    layout = build_web_layout(project)
    assert len(layout.pages[0].objective_rows[0].question_ids) == 20
    assert layout.question_layout(first.id).rect.h > first.height_mm
    assert layout.question_layout(incoming.id).rect.bottom == layout.pages[1].frame.column('L').rect.bottom
    assert layout.question_layout(final.id).rect.bottom == layout.pages[1].frame.column('R').rect.bottom
    incoming.slot_page, incoming.slot_column = 1, "R"
    moved = build_web_layout(project)
    assert not [issue for issue in moved.issues if issue.severity == "error"]
    assert moved.question_layout(first.id).rect.h == 50
    assert moved.question_layout(incoming.id).page_index == 1
    assert moved.question_layout(incoming.id).rect.y == moved.question_layout(first.id).rect.bottom
    assert [q.height_mm for q in project.subjective_questions] == [50,60,60]
    project.subjective_questions.pop()
    single_page = build_web_layout(project)
    assert single_page.page_count == 1
    assert single_page.question_layout(incoming.id).rect.bottom == single_page.pages[0].frame.column('R').rect.bottom


def test_final_question_continues_into_empty_right_column_and_reclaims_space(qapp):
    from web.layout import build_layout as build_web_layout
    from web.presentation import web_pdf_bytes
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    for question in project.subjective_questions:
        question.slot_page, question.slot_column, question.height_mm = 2, 'L', 60
    first, final = project.subjective_questions
    project.blank_pages = 1
    layout = build_web_layout(project)
    page = layout.pages[1]
    block = layout.question_layout(final.id)
    assert not layout.errors
    assert layout.page_count == 3 and layout.pages[-1].blank
    assert block.rect.bottom == page.frame.column('L').rect.bottom
    assert block.continuation_rect.bottom == page.frame.column('R').rect.bottom
    assert block.continuation_rect.y == page.frame.column('R').content_top
    assert layout.counts['subjective_questions'] == 2
    assert len({m.id for p in layout.pages for m in p.markers}) == layout.counts['markers_total']
    assert len(block.to_dict()['continuation']['marker_ids']) == 4
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        text = pdf[1].get_text()
        assert '第2题（续）' not in text
        assert text.count('15分') == 1
    final.slot_column = 'R'
    moved = build_web_layout(project)
    assert not moved.errors
    assert moved.question_layout(first.id).rect.bottom == page.frame.column('L').rect.bottom
    assert moved.question_layout(final.id).rect.bottom == page.frame.column('R').rect.bottom
    assert moved.question_layout(final.id).continuation_rect is None
    final.slot_column = 'L'
    added = type(final)(id='appended-final',kind='calculation',height_mm=47,score=5,slot_page=2,slot_column='R')
    project.subjective_questions.append(added)
    appended = build_web_layout(project)
    assert not appended.errors
    assert appended.page_count == 3
    assert appended.question_layout(final.id).continuation_rect is None
    assert appended.question_layout(added.id).rect.bottom == page.frame.column('R').rect.bottom
    assert [q.height_mm for q in project.subjective_questions] == [60,60,47]
    roundtrip = build_web_layout(parse_project(project.to_dict()))
    assert roundtrip.layout_hash == appended.layout_hash
    added.slot_column = 'L'
    same_column = build_web_layout(project)
    assert not same_column.errors
    assert same_column.question_layout(final.id).rect.h == 60
    assert same_column.question_layout(added.id).continuation_rect is not None


def test_web_restores_required_score_table_and_seal_from_old_files(qapp):
    data = Project.default().to_dict()
    data['seal_line'] = False
    data['show_score_table'] = False
    rendered = render_project(data)
    assert rendered['project']['seal_line'] is True
    assert rendered['project']['show_score_table'] is True
    # Preview and PDF share the normalized project; exported text verifies both.
    with fitz.open(stream=export_project_pdf(data, True), filetype='pdf') as pdf:
        text = pdf[0].get_text()
        assert '分数' in text
        assert '考试日期' in text
    assert data['seal_line'] is False and data['show_score_table'] is False


def test_web_omits_subjective_separator_rules_but_keeps_editing_geometry(qapp):
    from web.layout import build_layout as build_web_layout
    from web.presentation import web_pdf_bytes
    project = parse_project(Project.default().to_dict())
    layout = build_web_layout(project)
    boundaries_before = [list(page.boundaries) for page in layout.pages]
    shared = [b for page in layout.pages for b in page.boundaries
              if b.above_question_id and b.below_question_id]
    assert shared
    mm = 72 / 25.4
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        for page, rendered in zip(layout.pages, pdf):
            lines = [item for path in rendered.get_drawings() for item in path['items']
                     if item[0] == 'l']
            for boundary in page.boundaries:
                if not (boundary.above_question_id and boundary.below_question_id):
                    continue
                assert not any(abs(a.y-boundary.y*mm)<.2 and abs(b.y-boundary.y*mm)<.2
                               and abs(a.x-boundary.x1*mm)<.2 and abs(b.x-boundary.x2*mm)<.2
                               for _,a,b in lines)
            for block in page.subjective_blocks:
                if block.kind == 'fill':
                    assert any(abs(a.y-(block.rect.bottom-2.2)*mm)<.2
                               and abs(b.y-a.y)<.2 and abs(a.x-(block.rect.x+24)*mm)<.2
                               for _,a,b in lines)
            assert any(path['type']=='s' and path['rect'].width>100*mm
                       and path['rect'].height>100*mm for path in rendered.get_drawings())
    assert [page.boundaries for page in layout.pages] == boundaries_before


def test_web_answer_card_wording_in_defaults_pdf_and_ui(qapp):
    from pathlib import Path
    from web.model import WebProject, DEFAULT_SCHOOL_NAME

    project = WebProject.default()
    assert project.school_name == DEFAULT_SCHOOL_NAME == "中国民用航空飞行学院答题卡"
    with fitz.open(stream=export_project_pdf(project.to_dict(), True), filetype="pdf") as pdf:
        text = "".join(page.get_text() for page in pdf)
        assert DEFAULT_SCHOOL_NAME in text
        assert "答题卡密封线" in text
        assert "试卷" not in text
        assert "答题卡生成器" in pdf.metadata["creator"]
        assert "试卷" not in json.dumps(pdf.metadata, ensure_ascii=False)
    web_root = Path(__file__).resolve().parents[1] / "web"
    for path in [*web_root.rglob("*.py"), *web_root.glob("static/*.html"), *web_root.glob("static/*.js")]:
        assert "试卷" not in path.read_text(encoding="utf-8-sig"), path


def test_web_new_default_title_does_not_rewrite_teacher_content():
    from web.model import WebProject, DEFAULT_SCHOOL_NAME

    data = WebProject.default().to_dict()
    for title in ("教师自定义试卷抬头", ""):
        data["school_name"] = title
        assert WebProject.from_dict(data).school_name == title
    del data["school_name"]
    assert WebProject.from_dict(data).school_name == DEFAULT_SCHOOL_NAME

@pytest.mark.parametrize("start_column, crosses_page", [("L", False), ("R", True)])
def test_web_continuation_labels_are_printed_inside_only_continued_regions(qapp, start_column, crosses_page):
    from web.model import WebProject
    from web.layout import build_layout as build_web_layout
    from web.presentation import web_pdf_bytes

    project = WebProject.default()
    project.subjective_questions = project.subjective_questions[5:7]
    first, following = project.subjective_questions
    first.height_mm, following.height_mm = 100, 50
    first.slot_page, first.slot_column = 1, start_column
    following.slot_page, following.slot_column = 2, "L"
    project.continuation_settings[first.id] = {
        "primary_height_mm": 50, "continuation_height_mm": 50, "pin_to_bottom": False,
    }
    layout = build_web_layout(project)
    assert not layout.errors
    first_block = layout.question_layout(first.id)
    assert first_block.continuation_rect is not None
    assert (first_block.continuation_page_index != first_block.page_index) is crosses_page
    before = [page.to_dict() for page in layout.pages]
    continuations = [block for page in layout.pages for block in page.subjective_blocks
                     if block.continuation_rect is not None]
    mm = 72 / 25.4
    with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
        assert sum(page.get_text().count("（续第") for page in pdf) == len(continuations)
        assert all("（续答区）" not in page.get_text() for page in pdf)
        for block in continuations:
            rect = block.continuation_rect
            allowed = fitz.Rect(rect.x*mm, rect.y*mm, rect.right*mm, rect.bottom*mm)
            found = pdf[block.continuation_page_index-1].search_for(f"（续第{block.minor_number}题）")
            assert sum(label in allowed for label in found) == 1
    assert [page.to_dict() for page in layout.pages] == before


def test_web_continuation_label_tracks_displayed_question_number_after_deletion(qapp):
    from web.model import WebProject
    from web.layout import build_layout as build_web_layout
    from web.presentation import web_pdf_bytes

    project = WebProject.default()
    continued = project.subjective_questions[-1]
    continued.height_mm = 100
    continued.slot_page, continued.slot_column = 3, "L"
    project.continuation_settings[continued.id] = {
        "primary_height_mm": 50, "continuation_height_mm": 50, "pin_to_bottom": False,
    }
    for expected in (4, 3):
        layout = build_web_layout(project)
        assert not layout.errors
        block = layout.question_layout(continued.id)
        assert block.minor_number == expected
        assert block.continuation_rect is not None
        with fitz.open(stream=web_pdf_bytes(layout), filetype="pdf") as pdf:
            text = pdf[block.continuation_page_index - 1].get_text()
            assert f"（续第{expected}题）" in text
            assert "（续答区）" not in text
            if expected == 3:
                assert "（续第4题）" not in text
        project.subjective_questions.remove(next(q for q in project.subjective_questions if q.kind == "short"))


def test_assets_support_cloud_subdirectory(http_server):
    from html.parser import HTMLParser
    class Assets(HTMLParser):
        urls = []
        def handle_starttag(self, tag, attrs):
            self.urls.extend(value for name, value in attrs if name in ('src', 'href'))
    with urlopen(http_server + '/') as response:
        parser = Assets()
        parser.feed(response.read().decode('utf-8'))
    assert parser.urls
    assert all(not url.startswith('/') for url in parser.urls)
    with urlopen(http_server + '/api-path.js') as response:
        assert 'javascript' in response.headers['Content-Type']
        assert b'export function apiUrl' in response.read()


@pytest.mark.parametrize("digits", [8, 10, 11, 12, 16, None, "old-value"])
def test_web_student_id_is_fixed_to_eleven_for_legacy_files(digits):
    from copy import deepcopy
    from web.model import WebProject
    data = WebProject.default().to_dict()
    data["student_id"]["digits"] = digits
    original = deepcopy(data)
    project = parse_project(data)
    assert data == original
    assert project.student_digits == 11
    assert project.to_dict()["student_id"]["digits"] == 11
    assert WebProject.from_dict(project.to_dict()).student_digits == 11
    student = build_layout(project).pages[0].header.student
    assert student.digits == 11
    assert len(student.bubbles) == 110
    assert len(student.handwrite_rects) == 11


def test_web_student_id_control_removed_and_constructor_fixed():
    from pathlib import Path
    from web.model import WebProject
    assert WebProject(student_digits=16).student_digits == 11
    html = (Path(__file__).resolve().parents[1] / "web/static/index.html").read_text(encoding="utf-8")
    assert "学号位数" not in html
    assert 'data-nested="student_id.digits"' not in html
    assert 'data-field="target_total_score"' in html
