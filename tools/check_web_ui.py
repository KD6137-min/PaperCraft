"""Run the online editor in a fresh Chromium/QtWebEngine test window.

Uses the existing PySide6 dependency, without any personal browser profile.
Run: python -m tools.check_web_ui
Outputs screenshots and downloaded test files under build/web-smoke/.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", '--disable-gpu --no-proxy-server --host-resolver-rules="MAP paper-test.local 127.0.0.1"')

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from web.server import create_server
from app.model.project import Project

OUTPUT = Path(__file__).resolve().parents[1] / "build" / "web-smoke"


class Page(QWebEnginePage):
    chosen_file = ""
    confirm_result = True

    def __init__(self, profile, parent):
        super().__init__(profile, parent)
        self.errors = []

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.errors.append(f"{source}:{line}: {message}")

    def chooseFiles(self, mode, old_files, accepted):
        return [self.chosen_file]

    def javaScriptConfirm(self, origin, message):
        return self.confirm_result


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    profile = QWebEngineProfile()  # Off the record; never touches user profiles.
    view = QWebEngineView()
    page = Page(profile, view)
    view.setPage(page)
    loads = []
    view.loadFinished.connect(lambda ok: loads.append(ok))
    view.resize(1440, 1000)
    view.show()
    server = create_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    downloads = []

    def download_requested(item):
        name = f"download-{len(downloads)}{Path(item.downloadFileName()).suffix}"
        item.setDownloadDirectory(str(OUTPUT))
        item.setDownloadFileName(name)
        downloads.append((item, OUTPUT / name))
        item.accept()
    profile.downloadRequested.connect(download_requested)

    def wait_for(condition, message, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if condition():
                return
            QTest.qWait(30)
        raise AssertionError(f"Timeout: {message}; console={page.errors}")

    def js(code):
        result = []
        # Explicit JSON avoids QVariant conversion differences in Qt versions.
        page.runJavaScript(f"JSON.stringify({{value:({code})}})", 0, lambda value: result.append(value))
        wait_for(lambda: bool(result), "JavaScript response", 15)
        return json.loads(result[0] or "{}").get("value")

    def ready():
        return js("!document.querySelector('.shell').inert && document.querySelector('#status').textContent.includes('道主观题') && Array.from(document.querySelectorAll('.paper-background')).every(img=>img.complete && img.naturalWidth>0)")

    def point(selector, dx=None, dy=None):
        if selector.startswith('.question-row') and ' ' not in selector:
            selector += ' .question-select'
        encoded = json.dumps(selector)
        js(f"document.querySelector({encoded}).scrollIntoView({{block:'center',inline:'center'}})")
        QTest.qWait(60)
        rect = json.loads(js(f"JSON.stringify((() => {{const r=document.querySelector({encoded}).getBoundingClientRect();return {{x:r.x,y:r.y,w:r.width,h:r.height}};}})())"))
        return QPoint(round(rect["x"] + (dx if dx is not None else rect["w"] / 2)), round(rect["y"] + (dy if dy is not None else rect["h"] / 2)))

    def click(selector, dx=None, dy=None):
        QTest.mouseClick(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, point(selector, dx, dy))
        QTest.qWait(40)

    def wait_render():
        # Edits are intentionally debounced by the UI.
        QTest.qWait(450)
        wait_for(ready, "updated preview")
        assert js("""(() => {
            const objective = Array.from(document.querySelectorAll('.objective-item')).reduce((sum, row) =>
                sum + Number(row.querySelector('[data-property=count]').value) * Number(row.querySelector('[data-property=score]').value), 0);
            const subjective = Array.from(document.querySelectorAll('[data-question-score]')).reduce((sum, el) => sum + Number(el.value), 0);
            return Number(document.querySelector('#objectiveScoreTotal').textContent) === Number(objective.toFixed(6))
                && Number(document.querySelector('#subjectiveScoreTotal').textContent) === Number(subjective.toFixed(6));
        })()"""), 'section scores must match the current question lists'


    def assert_question_card():
        assert js("!document.querySelector('.action-card details,.action-card summary,.question-settings')")
        assert js("Array.from(document.querySelectorAll('.action-card [data-qfield]')).map(e=>e.dataset.qfield).join(',')") == "score,hint"
        assert js("!document.querySelector('.action-card').textContent.includes('题高')")
        assert js("document.querySelector('[data-qfield=hint]').getBoundingClientRect().height > 0")
        assert js("(() => {const score=document.querySelector('.card-heading [data-qfield=score]').getBoundingClientRect(),close=document.querySelector('.close-card').getBoundingClientRect();return score.right <= close.left && Math.abs((score.top+score.bottom-close.top-close.bottom)/2)<1})()")
        assert js("document.querySelector('.upload-button span').textContent") == "上传题图"
        assert js("document.querySelector('.upload-button').title") == "上传题图"
        assert js("document.querySelector('.upload-button').getAttribute('aria-label')") == "上传题图"
        assert js("getComputedStyle(document.querySelector('.upload-button')).backgroundColor !== getComputedStyle(document.querySelector('.nav-prev')).backgroundColor")

    def open_question_menu(qid):
        click(f'.question-row[data-select="{qid}"]')
        assert js("!document.querySelector('.action-card')")
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        assert js("!!document.querySelector('.action-card')")
        assert_question_card()

    def screenshot(name):
        QTest.qWait(300)  # Wait for Chromium's compositor after DOM updates.
        view.grab().save(str(OUTPUT / name))

    def choose(selector, value):
        js(f"(() => {{const e=document.querySelector({json.dumps(selector)});e.value={json.dumps(value)};e.dispatchEvent(new Event('change',{{bubbles:true}}));}})()")
        wait_render()

    def drag(source_selector, target_selector, after=False, group=False):
        # Exercise Chromium's actual HTML drag/drop handlers with a DataTransfer.
        js(f"(() => {{const source=document.querySelector({json.dumps(source_selector)}), target=document.querySelector({json.dumps(target_selector)}); const data=new DataTransfer(); const r=target.getBoundingClientRect(); const event={{bubbles:true,cancelable:true,dataTransfer:data,clientX:r.left+r.width*0.2,clientY:r.top+r.height*{0.8 if after else 0.2}}};source.dispatchEvent(new DragEvent('dragstart',event));target.dispatchEvent(new DragEvent('dragover',event));target.dispatchEvent(new DragEvent('drop',event));source.dispatchEvent(new DragEvent('dragend',event));}})()")
        wait_render()

    def image_geometry():
        return json.loads(js("JSON.stringify((() => {const e=document.querySelector('.image-hit');const s=document.querySelector('#canvasScroll');return {x:parseFloat(e.style.left),y:parseFloat(e.style.top),w:parseFloat(e.style.width),h:parseFloat(e.style.height),scrollX:s.scrollLeft,scrollY:s.scrollTop};})())"))

    try:
        view.load(QUrl(f"http://paper-test.local:{server.server_port}/"))
        wait_for(lambda: bool(loads), "initial document load")
        wait_for(lambda: js("!!document.querySelector('#status')"), "document")
        wait_for(ready, "initial preview")
        assert js("!document.querySelector('#exportWord')")
        assert js("document.querySelector('[data-field=school_name]').closest('label').textContent") == '答题卡抬头'
        assert js("document.querySelector('[data-field=school_name]').value") == '中国民用航空飞行学院答题卡'
        assert js("!document.body.textContent.includes('试卷')")
        assert js("document.querySelector('[data-field=course_name]').value") == ""
        assert js("Array.from(document.querySelectorAll('.major-number')).map(e=>e.textContent).join('|')") == "二、填空|三、简答"
        assert js("document.querySelector('.sidebar').getBoundingClientRect().width") == 380
        assert js("(() => {const a=document.querySelector('.insertion-position').getBoundingClientRect(),b=document.querySelector('#addQuestion').getBoundingClientRect();return Math.abs((a.top+a.bottom-b.top-b.bottom)/2)<1})()")
        assert js("document.querySelector('#objectiveScoreTotal').textContent") == '30'
        assert js("document.querySelector('#subjectiveScoreTotal').textContent") == '70'
        for panel in ('objectivePanel', 'subjectivePanel'):
            assert js(f"document.querySelector('#{panel}').lastElementChild.classList.contains('section-score-total')")
        choose('[data-objective=single][data-property=count]', '21')
        assert js("document.querySelector('#objectiveScoreTotal').textContent") == '31.5'
        choose('[data-objective=single][data-property=score]', '2')
        assert js("document.querySelector('#objectiveScoreTotal').textContent") == '42'
        choose('[data-objective=single][data-property=count]', '20')
        choose('[data-objective=single][data-property=score]', '1.5')
        assert js("document.querySelector('.chip-number').textContent") == '1.'
        assert js("!document.querySelector('.chip-score').textContent.includes('（') && !document.querySelector('.chip-score').textContent.includes('）')")
        assert js("parseFloat(getComputedStyle(document.querySelector('.chip-number')).fontSize) > parseFloat(getComputedStyle(document.querySelector('[data-question-score]')).fontSize)")
        assert js("getComputedStyle(document.querySelector('.chip-number')).fontWeight") == '700'
        assert js("getComputedStyle(document.querySelector('.chip-score')).backgroundColor") == 'rgba(0, 0, 0, 0)'
        assert js("getComputedStyle(document.querySelector('[data-question-score]')).backgroundColor") == 'rgb(255, 255, 255)'
        assert js("document.querySelector('[data-question-score]').nextElementSibling.matches('.chip-score-unit')")
        assert js("document.querySelector('.chip-score-unit').textContent") == '分'
        assert js("document.querySelector('.chip-score-unit').getBoundingClientRect().left > document.querySelector('[data-question-score]').getBoundingClientRect().right")
        first_score = '[data-question-score]'
        click(first_score)
        assert js("getComputedStyle(document.querySelector('.chip-score')).backgroundColor") == 'rgba(0, 0, 0, 0)'
        assert js("getComputedStyle(document.querySelector('[data-question-score]')).backgroundColor") == 'rgb(255, 255, 255)'
        QTest.keyClick(view.focusProxy(), Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(view.focusProxy(), '3.5')
        QTest.keyClick(view.focusProxy(), Qt.Key_Return)
        wait_render()
        assert js("document.querySelector('#subjectiveScoreTotal').textContent") == '71.5'
        assert js("!document.querySelector('.action-card')")
        click(first_score)
        QTest.keyClick(view.focusProxy(), Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(view.focusProxy(), '99')
        QTest.keyClick(view.focusProxy(), Qt.Key_Escape)
        assert js("document.querySelector('[data-question-score]').value") == '3.5'
        choose(first_score, '')
        assert js("document.querySelector('[data-question-score]').value") == '3.5'
        choose(first_score, '0')
        assert js("document.querySelector('#subjectiveScoreTotal').textContent") == '68'
        choose(first_score, '2')
        # Preview completion must preserve a draft that has not been committed.
        js("(() => {const course=document.querySelector('[data-field=course_name]');course.dispatchEvent(new Event('input',{bubbles:true}));const input=document.querySelector('[data-question-score]');input.focus();input.value='17.5';})()")
        QTest.qWait(650); wait_for(ready, 'preview while typing a score')
        assert js("document.activeElement.matches('[data-question-score]') && document.activeElement.value === '17.5'")
        assert js("document.querySelector('#subjectiveScoreTotal').textContent") == '70'
        js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
        assert js("document.querySelector('[data-question-score]').value") == '2'
        for value, expected_total, action in [('4.5', '72.5', "document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))"), ('5.5', '73.5', 'document.activeElement.blur()')]:
            js(f"(() => {{document.querySelector('[data-field=course_name]').dispatchEvent(new Event('input',{{bubbles:true}}));const input=document.querySelector('[data-question-score]');input.focus();input.value='{value}';}})()")
            QTest.qWait(650); wait_for(ready, 'preview preserves score before commit')
            js(action); wait_render()
            assert js("document.querySelector('#subjectiveScoreTotal').textContent") == expected_total
            choose(first_score, '2')
        screenshot('initial-defaults.png')
        assert js("window.isSecureContext") is False
        assert js("document.querySelectorAll('.zoom-controls button').length") == 2
        assert js("document.querySelector('.workspace').getBoundingClientRect().top") == 0
        assert js("!document.querySelector('.topbar,.workspace-toolbar,#selectedPanel')")
        assert js("document.querySelector('.sidebar').contains(document.querySelector('#exportPdf'))")
        view.resize(1440,650)
        QTest.qWait(100)
        assert js("getComputedStyle(document.querySelector('.sidebar-scroll'),'::-webkit-scrollbar').display") == 'none'
        js("document.querySelector('.sidebar-scroll').focus()")
        QTest.keyClick(view.focusProxy(),Qt.Key_End)
        wait_for(lambda:js("document.querySelector('.sidebar-scroll').scrollTop>0"),'sidebar keyboard scroll without scrollbar')
        QTest.keyClick(view.focusProxy(),Qt.Key_Home)
        wait_for(lambda:js("document.querySelector('.sidebar-scroll').scrollTop===0"),'sidebar keyboard return to top')
        view.resize(1440,1000)
        QTest.qWait(100)
        assert js("Math.abs(document.querySelector('.paper-page').clientWidth - (document.querySelector('#canvasScroll').clientWidth - 24)) < 2")
        assert js("document.querySelectorAll('.paper-page').length") == 3
        assert js("document.querySelector('.brand strong').textContent") == '答题卡生成器'
        assert js('document.title') == '答题卡生成器'
        assert js("document.querySelector('meta[name=description]').content.includes('供学生作答的空白答题卡生成器')")
        assert js("document.querySelector('[data-field=exam_duration_min]').value") == '120'
        assert js("document.querySelector('[data-field=target_total_score]').value") == '100'
        assert js("(() => {const button=document.querySelector('.remove-type').getBoundingClientRect();const icon=document.querySelector('.remove-type svg').getBoundingClientRect();return Math.abs((button.left+button.right-icon.left-icon.right)/2)<1 && Math.abs((button.top+button.bottom-icon.top-icon.bottom)/2)<1})()")
        assert js("(() => {const row=document.querySelector('.objective-item');const elements=[row.querySelector('.objective-title'),...row.querySelectorAll('input'),row.querySelector('.remove-type')];const centers=elements.map(e=>{const r=e.getBoundingClientRect();return (r.top+r.bottom)/2});return Math.max(...centers)-Math.min(...centers)<1})()")
        assert js("getComputedStyle(document.querySelector('.major-row + .major-row')).borderTopWidth") == '1px'
        assert js("document.querySelector('.paper-background').src.startsWith('data:image/svg+xml;base64,')")
        assert js("document.querySelectorAll('.hit-block[data-continuation]').length") == 1
        click('.hit-block[data-continuation]', 10, 10)
        assert js("document.querySelectorAll('.hit-block.selected').length") == 2
        assert js("document.querySelector('[data-card-label]').textContent.startsWith('三.4')")
        assert_question_card()
        assert js("(() => {const a=document.querySelector('[data-action=prev]').getBoundingClientRect(),b=document.querySelector('[data-action=image]').getBoundingClientRect(),c=document.querySelector('[data-action=next]').getBoundingClientRect(),d=document.querySelector('[data-action=delete]').getBoundingClientRect();return b.left>a.left && Math.abs(b.top-a.top)<1 && d.left>c.left && Math.abs(d.top-c.top)<1})()")
        assert js("!document.querySelector('[data-action=extend],.extend-button')")
        screenshot('menu-actions.png')
        click('.close-card')
        sidebar_before=js("document.querySelector('.sidebar').getBoundingClientRect().width")
        page_before=js("document.querySelector('.paper-page').getBoundingClientRect().width")
        pos=point("#sidebarResize")
        QTest.mousePress(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos)
        QTest.mouseMove(view.focusProxy(), pos+QPoint(80,0), 100)
        QTest.mouseRelease(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos+QPoint(80,0))
        QTest.qWait(100)
        assert js("document.querySelector('.sidebar').getBoundingClientRect().width") == sidebar_before+80
        assert abs(js("document.querySelector('.paper-page').getBoundingClientRect().width") - (page_before-80)) < 2
        prior_loads=len(loads)
        view.reload()
        wait_for(lambda: len(loads)>prior_loads,"reloaded document")
        wait_for(ready,"reload after sidebar resize")
        assert js("document.querySelector('.sidebar').getBoundingClientRect().width") == sidebar_before+80
        screenshot("initial.png")
        fit_width=js("document.querySelector('.paper-page').getBoundingClientRect().width")
        for _ in range(4):
            click("#zoomIn")
        assert abs(js("document.querySelector('.paper-page').getBoundingClientRect().width")-fit_width*2)<2
        screenshot("vector-200-percent.png")
        for _ in range(4):
            click("#zoomOut")
        assert abs(js("document.querySelector('.paper-page').getBoundingClientRect().width")-fit_width)<2
        js("(() => {const e=document.querySelector('#newQuestionKind');e.value='short';e.dispatchEvent(new Event('change',{bubbles:true}));})()")
        assert js("document.querySelector('.position-switch').dataset.position") == 'after'
        assert js("document.querySelector('[data-insert-position=after]').getAttribute('aria-pressed')") == 'true'
        assert js("document.querySelectorAll('.question-row').length") == 9
        click('#addQuestion')
        wait_render()
        assert js("document.querySelectorAll('.question-row').length") == 10
        js("(() => {const course=document.querySelector('[data-field=course_name]');course.value='浏览器验收课程';course.dispatchEvent(new Event('input',{bubbles:true}));})()")
        wait_render()
        # Select the fourth short-answer question, then upload through the real file dialog.
        rows = json.loads(js("JSON.stringify(Array.from(document.querySelectorAll('.question-row')).map(e => ({id:e.dataset.select,text:e.getAttribute('aria-label')})))"))
        qid = next(row["id"] for row in rows if row["text"].startswith("三.4"))
        open_question_menu(qid)
        assert js("document.querySelectorAll('.remote-pad button svg').length") == 8
        choose(f'[data-question-score="{qid}"]', '20.5')
        assert js("document.querySelector('[data-qfield=score]').value") == '20.5'
        choose('[data-qfield=score]', '21.5')
        js("(() => {const input=document.querySelector('[data-qfield=hint]');input.focus();input.value='请写出解题思路';input.dispatchEvent(new Event('input',{bubbles:true}));})()")
        wait_render()
        assert js("document.querySelector('[data-qfield=hint]').value") == '请写出解题思路'
        assert js("document.querySelector('[data-qfield=score]').value") == '21.5'
        screenshot('question-popup.png')
        click('.action-card [data-action="up"]')
        wait_render()
        assert js(f"document.querySelector('.question-row[data-select=\"{qid}\"]').getAttribute('aria-label').startsWith('三.3')")
        click('.action-card [data-action="down"]')
        wait_render()
        assert js(f"document.querySelector('.question-row[data-select=\"{qid}\"]').getAttribute('aria-label').startsWith('三.4')")
        image = QImage(500, 160, QImage.Format_RGB32)
        image.fill(QColor("#d4f0df"))
        painter = QPainter(image)
        painter.setPen(QColor("#1c5145"))
        painter.drawText(image.rect(), Qt.AlignCenter, "f(x) = x² + 2x + 1")
        painter.end()
        sample = OUTPUT / "sample.png"
        image.save(str(sample))
        page.chosen_file = str(sample)
        click('[data-action="image"]')
        wait_for(lambda: js("!!document.querySelector('.image-hit')"), "uploaded image")
        wait_render()
        pos = point(".image-hit")
        before = image_geometry()
        QTest.mousePress(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos)
        QTest.mouseMove(view.focusProxy(), pos + QPoint(35, 35), 100)
        QTest.mouseRelease(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos + QPoint(35, 35))
        wait_render()
        after = image_geometry()
        assert after["x"] > before["x"] and after["y"] > before["y"], (before, after)
        assert (after["scrollX"], after["scrollY"]) == (before["scrollX"], before["scrollY"])
        pos = point(".image-handle.se")
        before = image_geometry()
        QTest.mousePress(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos)
        QTest.mouseMove(view.focusProxy(), pos + QPoint(25, 8), 100)
        QTest.mouseRelease(view.focusProxy(), Qt.LeftButton, Qt.NoModifier, pos + QPoint(25, 8))
        wait_render()
        after = image_geometry()
        assert after["w"] > before["w"]
        assert abs(after["w"] / after["h"] - before["w"] / before["h"]) < .0001
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        assert js("!!document.querySelector('.action-card')")
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        assert js("!document.querySelector('.action-card')")
        click(f'.hit-block[data-id="{qid}"]', 5, 8)
        assert js("!!document.querySelector('.action-card')")
        assert js("document.querySelector('.action-card').getBoundingClientRect().right <= innerWidth")
        screenshot("remote-menu.png")
        click('.action-card [data-action="right"]')
        wait_render()
        click("#saveProject")
        wait_for(lambda: len(downloads) == 1 and downloads[0][0].isFinished(), "project download")
        saved = json.loads(downloads[0][1].read_text(encoding="utf-8"))
        saved_question = next(q for q in saved["subjective_questions"] if q["id"] == qid)
        assert saved_question["stem_image"]["rect"][2] > 70
        assert saved_question["slot_column"] == "R"
        assert saved_question['score'] == 21.5
        assert saved_question['hint'] == '请写出解题思路'
        click("#exportPdf")
        wait_for(lambda: len(downloads) == 2 and downloads[1][0].isFinished(), "PDF download")
        assert downloads[1][1].read_bytes().startswith(b"%PDF")
        wait_render()
        click("#newProject")
        wait_render()
        assert js("document.querySelector('[data-field=course_name]').value") == ""
        assert js("Array.from(document.querySelectorAll('.major-number')).map(e=>e.textContent).join('|')") == "二、填空|三、简答"
        assert js("document.querySelectorAll('.question-row').length") == 9
        page.chosen_file = str(downloads[0][1])
        click("#openProject")
        wait_render()
        assert js("document.querySelector('[data-field=course_name]').value") == "浏览器验收课程"
        open_question_menu(qid)
        assert js("document.querySelector('[data-qfield=score]').value") == '21.5'
        assert js("document.querySelector('[data-qfield=hint]').value") == '请写出解题思路'
        # Image deletion is prominent, cancellable and never removes the question.
        assert js("document.querySelector('.remove-image-button').getBoundingClientRect().bottom <= document.querySelector('.remote-pad').getBoundingClientRect().top")
        screenshot('remove-image-menu.png')
        page.confirm_result = False
        click('.remove-image-button')
        assert js("!!document.querySelector('.image-hit')")
        page.confirm_result = True
        click('.remove-image-button'); wait_render()
        assert js("!document.querySelector('.image-hit,.stem-visual,.remove-image-button,[data-image-width]')")
        assert js("document.querySelectorAll('.question-row').length") == 10
        assert js("document.querySelector('[data-qfield=score]').value") == '21.5'
        assert js("document.querySelector('[data-qfield=hint]').value") == '请写出解题思路'
        download_count = len(downloads)
        click('#saveProject')
        wait_for(lambda: len(downloads)>download_count and downloads[-1][0].isFinished(), 'image removal saved')
        cleared_path = downloads[-1][1]
        cleared = json.loads(cleared_path.read_text(encoding='utf-8'))
        assert cleared['subjective_questions'] == [
            {**q, 'stem_image': None} if q['id'] == qid else q for q in saved['subjective_questions']]
        assert cleared['objective_sections'] == saved['objective_sections']
        page.chosen_file = str(cleared_path)
        click('#openProject'); wait_render()
        assert js("!document.querySelector('.image-hit,.stem-visual')")
        open_question_menu(qid)
        assert js("!document.querySelector('.remove-image-button')")
        # Re-upload remains available after removing an image and reopening the project.
        page.chosen_file = str(sample)
        click('[data-action=image]'); wait_render()
        wait_for(lambda: js("!!document.querySelector('.image-hit')"), 're-upload after removal')
        open_question_menu(qid)
        assert js("!!document.querySelector('.remove-image-button')")
        click('.close-card')
        assert js("document.querySelectorAll('.question-row').length") == 10
        width=js("document.querySelector('.paper-page').clientWidth")
        zoom_top=js("document.querySelector('.zoom-controls').getBoundingClientRect().top")
        click("#zoomIn")
        assert js("document.querySelector('.paper-page').clientWidth") > width
        click("#zoomOut")
        assert abs(js("document.querySelector('.paper-page').clientWidth") - width) < 2
        js("document.querySelector('#canvasScroll').scrollTop=200")
        assert js("document.querySelector('.zoom-controls').getBoundingClientRect().top") == zoom_top
        js("document.querySelector('#canvasScroll').scrollTop=0")
        screenshot("editor.png")
        first_id=js("document.querySelector('.question-row').dataset.select")
        open_question_menu(first_id)
        assert_question_card()
        assert js("document.querySelector('.delete-button').getBoundingClientRect().height > 0")
        page.confirm_result=False
        click('.delete-button')
        assert js("!document.querySelector('.delete-confirm').hidden")
        screenshot('delete-confirmation.png')
        click('[data-action=delete-cancel]')
        assert js("document.querySelectorAll('.question-row').length") == 10
        page.confirm_result=True
        click('.delete-button')
        click('[data-action=delete-confirm]')
        wait_render()
        assert js("document.querySelectorAll('.question-row').length") == 9
        assert js("!document.querySelector('.action-card')")
        assert js("document.querySelectorAll('.objective-item').length") == 1
        js("(() => {const e=document.querySelector('#addObjectiveKind');e.value='multi';e.dispatchEvent(new Event('change',{bubbles:true}));})()")
        wait_render()
        assert js("document.querySelectorAll('.objective-item').length") == 2
        assert js("document.querySelector('[data-objective=multi][data-property=count]').value") == "10"
        assert js("document.querySelector('[data-objective=multi][data-property=options]').value") == "5"
        assert js("Array.from(document.querySelector('.has-options').querySelectorAll('input')).map(e=>e.dataset.property).join(',')") == "count,options,score"
        # Keep score right edges and delete icons aligned at every sidebar width,
        # including both compact container-query layouts.
        original_sidebar_width = js("document.documentElement.style.getPropertyValue('--sidebar-width')")
        try:
            for width in (240, 320, 360, 440, 640):
                js(f"document.documentElement.style.setProperty('--sidebar-width','{width}px')")
                QTest.qWait(100)
                geometry = js("""(() => Array.from(document.querySelectorAll('.objective-item')).map(row => {
                    const score = row.querySelector('[data-property=score]').getBoundingClientRect();
                    const button = row.querySelector('.remove-type').getBoundingClientRect();
                    const icon = row.querySelector('.remove-type svg').getBoundingClientRect();
                    const fields = Array.from(row.children).map(e => e.getBoundingClientRect());
                    return {
                        scoreRight: score.right,
                        buttonCenter: (button.left + button.right) / 2,
                        iconCenter: (icon.left + icon.right) / 2,
                        fits: fields.every((r, i) => r.width > 0 && (!i || fields[i-1].right <= r.left))
                            && button.right <= row.getBoundingClientRect().right + 1
                    };
                }))()""")
                assert len(geometry) == 2, geometry
                for key in ('scoreRight', 'buttonCenter', 'iconCenter'):
                    assert abs(geometry[0][key] - geometry[1][key]) < 1, (width, key, geometry)
                assert all(row['fits'] and abs(row['buttonCenter'] - row['iconCenter']) < 1 for row in geometry), (width, geometry)
                if width in (240, 360):
                    js("document.querySelector('#objectiveFields').scrollIntoView({block:'center'})")
                    screenshot(f'objective-alignment-{width}.png')
        finally:
            js(f"document.documentElement.style.setProperty('--sidebar-width',{json.dumps(original_sidebar_width)})")
        js("(() => {const e=document.querySelector('[data-objective=multi][data-property=options]');e.value='6';e.dispatchEvent(new Event('change',{bubbles:true}));})()")
        wait_render()
        screenshot('objective-options.png')
        click('[data-remove-objective=multi]')
        wait_render()
        assert js("document.querySelectorAll('.objective-item').length") == 1
        anchor_id=js("document.querySelector('.question-row').dataset.select")
        click(f'.question-row[data-select="{anchor_id}"]')
        assert js("document.querySelectorAll('.hit-block.selected').length") == 1
        js("document.querySelector('#canvasScroll').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
        assert js("document.querySelectorAll('.hit-block.selected').length") == 0
        assert js("document.querySelectorAll('.question-row.active').length") == 0
        js("(() => {const e=document.querySelector('#newQuestionKind');e.value='short';e.dispatchEvent(new Event('change',{bubbles:true}));})()")
        assert js("document.querySelectorAll('.question-row').length") == 9
        click('#addQuestion')
        wait_render()
        assert js("document.querySelectorAll('.question-row').length") == 10
        assert js("document.querySelectorAll('.question-row')[1].getAttribute('aria-label').startsWith('三.1')")
        assert js("document.querySelectorAll('.question-row')[2].getAttribute('aria-label').startsWith('四.1')")
        assert js("!document.querySelector('.action-card')")
        open_question_menu(js("document.querySelector('.question-row.active').dataset.select"))
        assert js("document.querySelector('.action-card [data-card-label]').textContent.startsWith('三.1')")
        assert js("getComputedStyle(document.querySelector('.swap-down')).gridRowStart") == "3"
        assert js("!document.querySelector('.card-heading').textContent.includes('布局调整')")
        click('.delete-button')
        click('[data-action=delete-confirm]')
        wait_render()
        assert js("document.querySelectorAll('.question-row').length") == 9
        assert js("document.querySelectorAll('.question-row')[1].getAttribute('aria-label').startsWith('二.2')")
        assert js("!document.querySelector('[data-nested=\"layout_options.rows_per_line\"]')")
        assert js("document.querySelector('#addObjectiveKind option[value=\"\"]').hidden")
        assert js("document.querySelector('#newQuestionKind').options[0].textContent") == "题型"
        assert js("Array.from(document.querySelectorAll('.objective-field-name')).map(e=>e.textContent).join(',')") == "数量,分值"
        assert js("!document.querySelector('#questionList').textContent.includes('mm')")
        assert js("Array.from(document.querySelectorAll('.question-row b')).every(e=>e.scrollWidth<=e.clientWidth)")
        assert js("Array.from(document.querySelectorAll('.major-questions')).every(e=>e.scrollWidth<=e.clientWidth)")
        assert js("Array.from(document.querySelectorAll('.major-questions')).every(group=>{const rows=[...group.querySelectorAll('.question-row')].map(e=>e.getBoundingClientRect());return rows.every((r,i)=>Math.abs(r.width-group.clientWidth)<1 && (!i || r.top>=rows[i-1].bottom));})")
        assert js("document.querySelector('#addObjectiveKind option[value=single]').disabled")
        click('[data-remove-objective=single]')
        wait_render()
        assert js("document.querySelectorAll('.objective-item').length") == 0
        assert js("!document.querySelector('#addObjectiveKind option[value=single]').disabled")
        choose('#addObjectiveKind','single')
        assert js("document.querySelectorAll('.objective-item').length") == 1
        assert js("document.querySelector('[data-objective=single]').value") == "10"
        first=js("document.querySelector('.question-row').dataset.select")
        click(f'.question-row[data-select="{first}"]')
        click('.major-number')
        assert js("document.querySelector('.question-row.active').dataset.select") == first
        assert js("document.querySelector('.major-number').tagName") == 'SPAN'
        click('[data-insert-position=before]')
        assert js("document.querySelector('.position-switch').dataset.position") == 'before'
        assert js("document.querySelector('[data-insert-position=before]').getAttribute('aria-pressed')") == 'true'
        choose('#newQuestionKind','fill')
        assert js("document.querySelectorAll('.question-row').length") == 9
        click('#addQuestion'); wait_render()
        click('[data-insert-position=after]')
        assert js("document.querySelector('.position-switch').dataset.position") == 'after'
        assert js("document.querySelectorAll('.question-row')[1].dataset.select") == first
        new_first=js("document.querySelector('.question-row').dataset.select")
        assert js("document.querySelector('.question-row .chip-number').textContent") == "1."
        assert js("document.querySelector('.question-row [data-question-score]').value") == "2"
        assert js("document.querySelector('.major-number').textContent") == "二、填空"
        open_question_menu(new_first)
        assert js("!document.querySelector('.remote-center').textContent.includes('当前题目')")
        drag(f'[data-select="{first}"]',f'[data-select="{new_first}"]')
        assert js("document.querySelector('.question-row').dataset.select") == first
        assert js("document.querySelectorAll('.question-row')[1].dataset.select") == new_first
        # Drop below a row while staying on its left: ordering must use Y, not X.
        drag(f'[data-select="{first}"]',f'[data-select="{new_first}"]',after=True)
        assert js("document.querySelector('.question-row').dataset.select") == new_first
        drag(f'[data-select="{first}"]',f'[data-select="{new_first}"]')
        assert js("document.querySelector('.question-row').dataset.select") == first
        groups=js("Array.from(document.querySelectorAll('.major-number')).map(e=>e.dataset.majorStart)")
        drag(f'[data-major-start="{groups[1]}"]',f'[data-major-start="{groups[0]}"]',group=True)
        assert js("document.querySelector('.major-number').dataset.majorStart") == groups[1]
        screenshot('compact-sidebar.png')

        # Four.1 can move back to a previous page whose preceding question is
        # already in its right column. A full target page must keep the original.
        for too_tall in (False, True):
            fixture=Project.default().to_dict()
            fixture['subjective_questions']=[fixture['subjective_questions'][i] for i in (0,5,6)]
            fixture['subjective_questions'][1]['height_mm']=160 if too_tall else 47
            last=fixture['subjective_questions'][-1]
            last['kind']='short'; last['height_mm']=180 if too_tall else 45
            for question in fixture['subjective_questions']:
                question['slot_page']=1; question['slot_column']='R'
            last['slot_page']=2; last['slot_column']='L'
            fixture_path=OUTPUT/'previous-page.jypaper'
            fixture_path.write_text(json.dumps(fixture),encoding='utf-8')
            page.chosen_file=str(fixture_path)
            click('#openProject'); wait_render()
            moving_id=last['id']
            assert js(f"document.querySelector('.hit-block[data-id=\"{moving_id}\"]').dataset.page") == "2"
            open_question_menu(moving_id)
            assert js("document.querySelector('[data-card-label]').textContent.startsWith('四.1')")
            click('.action-card [data-action=prev]'); wait_render()
            assert js(f"document.querySelector('.hit-block[data-id=\"{moving_id}\"]').dataset.page") == ("2" if too_tall else "1")
            if too_tall:
                assert js("document.querySelector('#toast').textContent.includes('空间不足')")
                download_count=len(downloads)
                click('#saveProject')
                wait_for(lambda:len(downloads)>download_count and downloads[-1][0].isFinished(),'failed move keeps saved anchor')
                unchanged=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
                assert unchanged['subjective_questions'][-1]['slot_page']==2
                assert unchanged['subjective_questions'][-1]['slot_column']=='L'
        fixture=Project.default().to_dict()
        for index, question in enumerate(fixture['subjective_questions']):
            question['slot_page']=1 if index<=5 else 2
            question['slot_column']='R' if index<=5 else 'L'
        tall=fixture['subjective_questions'][6]
        tall['height_mm']=116
        fixture_path=OUTPUT/'tall-previous-page.jypaper'
        fixture_path.write_text(json.dumps(fixture),encoding='utf-8')
        page.chosen_file=str(fixture_path)
        click('#openProject'); wait_render()
        assert js(f"document.querySelector('.hit-block[data-id=\"{tall['id']}\"]').dataset.page") == '2'
        open_question_menu(tall['id'])
        click('.action-card [data-action=prev]'); wait_render()
        assert js(f"document.querySelector('.hit-block[data-id=\"{tall['id']}\"]:not([data-continuation])').dataset.page") == '1'
        assert js(f"document.querySelector('.hit-block[data-id=\"{tall['id']}\"][data-continuation]').dataset.page") == '2'
        click(f'.hit-block[data-id="{tall["id"]}"][data-continuation]',10,10)
        assert js(f"document.querySelectorAll('.hit-block[data-id=\"{tall['id']}\"].selected').length") == 2
        download_count=len(downloads)
        click('#saveProject')
        wait_for(lambda:len(downloads)>download_count and downloads[-1][0].isFinished(),'split question project saved')
        saved=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
        saved_tall=next(q for q in saved['subjective_questions'] if q['id']==tall['id'])
        assert saved_tall['height_mm']==116 and saved_tall['slot_page']==1
        assert saved_tall['web_continuation']['primary_height_mm']==50
        continuation=f'.hit-block[data-id="{tall["id"]}"][data-continuation]'
        assert js(f"document.querySelector({json.dumps(continuation)}).title") == '（续第2题）'
        assert js(f"document.querySelector({json.dumps(continuation)}).getAttribute('aria-label').endsWith('（续第2题）')")
        continuation_handle=f'.continuation-end-hit[data-continuation-id="{tall["id"]}"]'
        before_continuation=js(f"document.querySelector({json.dumps(continuation)}).getBoundingClientRect().height")
        pos=point(continuation_handle)
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,-20),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,-20))
        wait_render()
        assert js(f"document.querySelector({json.dumps(continuation)}).getBoundingClientRect().height")<before_continuation
        following_id=fixture['subjective_questions'][7]['id']
        following_selector=f'.hit-block[data-id="{following_id}"]:not([data-continuation])'
        following_top=js(f"parseFloat(document.querySelector({json.dumps(following_selector)}).style.top)")
        pos=point(continuation_handle)
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,35),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,35))
        wait_render()
        assert js(f"parseFloat(document.querySelector({json.dumps(following_selector)}).style.top)")>following_top
        click('#exportPdf')
        wait_for(lambda:len(downloads)>download_count+1 and downloads[-1][0].isFinished(),'split question PDF downloaded')
        import fitz
        with fitz.open(downloads[-1][1]) as pdf:
            assert len(pdf)==2
            assert sum(page.get_text().count('第2题（15分）') for page in pdf)==1
        fixture=Project.default().to_dict()
        fixture['subjective_questions']=fixture['subjective_questions'][5:8]
        fixture['layout_options']['fill_last_block']=False
        for question in fixture['subjective_questions']:
            question['height_mm']=60; question['slot_page']=1; question['slot_column']='R'
        fixture_path=OUTPUT/'boundary-drag.jypaper'
        fixture_path.write_text(json.dumps(fixture),encoding='utf-8')
        page.chosen_file=str(fixture_path)
        click('#openProject'); wait_render()
        a,b,c=[q['id'] for q in fixture['subjective_questions']]
        def block_height(qid):
            return js(f"document.querySelector('.hit-block[data-id=\"{qid}\"]').getBoundingClientRect().height")
        def block_top(qid):
            return js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{qid}\"]').style.top)")
        assert js("getComputedStyle(document.querySelector('.hit-block')).cursor") == 'default'
        click(f'.hit-block[data-id="{a}"]',5,8)
        assert js("getComputedStyle(document.querySelector('.action-card button')).cursor") == 'pointer'
        click('.close-card')
        handle=f'.boundary-hit[data-above="{a}"][data-below="{b}"]'
        pos=point(handle)
        QTest.mouseMove(view.focusProxy(),pos)
        assert js(f"getComputedStyle(document.elementFromPoint({pos.x()},{pos.y()})).cursor") == 'ns-resize'
        before_a,before_b=block_height(a),block_height(b)
        before_b_top=block_top(b)
        scroll_before=js("[document.querySelector('#canvasScroll').scrollLeft,document.querySelector('#canvasScroll').scrollTop]")
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        wait_for(lambda:js("!!document.querySelector('.boundary-guide')"),'boundary guide on pointer down',3)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,20),100)
        assert js("!!document.querySelector('.boundary-guide')"), js(f"({{hit:document.elementFromPoint({pos.x()},{pos.y()})?.outerHTML,toast:document.querySelector('#toast').textContent,errors:{json.dumps(page.errors)}}})")
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,20))
        wait_render()
        assert block_height(a)>before_a and block_height(b)==before_b
        assert block_top(b)>before_b_top
        assert js("[document.querySelector('#canvasScroll').scrollLeft,document.querySelector('#canvasScroll').scrollTop]") == scroll_before
        pos=point(handle)
        before_cancel=block_height(a)
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,15),100)
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,15))
        QTest.qWait(100)
        assert not js("!!document.querySelector('.boundary-guide')")
        assert block_height(a)==before_cancel
        pos=point(f'.boundary-hit[data-above="{c}"]')
        before_c=block_height(c)
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,-15),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,-15))
        wait_render()
        assert block_height(c)<before_c
        screenshot('header-spacing-and-boundaries.png')
        download_count=len(downloads)
        click('#saveProject')
        wait_for(lambda:len(downloads)>download_count and downloads[-1][0].isFinished(),'resized project download')
        resized=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
        assert resized['subjective_questions'][0]['height_mm']>60
        assert resized['subjective_questions'][1]['height_mm']==60
        assert resized['subjective_questions'][2]['height_mm']<60
        assert all('web_start_gap_mm' not in q for q in resized['subjective_questions'])
        assert js("!document.querySelector('[data-field=seal_line],[data-field=show_score_table],.advanced,.question-list-hint,.save-note')")
        total = float(js("document.querySelector('#scoreSummary .score-number').textContent"))
        for target, state in ((total+5, 'under'), (total-5, 'over'), (total, 'equal')):
            choose('[data-field=target_total_score]', str(target))
            assert js(f"!!document.querySelector('#scoreSummary .score-{state}')")
            expected_color = 'rgb(37, 128, 92)' if state == 'equal' else 'rgb(194, 70, 62)'
            assert js(f"getComputedStyle(document.querySelector('#scoreSummary .score-{state}')).color") == expected_color
            assert js("!document.querySelector('#issues').textContent.includes('目标总分')")
        screenshot('score-and-single-row-sidebar.png')
        old_pages = js("document.querySelectorAll('.paper-page').length")
        click('#addPage'); wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == old_pages + 1
        assert js("(() => {const r=document.querySelector('.paper-page:last-child').getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;})()")
        open_question_menu(c)
        click('.action-card [data-action=next]'); wait_render()
        assert js(f"document.querySelector('.hit-block[data-id=\"{c}\"]').dataset.page") == str(old_pages+1)
        assert js("document.querySelectorAll('.paper-page').length") == old_pages+1
        download_count=len(downloads)
        click('#saveProject')
        wait_for(lambda:len(downloads)>download_count and downloads[-1][0].isFinished(),'used blank page saved')
        with_page=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
        assert with_page['blank_pages']==0
        click('#exportPdf')
        wait_for(lambda:len(downloads)>download_count+1 and downloads[-1][0].isFinished(),'added page PDF')
        import fitz
        with fitz.open(downloads[-1][1]) as pdf:
            assert len(pdf)==old_pages+1
        cross_fixture=OUTPUT/'cross-column-edge-drag.jypaper'
        cross_fixture.write_text(json.dumps(resized),encoding='utf-8')
        page.chosen_file=str(cross_fixture)
        click('#openProject'); wait_render()
        pos=point(f'.boundary-hit[data-above="{c}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,100),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,100))
        wait_render()
        assert js(f"!!document.querySelector('.hit-block[data-id=\"{c}\"][data-continuation]')")
        assert not page.errors, page.errors
        adjacent_fixture=Project.default().to_dict()
        adjacent_fixture['subjective_questions']=adjacent_fixture['subjective_questions'][5:7]
        previous,current=[q['id'] for q in adjacent_fixture['subjective_questions']]
        adjacent_fixture['subjective_questions'][0].update(height_mm=50,slot_page=1,slot_column='R')
        adjacent_fixture['subjective_questions'][1].update(height_mm=50,slot_page=2,slot_column='L')
        adjacent_path=OUTPUT/'adjacent-questions.jypaper'
        adjacent_path.write_text(json.dumps(adjacent_fixture),encoding='utf-8')
        page.chosen_file=str(adjacent_path)
        click('#openProject'); wait_render()
        before=block_top(current)
        pos=point(f'.start-edge-hit[data-start="{current}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,60),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,60))
        wait_render()
        assert block_top(current)>before
        assert js(f"!!document.querySelector('.hit-block[data-id=\"{previous}\"][data-continuation]')")
        pos=point(f'.start-edge-hit[data-start="{current}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,-180),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,-180))
        wait_render()
        after=block_top(current)
        assert abs(after-before)<0.05,(before,after)
        assert not js(f"!!document.querySelector('.hit-block[data-id=\"{previous}\"][data-continuation]')")
        # Reproduce the reported default-paper sequence through actual clicks
        # and pointer drags, including the once-only automatic layout action.
        click('#newProject'); wait_render()
        assert js("document.querySelector('#autoLayout').textContent") == '自动排版'
        click('#autoLayout'); wait_render()
        ids=js("Array.from(document.querySelectorAll('.question-row')).map(e=>e.dataset.select)")
        third,fourth=ids[-2:]
        open_question_menu(fourth)
        click('.action-card [data-action=prev]'); wait_render()
        assert js(f"document.querySelector('.hit-block[data-id=\"{fourth}\"]:not([data-continuation])').dataset.page") == '2'
        assert js(f"!!document.querySelector('.hit-block[data-id=\"{fourth}\"][data-continuation]')")
        for action in ('left','right'):
            open_question_menu(third)
            click(f'.action-card [data-action={action}]'); wait_render()
            download_count=len(downloads)
            click('#saveProject')
            wait_for(lambda:len(downloads)>download_count and downloads[-1][0].isFinished(),'moved layout saved')
            moved_data=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
            from web.server import parse_project
            from web.layout import build_layout as build_web_layout
            moved_layout=build_web_layout(parse_project(moved_data))
            moved_third=moved_layout.question_layout(third)
            moved_fourth=moved_layout.question_layout(fourth)
            assert moved_third.column_id == f'p2-{"L" if action=="left" else "R"}'
            assert abs(moved_fourth.rect.bottom-moved_layout.pages[1].frame.column('R').rect.bottom)<.001
            if action=='right':
                assert abs(moved_third.rect.bottom-moved_fourth.rect.y)<.001
        def fourth_top():
            return js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{fourth}\"]:not([data-continuation])').style.top)")
        before=fourth_top()
        pos=point(f'.boundary-hit[data-above="{third}"][data-below="{fourth}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,-20),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,-20))
        wait_render()
        assert fourth_top()<before
        before=fourth_top()
        pos=point(f'.boundary-hit[data-above="{third}"][data-below="{fourth}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,12),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,12))
        wait_render()
        assert fourth_top()>before
        screenshot('shared-edge-after-previous-page.png')
        pos=point(f'.continuation-end-hit[data-continuation-id="{fourth}"]')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(0,-130),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,-130))
        wait_render()
        assert not js(f"!!document.querySelector('.hit-block[data-id=\"{fourth}\"][data-continuation]')")
        assert js("document.querySelectorAll('.paper-page').length") == 2
        before=fourth_top()
        choose('[data-field=exam_duration_min]','130')
        assert abs(fourth_top()-before)<.001
        assert js("document.querySelectorAll('.paper-page').length") == 2
        click('#autoLayout'); wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 3
        screenshot('one-time-auto-layout.png')
        assert not page.errors, page.errors
        print("PASS: vector preview/200% zoom, draggable sidebar, floating zoom, menu toggle, adjacent exchange, image drag/resize/removal, column move, project/PDF roundtrip, inline subjective scoring, objective editing and section scores, insertion and renumbering, previous-page split, continuation resize, upper/lower edge drag, cross-column continuation, boundary cancel and stable scroll", flush=True)
        print(f"Artifacts: {OUTPUT}", flush=True)
    finally:
        view.close()
        page.deleteLater()
        app.processEvents()
        server.shutdown()
        server.server_close()
        server.renderer.shutdown(wait=True)
        thread.join()


if __name__ == "__main__":
    main()
