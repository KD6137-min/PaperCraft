"""Native-only reference-answer file dialogs and atomic, bound .jyref saves."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QIODevice, QSaveFile, Slot
from PySide6.QtWidgets import QFileDialog

MAX_REFERENCE_BYTES = 64 * 1024 * 1024
EXAMPLES_ROOT = Path(__file__).resolve().parents[1] / "reference_workbench" / "desktop" / "examples"


class ReferenceFiles(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.paper_path = None
        self.paper_hash = None
        self.answer_path = None
        self.pending_answer = None

    def _paper_digest(self):
        if not self.paper_path or not self.paper_path.is_file():
            raise ValueError('原答题卡文件已移动或删除')
        h = hashlib.sha256()
        with self.paper_path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(block)
        return h.hexdigest()

    @Slot(result='QVariantMap')
    def openPaper(self):
        try:
            chosen = self.window.choose_open_path()
            if not chosen:
                return {'cancelled': True}
            path = Path(chosen)
            assets = getattr(self.window.service, 'assets', None)
            if assets:
                project = assets.read_project(path)
            else:
                if path.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError('项目超过安全大小限制')
                project = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(project, dict) or project.get('schema_version', '1.0') != '1.0':
                raise ValueError('答题卡项目格式不受支持')
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            digest = digest.hexdigest()
            self.paper_path, self.paper_hash, self.answer_path = path, digest, None
            self.pending_answer = None
            return {'success': True, 'project': json.dumps(project, ensure_ascii=False),
                    'sha256': digest, 'name': path.name}
        except (OSError, ValueError, TypeError, MemoryError) as exc:
            return {'error': str(exc)}

    @Slot(result='QVariantMap')
    def openExample(self):
        """Read the bundled, explicitly fictional example; saves always make a copy."""
        try:
            path = EXAMPLES_ROOT / 'demo.jypaper'
            raw = path.read_bytes()
            project = json.loads(raw)
            content = (EXAMPLES_ROOT / 'demo.jyref').read_text(encoding='utf-8')
            document = json.loads(content)
            digest = hashlib.sha256(raw).hexdigest()
            if document.get('project_sha256') != digest:
                raise ValueError('示例文件校验失败')
            self.paper_path, self.paper_hash, self.answer_path = path, digest, None
            self.pending_answer = None
            return {'success': True, 'project': json.dumps(project, ensure_ascii=False),
                    'sha256': digest, 'content': content, 'name': '综合练习 · 100 分（演示示例）'}
        except (OSError, ValueError, UnicodeError) as exc:
            return {'error': str(exc)}

    @Slot(result='QVariantMap')
    def openAnswer(self):
        try:
            if not self.paper_path:
                raise ValueError('请先打开对应的答题卡项目')
            if self._paper_digest() != self.paper_hash:
                raise ValueError('原答题卡文件已更改，请重新打开项目')
            path, _ = QFileDialog.getOpenFileName(self.window, '打开参考答案',
                        str(self.paper_path.parent), '参考答案 (*.jyref)')
            if not path:
                return {'cancelled': True}
            target = Path(path)
            if target.suffix.lower() != '.jyref':
                raise ValueError('请选择 .jyref 参考答案文件')
            if target.stat().st_size > MAX_REFERENCE_BYTES:
                raise ValueError('参考答案文件超过 64 MB')
            text = target.read_text(encoding='utf-8-sig')
            token = uuid4().hex
            self.pending_answer = (token, target)
            return {'success': True, 'content': text, 'name': target.name, 'token': token}
        except (OSError, ValueError, UnicodeError) as exc:
            return {'error': str(exc)}

    @Slot(str, result=bool)
    def acceptAnswer(self, token):
        if not self.pending_answer or self.pending_answer[0] != token:
            return False
        self.answer_path = self.pending_answer[1]
        self.pending_answer = None
        return True

    @Slot(str, bool, result='QVariantMap')
    def saveAnswer(self, content, save_as):
        try:
            if not self.paper_path or self._paper_digest() != self.paper_hash:
                raise ValueError('原答题卡文件已更改，请重新打开项目，未保存答案')
            raw = content.encode('utf-8')
            if len(raw) > MAX_REFERENCE_BYTES:
                raise ValueError('参考答案超过 64 MB')
            document = json.loads(content)
            if (not isinstance(document, dict) or document.get('format') != 'papercraft-desktop-reference'
                    or document.get('schema_version') != 2 or document.get('project_sha256') != self.paper_hash):
                raise ValueError('参考答案格式或答题卡绑定信息无效')
            if save_as or not self.answer_path:
                suggested = self.paper_path.with_suffix('.jyref')
                if self.paper_path.resolve().is_relative_to(EXAMPLES_ROOT.resolve()):
                    storage = getattr(self.window, 'storage', None)
                    suggested = (storage.projects if storage else Path.home()) / '综合练习-参考答案.jyref'
                path, _ = QFileDialog.getSaveFileName(self.window, '保存参考答案',
                    str(suggested), '参考答案 (*.jyref)')
                if not path:
                    return {'cancelled': True}
                target = Path(path)
            else:
                target = self.answer_path
            if target.suffix.lower() != '.jyref':
                raise ValueError('只能保存为 .jyref 文件')
            if target.resolve().is_relative_to(EXAMPLES_ROOT.resolve()):
                raise ValueError('内置示例不能覆盖，请另存到自己的文件夹')
            if target.resolve() == self.paper_path.resolve():
                raise ValueError('不能覆盖答题卡项目')
            if target.exists():
                if target.stat().st_size > MAX_REFERENCE_BYTES:
                    raise ValueError('目标文件超过安全大小限制，请另存新文件')
                try:
                    previous = json.loads(target.read_text(encoding='utf-8-sig'))
                except (ValueError, UnicodeError) as exc:
                    raise ValueError('目标文件不是有效参考答案，请另存新文件') from exc
                if (not isinstance(previous, dict)
                        or previous.get('format') != document['format']
                        or previous.get('schema_version') != 2
                        or previous.get('project_sha256') != self.paper_hash):
                    raise ValueError('目标文件属于旧原型或其他答题卡，请另存新文件')
            file = QSaveFile(str(target))
            if not file.open(QIODevice.WriteOnly):
                raise OSError(file.errorString())
            if file.write(raw) != len(raw):
                file.cancelWriting()
                raise OSError(file.errorString())
            if not file.commit():
                raise OSError(file.errorString())
            self.answer_path = target
            return {'success': True, 'name': target.name}
        except (OSError, ValueError, TypeError, MemoryError) as exc:
            return {'error': str(exc)}
