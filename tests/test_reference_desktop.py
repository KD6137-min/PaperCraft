"""Native reference file boundary: atomic save, read-only project, binding and version separation."""
import hashlib
import os
import json
from types import SimpleNamespace

# Headless Chromium test processes only; production startup keeps the sandbox.
os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-gpu --no-sandbox --disable-dev-shm-usage')

from PySide6.QtWidgets import QMainWindow, QFileDialog, QMessageBox
from desktop.reference_files import ReferenceFiles


def test_native_reference_file_roundtrip_and_source_integrity(qapp, tmp_path, monkeypatch):
    paper = tmp_path / 'paper.jypaper'
    original = json.dumps({'schema_version': '1.0', 'objective_sections': [
        {'kind': 'single', 'question_ids': ['q1'], 'score_per_question': 2,
         'option_labels': ['A', 'B']}]}).encode()
    paper.write_bytes(original)
    target = tmp_path / 'answer.jyref'
    window = QMainWindow()
    window.service = SimpleNamespace(assets=None)
    window.choose_open_path = lambda: str(paper)
    files = ReferenceFiles(window)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(target), ''))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(target), ''))
    try:
        opened = files.openPaper()
        assert opened['sha256'] == hashlib.sha256(original).hexdigest()
        content = json.dumps({'format': 'papercraft-desktop-reference', 'schema_version': 2,
                              'project_sha256': opened['sha256'], 'answers': {}})
        saved = files.saveAnswer(content, False)
        assert saved['success'] and target.read_text() == content
        reloaded = files.openAnswer()
        assert reloaded['content'] == content and files.answer_path == target
        assert not files.acceptAnswer('not-the-token')
        assert files.acceptAnswer(reloaded['token'])
        assert files.answer_path == target
        assert files.saveAnswer(content, False)['success']
        assert paper.read_bytes() == original
        assert not files.saveAnswer(content.replace('desktop-reference', 'reference-session'), False).get('success')
        paper.write_bytes(original + b' ')
        assert '更改' in files.saveAnswer(content, False)['error']
        assert target.read_text() == content
        paper.write_bytes(original)
        files.answer_path = None
        monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: ('', ''))
        assert files.saveAnswer(content, False)['cancelled']
        legacy = tmp_path / 'legacy.jyref'
        legacy.write_text('{"format":"papercraft-reference-session","schema_version":1}', encoding='utf-8')
        legacy_before = legacy.read_bytes()
        monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(legacy), ''))
        assert '旧原型' in files.saveAnswer(content, True)['error']
        assert legacy.read_bytes() == legacy_before
    finally:
        window.close()


def test_reference_mode_in_real_desktop_window(qapp, qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from desktop.app import DesktopWindow
    from desktop.service import LocalService
    from desktop.storage_layout import StorageLayout

    paper = tmp_path / 'class.jypaper'
    paper.write_text(json.dumps({'schema_version': '1.0', 'course_name': 'Test paper',
        'objective_sections': [{'kind': 'single', 'question_ids': ['q1','q2'],
                                'score_per_question': 2, 'option_labels': ['A','B']}],
        'subjective_questions': [{'id': 'fill1', 'kind':'fill','score':3,
             'fill_blanks':[{'id':'blank1','score':1},{'id':'blank2','score':2}]},
            {'id':'short1','kind':'short','score':6},
            {'id':'short2','kind':'short','score':6},
            {'id':'english1','kind':'english_writing','score':15}]}), encoding='utf-8')
    original_paper = paper.read_bytes()
    target = tmp_path / 'answer.jyref'
    storage = StorageLayout.at(tmp_path / 'isolated').prepare()
    service = LocalService(draft_root=storage.drafts).start()
    window = None
    try:
        window = DesktopWindow(service, settings=QSettings(str(storage.preferences), QSettings.IniFormat),
                               storage=storage, reference_example=True)
        window.choose_open_path = lambda: str(paper)
        monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(target), ''))
        monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(target), ''))
        window.set_mode(True)
        window.show()
        def js(expr):
            values = []
            window.reference_page.runJavaScript(expr, 0, values.append)
            qtbot.waitUntil(lambda: bool(values), timeout=15000)
            return values[0]
        qtbot.waitUntil(lambda: js('typeof window.referenceDesktop') == 'object', timeout=15000)
        qtbot.waitUntil(lambda: '演示示例' in js("document.querySelector('#paperName').textContent"), timeout=15000)
        window.editor_commands.highlightTour('body')
        assert not window.tour_overlay.isVisible()
        window.set_mode(False)
        assert window.tour_overlay.isVisible()
        window.set_mode(True)
        assert not window.tour_overlay.isVisible()
        # The complete bundled example is accessible without native file dialogs.
        js("document.querySelector('#openExample').click()")
        qtbot.waitUntil(lambda: '演示示例' in js("document.querySelector('#paperName').textContent"), timeout=15000)
        assert js("document.querySelector('#groupInput').value") == 'ABBAB CDACD '
        assert js("document.querySelectorAll('#navigation button').length") == 7
        assert js("document.querySelectorAll('#navigation [data-objective-kind]').length") == 3
        assert json.loads(js('window.referenceDesktop.state()')) == {'dirty': False, 'busy': False}
        assert js("getComputedStyle(document.querySelector('header')).backgroundColor") == 'rgb(252, 253, 251)'
        qtbot.wait(650)
        window.grab().save(str(tmp_path / 'demo-objective.png'))
        js("document.querySelector('[data-question-id=demo-calculation]').click()")
        assert js("document.querySelectorAll('#rich img').length") == 1
        qtbot.wait(650)
        window.grab().save(str(tmp_path / 'demo-calculation.png'))
        window.resize(1000, 700)
        js("document.querySelector('[data-question-id=demo-fill]').click()")
        assert js("document.querySelectorAll('#blankRows textarea').length") == 9
        assert js("document.querySelector('#blankRows textarea').value") == 'H₂O'
        qtbot.wait(650)
        window.grab().save(str(tmp_path / 'demo-fill-compact.png'))
        assert js("JSON.stringify(document.documentElement.scrollWidth<=innerWidth)") == 'true'
        window.resize(1440, 950)
        js('window.referenceDesktop.openPaper()')
        qtbot.waitUntil(lambda: js('document.querySelector("#paperName").textContent') == 'class.jypaper', timeout=15000)
        assert js("document.querySelectorAll('#navigation [data-objective-kind=single]').length") == 1
        assert js("document.querySelectorAll('#navigation [data-question-id=q1],#navigation [data-question-id=q2]').length") == 0
        assert js("document.querySelectorAll('#navigation button').length") == 5
        assert '整组录入' in js("document.querySelector('#title').textContent")
        assert js("JSON.stringify(document.querySelector('#confirmed').parentElement.hidden)") == 'true'
        js("""(()=>{const input=document.querySelector('#groupInput');input.value='abcdc'.repeat(4)+'a';input.setSelectionRange(21,21);input.dispatchEvent(new Event('input'));})()""")
        assert js("document.querySelector('#groupInput').value") == 'ABCDC ABCDC ABCDC ABCDC A'
        assert js("document.querySelectorAll('#groupPreview .preview-row').length") == 2
        assert js("document.querySelectorAll('#groupPreview .preview-row:first-child span').length") == 4
        assert js("document.querySelector('#groupPreview .preview-row:first-child span').textContent") == '1-5\uFF1AABCDC'
        assert js("document.querySelector('#count').textContent") == '已填21/应填2'
        assert js("getComputedStyle(document.querySelector('#count')).position") == 'absolute'
        js("""(()=>{const input=document.querySelector('#groupInput');input.value='abcde';input.dispatchEvent(new Event('input'));input.dispatchEvent(new KeyboardEvent('keydown',{key:'Backspace',bubbles:true,cancelable:true}));})()""")
        assert js("document.querySelector('#groupInput').value") == 'ABCD'
        js("""(function(){const input=document.querySelector('#groupInput');input.value='aB';input.dispatchEvent(new Event('input'));document.querySelector('#navigation [data-question-id=fill1]').click();const blanks=document.querySelectorAll('#blankRows textarea');blanks[0].value='first';blanks[0].dispatchEvent(new Event('input'));blanks[3].value='second';blanks[3].dispatchEvent(new Event('input'));document.querySelector('#navigation [data-question-id=short1]').click();const rich=document.querySelector('#rich');rich.textContent='Before';rich.dispatchEvent(new Event('input'));return document.querySelector('#title').textContent;})()""")
        js("""(()=>{const root=document.querySelector('#rich'),url='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/vKsAAAAASUVORK5CYII=';
            function image(name){const node=document.createElement('img');node.src=url;node.dataset.part=JSON.stringify({type:'image',name,mime:'image/png',data:url,crop:{x:0,y:0,w:1,h:1}});return node;}
            root.replaceChildren(document.createTextNode('Before'),image('one.png'),document.createTextNode('After'),image('two.png'));
            root.dispatchEvent(new Event('input'));root.querySelector('img').click();
            const width=document.querySelector('[data-crop=w]');width.value='80';width.dispatchEvent(new Event('change'));const crop=document.querySelector('[data-crop=x]');crop.value='10';crop.dispatchEvent(new Event('change'));
        })()""")
        js('window.referenceDesktop.save()')
        qtbot.waitUntil(lambda: target.exists(), timeout=15000)
        content = json.loads(target.read_text(encoding='utf-8'))
        assert content['answers']['q1']['objective'] == 'A'
        assert content['answers']['q2']['objective'] == 'B'
        assert content['answers']['fill1']['blanks'][1]['standard'] == 'second'
        parts = content['answers']['short1']['content']
        assert [(p['type'], p.get('text') or p.get('name')) for p in parts] == [
            ('text','Before'), ('image','one.png'), ('text','After'), ('image','two.png')]
        assert parts[1]['crop']['x'] == 0.1
        window.set_mode(False)
        assert window.modes.currentWidget() is window.view
        window.set_mode(True)
        js('window.referenceDesktop.openAnswer()')
        qtbot.wait(650)
        assert 'answer.jyref' in js('document.querySelector("#notice").textContent')
        js("document.querySelector('#navigation [data-question-id=short1]').click()")
        assert js("JSON.stringify([...document.querySelectorAll('#rich img')].map(x=>JSON.parse(x.dataset.part).crop.x))") == '[0.1,0]'
        qtbot.wait(100)
        window.grab().save(str(tmp_path / 'reference.png'))
        assert js("""(()=>{const image=document.querySelector('#rich img');image.click();document.querySelector('#removeImage').click();const removed=document.querySelectorAll('#rich img').length;document.querySelector('#undoRich').click();return JSON.stringify([removed,document.querySelectorAll('#rich img').length]);})()""") == '[1,2]'
        js("""(()=>{document.querySelector('#confirmed').checked=true;document.querySelector('#confirmed').dispatchEvent(new Event('change'));const rubric=document.querySelector('#common');rubric.value='过程给分';rubric.dispatchEvent(new Event('input'));})()""")
        assert not js("document.querySelector('#confirmed').checked")
        js("""(()=>{const root=document.querySelector('#rich'),range=document.createRange();range.selectNodeContents(root);range.collapse(false);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);root.dispatchEvent(new MouseEvent('mouseup'));const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/vKsAAAAASUVORK5CYII=';const bytes=Uint8Array.from(atob(base64),c=>c.charCodeAt(0));const transfer=new DataTransfer();transfer.items.add(new File([bytes],'screenshot.png',{type:'image/png'}));root.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:transfer}));})()""")
        qtbot.waitUntil(lambda: js("document.querySelectorAll('#rich img').length") == 3, timeout=15000)
        assert js("JSON.stringify([...document.querySelectorAll('#rich img')].map(x=>JSON.parse(x.dataset.part).name))") == '["one.png","two.png","screenshot.png"]'
        js("""(()=>{document.querySelector('#navigation [data-question-id=short2]').click();const exclude=document.querySelector('#noCommon');exclude.checked=true;exclude.dispatchEvent(new Event('change'));const checked=document.querySelector('#confirmed');checked.checked=true;checked.dispatchEvent(new Event('change'));document.querySelector('#navigation [data-question-id=short1]').click();checked.checked=true;checked.dispatchEvent(new Event('change'));const common=document.querySelector('#common');common.value='new common rules';common.dispatchEvent(new Event('input'));})()""")
        assert js("JSON.stringify(document.querySelector('#confirmed').checked)") == 'false'
        js("document.querySelector('#navigation [data-question-id=short2]').click()")
        assert js("JSON.stringify(document.querySelector('#confirmed').checked)") == 'true'
        js("""(()=>{document.querySelector('#navigation [data-question-id=english1]').click();const rubric=document.querySelector('#rubric');rubric.value='content and grammar';rubric.dispatchEvent(new Event('input'));const extra=document.querySelector('#extra');extra.value='by contrast';extra.dispatchEvent(new Event('input'));})()""")
        js('window.referenceDesktop.save()')
        qtbot.waitUntil(lambda: json.loads(target.read_text(encoding='utf-8'))['answers']['english1']['extra'] == 'by contrast', timeout=15000)
        saved = json.loads(target.read_text(encoding='utf-8'))
        assert saved['answers']['english1']['rubric'] == 'content and grammar'
        assert saved['answers']['short2']['confirmed'] and saved['answers']['short2']['no_common']
        assert not saved['answers']['short1']['confirmed']
        assert paper.read_bytes() == original_paper
        js("(()=>{const e=document.querySelector('#extra');e.value+=' unsaved';e.dispatchEvent(new Event('input'));})()")
        prompts = []
        monkeypatch.setattr(QMessageBox, 'exec', lambda box: prompts.append(box.text()) or 0)
        window.close()
        qtbot.waitUntil(lambda: bool(prompts), timeout=15000)
        assert '参考答案尚未保存' in prompts[0]
        assert window.isVisible() and not window._closing

        # A modal dialog on the hidden design page must not trap reference mode.
        def design_js(expr):
            values = []
            window.page.runJavaScript(expr, 0, values.append)
            qtbot.waitUntil(lambda: bool(values), timeout=15000)
            return values[0]
        qtbot.waitUntil(lambda: design_js('typeof window.paperDesktop') == 'object', timeout=15000)
        design_js("if (!document.querySelector('dialog[open]')) {const d=document.createElement('dialog');document.body.append(d);d.showModal();}")
        state = json.loads(design_js('JSON.stringify(window.paperDesktop.state())'))
        assert state['busy'] and not state['closeBusy']
        monkeypatch.setattr(QMessageBox, 'clickedButton', lambda box: next(
            button for button in box.buttons() if box.buttonRole(button) == QMessageBox.DestructiveRole))
        monkeypatch.setattr(window, 'confirm_discard', lambda: True)
        window.close()
        qtbot.waitUntil(lambda: not window.isVisible(), timeout=20000)
        assert window._shutdown_done.is_set() and window._draft_flushed
    finally:
        if window is not None:
            window._shutdown_done.set()
            window.close()
            window.view.setPage(None)
            window.reference_view.setPage(None)
            window.page.deleteLater()
            window.reference_page.deleteLater()
            qapp.processEvents()
        service.stop()


def test_design_close_callback_is_consumed_once(monkeypatch):
    from desktop.app import DesktopWindow, QTimer
    timeouts, callbacks, checks = [], [], []
    monkeypatch.setattr(QTimer, 'singleShot', lambda delay, fn: timeouts.append(fn))
    window = SimpleNamespace(_closing=False, _checking_close=False, _close_serial=0,
        page=SimpleNamespace(runJavaScript=lambda script, world, fn: callbacks.append(fn)),
        check_close=checks.append)
    DesktopWindow._check_design_close(window)
    callbacks[0]('{"dirty":false,"busy":false}')
    # Draft flushing also holds _checking_close; an old timeout must not recheck.
    window._checking_close = True
    timeouts[0]()
    assert len(checks) == 1


def test_real_save_still_blocks_close():
    from desktop.app import DesktopWindow
    messages = []
    window = SimpleNamespace(_closing=False, _checking_close=True, _downloads=set(),
        statusBar=lambda: SimpleNamespace(showMessage=lambda *args: messages.append(args)))
    DesktopWindow.check_close(window, json.dumps({'dirty': False, 'busy': True, 'closeBusy': True}))
    assert messages and not window._closing


def test_bundled_demo_save_copy_and_protect_original(qapp, tmp_path, monkeypatch):
    from desktop.reference_files import EXAMPLES_ROOT
    window = QMainWindow()
    try:
        files = ReferenceFiles(window)
        paper_before = (EXAMPLES_ROOT / 'demo.jypaper').read_bytes()
        answer_before = (EXAMPLES_ROOT / 'demo.jyref').read_bytes()
        result = files.openExample()
        assert result['success'] and files.answer_path is None
        assert json.loads(result['content'])['project_sha256'] == hashlib.sha256(paper_before).hexdigest()
        monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(EXAMPLES_ROOT / 'demo.jyref'), ''))
        assert '不能覆盖' in files.saveAnswer(result['content'], False)['error']
        copy = tmp_path / 'demo-copy.jyref'
        monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(copy), ''))
        assert files.saveAnswer(result['content'], False)['success']
        assert json.loads(copy.read_text(encoding='utf-8')) == json.loads(result['content'])
        assert (EXAMPLES_ROOT / 'demo.jypaper').read_bytes() == paper_before
        assert (EXAMPLES_ROOT / 'demo.jyref').read_bytes() == answer_before
    finally:
        window.close()
