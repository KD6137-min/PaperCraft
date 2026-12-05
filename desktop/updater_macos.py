"""Per-user macOS app updates; Windows installer semantics stay untouched.

Only an app installed in /Applications or ~/Applications is eligible. A signed
manifest authenticates the exact DMG before a separate helper replaces the app
after the editor has saved its draft and exited.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

from app import APP_VERSION
from desktop.drafts import atomic_write
from desktop.release_key import PUBLIC_KEY
from desktop.update_manifest import verify_manifest, verify_package
from desktop.update_storage import CacheLock, read_state, write_state
from desktop.updater import download, fetch_manifest

MAC_MANIFEST_URL = 'https://47.109.153.33/answer-card/updates/macos-arm64.json'
APP_NAME = '答题卡生成器.app'
CHECK_INTERVAL = 86400


def installed_app(executable, *, home=None, applications=None):
    """Return only a real, directly installed bundle; never update a DMG mount."""
    executable = Path(executable).absolute()
    root = executable.parent.parent.parent
    home = Path.home() if home is None else Path(home)
    applications = Path('/Applications') if applications is None else Path(applications)
    if root.name != APP_NAME or executable != root / 'Contents/MacOS/答题卡生成器':
        return None
    if root not in (applications / APP_NAME, home / 'Applications' / APP_NAME):
        return None
    if any(path.is_symlink() for path in (root, root.parent, executable)):
        return None
    return root if root.is_dir() and executable.is_file() else None


class MacUpdateController(QObject):
    message = Signal(str)

    def __init__(self, root, cache, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.cache = Path(cache)
        self.cancel = threading.Event()
        self.thread = None
        self.closing = False

    def check(self, manual=False):
        if self.closing or (self.thread and self.thread.is_alive()):
            return
        if not os.access(self.root.parent, os.W_OK):
            if manual:
                self.message.emit('应用程序目录不可写；请手动安装新版 DMG')
            return
        self.thread = threading.Thread(target=self._check, args=(manual,), name='mac-update-download', daemon=True)
        self.thread.start()

    def _check(self, manual):
        try:
            with CacheLock(self.cache):
                state = read_state(self.cache)
                now = int(time.time())
                if state.get('status') == 'launching' and now - state.get('updated', 0) < 600:
                    return
                (self.cache / 'download.part').unlink(missing_ok=True)
                if not manual and state.get('status') == 'ready':
                    try:
                        data = verify_manifest((self.cache / 'ready-macos.json').read_bytes(), PUBLIC_KEY,
                                               APP_VERSION, platform='macos-arm64')
                        verify_package(self.cache / 'ready.dmg', data)
                    except Exception:
                        state.update(status='stale', next_check=0)
                        write_state(self.cache, state)
                    else:
                        self.message.emit('macOS 更新已就绪；正常退出后将原地安装')
                        return
                if not manual and state.get('next_check', 0) > now:
                    return
                if manual:
                    self.message.emit('正在检查 macOS 更新…')
                raw = fetch_manifest(url=MAC_MANIFEST_URL)
                data = verify_manifest(raw, PUBLIC_KEY, APP_VERSION, allow_current=True,
                                       platform='macos-arm64')
                state.update(next_check=now + CHECK_INTERVAL, failures=0)
                if data['version'] == APP_VERSION:
                    for name in ('ready.dmg', 'ready-macos.json', 'download.part'):
                        (self.cache / name).unlink(missing_ok=True)
                    state['status'] = 'current'
                    write_state(self.cache, state)
                    if manual:
                        self.message.emit('当前已是最新版本 ' + APP_VERSION)
                    return
                if not manual and state.get('failed_version') == data['version']:
                    write_state(self.cache, state)
                    return
                download(data, self.cache, self.cancel.is_set, filename='ready.dmg')
                atomic_write(self.cache / 'ready-macos.json', raw)
                state.update(status='ready', version=data['version'], updated=now, failed_version=None)
                write_state(self.cache, state)
                self.message.emit('macOS 新版 ' + data['version'] + ' 已下载；正常退出后原地安装')
        except Exception as error:
            logging.getLogger('desktop.update').info('Mac update unavailable: %s', error)
            try:
                with CacheLock(self.cache):
                    state = read_state(self.cache)
                    failures = min(6, state.get('failures', 0) + 1)
                    state.update(failures=failures,
                                 next_check=int(time.time()) + min(CHECK_INTERVAL, 1800 * 2 ** (failures - 1)))
                    write_state(self.cache, state)
            except Exception:
                pass
            if manual:
                self.message.emit('暂时无法检查更新；不影响离线编辑和保存。')

    def stop(self):
        self.closing = True
        self.cancel.set()

    def join(self):
        if self.thread:
            self.thread.join(timeout=12)

    def launch_on_exit(self, draft_saved):
        if not draft_saved or (self.thread and self.thread.is_alive()):
            return False
        try:
            if not os.access(self.root.parent, os.W_OK):
                self.message.emit('应用程序目录不可写；请手动安装新版 DMG')
                return False
            with CacheLock(self.cache):
                state = read_state(self.cache)
                if state.get('status') != 'ready':
                    return False
                data = verify_manifest((self.cache / 'ready-macos.json').read_bytes(), PUBLIC_KEY,
                                       APP_VERSION, platform='macos-arm64')
                verify_package(self.cache / 'ready.dmg', data)
                source = Path(sys._MEIPASS) / 'desktop' / 'macos_update_helper.sh'
                helper = self.cache / 'macos-update-helper.sh'
                shutil.copy2(source, helper)
                helper.chmod(0o700)
                state.update(status='launching', updated=int(time.time()))
                write_state(self.cache, state)
                subprocess.Popen(['/bin/bash', str(helper), str(self.root), str(self.cache),
                                  str(os.getpid()), data['version'], data['sha256']],
                                 start_new_session=True, close_fds=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
        except Exception:
            logging.exception('Could not start macOS updater; installed app was not changed')
            try:
                with CacheLock(self.cache):
                    state = read_state(self.cache)
                    state.update(status='stale', next_check=0)
                    write_state(self.cache, state)
            except Exception:
                pass
            return False
