"""Capture fresh screenshots and annotation coordinates for the eight-slide guide."""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['QT_SCALE_FACTOR'] = '2'
from tools.check_web_ui import Page
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication
from web.server import create_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/teacher-slides/assets'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    profile = QWebEngineProfile()
    view = QWebEngineView()
    page = Page(profile, view)
    view.setPage(page)
    view.resize(1600, 1000)
    view.show()
    server = create_server('127.0.0.1', 0, workers=1)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    manifest = {}
    downloads = []
    download_dir = ROOT / 'build/teacher-slides-downloads'
    download_dir.mkdir(exist_ok=True)

    def download(item):
        item.setDownloadDirectory(str(download_dir))
        item.setDownloadFileName(item.downloadFileName())
        downloads.append(item)
        item.accept()
    profile.downloadRequested.connect(download)

    def wait(condition, message='condition'):
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            app.processEvents()
            if condition():
                return
            QTest.qWait(35)
        raise AssertionError(f'Timeout: {message}; {page.errors}')

    def js(code):
        result = []
        page.runJavaScript(f'JSON.stringify({{value:({code})}})', 0, lambda value: result.append(value))
        wait(lambda: bool(result), 'JavaScript')
        return json.loads(result[0] or '{}').get('value')

    def ready():
        return js("!!document.querySelector('#status') && !document.querySelector('.shell').inert && document.querySelector('#status').textContent.includes('道主观题') && Array.from(document.querySelectorAll('.paper-background')).every(img=>img.complete && img.naturalWidth>0)")

    def rendered():
        QTest.qWait(450)
        wait(ready, 'preview')

    def bounds(selector):
        return js(f"(() => {{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return [r.x,r.y,r.width,r.height]}})()")

    def scroll(selector):
        js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block:'center',inline:'nearest'}})")
        QTest.qWait(350)

    def click(selector, dx=None, dy=None):
        scroll(selector)
        x, y, w, h = bounds(selector)
        QTest.mouseClick(view.focusProxy(), Qt.LeftButton, Qt.NoModifier,
                         QPoint(round(x + (w/2 if dx is None else dx)), round(y + (h/2 if dy is None else dy))))
        QTest.qWait(100)

    def choose(selector, value):
        js(f"(() => {{const e=document.querySelector({json.dumps(selector)});e.value={json.dumps(str(value))};e.dispatchEvent(new Event('change',{{bubbles:true}}));}})()")
        rendered()

    def capture(name, selector=None, targets=None, crop=None):
        if selector:
            scroll(selector)
        QTest.qWait(250)
        shot = view.grab()
        ratio = shot.devicePixelRatio()
        rect = bounds(selector) if selector else [0, 0, view.width(), view.height()]
        if crop:
            rx, ry, rw, rh = crop
            rect = [rect[0]+rect[2]*rx, rect[1]+rect[3]*ry, rect[2]*rw, rect[3]*rh]
        assert rect[0] >= -.5 and rect[1] >= -.5, (name, rect)
        assert rect[0]+rect[2] <= view.width()+.5 and rect[1]+rect[3] <= view.height()+.5, (name, rect)
        shot = shot.copy(*[round(v*ratio) for v in rect])
        shot.save(str(OUT / (name+'.png')))
        data = {'file': name+'.png', 'width': shot.width(), 'height': shot.height(), 'targets': {}}
        for label, target in (targets or {}).items():
            x, y, w, h = bounds(target)
            data['targets'][label] = {'x': (x-rect[0])/rect[2], 'y': (y-rect[1])/rect[3], 'w': w/rect[2], 'h': h/rect[3]}
        manifest[name] = data

    def reset():
        click('#newProject')
        rendered()
        js("document.querySelector('#exportWord').style.display='none'")
        js("document.querySelector('.sidebar-scroll').scrollTop=0")
        js("document.querySelector('#canvasScroll').scrollTop=0")

    try:
        view.load(QUrl(f'http://paper-test.local:{server.server_port}/'))
        wait(ready, 'initial load')
        js("(() => {const s=document.createElement('style');s.textContent='* { scroll-behavior: auto !important; }';document.head.appendChild(s);})()")
        js("document.querySelector('#exportWord').style.display='none'")
        capture('answer-card', '.paper-page')
        view.resize(1920, 900); QTest.qWait(250)
        capture('overview', targets={'menu': '.sidebar', 'preview': '.workspace'})
        view.resize(1600, 1000); QTest.qWait(250)
        choose('[data-field=school_name]', '示例学校期末考试')
        choose('[data-field=course_name]', '高等数学')
        choose('[data-field=class_names]', '2026级1班')
        capture('basic-info', '.basic-info', {'course': '[data-field=course_name]', 'class': '[data-field=class_names]'})
        js("document.querySelector('#canvasScroll').scrollTop=0")
        capture('info-preview', '.paper-page', crop=(.025, .015, .54, .41))
        capture('objective-default', '#objectivePanel', {'add': '#addObjectiveKind', 'count': '[data-objective=single][data-property=count]', 'delete': '[data-remove-objective=single]'})
        choose('#addObjectiveKind', 'multi')
        choose('#addObjectiveKind', 'judge')
        capture('objective-added', '#objectivePanel', {'multi': '[data-objective=multi][data-property=count]', 'judge': '[data-objective=judge][data-property=count]', 'delete': '[data-remove-objective=judge]'})
        reset()
        ids = js("Array.from(document.querySelectorAll('.question-row')).map(e=>e.dataset.select)")
        qid = ids[6]
        click(f'.question-row[data-select="{qid}"] .question-select')
        click('[data-insert-position=after]')
        choose('#newQuestionKind', 'short')
        capture('subjective-add', '#subjectivePanel', {
            'select': f'.question-row[data-select="{qid}"]', 'position': '.position-switch',
            'kind': '#newQuestionKind', 'add': '#addQuestion'})
        click('#addQuestion'); rendered()
        assert js("document.querySelectorAll('.question-row').length") == 10
        capture('subjective-result', '#subjectivePanel')
        reset()
        ids = js("Array.from(document.querySelectorAll('.question-row')).map(e=>e.dataset.select)")
        qid = ids[6]
        click(f'.question-row[data-select="{qid}"] .question-select')
        scroll('.paper-page:nth-child(2)')
        # Open at the selected question's upper left, keeping its far edge visible.
        click(f'.hit-block[data-id="{qid}"]', 15, 25)
        capture('layout-menu', '.workspace', {'question': f'.hit-block[data-id="{qid}"]', 'popup': '.action-card'})
        click('.close-card')
        capture('auto-button', '.paper-actions', {'auto': '#autoLayout'})
        click('#autoLayout'); rendered()
        capture('auto-preview', '.paper-page:nth-child(2)')
        for target, state in [(110, 'under'), (90, 'over'), (100, 'equal')]:
            choose('[data-field=target_total_score]', target)
            expected = 'rgb(37, 128, 92)' if state == 'equal' else 'rgb(194, 70, 62)'
            assert js(f"getComputedStyle(document.querySelector('.score-{state}')).color") == expected
            capture('score-'+state, '#scoreSummary', {'total': '.score-'+state})
        capture('file-actions', '.file-actions', {'save': '#saveProject', 'pdf': '#exportPdf'})
        click('#saveProject')
        wait(lambda: len(downloads) == 1 and downloads[0].isFinished(), 'project download')
        click('#exportPdf')
        wait(lambda: len(downloads) == 2 and downloads[1].isFinished(), 'PDF download')
        assert not page.errors, page.errors
        (OUT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Captured {len(manifest)} fresh screenshots: {OUT}')
    finally:
        view.close(); page.deleteLater(); app.processEvents()
        server.shutdown(); server.server_close(); server.renderer.shutdown(wait=True); thread.join()


if __name__ == '__main__':
    main()
