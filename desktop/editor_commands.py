"""Native menus and atomic project file commands for the embedded editor."""
from __future__ import annotations
import json
import re
from pathlib import Path
from uuid import uuid4
from PySide6.QtCore import QObject, QIODevice, QSaveFile, Signal, Slot

MAX_PROJECT_BYTES = 16 * 1024 * 1024


def atomic_project_write(path, content, assets=None):
    data = content.encode('utf-8')
    if len(data) > MAX_PROJECT_BYTES:
        raise ValueError('项目文件不能超过 16 MB')
    if not isinstance(json.loads(content), dict):
        raise ValueError('项目文件格式无效')
    file = QSaveFile(str(path))
    if not file.open(QIODevice.WriteOnly):
        raise OSError(file.errorString())
    try:
        for chunk in assets.portable_chunks(json.loads(content)) if assets else [data]:
            if file.write(chunk) != len(chunk):raise OSError(file.errorString())
    except BaseException:
        file.cancelWriting();raise
    if not file.commit():
        raise OSError(file.errorString())


class EditorCommands(QObject):
    stateChanged = Signal(dict)
    tourHighlighted = Signal(str)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.current_path = None
        self.pending_open = None
        self.state = {}

    @Slot(str)
    def updateState(self, payload):
        if len(payload) > 4096:
            return
        try:
            value = json.loads(payload)
            self.state = {key: bool(value.get(key)) for key in ('dirty','busy','canUndo','canRedo','tour','canRecoverDraft')}
            self.state.update({key: str(value.get(key, ''))[:80] for key in ('undoLabel','redoLabel')})
        except (ValueError, TypeError, AttributeError):
            return
        self.stateChanged.emit(self.state)

    @Slot()
    def newDocument(self):
        self.current_path = None
        self.stateChanged.emit(self.state)

    @Slot(str, bool, result='QVariantMap')
    def saveProject(self, content, save_as):
        try:
            name = (self.current_path.name if self.current_path else
                    str(json.loads(content).get('course_name') or '未命名答题卡')[:50] + '.jypaper')
            # Only native dialogs may choose paths; never accept a filesystem path from JS.
            name = re.sub(r'[\\/:*?"<>|]', '_', name)
            path = self.window.choose_save_path(name) if save_as or not self.current_path else str(self.current_path)
            if not path:
                return {'success': False, 'cancelled': True}
            target = Path(path)
            if target.suffix.lower() != '.jypaper':
                raise ValueError('请选择 .jypaper 项目文件')
            assets=getattr(getattr(self.window,'service',None),'assets',None)
            atomic_project_write(target, content, assets)
            self.current_path = target
            self.window.prefs.setValue('project_directory', str(target.parent))
            self.stateChanged.emit(self.state)
            return {'success': True, 'name': target.name}
        except (OSError, ValueError, TypeError, AttributeError, MemoryError, RecursionError) as error:
            return {'success': False, 'error': str(error) or '处理项目时内存不足，请关闭其他大型软件后重试'}

    @Slot(result='QVariantMap')
    def readProject(self):
        self.pending_open = None
        try:
            chosen = self.window.choose_open_path()
            if not chosen:
                return {'success': False, 'cancelled': True}
            path = Path(chosen)
            assets=getattr(getattr(self.window,'service',None),'assets',None)
            if assets:
                content=json.dumps(assets.read_project(path),ensure_ascii=False)
            else:
                if path.stat().st_size > MAX_PROJECT_BYTES:raise ValueError('项目文件不能超过 16 MB')
                content=path.read_text(encoding='utf-8-sig')
                if not isinstance(json.loads(content),dict):raise ValueError('项目文件格式无效')
            token = uuid4().hex
            self.pending_open = (token, path)
            return {'success': True, 'content': content, 'token': token}
        except (OSError, ValueError, TypeError, MemoryError, RecursionError) as error:
            return {'success': False, 'error': str(error) or '处理项目时内存不足，请关闭其他大型软件后重试'}

    @Slot(str, result=bool)
    def acceptOpen(self, token):
        if not self.pending_open or token != self.pending_open[0]:
            return False
        self.current_path = self.pending_open[1]
        self.pending_open = None
        self.window.prefs.setValue('project_directory', str(self.current_path.parent))
        self.stateChanged.emit(self.state)
        return True

    @Slot(str)
    def highlightTour(self, target):
        if target in ('', 'body', 'files', 'history', 'help', 'pdf'):
            self.tourHighlighted.emit(target)
