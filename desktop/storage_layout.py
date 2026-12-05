"""Explicit per-user storage; never silently falls back to a different drive."""
from __future__ import annotations
import configparser
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid
import sys
from desktop.release_config import PRODUCT

PROGRAM = '程序文件'
DATA = '软件数据'


def checked(path: Path) -> Path:
    """Reject reparse points, including junctions on Python 3.11."""
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        if part.exists() or part.is_symlink():
            if part.is_symlink() or getattr(part.lstat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError('软件目录不能使用符号链接或目录联接：' + str(part))
    return path


def remove_tree(path, parent):
    path, parent = checked(path), checked(parent)
    if path == parent or not path.is_relative_to(parent):
        raise ValueError('拒绝清理目录范围之外的文件')
    if not path.exists():
        return
    for base, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            checked(Path(base) / name)
    shutil.rmtree(path)


@dataclass(frozen=True)
class StorageLayout:
    root: Path
    program: Path
    data: Path
    projects: Path
    exports: Path

    @classmethod
    def at(cls, root):
        root = checked(root)
        return cls(root, root / PROGRAM, root / DATA, root / '我的答题卡', root / '导出文件')

    def with_documents(self, root):
        """Keep internal data in place while exposing teacher files under a stable root."""
        root = checked(root)
        return replace(self, projects=root / '我的答题卡', exports=root / '导出文件')

    def document_folder(self, remembered=None, *, pdf=False):
        default = self.exports if pdf else self.projects
        if not remembered:
            return default
        try:
            candidate = Path(remembered)
            legacy = self.root / ('导出文件' if pdf else '我的答题卡')
            # Only replace the old internal default. Keep explicit external choices.
            if default != legacy and candidate.is_relative_to(legacy):
                return default
            return candidate if candidate.is_absolute() and candidate.is_dir() else default
        except (OSError, ValueError, TypeError):
            return default

    @property
    def drafts(self): return self.data / '草稿'
    @property
    def logs(self): return self.data / '日志'
    @property
    def updates(self): return self.data / '更新'
    @property
    def cache(self): return self.data / '缓存'
    @property
    def preferences(self): return self.data / '设置' / 'preferences.ini'

    def prepare(self):
        identity = (os.environ.get('USERDOMAIN', '') + '\\' + os.environ.get('USERNAME', '')
                    if os.name == 'nt' else str(os.getuid()))
        owner = checked(self.preferences.parent / 'owner.txt')
        if owner.exists() and owner.read_text(encoding='utf-8') != identity:
            raise ValueError('该软件数据目录属于另一位系统用户')
        for path in (self.projects, self.exports, self.drafts, self.logs, self.updates,
                     self.cache, self.preferences.parent):
            checked(path).mkdir(parents=True, exist_ok=True)
            # Check real write permission instead of trusting the read-only attribute.
            with tempfile.TemporaryFile(dir=path) as probe:
                probe.write(b'PaperCraft'); probe.flush()
        return self


def installed_layout(program):
    program = checked(program)
    ini = configparser.ConfigParser()
    ini.read(program / 'installation.ini', encoding='utf-8-sig')
    if (ini.get('Installation', 'Product', fallback='') == PRODUCT
            and ini.get('Installation', 'Layout', fallback='') == '2'
            and program.name == PROGRAM):
        return StorageLayout.at(program.parent)
    return None


def macos_layout(home=None):
    """Use per-user writable macOS folders; never write beside the .app executable."""
    home = checked(Path(home) if home is not None else Path.home())
    data_root = home / 'Library' / 'Application Support' / 'PaperCraft'
    documents = home / 'Documents' / 'PaperCraft'
    return StorageLayout.at(data_root).with_documents(documents)


def select_layout(executable, *, frozen, smoke=None, development_root=None, preview=None,
                  platform=None, home=None):
    if preview and (smoke or frozen):
        raise ValueError('交互预览不能与隔离测试或正式安装混用')
    if smoke:
        return StorageLayout.at(Path(smoke) / 'isolated-storage').prepare()
    platform = platform or sys.platform
    if frozen and platform == 'darwin':
        return macos_layout(home).prepare()
    program = Path(executable).absolute().parent
    layout = installed_layout(program) if frozen else None
    if layout:
        return layout.prepare()
    if frozen:
        return StorageLayout.at(program).prepare()
    # Teacher files live at ./PaperCraft; development/preview settings and caches stay put.
    source_root = checked(development_root)
    data_root = Path(preview) / 'isolated-storage' if preview else source_root / 'build' / 'desktop-local'
    return StorageLayout.at(data_root).with_documents(source_root).prepare()


class TempSession:
    """A lock protects live windows; only our marked, abandoned sessions are removed."""
    def __init__(self, cache):
        from desktop.update_storage import CacheLock
        self.base = checked(Path(cache) / 'sessions')
        self.base.mkdir(parents=True, exist_ok=True)
        self.cleanup(self.base)
        self.path = self.base / uuid.uuid4().hex
        self.path.mkdir()
        self.lock = CacheLock(self.path)
        (self.path / '.papercraft-session').write_text(PRODUCT, encoding='utf-8')
        self.previous = {key: os.environ.get(key) for key in ('TEMP', 'TMP', 'TMPDIR')}
        self.old_temp = tempfile.tempdir
        for key in self.previous: os.environ[key] = str(self.path)
        tempfile.tempdir = str(self.path)

    @staticmethod
    def cleanup(base):
        from desktop.update_storage import CacheLock
        base = checked(base)
        for path in base.iterdir():
            if len(path.name) != 32 or any(c not in '0123456789abcdef' for c in path.name):
                continue
            try:
                checked(path)
                if (path / '.papercraft-session').read_text(encoding='utf-8') != PRODUCT:
                    continue
                with CacheLock(path): pass
                remove_tree(path, base)
            except (OSError, ValueError, RuntimeError):
                continue

    def close(self):
        for key, value in self.previous.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value
        tempfile.tempdir = self.old_temp
        self.lock.__exit__(None, None, None)
        try: remove_tree(self.path, self.base)
        except (OSError, ValueError): pass  # Chromium children may still be closing; next launch retries.


def migrate_drafts(layout, old_root):
    """Copy valid recovery records, without replacing conflicting or current drafts."""
    import hashlib
    from desktop.drafts import DraftStore, atomic_write
    old_root = checked(old_root)
    source = old_root / 'drafts'
    if not source.is_dir() or source == layout.drafts:
        return
    checked(source)
    source_store = DraftStore(source)
    ledger = layout.preferences.parent / 'legacy-drafts.json'
    try: imported = set(json.loads(ledger.read_text(encoding='utf-8')))
    except FileNotFoundError: imported = set()
    for item in source_store.list():
        checked(source_store.path(item['id']))
        record = source_store.read(item['id'])
        body = json.dumps(record, ensure_ascii=False, sort_keys=True).encode('utf-8')
        fingerprint = str(source) + ':' + hashlib.sha256(body).hexdigest()
        if fingerprint in imported: continue
        target = layout.drafts / (record['id'] + '.json')
        if target.exists():
            try:
                if json.loads(target.read_text(encoding='utf-8')) == record:
                    imported.add(fingerprint); continue
            except (OSError, ValueError): pass
            # Stable alternate ID avoids copying the same conflicting record every startup.
            record['id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, str(source) + hashlib.sha256(body).hexdigest()))
            target = layout.drafts / (record['id'] + '.json')
            if target.exists():
                imported.add(fingerprint); continue
        atomic_write(target, json.dumps(record, ensure_ascii=False).encode('utf-8'))
        imported.add(fingerprint)
    atomic_write(ledger, json.dumps(sorted(imported), ensure_ascii=False).encode('utf-8'))
