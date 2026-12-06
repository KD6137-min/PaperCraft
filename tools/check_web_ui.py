"""Run the online editor in a fresh Chromium/QtWebEngine test window.

Uses the existing PySide6 dependency, without any personal browser profile.
Run: python -m tools.check_web_ui
Outputs screenshots and downloaded test files under build/web-smoke/.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "cocoa" if sys.platform == "darwin" else "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", '--disable-gpu --no-proxy-server --host-resolver-rules="MAP paper-test.local 127.0.0.1"')

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from web.server import create_server
from app.model.project import Project
from app import APP_VERSION

OUTPUT = Path(os.environ.get("PAPER_TEST_OUTPUT", Path(__file__).resolve().parents[1] / "build" / "web-smoke")).resolve()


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
    storage_probe=QWebEngineScript()
    storage_probe.setInjectionPoint(QWebEngineScript.DocumentCreation)
    storage_probe.setWorldId(QWebEngineScript.MainWorld)
    storage_probe.setSourceCode("""
      window.__draftStorageAccess=[];
      const open=IDBFactory.prototype.open;
      IDBFactory.prototype.open=function(...args){window.__draftStorageAccess.push(['indexedDB',...args]);return open.apply(this,args);};
      const write=Storage.prototype.setItem;
      Storage.prototype.setItem=function(key,value){if(/draft|refresh-draft/i.test(key))window.__draftStorageAccess.push(['storage',key]);return write.call(this,key,value);};
    """)
    page.scripts().insert(storage_probe)
    loads = []
    view.loadFinished.connect(lambda ok: loads.append(ok))
    view.resize(1440, 1000)
    view.show()
    target_url = os.environ.get("PAPER_TEST_URL")
    server = None
    if not target_url:
        server = create_server("127.0.0.1", 0, app_installer=os.environ.get("PAPER_TEST_APP_INSTALLER"), macos_package=os.environ.get("PAPER_TEST_MACOS_PACKAGE"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        target_url = f"http://paper-test.local:{server.server_port}/"
    downloads = []
    app_downloads = []

    def download_requested(item):
        if item.downloadFileName().endswith(('.zip','.exe','.dmg')):
            # Confirm a real native attachment, without downloading the entire installer each run.
            app_downloads.append({'name': item.downloadFileName(), 'url': item.url().toString(), 'size': item.totalBytes()})
            item.cancel()
            return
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
        menu = js(f"document.querySelector({json.dumps(selector)})?.closest('[role=menu]')?.id")
        if menu and js(f"document.getElementById({json.dumps(menu)}).hidden"):
            js(f"document.querySelector('[aria-controls={menu}]').click()")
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
        if js("!!document.querySelector('.fill-action-card')"):
            assert js("!document.querySelector('.action-card [data-action=image],.action-card [data-action=left],.action-card [data-action=right],.action-card [data-action=prev],.action-card [data-action=next]')")
            assert js("Array.from(document.querySelectorAll('.action-card [data-action]')).some(e=>e.dataset.action==='blank-add')")
            return
        assert js("!document.querySelector('.action-card details,.action-card summary,.question-settings')")
        assert js("Array.from(document.querySelectorAll('.action-card [data-qfield]')).map(e=>e.dataset.qfield).join(',')") == "score,hint"
        assert js("!document.querySelector('.action-card').textContent.includes('题高')")
        assert js("document.querySelector('[data-qfield=hint]').getBoundingClientRect().height > 0")
        assert js("!document.querySelector('.close-card,[data-card-label],[data-action=up],[data-action=down]')")
        assert js("(() => {const score=document.querySelector('.card-score').getBoundingClientRect(),prev=document.querySelector('.nav-prev').getBoundingClientRect(),left=document.querySelector('.nav-left').getBoundingClientRect();return score.right <= prev.left && Math.abs(score.top-prev.top)<1 && Math.abs(score.left-left.left)<1})()")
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
        view.load(QUrl(target_url))
        wait_for(lambda: bool(loads), "initial document load")
        wait_for(lambda: js("!!document.querySelector('#status')"), "document")
        wait_for(ready, "initial preview")
        wait_for(lambda:js("document.querySelector('#onboarding')?.dataset.stepId==='welcome'"),'browser first-use welcome')
        screenshot('browser-welcome.png')
        tour_steps=[]
        for _ in range(25):
            if not js("!!document.querySelector('#onboarding')"):break
            step=js("document.querySelector('#onboarding').dataset.stepId");tour_steps.append(step)
            if step in ('question-menu','fill'):screenshot('browser-tour-'+step+'.png')
            if js("document.querySelector('#onboarding').dataset.awaiting==='true'"):
                if js("!document.querySelector('#tourSelect').hidden"):
                    js("(()=>{const e=document.querySelector('#tourSelect');e.value='short';e.dispatchEvent(new Event('change',{bubbles:true}));})()")
                elif js("!document.querySelector('#tourChoices').hidden"):click('#tourChoices button')
                else:click('#tourHotspot')
            else:click('#tourNext')
        wait_for(lambda:not js("!!document.querySelector('#onboarding')"),'browser tour completed')
        assert {'objective','insert-position','insert-side','insert-kind','insert-add','pick-question','question-menu','resize','fill','layout'}.issubset(set(tour_steps)),tour_steps
        assert js("localStorage.getItem('papercraft.onboarding.v1')")=='seen'
        assert not js("document.title.includes('*')")
        assert js("document.querySelectorAll('.question-row').length")==9
        click('#webFileMenu');screenshot('browser-file-menu.png')
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape)
        wait_for(lambda:js("document.querySelector('#webFileItems').hidden"), "Escape closes file menu")
        assert js("document.activeElement.id")=='webFileMenu'
        js("(()=>{const e=document.querySelector('[data-field=course_name]');e.value='网页撤销验收';e.dispatchEvent(new Event('input',{bubbles:true}));e.blur();})()")
        wait_render();click('#webUndo');wait_render()
        assert js("document.querySelector('[data-field=course_name]').value")==''
        assert not js("document.querySelector('#webRedo').disabled")
        click('#webRedo');wait_render()
        assert js("document.querySelector('[data-field=course_name]').value")=='网页撤销验收'
        QTest.keyClick(view.focusProxy(),Qt.Key_Z,Qt.ControlModifier);wait_render()
        assert js("document.querySelector('[data-field=course_name]').value")==''
        click('#webStartTour');wait_for(lambda:js("!!document.querySelector('#onboarding')"),'help restarts browser guide');click('#tourSkip')
        wait_for(lambda:not js("document.querySelector('#exportPdf').disabled"),'toolbar enabled after tour')
        screenshot('browser-desktop-parity.png')
        # Toolbar stays within the viewport on laptops and compact browser windows.
        original_size=view.size()
        try:
            for width in (1280, 800, 600, 390):
                view.resize(width,900);QTest.qWait(150)
                assert js("(() => {const a=document.querySelector('#webToolbar').getBoundingClientRect(),b=document.querySelector('#webRedo').getBoundingClientRect();return a.left>=0 && b.right<=innerWidth && b.top>=a.top && b.bottom<=a.bottom})()"),width
                screenshot(f'browser-toolbar-{width}.png')
        finally:
            view.resize(original_size);QTest.qWait(150)
        click('#webFileMenu')
        QTest.keyClick(view.focusProxy(),Qt.Key_Down)
        wait_for(lambda:js("document.activeElement.id==='newProject'"),'file menu keyboard focus')
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape)
        wait_for(lambda:js("document.querySelector('#webFileItems').hidden"),'keyboard menu dismissal')
        click('[data-command="about"]')
        wait_for(lambda:js("document.querySelector('#webAboutVersion').textContent") == "版本 "+APP_VERSION,'web version shown')
        click('#webAboutDialog button')
        wait_for(lambda:not js("document.querySelector('#exportPdf').disabled"),'toolbar enabled after about')
        assert js("getComputedStyle(document.querySelector('#recoverDraft')).display")=='none'
        assert js("!document.querySelector('#webFileItems [data-command=recoverDraft]')")
        assert js("!document.querySelector('#webFileItems [data-command=saveAs]')")
        assert js("document.querySelector('#saveProject').textContent.includes('保存项目')")
        assert js("window.__draftStorageAccess")==[]
        assert js("getComputedStyle(document.querySelector('#retryDraft')).display")=='none'
        assert js("!document.querySelector('#downloadApp').hidden")
        assert js("document.querySelector('.brand #downloadApp').textContent.includes('下载客户端')")
        assert js("document.querySelector('#clientDownloadDialog a[href$=\".dmg\"]').download") == "答题卡生成器-macOS-arm64.dmg"
        sidebar_width = js("document.documentElement.style.getPropertyValue('--sidebar-width')")
        try:
            for width in (240, 360, 380, 640):
                js(f"document.documentElement.style.setProperty('--sidebar-width','{width}px')")
                assert js("(() => {const a=document.querySelector('#downloadApp').getBoundingClientRect(), b=document.querySelector('.brand').getBoundingClientRect(), title=document.querySelector('.brand-name').getBoundingClientRect();return a.width>60 && a.right<=b.right+1 && a.left>=title.right && Math.abs(a.top+a.height/2-b.top-b.height/2)<1})()"), width
                screenshot(f'app-download-{width}.png')
        finally:
            js(f"document.documentElement.style.setProperty('--sidebar-width',{json.dumps(sidebar_width)})")
        if os.environ.get('PAPER_TEST_APP_DOWNLOAD') == '1':
            click('#downloadApp')
            wait_for(lambda: js("document.querySelector('#clientDownloadDialog').open"), 'client download dialog')
            screenshot('client-download-dialog.png')
            click('#clientDownloadDialog a[href$=".dmg"]')
            wait_for(lambda: bool(app_downloads), 'native macOS disk image download', 40)
            # Qt may append " (1)" when the user's Downloads folder already
            # contains the DMG; the server URL and attachment remain the same.
            assert re.fullmatch(r'答题卡生成器-macOS-arm64(?: \([1-9][0-9]*\))?\.dmg',
                                app_downloads[0]['name']), app_downloads
            assert app_downloads[0]['url'].endswith('/answer-card/downloads/answer-card-macos-arm64.dmg')
            assert app_downloads[0]['size'] > 0, app_downloads
            assert page.url().toString() == target_url
            (OUTPUT / 'app-download.json').write_text(json.dumps(app_downloads, ensure_ascii=False, indent=2), encoding='utf-8')
            click('#clientDownloadDialog form button')
            if os.environ.get('PAPER_TEST_DOWNLOAD_ONLY') == '1':
                assert not page.errors, page.errors
                print('PASS: macOS DMG download dialog and native attachment', flush=True)
                return
        assert js("!document.querySelector('#exportWord')")
        assert js("!document.querySelector('[data-nested=\"student_id.digits\"]')")
        assert js("!document.querySelector('.basic-info').textContent.includes('学号位数')")
        assert js("document.querySelector('[data-field=school_name]').closest('label').textContent") == '答题卡抬头'
        assert js("document.querySelector('[data-field=school_name]').value") == '中国民用航空飞行学院答题卡'
        assert js("!document.body.textContent.includes('试卷')")
        assert js("document.querySelector('[data-field=course_name]').value") == ""
        assert js("Array.from(document.querySelectorAll('.major-number')).map(e=>e.textContent).join('|')") == "二、填空|三、简答"
        assert js("document.querySelector('.sidebar').getBoundingClientRect().width") == 380
        scroll = js("(() => {const e=document.querySelector('.sidebar-scroll');return {width:e.offsetWidth,height:e.clientHeight,gutter:e.offsetWidth-e.clientWidth,overflow:e.scrollHeight>e.clientHeight}})()")
        assert scroll['gutter'] >= 6 and scroll['overflow'], scroll
        assert js("getComputedStyle(document.querySelector('.sidebar-scroll')).scrollbarWidth") != 'none'
        click('.sidebar-scroll', scroll['width'] - scroll['gutter']/2, scroll['height'] - 20)
        QTest.qWait(400)
        assert js("document.querySelector('.sidebar-scroll').scrollTop > 0"), 'visible scrollbar track must scroll the menu'
        assert js("document.querySelector('.sidebar-footer').getBoundingClientRect().bottom <= innerHeight")
        screenshot('sidebar-scrollbar.png')
        js("document.querySelector('.sidebar-scroll').scrollTop=0")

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
        # Local HTTP deliberately exercises the fallback; cloud HTTPS must be secure.
        assert js("window.isSecureContext") is target_url.startswith("https://")
        assert js("document.querySelectorAll('.zoom-controls button').length") == 2
        assert js("document.querySelector('.workspace').getBoundingClientRect().top") == js("document.querySelector('#webToolbar').getBoundingClientRect().height")
        assert js("!document.querySelector('.topbar,.workspace-toolbar,#selectedPanel')")
        assert js("document.querySelector('#webToolbar').contains(document.querySelector('#exportPdf'))")
        view.resize(1440,650)
        QTest.qWait(100)
        assert js("getComputedStyle(document.querySelector('.sidebar-scroll'),'::-webkit-scrollbar').display") != 'none'
        js("document.querySelector('.sidebar-scroll').focus()")
        QTest.keyClick(view.focusProxy(),Qt.Key_End)
        wait_for(lambda:js("document.querySelector('.sidebar-scroll').scrollTop>0"),'sidebar keyboard scroll with visible scrollbar')
        QTest.keyClick(view.focusProxy(),Qt.Key_Home)
        wait_for(lambda:js("document.querySelector('.sidebar-scroll').scrollTop===0"),'sidebar keyboard return to top')
        view.resize(1440,1000)
        QTest.qWait(100)
        assert js("Math.abs(document.querySelector('.paper-page').clientWidth - (document.querySelector('#canvasScroll').clientWidth - 24)) < 2")
        assert js("document.querySelectorAll('.paper-page').length") == 3
        assert js("document.querySelector('.brand strong').textContent") == '答题卡生成器'
        assert js('document.title').endswith(' — 答题卡生成器')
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
        assert js("document.querySelector('[data-card-number]').textContent.startsWith('三.4')")
        assert_question_card()
        assert js("(() => {const a=document.querySelector('[data-action=prev]').getBoundingClientRect(),b=document.querySelector('[data-action=image]').getBoundingClientRect(),c=document.querySelector('[data-action=next]').getBoundingClientRect(),d=document.querySelector('[data-action=delete]').getBoundingClientRect();return b.left>a.left && Math.abs(b.top-a.top)<1 && d.left>c.left && Math.abs(d.top-c.top)<1})()")
        assert js("!document.querySelector('[data-action=extend],.extend-button')")
        screenshot('menu-actions.png')
        QTest.keyClick(view.focusProxy(), Qt.Key_Escape)
        wait_for(lambda: js("!document.querySelector('.action-card')"), "Escape closes question menu")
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
        assert js("document.querySelectorAll('.remote-pad button svg').length") == 6
        choose(f'[data-question-score="{qid}"]', '20.5')
        assert js("document.querySelector('[data-qfield=score]').value") == '20.5'
        choose('[data-qfield=score]', '21.5')
        js("(() => {const input=document.querySelector('[data-qfield=hint]');input.focus();input.value='请写出解题思路';input.dispatchEvent(new Event('input',{bubbles:true}));})()")
        wait_render()
        assert js("document.querySelector('[data-qfield=hint]').value") == '请写出解题思路'
        assert js("document.querySelector('[data-qfield=score]').value") == '21.5'
        screenshot('question-popup.png')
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
        QTest.keyClick(view.focusProxy(), Qt.Key_Escape)
        wait_for(lambda: js("!document.querySelector('.action-card')"), "Escape closes question menu")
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
        assert js("document.querySelector('.action-card [data-card-number]').textContent.startsWith('三.1')")
        assert_question_card()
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

        # Tiled movement replaces fixed-height previous-page tails.
        click('#newProject'); wait_render()
        ids=js("Array.from(document.querySelectorAll('.question-row')).slice(5).map(e=>e.dataset.select)")
        first,second,third,fourth=ids
        open_question_menu(second)
        click('.action-card [data-action=right]'); wait_render()
        first_tail=f'.hit-block[data-id="{first}"][data-continuation][data-page="2"]'
        assert js(f"!!document.querySelector({json.dumps(first_tail)})")
        assert js(f"document.querySelector({json.dumps(first_tail)}).title") == '（续第1题）'
        assert js(f"Math.abs(parseFloat(document.querySelector('.hit-block[data-id=\"{second}\"]').style.height)-parseFloat(document.querySelector('.hit-block[data-id=\"{third}\"]').style.height))<.001")
        screenshot('tiled-second-right.png')

        click('#newProject'); wait_render()
        ids=js("Array.from(document.querySelectorAll('.question-row')).slice(5).map(e=>e.dataset.select)")
        first,second,third,fourth=ids
        open_question_menu(fourth)
        click('.action-card [data-action=prev]'); wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 2
        assert not js(f"!!document.querySelector('.hit-block[data-id=\"{fourth}\"][data-continuation]')")
        assert js(f"Math.abs(parseFloat(document.querySelector('.hit-block[data-id=\"{third}\"]').style.height)-parseFloat(document.querySelector('.hit-block[data-id=\"{fourth}\"]').style.height))<.001")
        choose('[data-field=exam_duration_min]','130')
        assert js("document.querySelectorAll('.paper-page').length") == 2
        screenshot('tiled-previous-page.png')
        count=len(downloads); click('#saveProject')
        wait_for(lambda:len(downloads)>count and downloads[-1][0].isFinished(),'tiled project saved')
        saved=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
        assert saved['web_tiling']['end']['page']==2
        page.chosen_file=str(downloads[-1][1]);click('#openProject');wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 2

        def drag_mm(selector,mm,cancel=False):
            pos=point(selector)
            scale=js(f"(() => {{const p=document.querySelector({json.dumps(selector)}).closest('.paper-page');return p.clientHeight/Number(p.dataset.height);}})()")
            QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
            QTest.mouseMove(view.focusProxy(),pos+QPoint(0,round(mm*scale)),100)
            if cancel:
                QTest.keyClick(view.focusProxy(),Qt.Key_Escape)
            QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(0,round(mm*scale)))
            wait_render()

        click('#newProject');wait_render()
        ids=js("Array.from(document.querySelectorAll('.question-row')).slice(5).map(e=>e.dataset.select)")
        first,second,third,fourth=ids
        # A section heading must not displace the first short question's top hit area.
        click(f'.question-row[data-select="{first}"]')
        top_first=f'.start-edge-hit[data-start="{first}"]'
        assert js(f"(() => {{const b=document.querySelector('.hit-block[data-id=\"{first}\"]').getBoundingClientRect();const h=document.elementFromPoint(b.x+b.width/2,b.y);return h?.matches('.start-edge-hit[data-start=\"{first}\"]');}})()"), 'visible top edge must be draggable, not the section heading'
        def first_top():
            return js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.top)")
        original_top=first_top()
        drag_mm(top_first,12,cancel=True);assert first_top()==original_top
        drag_mm(top_first,12);assert first_top()>original_top+2
        drag_mm(top_first,-12);assert abs(first_top()-original_top)<.1
        # Default fill rows are already at minimum height, so upward travel must stop.
        drag_mm(top_first,-30);assert abs(first_top()-original_top)<.1
        lower=f'.tiled-boundary-hit[data-above="{second}"][data-below="{third}"]'
        drag_mm(lower,-70,cancel=True)
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{third}\"]').style.left)>40")
        drag_mm(lower,-70)
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{third}\"]').style.left)<40")
        assert js(f"!!document.querySelector('.hit-block[data-id=\"{third}\"][data-continuation]')")
        screenshot('tiled-shared-edge.png')
        # Leave only nine mm: this must snap back rather than create a tiny start.
        top=f'.start-edge-hit[data-start="{third}"]'
        drag_mm(top,61)
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{third}\"]').style.left)>40")
        assert not js(f"!!document.querySelector('.hit-block[data-id=\"{third}\"][data-continuation]')")

        click('#newProject');wait_render()
        first=js("document.querySelectorAll('.question-row')[5].dataset.select")
        open_question_menu(first);click('.action-card [data-action=next]');wait_render()
        heights=js("Array.from(document.querySelectorAll('.question-row')).slice(0,5).map(e=>parseFloat(document.querySelector('.hit-block[data-id=\"'+e.dataset.select+'\"]').style.height))")
        assert max(heights)-min(heights)<.001
        screenshot('tiled-fill-group.png')

        # All continuation pieces can be retracted; score edits and reload keep the end.
        click('#newProject');wait_render()
        fourth=js("document.querySelectorAll('.question-row')[8].dataset.select")
        click('#addPage');wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 4
        assert js(f"document.querySelectorAll('.hit-block[data-id=\"{fourth}\"][data-continuation]').length") == 3
        selector=f'.paper-page:last-child .continuation-end-hit[data-continuation-id="{fourth}"]:last-child'
        # Each piece has its own handle; choose rightmost then the remaining left.
        selector=f'.paper-page:last-child .continuation-end-hit[data-continuation-id="{fourth}"]'
        js(f"document.querySelectorAll({json.dumps(selector)}).item(1).dataset.testLast='true'")
        drag_mm('[data-test-last=true]',-219)
        assert js("document.querySelectorAll('.paper-page').length") == 4
        drag_mm(selector,-219)
        assert js("document.querySelectorAll('.paper-page').length") == 3
        choose('[data-field=exam_duration_min]','125')
        assert js("document.querySelectorAll('.paper-page').length") == 3
        screenshot('tiled-retracted-last-page.png')
        count=len(downloads);click('#saveProject')
        wait_for(lambda:len(downloads)>count and downloads[-1][0].isFinished(),'retracted project saved')
        page.chosen_file=str(downloads[-1][1]);click('#openProject');wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 3
        click('#autoLayout');click('#confirmAutoLayout');wait_render()
        assert js("document.querySelectorAll('.paper-page').length") == 3
        # Fill-specific menu, integer scores, per-blank selection and real pointer drags.
        click('#newProject');wait_render()
        fill_ids=js("Array.from(document.querySelectorAll('.fill-question-row')).map(e=>e.dataset.select)")
        first,second=fill_ids[:2]
        open_question_menu(first)
        assert js("document.querySelector('[data-action=fill-up]').disabled")
        assert js("document.querySelector('[data-action=blank-delete]').disabled")
        choose('[data-qfield=score]','5')
        click('[data-action=blank-add]');wait_render()
        click('[data-action=blank-add]');wait_render()
        def blank_scores():
            return js(f"Array.from(document.querySelectorAll('.question-row[data-select=\"{first}\"] [data-blank-score]')).map(e=>Number(e.value))")
        assert blank_scores()==[2,2,1]
        blank_ids=js(f"Array.from(document.querySelectorAll('.blank-hit[data-id=\"{first}\"]')).map(e=>e.dataset.blank)")
        third_blank=f'.blank-hit[data-id="{first}"][data-blank="{blank_ids[2]}"]'
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape);QTest.qWait(80)
        click(third_blank)
        assert js("document.querySelector('[data-card-blank]').textContent")=='第3空'
        click('[data-action=blank-break]');wait_render()
        assert js(f"parseFloat(document.querySelector({json.dumps(third_blank)}).style.top)>parseFloat(document.querySelector('.blank-hit[data-id=\"{first}\"]').style.top)")
        assert js("document.querySelector('[data-action=blank-break] span').textContent")=='取消此处换行'
        screenshot('fill-menu-multiple-blanks.png')
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape);QTest.qWait(80)
        def width_of_blank():
            return js(f"parseFloat(document.querySelector({json.dumps(third_blank)}).style.width)")
        old_width=width_of_blank()
        edge=third_blank+' .blank-right'
        pos=point(edge)
        scale=js(f"document.querySelector({json.dumps(third_blank)}).closest('.paper-page').clientWidth/364")
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(-round(12*scale),0),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(-round(12*scale),0))
        wait_render()
        assert width_of_blank()<old_width-2
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape);QTest.qWait(80)
        old_left=js(f"parseFloat(document.querySelector({json.dumps(third_blank)}).style.left)")
        pos=point(third_blank+' .blank-left')
        QTest.mousePress(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos)
        QTest.mouseMove(view.focusProxy(),pos+QPoint(round(5*scale),0),100)
        QTest.mouseRelease(view.focusProxy(),Qt.LeftButton,Qt.NoModifier,pos+QPoint(round(5*scale),0))
        wait_render()
        assert js(f"parseFloat(document.querySelector({json.dumps(third_blank)}).style.left)")>old_left+1
        # Cancel after resizing: the selected blank must actually return, not just relabel.
        click(third_blank)
        click('[data-action=blank-break]');wait_render()
        def blank_tops():
            return js(f"Array.from(document.querySelectorAll('.blank-hit[data-id=\"{first}\"]')).map(el=>parseFloat(el.style.top))")
        assert len(set(blank_tops()))==1
        assert js("document.querySelector('[data-action=blank-break] span').textContent")=='移到下一行'
        screenshot('fill-cancel-break.png')
        # Repeat the user's second-blank sequence, keeping all later blanks in order.
        second_blank=f'.blank-hit[data-id="{first}"][data-blank="{blank_ids[1]}"]'
        click(second_blank);click('[data-action=blank-break]');wait_render()
        tops=blank_tops();assert tops[0]<tops[1] and tops[1]==tops[2]
        assert js("document.querySelector('[data-action=blank-break] span').textContent")=='取消此处换行'
        click('[data-action=blank-break]');wait_render()
        assert len(set(blank_tops()))==1
        click(third_blank);click('[data-action=blank-break]');wait_render()
        choose(f'[data-blank-score="{blank_ids[2]}"]','4')
        assert blank_scores()==[2,2,4]
        assert js(f"document.querySelector('[data-question-score=\"{first}\"]').value")=='8'
        open_question_menu(first)
        QTest.keyClick(view.focusProxy(),Qt.Key_Escape);QTest.qWait(80)
        boundary=f'.boundary-hit[data-above="{first}"][data-below="{second}"]'
        old_height=js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.height)")
        drag_mm(boundary,5)
        new_height=js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.height)")
        assert new_height>old_height+1
        open_question_menu(first)
        click('[data-action=fill-down]');wait_render()
        assert js("document.querySelectorAll('.fill-question-row')[1].dataset.select")==first
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.height)")==new_height
        count=len(downloads);click('#saveProject')
        wait_for(lambda:len(downloads)>count and downloads[-1][0].isFinished(),'multi-blank saved')
        stored=json.loads(downloads[-1][1].read_text(encoding='utf-8'))
        stored_q=next(q for q in stored['subjective_questions'] if q['id']==first)
        assert stored_q['fill_height_mm']>14
        assert stored_q['fill_blanks'][2]['break_before']
        assert stored_q['fill_blanks'][2]['width_mm'] is not None
        page.chosen_file=str(downloads[-1][1]);click('#openProject');wait_render()
        assert blank_scores()==[2,2,4]
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.height)")==new_height
        click('#autoLayout')
        assert js("!document.querySelector('#autoLayoutConfirm').hidden")
        assert js("document.querySelector('#autoLayoutConfirm').textContent.includes('覆盖已手动调整')")
        screenshot('auto-layout-confirm.png')
        click('#cancelAutoLayout')
        assert js(f"parseFloat(document.querySelector('.hit-block[data-id=\"{first}\"]').style.height)")==new_height
        click('#autoLayout');click('#confirmAutoLayout');wait_render()
        assert blank_scores()==[2,2,4]
        # Cancel/confirm removal is per blank, without removing the question.
        click(third_blank)
        click('[data-action=blank-delete]')
        click('[data-action=delete-cancel]')
        assert len(blank_scores())==3
        click('[data-action=blank-delete]');click('[data-action=delete-confirm]');wait_render()
        assert blank_scores()==[4,4]
        assert js("document.querySelectorAll('.question-row').length")==9
        screenshot('fill-edited-layout.png')
        choose(f'[data-question-score="{first}"]','1')
        assert blank_scores()==[1,0]
        assert js(f"document.querySelector('.question-row[data-select=\"{first}\"] .blank-score-warning').textContent.includes('0分空')")
        if server is not None:
            # Network errors keep only the in-memory design; no browser draft database.
            js("(()=>{window.__realFetch=window.fetch; window.fetch=(url,...args)=>String(url).endsWith('/api/render')?Promise.reject(new Error('test-offline')):window.__realFetch(url,...args);})()")
            js("(()=>{const e=document.querySelector('[data-field=course_name]');e.value='断网手动保存验收';e.dispatchEvent(new Event('input',{bubbles:true}));})()")
            wait_for(lambda:js("!document.querySelector('#retryPreview').hidden"),'failed preview notice')
            QTest.qWait(900)
            assert js("document.querySelector('[data-field=course_name]').value")=='断网手动保存验收'
            assert js("window.__draftStorageAccess")==[]
            count=len(downloads);click('#saveProject')
            wait_for(lambda:len(downloads)>count and downloads[-1][0].isFinished(),'offline manual project download')
            saved_path=downloads[-1][1]
            assert json.loads(saved_path.read_text(encoding='utf-8'))['course_name']=='断网手动保存验收'
            js("window.fetch=window.__realFetch");click('#retryPreview');wait_render()
            # A cancelled update preserves edits; a confirmed update starts fresh, not from a draft.
            js("(()=>{const e=document.querySelector('[data-field=course_name]');e.value='未保存更新验收';e.dispatchEvent(new Event('input',{bubbles:true}));})()")
            wait_render();page.confirm_result=False
            js("(()=>{document.querySelector('#applyWebUpdate').hidden=false;document.querySelector('#applyWebUpdate').click();})()")
            assert js("document.querySelector('[data-field=course_name]').value")=='未保存更新验收'
            assert js("document.title.includes('*')")
            assert js("window.__draftStorageAccess")==[]
            page.confirm_result=True
            js("document.querySelector('#applyWebUpdate').click()")
            QTest.qWait(1200)
            wait_for(lambda:js("document.querySelector('[data-field=course_name]')?.value==='' && !document.querySelector('.shell').inert"),'explicit refresh starts fresh without draft recovery')
            assert js("window.__draftStorageAccess")==[]
            page.chosen_file=str(saved_path);click('#openProject');wait_render()
            assert js("document.querySelector('[data-field=course_name]').value")=='断网手动保存验收'
            screenshot('web-manual-save-no-drafts.png')
        if os.environ.get('PAPER_TEST_LARGE_IMAGE_SAMPLES'):
            samples=Path(os.environ['PAPER_TEST_LARGE_IMAGE_SAMPLES'])
            records=json.loads((samples/'图片信息.json').read_text(encoding='utf-8'))
            qid=js("Array.from(document.querySelectorAll('.question-row')).find(e=>!e.classList.contains('fill-question-row')).dataset.select")
            open_question_menu(qid);page.chosen_file=str(samples/records[0]['file']);click('[data-action=image]');wait_render()
            wait_for(lambda:js("!!document.querySelector('.stem-visual img') && document.querySelector('.stem-visual img').naturalWidth>0"),'web image above old 6MB limit')
            assert js("!document.querySelector('#retryPreview').hidden")==False
            open_question_menu(qid);page.chosen_file=str(samples/records[1]['file']);click('[data-action=image]')
            wait_for(lambda:js("document.querySelector('#toast').textContent.includes('10 MB')"),'web rejects above 10MB')
            assert js("!!document.querySelector('.stem-visual img')")
            screenshot('web-10mb-image-limit.png')
        assert not page.errors,page.errors
        print('PASS: editor, images, scores, save/PDF, tiled moves, fill-group distribution, shared-edge drag/cancel, dynamic snapping, multiple continuations and terminal-page retraction',flush=True)
        print(f'Artifacts: {OUTPUT}',flush=True)
    except Exception:
        view.grab().save(str(OUTPUT / 'failure.png'))
        raise
    finally:
        view.close()
        page.deleteLater()
        app.processEvents()
        if server is not None:
            server.shutdown()
            server.server_close()
            server.renderer.shutdown(wait=True)
            thread.join()


if __name__ == "__main__":
    main()
