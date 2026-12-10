"""Comprehensive questions and presentation-only singleton numbering."""
import importlib
import json
from pathlib import Path

import fitz
import pytest

from app.model.project import Project
from app.model.question import SubjectiveQuestion, SUBJECTIVE_KINDS
from app.storage.project_io import load_project, save_project
from web.server import render_project, parse_project
from web.layout import build_layout
from web.presentation import web_pdf_bytes
from web.pdf_cut_manifest import read_cut_layout


def sample(kinds):
    data = Project.default().to_dict()
    for section in data['objective_sections']:
        section['question_ids'] = []
    data['subjective_questions'] = [dict(id=f'q-test-{i}', kind=kind, score=20,
        height_mm=65) for i, kind in enumerate(kinds)]
    data['target_total_score'] = 20 * len(kinds)
    return data


def test_comprehensive_roundtrip_preview_pdf(qapp, tmp_path):
    assert 'comprehensive' in SUBJECTIVE_KINDS
    result = render_project(sample(['comprehensive']))
    assert not result['summary']['errors']
    q = result['project']['subjective_questions'][0]
    assert q['kind'] == 'comprehensive'
    path = tmp_path / 'comprehensive.jypaper'
    path.write_text(json.dumps(result['project'], ensure_ascii=False), encoding='utf-8')
    project = load_project(path)
    assert project.subjective_questions[0].type_name == 'comprehensive'
    assert project.major_sections()[0].name == '综合题'
    save_project(project, path)
    assert load_project(path).subjective_questions[0].kind == 'comprehensive'
    layout = build_layout(parse_project(result['project']))
    block = layout.question_layout(q['id'])
    assert block.kind == block.type_name == 'comprehensive'
    assert block.minor_number == 1
    with fitz.open(stream=web_pdf_bytes(layout), filetype='pdf') as pdf:
        assert read_cut_layout(pdf)
    html = (Path(__file__).parents[1] / 'web/static/index.html').read_text(encoding='utf-8')
    assert '<option value="comprehensive">综合题</option>' in html


@pytest.mark.parametrize('kinds,expected,forbidden', [
    (['short'], ['（20分）', '一'], ['第1题（20分）', '一.1', '一1']),
    (['fill'], [], ['1、']),
    (['short', 'short', 'comprehensive'], ['第1题（20分）', '第2题（20分）', '（20分）'], []),
    (['short', 'comprehensive', 'short'], ['（20分）'], ['第1题（20分）']),
])
def test_singleton_number_hidden_only_in_rendering(qapp, monkeypatch, kinds, expected, forbidden):
    module = importlib.import_module('app.render.draw_page')
    original = module._text
    texts = []
    def record(painter, x, y, text, *args, **kwargs):
        texts.append(text)
        return original(painter, x, y, text, *args, **kwargs)
    monkeypatch.setattr(module, '_text', record)
    result = render_project(sample(kinds))
    assert not result['summary']['errors']
    for text in expected:
        assert text in texts
    for text in forbidden:
        assert text not in texts
    texts.clear()
    layout = build_layout(parse_project(result['project']))
    web_pdf_bytes(layout)
    for text in expected:
        assert text in texts
    for text in forbidden:
        assert text not in texts
    # Actual model numbers remain available to sidebar, cut manifest and editing.
    assert layout.project.major_sections()[0].minor_numbers['q-test-0'] == 1
    assert layout.question_layout('q-test-0').minor_number == 1


def test_singleton_continuation_has_no_minor_number(qapp, monkeypatch):
    module = importlib.import_module('web.presentation')
    original = module._text
    texts = []
    def record(painter, x, y, text, *args, **kwargs):
        texts.append(text)
        return original(painter, x, y, text, *args, **kwargs)
    monkeypatch.setattr(module, '_text', record)
    source = sample(['comprehensive'])
    source['web_tiling'] = {'version': 1}
    data = render_project(source)['project']
    data['web_tiling']['end'] = {'page': 2, 'side': 'R', 'y': 242}
    result = render_project(data)
    assert not result['summary']['errors']
    assert '（续答）' in texts
    assert '（续第1题）' not in texts


def test_add_comprehensive_in_desktop_design(qapp, qtbot, tmp_path):
    from PySide6.QtCore import QSettings
    from desktop.app import DesktopWindow
    from desktop.service import LocalService
    from desktop.storage_layout import StorageLayout
    from desktop.onboarding import SEEN_KEY
    storage = StorageLayout.at(tmp_path / 'isolated').prepare()
    service = LocalService(draft_root=storage.drafts).start()
    settings = QSettings(str(storage.preferences), QSettings.IniFormat)
    settings.setValue(SEEN_KEY, True)
    window = None
    try:
        window = DesktopWindow(service, settings=settings, storage=storage)
        window.show()
        def js(expr):
            values = []
            window.page.runJavaScript(expr, 0, values.append)
            qtbot.waitUntil(lambda: bool(values), timeout=15000)
            return values[0]
        qtbot.waitUntil(lambda: js('JSON.stringify(!!window.paperDesktop && !window.paperDesktop.state().busy)') == 'true', timeout=15000)
        js("const selector=document.querySelector('#newQuestionKind');selector.value='comprehensive';selector.dispatchEvent(new Event('change'));document.querySelector('#addQuestion').click();")
        qtbot.waitUntil(lambda: '综合' in js("document.querySelector('#questionList').textContent"), timeout=15000)
        qtbot.waitUntil(lambda: js("JSON.stringify(!document.querySelector('#status').textContent.startsWith('正在') && [...document.querySelectorAll('.paper-background')].every(i=>i.complete&&i.naturalWidth>0))") == 'true', timeout=15000)
        target = tmp_path / 'comprehensive.jypaper'
        window.choose_save_path = lambda name: str(target)
        js("document.querySelector('#saveProject').click()")
        qtbot.waitUntil(target.exists, timeout=15000)
        saved = json.loads(target.read_text(encoding='utf-8'))
        q = next(q for q in saved['subjective_questions'] if q['kind'] == 'comprehensive')
        assert q['score'] == 20
        # Sidebar keeps the minor number even when printed singleton numbering is hidden.
        assert js(f"document.querySelector('[data-select=\"{q['id']}\"] .chip-number').textContent") == '1.'
        qtbot.wait(500)
        window.grab().save(str(tmp_path / 'comprehensive-design.png'))
    finally:
        if window is not None:
            window._shutdown_done.set()
            window.close()
            window.view.setPage(None)
            if hasattr(window, "reference_view"):
                window.reference_view.setPage(None)
            window.page.deleteLater()
            if hasattr(window, "reference_page"):
                window.reference_page.deleteLater()
            qapp.processEvents()
        service.stop()
