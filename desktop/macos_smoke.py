"""Core frozen-app acceptance checks that are stable with the macOS Cocoa backend."""
from __future__ import annotations

import json
from pathlib import Path
import time
import traceback
from urllib.request import Request,urlopen

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest


def install_macos_smoke_test(app,window,output:Path):
    output=output.resolve();output.mkdir(parents=True,exist_ok=True)

    def run():
        report={'ok':False,'checks':[]}
        def wait_for(predicate,label,timeout=90):
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                app.processEvents()
                if predicate():return
                QTest.qWait(25)
            raise AssertionError('Timeout: '+label)
        def js(code):
            result=[]
            window.page.runJavaScript('JSON.stringify({value:('+code+')})',0,result.append)
            wait_for(lambda:bool(result),'JavaScript response')
            return json.loads(result[0] or '{}').get('value')
        try:
            wait_for(lambda:js("!!window.paperDesktop && document.querySelectorAll('.paper-page').length>0 && !document.querySelector('#status').textContent.startsWith('正在')"),'offline editor')
            assert js("document.querySelector('[data-field=school_name]').value")=='中国民用航空飞行学院答题卡'
            assert window.updater is None
            assert window.storage.root.is_relative_to(output)
            report['checks'].append('offline-qt-webengine-editor-and-isolated-storage')

            wait_for(lambda:js("!!document.querySelector('#onboarding[open]')"),'first-use tour')
            js("document.querySelector('#tourSkip').click()")
            from desktop.unsaved_smoke import check_unsaved_documents
            check_unsaved_documents(window, js, wait_for, report['checks'])

            from app.render.fonts import font_files,print_font_files,resources_dir
            resources=resources_dir()
            assert (resources/'translations/qtbase_zh_CN.qm').is_file()
            assert any(path.name=='DroidSansFallbackFull.ttf' for path in font_files())
            installed={path.name.lower() for path in print_font_files()}
            assert {'simsun.ttc','simhei.ttf'} <= installed, installed
            report['checks'].append('bundled-fonts-and-qt-translations')

            headers={'X-Desktop-Token':window.service.token,'Content-Type':'application/json',
                     'X-Allow-Warnings':'1'}
            with urlopen(Request(window.service.origin+'/api/default',headers={'X-Desktop-Token':window.service.token}),timeout=15) as response:
                project=json.loads(response.read())['project']
            project['course_name']='macOS 冻结版 PDF 验收'
            body=json.dumps(project,ensure_ascii=False).encode('utf-8')
            with urlopen(Request(window.service.origin+'/api/pdf',data=body,headers=headers),timeout=120) as response:
                pdf=response.read()
            target=output/'macos-smoke.pdf';target.write_bytes(pdf)
            import fitz
            document=fitz.open(stream=pdf,filetype='pdf')
            assert document.page_count>=1 and 'macOS 冻结版 PDF 验收' in ''.join(page.get_text() for page in document)
            assert document[0].rect.width>0 and document[0].rect.height>0
            embedded={font[3] for page in document for font in page.get_fonts()}
            assert {'SimSun','SimHei'} <= embedded, embedded
            spans=[span for block in document[0].get_text('dict')['blocks']
                   for line in block.get('lines',[]) for span in line['spans']]
            for label,family in ((project['school_name'],'SimSun'),('选择题','SimHei')):
                selected=[span for span in spans if label in span['text']]
                assert selected and all(span['font']==family for span in selected), (label,selected)
            document.close()
            report['checks'].append('frozen-pdf-export-embeds-simsun-and-simhei')

            window.grab().save(str(output/'macos-editor.png'))
            report['checks'].append('native-window-rendered')
            report['ok']=True
        except Exception:
            report['error']=traceback.format_exc()
            window.grab().save(str(output/'failure.png'))
        finally:
            (output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            window.begin_shutdown()
            wait_for(lambda:window._shutdown_done.is_set(),'service shutdown')
            app.exit(0 if report['ok'] else 1)
    QTimer.singleShot(0,run)
