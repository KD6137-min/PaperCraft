"""App-only image resources. Originals stay on disk; editor/history carry hashes.

Exported .jypaper remains portable JSON with embedded original bytes. No paths
from a document are trusted. Resource files live alongside native drafts.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from contextlib import contextmanager
from desktop.drafts import DraftLease
from uuid import uuid4
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImageReader

PREFIX = 'local-image:'
MAX_IMAGE_BYTES = 128 * 1024 * 1024
MAX_IMAGE_PIXELS = 64_000_000
MAX_PROJECT_BYTES = 512 * 1024 * 1024
MAX_METADATA_BYTES = 16 * 1024 * 1024
PREVIEW_EDGE = 2000
REF = re.compile(r'local-image:([a-f0-9]{64})\Z')


def asset_paths(root, reference):
    match = REF.fullmatch(reference) if isinstance(reference, str) else None
    if not match:
        raise ValueError('本机题图引用无效')
    root = Path(root).resolve()
    paths = [root / (match[1] + suffix) for suffix in ('.image', '.json', '.preview.png')]
    for path in paths:
        if path.is_symlink() or path.resolve().parent != root:
            raise ValueError('本机题图路径无效')
    return paths


def asset_info(root, reference):
    original, meta, preview = asset_paths(root, reference)
    info = json.loads(meta.read_text(encoding='utf-8'))
    if original.stat().st_size != info['size'] or not 0 < info['size'] <= MAX_IMAGE_BYTES:
        raise ValueError('本机题图资源损坏，请重新添加图片')
    if not 0 < info['width'] * info['height'] <= MAX_IMAGE_PIXELS:
        raise ValueError('本机题图像素无效')
    return info


class ImageAssets:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        # Qt has a decoded-memory safety limit in addition to the pixel bound.
        QImageReader.setAllocationLimit(384)
        with self.catalog_lock():
            self.session=self.root/(uuid4().hex+'.active')
            self.lease=DraftLease(self.session)

    @contextmanager
    def catalog_lock(self):
        deadline=time.monotonic()+5
        while True:
            try:lease=DraftLease(self.root/'.catalog.lock');break
            except ValueError:
                if time.monotonic()>deadline:raise ValueError('另一窗口正在整理图片资源，请稍后重试')
                time.sleep(.05)
        try:yield
        finally:lease.close()

    def close(self, draft_root=None):
        # Only the last live App may collect unreferenced images. Other windows'
        # in-memory edits and undo history must not be invalidated by cleanup.
        with self.catalog_lock():
            self.lease.close();self.session.unlink(missing_ok=True)
            for marker in self.root.glob('*.active'):
                try:lease=DraftLease(marker)
                except ValueError:return
                lease.close();marker.unlink(missing_ok=True)
            retained=set()
            if draft_root is not None:
                try:
                    for pattern in ('*.json','*.previous'):
                        for path in Path(draft_root).glob(pattern):
                            record=json.loads(path.read_text(encoding='utf-8'))
                            for q in record['project']['subjective_questions']:
                                data=(q.get('stem_image') or {}).get('data','')
                                if REF.fullmatch(data):retained.add(data[len(PREFIX):])
                except (OSError,ValueError,KeyError,TypeError):return  # Preserve if a draft cannot be inspected.
            for path in self.root.iterdir():
                match=re.fullmatch(r'([a-f0-9]{64})\.(image|json|preview\.png)',path.name)
                if match and match[1] not in retained and not path.is_symlink():path.unlink(missing_ok=True)

    def import_stream(self, stream, size):
        if not 0 < size <= MAX_IMAGE_BYTES:
            raise ValueError('App 单张题图超过 128 MB 安全上限，请裁剪无关区域后重试')
        with tempfile.NamedTemporaryFile(dir=self.root, suffix='.tmp', delete=False) as out:
            temp = Path(out.name);digest = hashlib.sha256();remaining = size
            try:
                while remaining:
                    data = stream.read(min(1024 * 1024, remaining))
                    if not data:
                        raise ValueError('图片数据未传输完整')
                    out.write(data);digest.update(data);remaining -= len(data)
            except BaseException:
                out.close();temp.unlink(missing_ok=True);raise
        ref = PREFIX + digest.hexdigest()
        original, meta, preview = asset_paths(self.root, ref)
        reader=None
        try:
            with self.lock:
                if original.exists() and meta.exists() and preview.exists():
                    return {'data': ref, **asset_info(self.root, ref)}
                reader = QImageReader(str(temp));reader.setAutoTransform(True)
                fmt = bytes(reader.format()).decode('ascii', 'ignore')
                if fmt not in ('png', 'jpeg', 'jpg', 'webp'):
                    raise ValueError('请选择 PNG、JPEG 或 WebP 图片')
                dimensions = reader.size()
                if not dimensions.isValid() or dimensions.width() * dimensions.height() > MAX_IMAGE_PIXELS:
                    raise ValueError('图片超过 6400 万像素安全上限，请裁剪后重试；原文件不会被修改')
                # Decode once to validate, preserving orientation and all original pixels.
                image = reader.read();reader=None
                if image.isNull():
                    raise ValueError('图片无法解码或可用内存不足，请换用较小的图片')
                width,height = image.width(),image.height()
                thumb = image.scaled(QSize(PREVIEW_EDGE,PREVIEW_EDGE),Qt.KeepAspectRatio,Qt.SmoothTransformation) if max(width,height)>PREVIEW_EDGE else image
                info = {'mime':'image/jpeg' if fmt in ('jpg','jpeg') else 'image/'+fmt,
                        'width':width,'height':height,'size':size}
                thumb_temp = self.root/(uuid4().hex+'.tmp')
                meta_temp = self.root/(uuid4().hex+'.tmp')
                try:
                    if not thumb.save(str(thumb_temp),'PNG'):
                        raise OSError('无法保存题图预览，请检查磁盘空间')
                    meta_temp.write_text(json.dumps(info),encoding='utf-8')
                    os.replace(temp,original);os.replace(thumb_temp,preview);os.replace(meta_temp,meta)
                finally:
                    thumb_temp.unlink(missing_ok=True);meta_temp.unlink(missing_ok=True)
                return {'data':ref,**info}
        finally:
            reader=None
            temp.unlink(missing_ok=True)

    def internalize(self, project, *, allow_references=False):
        if not isinstance(project,dict):
            raise ValueError('项目文件格式无效')
        questions=project.get('subjective_questions',[])
        if not isinstance(questions,list):raise ValueError('题目格式无效')
        for q in questions:
            if not isinstance(q,dict):raise ValueError('题目格式无效')
            stem=q.get('stem_image')
            if not stem:continue
            if not isinstance(stem,dict):raise ValueError('题图格式无效')
            data=stem.get('data','')
            if not data:continue
            if isinstance(data,str) and data.startswith(PREFIX):
                if not allow_references:raise ValueError('项目缺少完整题图，请在原 App 中重新保存项目文件')
                asset_info(self.root,data);continue
            if not isinstance(data,str) or len(data)>MAX_IMAGE_BYTES*4//3+16:
                raise ValueError('项目中的单张题图超过 128 MB 安全上限')
            try:raw=base64.b64decode(data,validate=True)
            except (ValueError,UnicodeError) as exc:raise ValueError('项目中的题图数据损坏') from exc
            import io
            info=self.import_stream(io.BytesIO(raw),len(raw))
            stem['data']=info['data'];stem['mime']=info['mime']
        if len(json.dumps(project,ensure_ascii=False).encode('utf-8'))>MAX_METADATA_BYTES:
            raise ValueError('项目文字及布局数据超过 16 MB，不能打开')
        return project

    def read_project(self,path):
        path=Path(path)
        if path.stat().st_size>MAX_PROJECT_BYTES:
            raise ValueError('项目超过 512 MB 安全上限，请拆分为多个答题卡')
        with path.open(encoding='utf-8-sig') as stream:project=json.load(stream)
        return self.internalize(project)

    def portable_chunks(self, project):
        # Replace only validated image fields, never arbitrary user text or paths.
        import copy
        project=copy.deepcopy(project);images={};total=0
        for q in project.get('subjective_questions',[]):
            stem=q.get('stem_image') or {};data=stem.get('data','')
            if not isinstance(data,str) or not data.startswith(PREFIX):continue
            info=asset_info(self.root,data);original=asset_paths(self.root,data)[0]
            token='__papercraft_'+uuid4().hex+'__';stem['data']=token;images[token]=original
            total+=4*((info['size']+2)//3)
        text=json.dumps(project,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        if total+len(text.encode('utf-8'))>MAX_PROJECT_BYTES:
            raise ValueError('项目超过 512 MB 安全上限，请拆分后保存')
        pattern=re.compile('('+'|'.join(map(re.escape,images))+')') if images else None
        for part in pattern.split(text) if pattern else [text]:
            if part not in images:
                yield part.encode('utf-8');continue
            with images[part].open('rb') as stream:
                # A multiple of three keeps independently encoded chunks valid.
                for chunk in iter(lambda:stream.read(3*256*1024),b''):
                    yield base64.b64encode(chunk)
