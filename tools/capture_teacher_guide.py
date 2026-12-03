"""Capture high-DPI teacher-guide screenshots in an isolated test browser."""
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


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / 'docs/teacher-guide/assets'
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    profile = QWebEngineProfile()
    view = QWebEngineView()
    page = Page(profile, view)
    view.setPage(page)
    view.resize(1440, 1000)
    view.show()
    server = create_server('127.0.0.1', 0, workers=1)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def wait(condition):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            app.processEvents()
            if condition():
                return
            QTest.qWait(40)
        raise AssertionError('Capture timed out: ' + str(page.errors))

    def js(code):
        result = []
        page.runJavaScript(f'JSON.stringify({{value:({code})}})', 0, lambda value: result.append(value))
        wait(lambda: bool(result))
        return json.loads(result[0] or '{}').get('value')

    def capture(name, selector=None):
        js("document.querySelector('.sidebar-scroll').scrollTop=0")
        if selector:
            js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block:'center',inline:'nearest'}})")
        QTest.qWait(250)
        image = view.grab()
        if selector:
            bounds = js(f"(() => {{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return [r.x,r.y,r.width,r.height]}})()")
            ratio = image.devicePixelRatio()
            image = image.copy(*[round(v * ratio) for v in bounds])
        image.save(str(output / name))

    def click(selector, dx=None, dy=None):
        js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block:'center'}})")
        QTest.qWait(80)
        bounds = js(f"(() => {{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return [r.x,r.y,r.width,r.height]}})()")
        QTest.mouseClick(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, QPoint(round(bounds[0] + (bounds[2]/2 if dx is None else dx)), round(bounds[1] + (bounds[3]/2 if dy is None else dy))))
        QTest.qWait(120)

    try:
        view.load(QUrl(f'http://paper-test.local:{server.server_port}/'))
        wait(lambda: js("!!document.querySelector('#status') && document.querySelector('#status').textContent.includes('道主观题')"))
        wait(lambda: js("Array.from(document.querySelectorAll('.paper-background')).every(img=>img.complete && img.naturalWidth>0)"))
        js("document.querySelector('#exportWord').style.display='none'")
        capture('overview.png')
        capture('objective.png', '#objectivePanel')
        capture('subjective.png', '#subjectivePanel')
        qid = js("Array.from(document.querySelectorAll('.question-row')).at(-1).dataset.select")
        click(f'.question-row[data-select="{qid}"] .question-select')
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        page.chosen_file = str(root / 'build/web-smoke/sample.png')
        click('[data-action=image]')
        wait(lambda: js("!!document.querySelector('.image-hit')"))
        QTest.qWait(500)
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        wait(lambda: js("!!document.querySelector('.remove-image-button')"))
        capture('image-menu.png', '.action-card')
        assert not page.errors, page.errors
        print(output)
    finally:
        view.close()
        page.deleteLater()
        app.processEvents()
        server.shutdown()
        server.server_close()
        server.renderer.shutdown(wait=True)
        thread.join()


if __name__ == '__main__':
    main()
