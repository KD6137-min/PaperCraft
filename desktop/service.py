"""Private loopback service with a per-launch credential, never exposed in URLs."""
from __future__ import annotations

import json
import logging
from urllib.parse import urlsplit

from desktop.drafts import DraftStore
import secrets
import threading
import tempfile
from pathlib import Path
from desktop.image_assets import ImageAssets, MAX_IMAGE_BYTES, MAX_PROJECT_BYTES, MAX_METADATA_BYTES, asset_paths, asset_info

from web.server import Handler, MAX_BODY, create_server


class DesktopHandler(Handler):
    def log_message(self, format, *args):
        logging.getLogger('desktop.http').info(format, *args)

    def _authorized(self):
        expected = self.server.desktop_origin
        token = self.headers.get('X-Desktop-Token', '').encode('utf-8')
        valid = secrets.compare_digest(token, self.server.desktop_token.encode('ascii'))
        valid = valid and self.headers.get('Host') == expected.removeprefix('http://')
        origin = self.headers.get('Origin')
        valid = valid and (origin is None or origin == expected)
        if valid:
            return True
        # Drain only a bounded body, so a deliberate denial is not a TCP reset.
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if 0 < length <= MAX_BODY:
                self.rfile.read(length)
        except (ValueError, TimeoutError):
            pass
        self.close_connection = True
        self._json(403, {'error': '此接口仅供本机答题卡应用使用。'})
        return False

    def do_GET(self):
        if not self._authorized():
            return
        path = urlsplit(self.path).path
        if path.startswith('/reference/desktop/'):
            name = path.removeprefix('/reference/desktop/')
            allowed = {'index.html': 'text/html', 'style.css': 'text/css',
                       'model.js': 'text/javascript', 'app.js': 'text/javascript'}
            if name not in allowed:
                self._json(404, {'error': '页面不存在'})
                return
            file = Path(__file__).resolve().parents[1] / 'reference_workbench' / 'desktop' / name
            self._send(200, file.read_bytes(), allowed[name] + '; charset=utf-8')
            return
        if path.startswith('/api/local/images/'):
            try:
                digest=path.removeprefix('/api/local/images/')
                preview=asset_paths(self.server.image_root,'local-image:'+digest)[2]
                self._send(200,preview.read_bytes(),'image/png')
            except (OSError,ValueError):self._json(404,{'error':'题图预览不存在'})
            return
        if path.startswith('/api/local/drafts') and self.server.drafts is not None:
            try:
                data = ({'drafts': self.server.drafts.list()} if path == '/api/local/drafts'
                        else self.server.drafts.read(path.removeprefix('/api/local/drafts/')))
                if 'project' in data:data['project']=self.server.assets.internalize(data['project'],allow_references=True)
                self._json(200, data)
            except ValueError as exc:
                self._json(400, {'error': str(exc)})
            return
        super().do_GET()

    def do_POST(self):
        if not self._authorized():
            return
        if urlsplit(self.path).path == '/api/local/images':
            if not self.server.image_slots.acquire(blocking=False):
                self.close_connection=True;self._json(503,{'error':'正在处理另一张题图，请稍后重试'});return
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=MAX_IMAGE_BYTES:
                    self.close_connection=True;raise ValueError('App 单张题图超过 128 MB 安全上限')
                references=json.loads(self.headers.get('X-Image-References','[]'))
                if not isinstance(references,list) or len(references)>500:raise ValueError('题图列表无效')
                total=4*((length+2)//3)+MAX_METADATA_BYTES
                for reference in references:total+=4*((asset_info(self.server.image_root,reference)['size']+2)//3)
                if total>MAX_PROJECT_BYTES:
                    self.close_connection=True;raise ValueError('题图合计将使项目超过 512 MB，请减少图片或拆分答题卡；本次未添加')
                self.connection.settimeout(120)
                self._json(200,self.server.assets.import_stream(self.rfile,length))
            except (ValueError,TypeError,MemoryError) as exc:self._json(400,{'error':str(exc) or '处理图片时内存不足'})
            except OSError:self._json(507,{'error':'图片写入失败，请检查磁盘空间'})
            finally:self.server.image_slots.release()
            return
        if urlsplit(self.path).path == '/api/local/drafts' and self.server.drafts is not None:
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= MAX_BODY:
                    self.close_connection = True
                    raise ValueError('草稿大小无效')
                data = json.loads(self.rfile.read(length))
                # A session can only write its own documents, never another running window's drafts.
                if data['id'] not in self.server.draft_documents:
                    self.server.draft_documents.add(data['id'])
                    if self.server.drafts.path(data['id']).exists():
                        self.server.draft_documents.discard(data['id'])
                        raise ValueError('请将恢复的草稿另存为当前会话')
                self.server.drafts.claim(data['id'])
                data['project']=self.server.assets.internalize(data['project'],allow_references=True)
                sequence = self.server.drafts.save(data['id'], data['sequence'], data['project'])
                self._json(200, {'sequence': sequence})
            except (ValueError, KeyError, TypeError, RecursionError) as exc:
                self._json(400, {'error': str(exc)})
            except OSError:
                self._json(507, {'error': '本机草稿写入失败，请检查磁盘空间并手动保存项目'})
            return
        super().do_POST()


class LocalService:
    def __init__(self, workers=2, *, draft_root=None):
        self.token = secrets.token_urlsafe(32)
        self._image_temp=tempfile.TemporaryDirectory(prefix='papercraft-images-') if draft_root is None else None
        image_root=Path(draft_root)/'题图' if draft_root is not None else Path(self._image_temp.name)
        self.assets=ImageAssets(image_root)
        self.server = create_server('127.0.0.1', 0, workers, handler_class=DesktopHandler,image_root=image_root)
        self.server.assets=self.assets
        self.server.image_slots=threading.BoundedSemaphore(1)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'
        self.server.desktop_origin = self.origin
        self.server.desktop_token = self.token
        self.server.drafts = DraftStore(draft_root) if draft_root is not None else None
        self.server.draft_documents = set()
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={'poll_interval': .1}, name='local-web', daemon=True)
        self._stop_lock = threading.Lock()
        self._started = False
        self._stopped = False

    def start(self):
        self.thread.start()
        self._started = True
        return self

    def stop(self):
        with self._stop_lock:
            if self._stopped:
                return
            if self._started:
                self.server.shutdown()
            self.server.server_close()
            self.server.renderer.shutdown(wait=True, cancel_futures=True)
            if self._started:
                self.thread.join(timeout=3)
            if self.server.drafts is not None: self.server.drafts.close()
            try:self.assets.close(self.server.drafts.root if self.server.drafts is not None else None)
            except (OSError,ValueError):logging.getLogger('desktop.images').exception('Image cleanup deferred')
            if self._image_temp is not None:self._image_temp.cleanup()
            self._stopped = True
