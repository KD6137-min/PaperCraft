"""Native shell acceptance test, also runnable inside the frozen executable."""
from __future__ import annotations

import json
from pathlib import Path
import time
import traceback
from urllib.error import HTTPError
from urllib.request import urlopen

from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtTest import QTest


def install_smoke_test(app, window, output: Path):
    output=output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    def run():
        report={'ok':False,'checks':[]}
        def wait_for(predicate, label, timeout=45):
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                app.processEvents()
                if predicate():return
                QTest.qWait(25)
            raise AssertionError('Timeout: '+label)
        def js(code):
            result=[]
            window.page.runJavaScript(f'JSON.stringify({{value:({code})}})',0,lambda x:result.append(x))
            wait_for(lambda:bool(result),'JavaScript response')
            return json.loads(result[0] or '{}').get('value')
        def ready():
            return js("!!window.paperDesktop && !document.querySelector('.shell').inert && document.querySelectorAll('.paper-page').length>0 && Array.from(document.querySelectorAll('.paper-background')).every(i=>i.complete&&i.naturalWidth>0)")
        def edited(name):
            js(f"(()=>{{const e=document.querySelector('[data-field=course_name]');e.value={json.dumps(name)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()")
            QTest.qWait(500);wait_for(ready,'preview after editing')
        try:
            wait_for(ready,'initial offline editor',90)
            assert js("!document.querySelector('#exportWord')")
            assert js("document.querySelector('[data-field=school_name]').value")=='中国民用航空飞行学院答题卡'
            try:
                urlopen(window.service.origin+'/api/default',timeout=5)
                raise AssertionError('Unauthenticated local request was accepted')
            except HTTPError as exc:
                assert exc.code==403
            report['checks'].append('private-loopback-and-current-editor')
            assert window.storage.root.is_relative_to(output)
            assert Path(window.prefs.fileName()) == window.storage.preferences
            assert window.profile.httpCacheType() == type(window.profile).NoCache
            assert [action.text() for action in window.menuBar().actions()] == ['文件','编辑','帮助']
            assert window.quick_buttons['pdf'].x()<window.quick_buttons['undo'].x()<window.quick_buttons['redo'].x()
            assert window.quick_toolbar.x()>window.menuBar().actionGeometry(window.menuBar().actions()[-1]).right()
            assert window.quick_toolbar.geometry().right()<window.width()//2
            menu_rect=window.menuBar().actionGeometry(window.menuBar().actions()[0])
            assert window.menuBar().font().pixelSize()==15
            for button in window.quick_buttons.values():
                top=button.mapTo(window.menuBar(),QPoint()).y()
                assert abs(top+button.height()/2-menu_rect.y()-menu_rect.height()/2)<=1
            report['checks'].append('organized-storage-and-no-disk-browser-cache')
            wait_for(lambda:js("!!document.querySelector('#onboarding[open]')"),'first-use tour')
            assert not js('window.paperDesktop.state().dirty')
            window.grab().save(str(output/'onboarding-first.png'))
            for step in range(6):
                QTest.qWait(100)  # Wait for the compositor before screenshots and real clicks.
                assert js("document.querySelector('#onboarding').dataset.step")==str(step)
                assert js("document.querySelector('#onboarding').contains(document.activeElement)")
                wait_for(lambda:window.tour_overlay.target=='body','menu stays dim without routine menu steps')
                assert js("!!document.querySelector('.tour-leader-path').getAttribute('d')")
                if step in (1,4):
                    assert not js("!!document.querySelector('.action-card')")
                    assert js("document.querySelector('#tourNext').disabled")
                    js("document.querySelector('#tourNext').click()")
                    assert js("document.querySelector('#onboarding').dataset.step")==str(step)
                    window.grab().save(str(output/f'onboarding-click-{step}.png'))
                    point=js("(()=>{const r=document.querySelector('#tourHotspot').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};})()")
                    QTest.mouseClick(window.view.focusProxy(),Qt.LeftButton,pos=QPoint(round(point['x']),round(point['y'])))
                    wait_for(lambda:js("!!document.querySelector('.action-card')"),'click opens real question popup')
                    if step==1:
                        assert js("document.querySelector('#onboarding').dataset.step")=='2'
                        continue
                    assert js("!!document.querySelector('.fill-action-card')")
                    assert js("!!document.querySelector('.blank-hit.selected')")
                    assert not js("document.querySelector('#tourNext').disabled")
                if step in (2,4):
                    assert js("!!document.querySelector('.action-card')")
                    QTest.qWait(100)
                    window.grab().save(str(output/f'onboarding-menu-{step}.png'))
                if step==3:
                    js("document.querySelector('#tourBack').click()")
                    assert js("document.querySelector('#onboarding').dataset.step")=='2'
                    js("document.querySelector('#tourNext').click()")
                    window.resize(1050,720);QTest.qWait(100)
                    assert js("(()=>{const r=document.querySelector('.tour-card').getBoundingClientRect();return r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight})()")
                    assert not js("document.querySelector('.tour-drag-demo').hidden")
                    # Observe movement, then pause it. No editor drag events are fired.
                    transforms=[]
                    for _ in range(3):
                        transforms.append(js("getComputedStyle(document.querySelector('.tour-drag-moving')).transform"));QTest.qWait(550)
                    assert len(set(transforms))>1
                    js("document.querySelector('#tourMotion').click()")
                    assert js("getComputedStyle(document.querySelector('.tour-drag-moving')).animationPlayState")=='paused'
                    window.grab().save(str(output/'onboarding-drag.png'))
                    js("document.querySelector('#tourMotion').click()")
                js("document.querySelector('#tourNext').click()")
            wait_for(lambda:window.onboarding_preferences.hasSeen(),'tour persisted')
            assert not js("!!document.querySelector('#onboarding')")
            assert not js('window.paperDesktop.state().dirty')
            assert not js("!!document.querySelector('.action-card')")
            wait_for(lambda:not window.tour_overlay.isVisible(),'native spotlight cleared')
            window.onboarding_action.trigger()
            wait_for(lambda:js("!!document.querySelector('#onboarding[open]')"),'help restarts tour')
            js("document.querySelector('#tourSkip').click()")
            reloaded=[]
            on_reload=lambda ok:reloaded.append(ok)
            window.view.loadFinished.connect(on_reload)
            window.view.reload()
            wait_for(lambda:bool(reloaded),'new document load',90)
            window.view.loadFinished.disconnect(on_reload)
            assert reloaded[-1]
            wait_for(ready,'reload after tour',90)
            QTest.qWait(300)
            assert not js("!!document.querySelector('#onboarding[open]')")
            assert window.onboarding_preferences.hasSeen()
            window.resize(1440,950)
            report['checks'].append('six-step-tour-real-click-arrows-motion-and-persistence')
            assert js("getComputedStyle(document.querySelector('.sidebar-header')).display==='none'")
            edited('撤销验收')
            wait_for(lambda:window.editor_actions['undo'].isEnabled(),'native undo enabled')
            QTest.keyClick(window.view.focusProxy(),Qt.Key_Z,Qt.ControlModifier)
            wait_for(lambda:ready() and js("document.querySelector('[data-field=course_name]').value")=='' ,'Ctrl+Z restores text')
            assert not js('window.paperDesktop.state().dirty')
            wait_for(lambda:window.editor_actions['redo'].isEnabled(),'native redo enabled')
            window.editor_actions['redo'].trigger()
            wait_for(lambda:ready() and js("document.querySelector('[data-field=course_name]').value")=='撤销验收','redo restores text')
            edited('离线验收课程')
            assert js('window.paperDesktop.state().dirty')
            report['checks'].append('native-menu-pdf-order-and-undo-redo')
            confirms=[]
            window.confirm_discard=lambda:confirms.append(True) or False
            window.close()
            wait_for(lambda:bool(confirms),'close guard')
            assert not window._closing and window.isVisible()
            assert js("document.querySelector('#downloadApp').hidden && getComputedStyle(document.querySelector('#downloadApp')).display === 'none'")
            report['checks'].append('unsaved-close-cancel')
            window.choose_save_path=lambda name:''
            js("document.querySelector('#saveProject').click()")
            wait_for(lambda:not js('window.paperDesktop.state().busy'),'cancel native save')
            assert js('window.paperDesktop.state().dirty')
            report['checks'].append('cancel-save-keeps-dirty')
            folder=output/f'中文 文件目录-{time.time_ns()}';folder.mkdir(exist_ok=True)
            project=folder/'离线答题卡.jypaper'
            window.choose_save_path=lambda name:str(project)
            js("document.querySelector('#saveProject').click()")
            wait_for(lambda:project.exists() and not js('window.paperDesktop.state().dirty'),'native project save')
            saved=json.loads(project.read_text(encoding='utf-8'))
            assert saved['course_name']=='离线验收课程'
            assert len(saved['subjective_questions'])==9
            report['checks'].append('native-save-chinese-path')
            # A newly edited project must not be marked saved by an older snapshot.
            edited('旧快照')
            snapshot=folder/'保存期间修改.jypaper'
            def save_while_editing(name):
                # Do not nest a JavaScript roundtrip inside downloadRequested.
                window.page.runJavaScript("(()=>{const e=document.querySelector('[data-field=course_name]');e.value='保存期间的新修改';e.dispatchEvent(new Event('input',{bubbles:true}));})()")
                return str(snapshot)
            window.choose_save_path=save_while_editing
            js("window.paperDesktop.command('saveAs')")
            wait_for(lambda:snapshot.exists() and not window._downloads,'save with concurrent edit')
            wait_for(lambda:not js('window.paperDesktop.state().busy'),'save callback')
            assert json.loads(snapshot.read_text(encoding='utf-8'))['course_name']=='旧快照'
            assert js('window.paperDesktop.state().dirty')
            report['checks'].append('save-snapshot-revision-guard')
            pdf=folder/'离线答题卡.pdf'
            window.choose_save_path=lambda name:str(pdf)
            js("document.querySelector('#exportPdf').click()")
            assert js('window.paperDesktop.state().busy')
            window.close()
            wait_for(lambda:not window._checking_close,'close blocked while exporting')
            assert not window._closing
            wait_for(lambda:pdf.exists() and not window._downloads,'native PDF download',90)
            import fitz
            with fitz.open(pdf) as doc:
                assert len(doc)==3
                assert '1-20' in doc[0].get_text()
                assert '保存期间的新修改' in doc[0].get_text()
            report['checks'].append('native-pdf-export')
            window.grab().save(str(output/'desktop.png'))
            # Open through the native menu and keep its path for subsequent Save.
            window.choose_open_path=lambda:str(project)
            window.page.javaScriptConfirm=lambda origin,message:True
            wait_for(lambda:ready() and not js('window.paperDesktop.state().busy') and window.editor_actions['open'].isEnabled(),'native open enabled after PDF')
            window.editor_actions['open'].trigger()
            wait_for(lambda:ready() and js("document.querySelector('[data-field=course_name]').value")=='离线验收课程','reopen project')
            assert not js('window.paperDesktop.state().dirty')
            assert not js('window.paperDesktop.state().canUndo')
            assert window.editor_commands.current_path==project
            report['checks'].append('project-reopen-resets-history-and-keeps-save-path')
            # Replay from an existing popup: selection, scroll, content and history are restored.
            js("document.querySelectorAll('.blank-hit')[2].click()")
            selection=js("document.querySelector('.blank-hit.selected').dataset.blank")
            scroll=js("[document.querySelector('.sidebar-scroll').scrollTop,document.querySelector('#canvasScroll').scrollTop]")
            before_state=js('window.paperDesktop.state()')
            window.onboarding_action.trigger()
            wait_for(lambda:js("!!document.querySelector('#onboarding[open]')"),'replay from popup')
            js("document.querySelector('#tourNext').click()")
            js("document.querySelector('#tourHotspot').click()")
            js("document.querySelector('#tourNext').click()")
            js("document.querySelector('#tourNext').click()")
            js("document.querySelector('#tourHotspot').click()")
            js("document.querySelector('#tourSkip').click()")
            assert js("document.querySelector('.blank-hit.selected').dataset.blank")==selection
            assert js("!!document.querySelector('.fill-action-card')")
            assert js("[document.querySelector('.sidebar-scroll').scrollTop,document.querySelector('#canvasScroll').scrollTop]")==scroll
            assert js('window.paperDesktop.state()')==before_state
            # Save uses the current file without asking for a new path.
            def unexpected_dialog(name):raise AssertionError('Save should reuse the open path')
            window.choose_save_path=unexpected_dialog
            js("window.paperDesktop.command('save')")
            wait_for(lambda:not js('window.paperDesktop.state().busy'),'save after replay')
            assert json.loads(project.read_text(encoding='utf-8'))==saved
            report['checks'].append('tour-restores-selection-popup-scroll-and-project')
            # Exercise actual popup transactions, then undo and redo in the rendered editor.
            before_blanks=js("document.querySelectorAll('.blank-hit').length")
            js("document.querySelector('[data-action=blank-add]').click()")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks+1,'add blank')
            js("window.paperDesktop.command('undo')")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks,'undo blank')
            js("window.paperDesktop.command('redo')")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks+1,'redo blank')
            js("(()=>{document.querySelectorAll('.blank-hit')[2].click();document.querySelector('[data-action=delete]').click();document.querySelector('[data-action=delete-confirm]').click();})()")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks-1,'delete whole fill question')
            js("window.paperDesktop.command('undo')")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks+1,'undo deleted question with blanks')
            report['checks'].append('popup-add-blank-delete-question-undo-redo')
            # A teacher document without subjective questions gets explanations, not demo edits.
            empty=folder/'无主观题.jypaper'
            empty_state={**saved,'subjective_questions':[]}
            empty.write_text(json.dumps(empty_state,ensure_ascii=False),encoding='utf-8')
            window.choose_open_path=lambda:str(empty)
            js("window.paperDesktop.command('open')")
            wait_for(lambda:ready() and not js("document.querySelectorAll('.hit-block').length"),'open no-subjective project')
            window.onboarding_action.trigger()
            wait_for(lambda:js("!!document.querySelector('#onboarding[open]')"),'tour without subjective questions')
            js("document.querySelector('#tourNext').click()")
            assert '没有可演示' in js("document.querySelector('#tourText').textContent")
            assert not js("document.querySelector('#tourNext').disabled")
            for _ in range(3):js("document.querySelector('#tourNext').click()")
            assert '没有可演示的填空题' in js("document.querySelector('#tourText').textContent")
            assert js("document.querySelector('#tourHotspot').hidden")
            assert not js("document.querySelector('#tourNext').disabled")
            assert not js("!!document.querySelector('.action-card')")
            assert not js('window.paperDesktop.state().dirty')
            js("document.querySelector('#tourSkip').click()")
            window.choose_open_path=lambda:str(project)
            js("window.paperDesktop.command('open')")
            wait_for(lambda:ready() and js("document.querySelectorAll('.blank-hit').length")==before_blanks,'restore full project')
            report['checks'].append('tour-without-subjective-questions-does-not-add-content')
            # Native draft storage survives a renderer reload / random future loopback port.
            edited('自动恢复验收')
            wait_for(lambda:any(r['title']=='自动恢复验收' for r in window.service.server.drafts.list()),'native autosave')
            records=window.service.server.drafts.list()
            record=next(r for r in records if r['title']=='自动恢复验收')
            assert window.service.server.drafts.read(record['id'])['project']['course_name']=='自动恢复验收'
            js("document.querySelector('#recoverDraft').click()")
            wait_for(lambda:js("document.querySelector('#recoveryDialog').open"),'recovery list')
            js("Array.from(document.querySelectorAll('#draftList button')).find(b=>b.textContent.startsWith('自动恢复验收')).click()")
            wait_for(lambda:not js("document.querySelector('#recoveryDialog').open"),'recover draft')
            assert js("document.querySelector('[data-field=course_name]').value")=='自动恢复验收'
            report['checks'].append('native-autosave-and-recovery')
            window.confirm_discard=lambda:True
            original_save=window.service.server.drafts.save
            def disk_full(*args,**kwargs):raise OSError('test disk full')
            window.service.server.drafts.save=disk_full
            window.confirm_close_without_draft=lambda:False
            edited('草稿失败保留编辑')
            window.close()
            wait_for(lambda:not window._checking_close,'failed flush cancels exit')
            assert not window._closing and window.view.isEnabled()
            assert js("document.querySelector('[data-field=course_name]').value")=='草稿失败保留编辑'
            window.service.server.drafts.save=original_save
            report['checks'].append('failed-draft-save-cancels-exit')
            worker_ids=[p.pid for p in window.service.server.renderer._processes.values()]
            window.close()
            wait_for(lambda:window._shutdown_done.is_set(),'local service shutdown',90)
            assert not window.service.thread.is_alive()
            import multiprocessing
            assert not any(p.pid in worker_ids and p.is_alive() for p in multiprocessing.active_children())
            report['checks'].append('clean-service-and-worker-shutdown')
            report['ok']=True
        except Exception:
            report['error']=traceback.format_exc()
            window.grab().save(str(output/'failure.png'))
            window.begin_shutdown()
            wait_for(lambda:window._shutdown_done.is_set(),'shutdown after failure',90)
        finally:
            (output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            app.exit(0 if report['ok'] else 1)
    QTimer.singleShot(0,run)
