"""Isolated offscreen browser smoke: python -m reference_workbench.smoke."""
from __future__ import annotations
import base64
import json
import os
import threading
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-gpu --no-proxy-server')
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from .server import create_server
from .bundle import validate_bundle


class Page(QWebEnginePage):
    chosen_file = ''
    def __init__(self, profile, view):
        super().__init__(profile, view)
        self.errors = []
    def chooseFiles(self, mode, old, accepted):
        return [self.chosen_file]
    def javaScriptConfirm(self, origin, message):
        return True
    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.errors.append(f'{source}:{line}: {message}')


def main():
    output = Path('build/reference-browser-smoke').resolve()
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    profile = QWebEngineProfile()
    view = QWebEngineView()
    page = Page(profile, view)
    view.setPage(page)
    view.resize(1400, 1000)
    view.show()
    server = create_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    downloads = []
    def download(item):
        path = output / f'download-{len(downloads)}{Path(item.downloadFileName()).suffix}'
        item.setDownloadDirectory(str(output))
        item.setDownloadFileName(path.name)
        downloads.append((item, path))
        item.accept()
    profile.downloadRequested.connect(download)
    def wait(condition, label, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if condition():
                return
            QTest.qWait(30)
        raise AssertionError(f'{label}: {page.errors}')
    def js(code):
        result = []
        page.runJavaScript(f'JSON.stringify({{value:({code})}})', 0, result.append)
        wait(lambda: bool(result), 'JS callback')
        return json.loads(result[0] or '{}').get('value')
    def click(selector):
        sel = json.dumps(selector)
        js(f'document.querySelector({sel}).scrollIntoView({{block:"center"}})')
        QTest.qWait(40)
        rect = js(f'(() => {{const r=document.querySelector({sel}).getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2];}})()')
        QTest.mouseClick(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, QPoint(round(rect[0]),round(rect[1])))
    def open_file(path, selector):
        page.chosen_file = str(path)
        click(selector)
    def text(selector, value):
        js(f'(() => {{const el=document.querySelector({json.dumps(selector)});el.value={json.dumps(value)};el.dispatchEvent(new Event("input",{{bubbles:true}}));}})()')
    try:
        loads=[]
        view.loadFinished.connect(loads.append)
        view.load(QUrl(f'http://127.0.0.1:{server.server_port}/'))
        wait(lambda: bool(loads), 'load')
        assert loads[-1]
        assert js('getComputedStyle(document.querySelector("#workspace")).display') == 'none'
        project={"schema_version":"1.0","revision":7,"course_name":"参考答案浏览器验收",
            "objective_sections":[{"kind":"single","score_per_question":2,"option_labels":["A","B"],"question_ids":["q1"]}],
            "subjective_questions":[{"id":"q2","kind":"calculation","score":5}]}
        source=output/'source.jypaper'
        source.write_text(json.dumps(project,ensure_ascii=False),encoding='utf-8')
        original=source.read_bytes()
        open_file(source, 'label:has(#projectFile)')
        wait(lambda: js('document.querySelectorAll(".question-button").length')==2,'project import')
        assert js('getComputedStyle(document.querySelector("#subjectiveEditor")).display')=='none'
        click('#optionChoices label:first-child')
        click('#confirmed')
        click('.question-button:last-child')
        text('#answerText','F = ma，计算结果为 12 N。')
        click('#addRubric')
        text('.rubric-row input[type=number]','5')
        text('.rubric-row input:not([type=number])','公式、代入和结果正确')
        image=QImage(600,300,QImage.Format_RGB32)
        image.fill(QColor('#e8f1fb'))
        image_path=output/'answer.png'
        image.save(str(image_path))
        open_file(image_path,'label:has(#answerImages)')
        wait(lambda: js('document.querySelectorAll(".asset-card").length')==1,'image import')
        wait(lambda: js('document.querySelector("#cropImage").naturalWidth')==600,'image decode')
        # Send actual pointer events through the editor's crop handler.
        js('''(() => {
          const handle=document.querySelector('#cropBox span'),r=handle.getBoundingClientRect();
          handle.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:r.x,clientY:r.y}));
          window.dispatchEvent(new PointerEvent('pointermove',{clientX:r.x-120,clientY:r.y-60}));
          window.dispatchEvent(new PointerEvent('pointerup'));
        })()''')
        assert js('answerFor(selectedId).assets[0].crop.w') < 1
        click('#confirmed')
        assert js('answerFor(selectedId).teacher_confirmed')
        text('#answerText','F = ma，计算结果为 12 N。已复核。')
        assert not js('answerFor(selectedId).teacher_confirmed')
        click('#confirmed')
        click('#saveSession')
        wait(lambda: len(downloads)==1 and downloads[0][0].isFinished(),'session download')
        saved=downloads[0][1]
        session=json.loads(saved.read_text(encoding='utf-8'))
        assert session['answers']['q2']['assets'][0]['crop']['w']<1
        # Clear state through importing a different document, then reopen downloaded file.
        open_file(source,'label:has(#openSession)')
        wait(lambda: js('answerFor("q2").assets.length')==0,'new session')
        open_file(saved,'label:has(#openSession)')
        wait(lambda: js('answerFor("q2").assets.length')==1,'restored image')
        click('.question-button:last-child')
        assert js('answerFor("q2").text')==session['answers']['q2']['text']
        assert js('answerFor("q2").assets[0].crop')==session['answers']['q2']['assets'][0]['crop']
        broken=output/'invalid.jyref'
        broken.write_text('{"format":"bad"}',encoding='utf-8')
        open_file(broken,'label:has(#openSession)')
        wait(lambda: '无法打开' in js('document.querySelector("#status").textContent'),'bad file rejected')
        assert js('answerFor("q2").assets.length')==1
        click('#exportPackage')
        wait(lambda: len(downloads)==2 and downloads[1][0].isFinished(),'bundle download')
        manifest=validate_bundle(downloads[1][1])
        assert manifest['validation']['warnings']==[]
        assert manifest['questions'][1]['answer']['assets'][0]['crop']==session['answers']['q2']['assets'][0]['crop']
        assert source.read_bytes()==original
        assert not page.errors, page.errors
        view.grab().save(str(output/'workbench.png'))
        print(json.dumps({'passed':True,'checks':['visibility','file chooser','objective answer','text','rubric','image upload',
            'crop','confirmation invalidation','session save/reopen','corrupt session rejection','bundle download/hash check','original unchanged'],
            'screenshot':str(output/'workbench.png')},ensure_ascii=False))
    finally:
        js('dirty=false')
        server.shutdown();server.server_close();thread.join(timeout=5)
        view.close();page.deleteLater()
        QTest.qWait(100)
        profile.deleteLater()
        QTest.qWait(100)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
