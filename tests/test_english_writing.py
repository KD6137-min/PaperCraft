"""English composition answer-card ruling in preview, PDF and saved projects."""
import json

import fitz

from app.model.project import Project
from app.model.units import Rect, PT_PER_MM
from app.render.writing_lines import writing_line_segments
from app.storage.project_io import load_project
from web.layout import build_layout
from web.server import parse_project, render_project
from web.presentation import web_pdf_bytes


def _pdf_lines(page):
    return [(a.x, a.y, b.x, b.y) for drawing in page.get_drawings()
            for item in drawing['items'] if item[0] == 'l'
            for a, b in [item[1:3]]]


def _assert_ruling(page, roi, header_bottom):
    expected = writing_line_segments(roi, header_bottom=header_bottom)
    assert len(expected) >= 2
    lines = _pdf_lines(page)
    for x1, y, x2 in expected:
        assert any(abs(ax - x1*PT_PER_MM) < .3 and abs(bx - x2*PT_PER_MM) < .3
                   and abs(ay - y*PT_PER_MM) < .3 and abs(by - ay) < .1
                   for ax, ay, bx, by in lines)


def test_english_writing_is_independent_and_roundtrips(qapp, tmp_path):
    data = Project.default().to_dict()
    data['subjective_questions'] = data['subjective_questions'][5:6]
    data['subjective_questions'][0].update(kind='english_writing', height_mm=65, score=15)
    result = render_project(data)
    assert not result['summary']['errors']
    assert result['project']['subjective_questions'][0]['kind'] == 'english_writing'
    assert result['pages'][0]['image'].startswith('data:image/svg+xml;base64,')
    path = tmp_path / 'composition.jypaper'
    path.write_text(json.dumps(result['project'], ensure_ascii=False), encoding='utf-8')
    saved = load_project(path)
    assert saved.subjective_questions[0].kind == 'english_writing'
    assert saved.subjective_questions[0].type_name == 'english_writing'
    layout = build_layout(parse_project(result['project']))
    assert layout.project.major_sections()[-1].name == '\u82f1\u8bed\u4f5c\u6587\u9898'
    block = layout.question_layout(saved.subjective_questions[0].id)
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        _assert_ruling(pdf[block.page_index-1], block.answer_roi, block.header_rect.bottom)


def test_writing_lines_avoid_stem_picture_and_tiny_space():
    roi = Rect(20, 20, 80, 42)
    image = Rect(30, 23, 32, 16)
    lines = writing_line_segments(roi, header_bottom=20, image=image)
    assert lines
    assert all(not (image.y-1.5 <= y <= image.bottom+1.5 and
                    x1 < image.right+2 and x2 > image.x-2)
               for x1, y, x2 in lines)
    assert writing_line_segments(Rect(20, 20, 80, 7), header_bottom=20) == []


def test_writing_lines_continue_across_pages(qapp):
    project = parse_project(Project.default().to_dict())
    project.subjective_questions = project.subjective_questions[5:7]
    first, following = project.subjective_questions
    first.kind = 'english_writing'
    first.height_mm, following.height_mm = 230, 70
    first.slot_page, first.slot_column = 1, 'R'
    following.slot_page, following.slot_column = 2, 'L'
    project.continuation_settings[first.id] = {
        'primary_height_mm': 50, 'continuation_height_mm': 180, 'pin_to_bottom': False,
    }
    layout = build_layout(project)
    assert not layout.errors
    block = layout.question_layout(first.id)
    assert block.continuation_rect is not None
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        _assert_ruling(pdf[block.page_index-1], block.answer_roi, block.header_rect.bottom)
        if block.continuations:
            for part in block.continuations:
                rect = part['question_rect']
                _assert_ruling(pdf[part['page_index']-1], Rect(**part['answer_roi']), rect['y']+8)
        else:
            _assert_ruling(pdf[block.continuation_page_index-1],
                           Rect(block.continuation_rect.x+8, block.continuation_rect.y+2,
                                block.continuation_rect.w-16, block.continuation_rect.h-4),
                           block.continuation_rect.y+8)


def test_english_writing_in_tiled_editor_and_cut_manifest(qapp):
    from web.model import WebProject
    from web.pdf_cut_manifest import read_cut_layout

    project = WebProject.default()
    last = project.subjective_questions[-1]
    last.kind = 'english_writing'
    layout = build_layout(project)
    assert not layout.errors
    block = layout.question_layout(last.id)
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        _assert_ruling(pdf[block.page_index-1], block.answer_roi, block.header_rect.bottom)
        assert read_cut_layout(pdf)
