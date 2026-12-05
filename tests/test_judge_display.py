"""Judgment symbols are paint-only; saved options and recognition layout stay semantic."""
from copy import deepcopy
from importlib import import_module

import fitz
import pytest

from app.render.draw_page import _objective_option_label
from web.model import WebProject
from web.layout import build_layout
from web.presentation import svg_previews, web_pdf_bytes
from web.cut_qr import encode_layout


@pytest.mark.parametrize('kind,value,expected', [
    ('judge','对','√'), ('judge','错','×'), ('judge','√','√'), ('judge','×','×'),
    ('single','对','对'), ('multi','错','错'), ('judge','自定义','自定义'),
])
def test_only_standard_judgment_labels_change(kind,value,expected):
    assert _objective_option_label(kind,value)==expected


def test_svg_and_pdf_use_symbols_without_changing_project_geometry_or_qr(qapp, monkeypatch):
    project=WebProject.default()
    project.set_objective_count('judge',3)
    layout=build_layout(project)
    before_project=deepcopy(layout.project.to_dict())
    before_pages=deepcopy([p.to_dict() for p in layout.pages])
    before_qr=encode_layout(layout)
    for page in layout.pages:
        for q in page.objective_questions:
            if q.kind=='judge':
                assert [(b.option_index,b.value) for b in q.bubbles]==[(0,'对'),(1,'错')]
    renderer = import_module("app.render.draw_page")
    original_text = renderer._text
    painted_labels = []

    def record_text(painter, x, y, text, *args, **kwargs):
        painted_labels.append(text)
        return original_text(painter, x, y, text, *args, **kwargs)

    monkeypatch.setattr(renderer, "_text", record_text)
    previews = svg_previews(layout)
    assert len(previews) == len(layout.pages)
    # Preview SVG outlines glyphs, so observe the shared painter rather than XML text.
    assert painted_labels.count("\u221a") == 3
    assert painted_labels.count("\u00d7") == 3
    assert "\u5bf9" not in painted_labels and "\u9519" not in painted_labels
    mm=72/25.4
    with fitz.open(stream=web_pdf_bytes(layout),filetype='pdf') as pdf:
        for index,page in enumerate(layout.pages):
            for q in page.objective_questions:
                if q.kind!='judge':continue
                r=q.question_rect
                text=pdf[index].get_text(clip=fitz.Rect(r.x*mm,r.y*mm,r.right*mm,r.bottom*mm))
                assert '√' in text and '×' in text
                assert '对' not in text and '错' not in text
    assert layout.project.to_dict()==before_project
    assert [p.to_dict() for p in layout.pages]==before_pages
    assert encode_layout(layout)==before_qr
