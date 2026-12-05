"""Native, low-frequency, authenticated update staging. Never interrupts editing."""
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from urllib.request import HTTPRedirectHandler,Request,build_opener
from PySide6.QtCore import QObject,Signal
from app import APP_VERSION
from desktop.drafts import atomic_write
from desktop.release_config import MANIFEST_URL,CHECK_INTERVAL
from desktop.release_key import PUBLIC_KEY
from desktop.update_manifest import verify_manifest,verify_package
from desktop.update_storage import CacheLock,installation,read_state,write_state


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('更新请求禁止重定向')


def network_open(url):
    if not url.startswith('https://'):raise ValueError('更新必须通过HTTPS')
    return build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'PaperCraft-Updater/'+APP_VERSION}),timeout=10)


def fetch_manifest(opener=network_open, *, url=MANIFEST_URL):
    with opener(url) as response:
        raw=response.read(65537)
        if len(raw)>65536:raise ValueError('更新清单过大')
        return raw


def download(manifest,cache,cancelled,*,opener=network_open,filename='ready.exe'):
    if filename not in ('ready.exe', 'ready.dmg'):
        raise ValueError('更新缓存文件名无效')
    target=Path(cache)/filename;part=Path(cache)/'download.part'
    if target.exists():
        try:verify_package(target,manifest);return target
        except ValueError:pass
    deadline=time.monotonic()+1800
    try:
        count=0
        with opener(manifest['url']) as response,part.open('wb') as output:
            while True:
                if cancelled() or time.monotonic()>deadline:raise InterruptedError('下载暂停')
                block=response.read(256*1024)
                if not block:break
                count+=len(block)
                if count>manifest['size']:raise ValueError('下载超过声明大小')
                output.write(block)
            output.flush();os.fsync(output.fileno())
        verify_package(part,manifest);os.replace(part,target);return target
    finally:part.unlink(missing_ok=True)


class UpdateController(QObject):
    message=Signal(str)
    def __init__(self,root,data_root,parent=None,*,cache=None):
        super().__init__(parent);self.root=Path(root);self.cache=Path(cache) if cache is not None else Path(data_root)/'updates'
        self.cancel=threading.Event();self.thread=None;self.closing=False
        installation(self.root)
    def check(self,manual=False):
        if self.closing or (self.thread and self.thread.is_alive()):return
        self.thread=threading.Thread(target=self._check,args=(manual,),name='update-download',daemon=True);self.thread.start()
    def _check(self,manual):
        try:
            with CacheLock(self.cache):
                state=read_state(self.cache);now=int(time.time())
                if state.get('status')=='launching' and now-state.get('updated',0)<600:return
                from desktop.storage_layout import remove_tree
                runtime=self.cache/'helper-runtime'
                try:remove_tree(runtime,self.cache)
                except (OSError,ValueError):pass
                (self.cache/'download.part').unlink(missing_ok=True)
                if not manual and state.get('status')=='ready':
                    try:verify_manifest((self.cache/'ready.json').read_bytes(),PUBLIC_KEY,APP_VERSION)
                    except Exception:
                        state.update(status='stale',next_check=0);write_state(self.cache,state)
                    else:
                        self.message.emit('更新已就绪，将在正常退出后安装');return
                if not manual and state.get('next_check',0)>now:return
                if manual:self.message.emit('正在检查更新…')
                raw=fetch_manifest()
                data=verify_manifest(raw,PUBLIC_KEY,APP_VERSION,allow_current=True)
                state.update(next_check=now+CHECK_INTERVAL,failures=0)
                if data['version']==APP_VERSION:
                    for name in ('ready.exe','ready.json','download.part'): (self.cache/name).unlink(missing_ok=True)
                    state['status']='current';write_state(self.cache,state)
                    if manual:self.message.emit('当前已是最新版本 '+APP_VERSION)
                    return
                if not manual and state.get('failed_version')==data['version']:
                    write_state(self.cache,state)
                    return  # An automatic check must not repeat a previous failure notice.
                download(data,self.cache,self.cancel.is_set)
                atomic_write(self.cache/'ready.json',raw)
                state.update(status='ready',version=data['version'],updated=now,failed_version=None)
                write_state(self.cache,state)
                self.message.emit('新版 '+data['version']+' 已下载；正常退出后安装，不影响当前编辑')
        except Exception as error:
            logging.getLogger('desktop.update').info('Update unavailable: %s',error)
            try:
                with CacheLock(self.cache):
                    state=read_state(self.cache);failures=min(6,state.get('failures',0)+1)
                    state.update(failures=failures,next_check=int(time.time())+min(CHECK_INTERVAL,1800*2**(failures-1)))
                    write_state(self.cache,state)
            except Exception:pass
            if manual:self.message.emit('暂时无法检查更新，请稍后重试；不影响编辑和保存。')
    def stop(self):
        self.closing=True;self.cancel.set()
    def join(self):
        if self.thread:self.thread.join(timeout=12)
    def launch_on_exit(self,draft_saved):
        if not draft_saved or (self.thread and self.thread.is_alive()):return False
        try:
            with CacheLock(self.cache):
                state=read_state(self.cache)
                if state.get('status')!='ready':return False
                data=verify_manifest((self.cache/'ready.json').read_bytes(),PUBLIC_KEY,APP_VERSION)
                verify_package(self.cache/'ready.exe',data)
                helper=self.cache/'update-helper.exe'
                shutil.copy2(self.root/'update-helper.exe',helper)
                state.update(status='launching',updated=int(time.time()));write_state(self.cache,state)
                args=[str(helper),'--cache',str(self.cache),'--root',str(self.root),'--parent',str(os.getpid())]
                runtime=self.cache/'helper-runtime';runtime.mkdir(exist_ok=True)
                env=os.environ.copy();env['TEMP']=env['TMP']=str(runtime)
                subprocess.Popen(args,env=env,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS,
                                 close_fds=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                return True
        except Exception:
            logging.exception('Could not start updater; editing data was not changed')
            try:
                with CacheLock(self.cache):
                    state=read_state(self.cache);state.update(status='stale',next_check=0);write_state(self.cache,state)
            except Exception:pass
            return False
