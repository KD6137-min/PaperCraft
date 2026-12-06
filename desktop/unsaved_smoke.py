"""Exercise unsaved document replacement in the real embedded editor."""
import json

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest


def check_unsaved_documents(window, js, wait_for, checks):
    def field():
        return js("document.querySelector('[data-field=course_name]').value")

    def ready():
        return js("!window.paperDesktop.state().busy && !document.querySelector('#status').textContent.startsWith('正在')")

    def edit(name):
        js("(()=>{const e=document.querySelector('[data-field=course_name]');"
           f"e.value={json.dumps(name)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()")

    def click(selector):
        point = js(f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];}})()")
        QTest.mouseClick(window.view.focusProxy(), Qt.LeftButton,
                        pos=QPoint(round(point[0]), round(point[1])))

    def start(command):
        wait_for(lambda: window.editor_actions[command].isEnabled(), command + ' enabled')
        window.editor_actions[command].trigger()
        wait_for(lambda: js("document.querySelector('#editorConfirmDialog').open"), 'unsaved confirmation')
        wait_for(lambda: not window.editor_actions['new'].isEnabled(), 'commands blocked by confirmation')

    # The native synchronous JS dialog must never be entered by these commands.
    native_confirms = []
    original_confirm = window.page.javaScriptConfirm
    window.page.javaScriptConfirm = lambda *args: native_confirms.append(args) or False
    try:
        edit('未保存的新建回归')
        start('new')
        # Help uses the same native callback boundary, including false results.
        window.show_onboarding()
        wait_for(lambda: '请先完成当前操作' in window.statusBar().currentMessage(), 'blocked help callback')
        click('#editorConfirmDialog [value=cancel]')
        wait_for(ready, 'cancel new')
        assert field() == '未保存的新建回归'
        assert js('window.paperDesktop.state().dirty && window.paperDesktop.state().canUndo')
        checks.append('unsaved-new-cancel-retains-edits-and-history')

        start('new')
        QTest.keyClick(window.view.focusProxy(), Qt.Key_Escape)
        wait_for(ready, 'Escape cancels new')
        assert field() == '未保存的新建回归'
        checks.append('unsaved-new-escape-retains-edits')

        # Failure to write the recovery draft must keep the original document.
        store = window.service.server.drafts
        save = store.save
        failures = []
        def fail_save(*args):
            failures.append(True)
            raise OSError('simulated full disk')
        store.save = fail_save
        try:
            edit('草稿失败仍保留修改')
            start('new')
            click('#editorConfirmAccept')
            wait_for(lambda: failures and ready() and js("document.querySelector('#toast').textContent.includes('草稿写入失败')"), 'failed draft blocks new')
            assert field() == '草稿失败仍保留修改'
            assert js('window.paperDesktop.state().dirty')
        finally:
            store.save = save
        checks.append('unsaved-new-draft-failure-preserves-document')

        start('new')
        click('#editorConfirmAccept')
        wait_for(lambda: ready() and field() == '', 'confirmed new document')
        assert not js('window.paperDesktop.state().dirty || window.paperDesktop.state().canUndo')
        assert window.editor_commands.current_path is None
        drafts = [store.read(item['id']) for item in store.list()]
        assert any(item['project']['course_name'] == '草稿失败仍保留修改' for item in drafts)
        checks.append('unsaved-new-confirm-preserves-draft-and-resets-document')

        # Opening another document shares the same confirmation path.
        edit('未保存的打开回归')
        choose_open = window.choose_open_path
        opened = []
        window.choose_open_path = lambda: opened.append(True) or ''
        try:
            start('open')
            click('#editorConfirmDialog [value=cancel]')
            wait_for(ready, 'cancel open')
            assert not opened and field() == '未保存的打开回归'
            start('open')
            click('#editorConfirmAccept')
            wait_for(lambda: opened and ready(), 'cancel file chooser')
            assert field() == '未保存的打开回归'
            assert js('window.paperDesktop.state().dirty')
        finally:
            window.choose_open_path = choose_open
        checks.append('unsaved-open-cancel-preserves-document')
        start('new')
        click('#editorConfirmAccept')
        wait_for(lambda: ready() and field() == '', 'reset regression document')
        assert not native_confirms, 'Editor entered synchronous native JavaScript confirmation'
        window.editor_command('unknown-regression-command')
        wait_for(lambda: '请等待当前操作' in window.statusBar().currentMessage(), 'rejected command callback')
        window.show_onboarding()
        wait_for(lambda: js("!!document.querySelector('#onboarding[open]')"), 'native help callback')
        js("document.querySelector('#tourSkip').click()")
        wait_for(lambda: ready() and not js('window.paperDesktop.state().tour'), 'close help')
        checks.append('native-command-and-help-true-false-callbacks')
    finally:
        window.page.javaScriptConfirm = original_confirm
