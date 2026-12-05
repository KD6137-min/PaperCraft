"""Actual native UI acceptance with the generated multi-megabyte image fixtures."""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import time
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from desktop.app import DesktopWindow, DesktopPage
from desktop.service import LocalService
from desktop.storage_layout import StorageLayout
from app.render.fonts import ensure_fonts
import fitz

class Page(DesktopPage):
    chosen=''
    errors=[]
    def chooseFiles(self,*args):return [self.chosen]
    def javaScriptConfirm(self,*args):return True
    def javaScriptConsoleMessage(self,level,message,line,source):
        if level==self.JavaScriptConsoleMessageLevel.ErrorMessageLevel:self.errors.append(message)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--samples',type=Path,default=Path('题图测试素材'));parser.add_argument('--output',type=Path,default=Path('build/large-image-native'));args=parser.parse_args()
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=True)
    samples=json.loads((args.samples/'图片信息.json').read_text(encoding='utf-8'))
    app=QApplication.instance() or QApplication([]);ensure_fonts();app.setQuitOnLastWindowClosed(False)
    storage=StorageLayout.at(output/'storage').prepare();service=LocalService(workers=1,draft_root=storage.drafts).start()
    preferences=QSettings(str(storage.preferences),QSettings.IniFormat);preferences.setValue('onboarding/seen',True)
    window=DesktopWindow(service,page_class=Page,settings=preferences,storage=storage);window.show()
    report={'ok':False,'checks':[],'imports':[]}
    def wait(predicate,label,timeout=120):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            app.processEvents()
            if predicate():return
            QTest.qWait(30)
        raise AssertionError('Timeout '+label+' '+str(Page.errors))
    def js(code):
        values=[];window.page.runJavaScript('JSON.stringify({value:('+code+')})',0,lambda value:values.append(value))
        wait(lambda:bool(values),'JavaScript');return json.loads(values[0] or '{}').get('value')
    def ready():return js("!!window.paperDesktop && !window.paperDesktop.state().busy && !!document.querySelector('.paper-page') && !document.querySelector('#status').textContent.startsWith('正在')")
    def point(selector):
        encoded=json.dumps(selector);js(f"document.querySelector({encoded}).scrollIntoView({{block:'center'}})");QTest.qWait(80)
        p=js(f"(()=>{{let r=document.querySelector({encoded}).getBoundingClientRect();return [r.left+Math.min(8,r.width/2),r.top+Math.min(8,r.height/2)]}})()")
        return QPoint(round(p[0]),round(p[1]))
    def click(selector):QTest.mouseClick(window.view.focusProxy(),Qt.LeftButton,pos=point(selector));QTest.qWait(80)
    def images(n):return js(f"document.querySelectorAll('.stem-visual img').length==={n} && Array.from(document.querySelectorAll('.stem-visual img')).every(e=>e.complete&&e.naturalWidth>0)")
    try:
        wait(ready,'startup')
        js("(()=>{window.__renderSizes=[];const f=window.fetch;window.fetch=(url,opts)=>{if(String(url).endsWith('/api/render'))window.__renderSizes.push(opts.body.length);return f(url,opts)};const e=document.querySelector('[data-field=course_name]');e.value='大图完整流程验收';e.dispatchEvent(new Event('input',{bubbles:true}));})()")
        QTest.qWait(600);wait(ready,'course')
        ids=js("Array.from(document.querySelectorAll('.question-row')).slice(5,8).map(e=>e.dataset.select)")
        for index,(sample,qid) in enumerate(zip(samples,ids),1):
            click(f'.question-row[data-select="{qid}"] .question-select');click(f'.hit-block[data-id="{qid}"]')
            window.page.chosen=str((args.samples/sample['file']).resolve());started=time.monotonic();click('[data-action=image]')
            wait(lambda:ready() and images(index),'image '+str(index))
            report['imports'].append({'file':sample['file'],'seconds':round(time.monotonic()-started,2)})
        assert js("Array.from(document.querySelectorAll('.stem-visual img')).every(e=>e.src.includes('/api/local/images/')&&Math.max(e.naturalWidth,e.naturalHeight)<=2000)")
        assert max(js('window.__renderSizes'))<100_000
        report['checks'].append('three-originals-uploaded-with-thumbnail-previews-and-small-render-requests')
        js("window.paperDesktop.command('undo')");QTest.qWait(500);wait(lambda:ready() and images(2),'undo upload')
        js("window.paperDesktop.command('redo')");QTest.qWait(500);wait(lambda:ready() and images(3),'redo upload')
        selector=f'.image-hit[data-id="{ids[0]}"]';start=point(selector)
        before=js(f"document.querySelector({json.dumps(selector)}).style.left")
        QTest.mousePress(window.view.focusProxy(),Qt.LeftButton,pos=start);QTest.mouseMove(window.view.focusProxy(),start+QPoint(20,12),80);QTest.mouseRelease(window.view.focusProxy(),Qt.LeftButton,pos=start+QPoint(20,12));QTest.qWait(500);wait(ready,'drag image')
        assert js(f"document.querySelector({json.dumps(selector)}).style.left")!=before
        report['checks'].append('image-drag-and-undo-redo')
        project=output/'大图测试.jypaper';window.choose_save_path=lambda name:str(project)
        js("window.paperDesktop.command('save')");wait(lambda:project.exists() and not js('window.paperDesktop.state().dirty'),'save portable project')
        assert project.stat().st_size>16*1024*1024
        saved=json.loads(project.read_text(encoding='utf-8'));stems=[q['stem_image'] for q in saved['subjective_questions'] if q.get('stem_image')]
        assert len(stems)==3
        for stem,sample in zip(stems,samples):assert hashlib.sha256(base64.b64decode(stem['data'])).hexdigest()==sample['sha256']
        report['project_bytes']=project.stat().st_size;del saved,stems
        report['checks'].append('portable-json-over-16mb-preserves-all-original-bytes')
        js("window.paperDesktop.command('new')");QTest.qWait(600);wait(lambda:ready() and images(0),'new')
        window.choose_open_path=lambda:str(project);js("window.paperDesktop.command('open')");wait(lambda:ready() and images(3),'reopen large project')
        pdf=output/'大图测试.pdf';window.choose_save_path=lambda name:str(pdf)
        js("window.paperDesktop.command('pdf')");wait(lambda:pdf.exists() and not window._downloads and ready(),'PDF',180)
        with fitz.open(pdf) as doc:
            sizes={(i[2],i[3]) for page in doc for i in page.get_images()}
            for sample in samples:assert (sample['width'],sample['height']) in sizes,sizes
        report['pdf_bytes']=pdf.stat().st_size;report['checks'].append('reopen-and-export-pdf-at-original-pixel-dimensions')
        js("(()=>{window.__flush=null;window.paperDesktop.flushDraft().then(()=>window.__flush=true)})()");wait(lambda:js('window.__flush===true'),'draft flush')
        records=service.server.drafts.list();record=next(r for r in records if r['title']=='大图完整流程验收')
        draft=service.server.drafts.read(record['id'])
        assert len(json.dumps(draft))<100_000
        js("window.paperDesktop.command('new')");QTest.qWait(600);wait(lambda:ready() and images(0),'new before recovery')
        js("window.paperDesktop.command('recoverDraft')");wait(lambda:js("document.querySelector('#recoveryDialog').open"),'draft list')
        js("Array.from(document.querySelectorAll('#draftList button')).find(b=>b.textContent.startsWith('大图完整流程验收')).click()")
        wait(lambda:ready() and images(3),'recover images')
        report['checks'].append('small-native-draft-restores-large-images')
        window.grab().save(str(output/'large-images.png'))
        assert not Page.errors,Page.errors
        report['ok']=True
    except Exception:
        import traceback;report['error']=traceback.format_exc();window.grab().save(str(output/'failure.png'));raise
    finally:
        (output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window.begin_shutdown();wait(lambda:window._shutdown_done.is_set(),'shutdown');service.stop()
        window.view.setPage(None);window.page.deleteLater();app.processEvents()
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
