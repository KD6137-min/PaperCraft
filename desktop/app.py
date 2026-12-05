"""Offline desktop application reusing the current web editor and PDF engine."""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading
import time

from app import APP_VERSION

from PySide6.QtCore import QByteArray, QSettings, QStandardPaths, QTimer, QUrl, Qt, QSize
from PySide6.QtGui import QAction, QFont, QIcon, QDesktopServices, QPixmap, QPainter
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QDialog, QListWidget, QListWidgetItem, QVBoxLayout, QPushButton, QLabel, QWidget, QHBoxLayout, QToolButton
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile,
    QWebEngineScript, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from app.i18n import install_translations
from app.render.fonts import ui_families
from desktop.service import LocalService
from desktop.onboarding import install_onboarding
from desktop.editor_commands import EditorCommands
from desktop.tour_overlay import MenuTourOverlay
from PySide6.QtSvg import QSvgRenderer

TITLE = '答题卡生成器 · 离线版'
ROOT = Path(__file__).resolve().parents[1]


def is_local_url(url, origin):
    return url.scheme() == 'http' and url.host() == '127.0.0.1' and url.port() == QUrl(origin).port()


class LocalRequests(QWebEngineUrlRequestInterceptor):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.origin, self.token = service.origin, service.token

    def interceptRequest(self, info):
        url = info.requestUrl()
        if is_local_url(url, self.origin):
            # Do not lend the credential to a page outside this application.
            first = info.firstPartyUrl()
            if first.isEmpty() or first.scheme() == 'about' or is_local_url(first, self.origin):
                info.setHttpHeader(QByteArray(b'X-Desktop-Token'), QByteArray(self.token.encode('ascii')))
                return
        if url.scheme() == 'data' or url.toString().startswith('blob:' + self.origin + '/'):
            return
        info.block(True)


class DesktopPage(QWebEnginePage):
    def __init__(self, profile, window):
        super().__init__(profile, window)
        self.window = window
        self.featurePermissionRequested.connect(
            lambda origin, feature: self.setFeaturePermission(origin, feature, self.PermissionDeniedByUser))

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        return is_local_url(url, self.window.service.origin) or url.toString().startswith('blob:' + self.window.service.origin + '/')

    def javaScriptConfirm(self, origin, message):
        return QMessageBox.question(self.window, TITLE, message, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def javaScriptAlert(self, origin, message):
        QMessageBox.information(self.window, TITLE, message)

    def javaScriptConsoleMessage(self, level, message, line, source):
        logging.getLogger('desktop.browser').warning('%s:%s %s', QUrl(source).path(), line, message)


class DesktopWindow(QMainWindow):
    def __init__(self, service, *, page_class=DesktopPage, settings=None, updater=None, storage=None):
        super().__init__()
        self.service = service
        self.updater = updater
        self.storage = storage
        self._draft_flushed = False
        self.prefs = settings or QSettings('PaperCraft', 'OfflineAnswerCard')
        self._checking_close = False
        self._close_serial = 0
        self._closing = False
        self._shutdown_done = threading.Event()
        self._downloads = set()
        self.setWindowTitle(f'{TITLE} · {APP_VERSION}')
        self.setWindowIcon(QIcon(str(ROOT / 'app/resources/app_icon.ico')))
        self.resize(1440, 950)
        self.setMinimumSize(1000, 650)
        geometry = self.prefs.value('window_geometry')
        if geometry:
            self.restoreGeometry(geometry)
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        # Off-the-record profile: no remote cookies, browsing history, or cached papers.
        self.profile = QWebEngineProfile(self)
        self.profile.setHttpCacheType(QWebEngineProfile.NoCache)
        self.requests = LocalRequests(service, self.profile)
        self.profile.setUrlRequestInterceptor(self.requests)
        self.page = page_class(self.profile, self)
        self.view.setPage(self.page)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        settings = self.page.settings()
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, False)
        settings.setAttribute(QWebEngineSettings.PdfViewerEnabled, False)
        script = QWebEngineScript()
        script.setName('offline-shell')
        script.setInjectionPoint(QWebEngineScript.DocumentCreation)
        script.setWorldId(QWebEngineScript.MainWorld)
        script.setRunsOnSubFrames(False)
        self.editor_commands = EditorCommands(self)
        self.onboarding_channel, self.onboarding_preferences, onboarding_script = install_onboarding(self.page, self.prefs, self.editor_commands)
        script.setSourceCode("Object.defineProperty(window,'__PAPER_DESKTOP__',{value:true});\n" + onboarding_script)
        self.page.scripts().insert(script)
        self.profile.downloadRequested.connect(self.on_download)
        self.view.loadFinished.connect(self.on_loaded)
        self.page.renderProcessTerminated.connect(self.on_renderer_stopped)
        self.statusBar().showMessage('正在启动本机排版引擎…')
        file_menu = self.build_editor_menus()
        if storage:
            files = file_menu.addMenu('文件与存储')
            for label, folder in (('打开答题卡文件夹', storage.projects), ('打开导出文件夹', storage.exports),
                                  ('打开软件目录', storage.root)):
                action = QAction(label, self)
                action.triggered.connect(lambda _=False, path=folder: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
                files.addAction(action)
            manage = QAction('管理恢复草稿', self)
            manage.triggered.connect(self.manage_drafts)
            files.addAction(manage)
            clean = QAction('清理临时缓存（不删除草稿）', self)
            clean.triggered.connect(self.clean_cache)
            files.addAction(clean)
        help_menu=self.menuBar().addMenu('帮助')
        self.onboarding_action = QAction('新手引导', self)
        self.onboarding_action.triggered.connect(self.show_onboarding)
        help_menu.addAction(self.onboarding_action)
        help_menu.addSeparator()
        about=QAction('关于 · '+APP_VERSION,self)
        about.triggered.connect(lambda:QMessageBox.information(self,TITLE,'答题卡生成器 '+APP_VERSION+'\n'+('安装版：更新在后台下载，正常退出后安装。' if updater else '便携/开发版：请通过安装包迁移到安装版。')+'\n草稿保存在本机，请继续手动保存项目备份。'))
        help_menu.addAction(about)
        check=QAction('检查更新',self)
        check.triggered.connect(lambda:updater.check(manual=True) if updater else QMessageBox.information(self,TITLE,'当前为便携或开发版，不自动替换此文件夹。使用安装版后可覆盖升级，项目文件无需搬入安装目录。'))
        help_menu.addAction(check)
        if updater:
            updater.message.connect(lambda text:self.statusBar().showMessage(text))
            QTimer.singleShot(15000,updater.check)
        self.editor_commands.stateChanged.connect(self.refresh_editor_actions)
        self.tour_overlay = MenuTourOverlay(self.menuBar(), {'files': self.file_menu, 'history': self.edit_menu, 'help': help_menu}, self.quick_buttons)
        self.editor_commands.tourHighlighted.connect(self.tour_overlay.highlight)
        self.refresh_editor_actions({"busy": True})
        self.view.load(QUrl(service.origin + '/'))

    def build_editor_menus(self):
        files = self.menuBar().addMenu('文件')
        edit = self.menuBar().addMenu('编辑')
        self.file_menu, self.edit_menu = files, edit
        self.editor_actions = {}
        for menu, key, label, shortcut in (
            (files, 'new', '新建', 'Ctrl+N'), (files, 'open', '打开…', 'Ctrl+O'),
            (files, 'save', '保存', 'Ctrl+S'), (files, 'saveAs', '另存为…', 'Ctrl+Shift+S'),
            (files, 'pdf', '导出 PDF…', ''), (edit, 'undo', '撤销', 'Ctrl+Z'),
            (edit, 'redo', '重做', 'Ctrl+Y')):
            action = QAction(label, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(lambda _=False, command=key: self.editor_command(command))
            menu.addAction(action)
            self.editor_actions[key] = action
        files.addSeparator()
        toolbar = QWidget(self.menuBar())
        row = QHBoxLayout(toolbar)
        row.setContentsMargins(8, 2, 12, 2)
        row.setSpacing(4)
        paths = {
            'pdf': '<path d="M14 2H6v20h12V6zM14 2v5h5M12 10v7m-3-3 3 3 3-3"/>',
            'undo': '<path d="m9 5-6 5 6 5M3 10h11a6 6 0 0 1 0 12"/>',
            'redo': '<path d="m15 5 6 5-6 5m6-5H10a6 6 0 0 0 0 12"/>',
        }
        self.quick_buttons = {}
        for key in ('pdf', 'undo', 'redo'):
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#28624e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + paths[key] + '</svg>').encode()
            pix = QPixmap(24, 24)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            QSvgRenderer(QByteArray(svg)).render(painter)
            painter.end()
            action = self.editor_actions[key]
            action.setIcon(QIcon(pix))
            button = QToolButton(toolbar)
            button.setDefaultAction(action)
            button.setIconSize(QSize(21, 21))
            button.setAutoRaise(True)
            button.setAccessibleName({'pdf': '导出 PDF', 'undo': '撤销', 'redo': '重做'}[key])
            if key == 'pdf':
                button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                action.setIconText('PDF')
            row.addWidget(button)
            self.quick_buttons[key] = button
        self.menuBar().setCornerWidget(toolbar, Qt.TopRightCorner)
        return files

    def editor_command(self, command):
        if self._closing:
            return
        self.page.runJavaScript(f'Boolean(window.paperDesktop?.command?.({json.dumps(command)}))', 0,
            lambda accepted: None if accepted else self.statusBar().showMessage('请等待当前操作完成后重试。', 5000))

    def refresh_editor_actions(self, state):
        blocked = bool(state.get('busy') or state.get('tour'))
        for key, action in self.editor_actions.items():
            action.setEnabled(not blocked and (state.get('canUndo', False) if key == 'undo' else state.get('canRedo', False) if key == 'redo' else True))
        for key, label in (('undo', '撤销'), ('redo', '重做')):
            detail = state.get(key + 'Label')
            text = label + ('：' + detail if detail else '')
            self.editor_actions[key].setToolTip(text + ('（Ctrl+Z）' if key == 'undo' else '（Ctrl+Y）'))
        self.editor_actions['pdf'].setToolTip('导出 PDF，用于查看和打印')
        name = self.editor_commands.current_path.name if self.editor_commands.current_path else '未命名答题卡'
        self.setWindowTitle(name + (' *' if state.get('dirty') else '') + ' — ' + TITLE + ' · ' + APP_VERSION)


    def choose_open_path(self):
        default = str(self.storage.projects) if self.storage else QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        path, _ = QFileDialog.getOpenFileName(self, '打开答题卡项目', self.prefs.value('project_directory', default), '答题卡项目 (*.jypaper)')
        return path

    def show_onboarding(self):
        if self._closing:
            return
        def checked(started):
            if not started and not self._closing:
                self.statusBar().showMessage('请先完成当前操作，等待预览加载后再打开新手引导。', 6000)
        self.page.runJavaScript('Boolean(window.paperDesktop?.startOnboarding?.())', 0, checked)

    def clean_cache(self):
        from desktop.storage_layout import TempSession
        try:
            sessions = self.storage.cache / 'sessions'
            if sessions.exists(): TempSession.cleanup(sessions)
            QMessageBox.information(self, TITLE, '已清理不再使用的临时缓存。正在使用的文件、答题卡和恢复草稿不会删除。')
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, TITLE, '暂时无法清理：' + str(error))

    def manage_drafts(self):
        dialog = QDialog(self); dialog.setWindowTitle('管理恢复草稿'); dialog.resize(620, 400)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel('恢复请使用编辑页面中的“恢复草稿”。删除不会影响已保存的 .jypaper。\n正在使用的草稿受保护；未保存内容的最后一份草稿请勿删除。'))
        items = QListWidget(dialog); layout.addWidget(items)
        def reload():
            items.clear()
            for record in self.service.server.drafts.list():
                stamp = time.strftime('%Y-%m-%d %H:%M', time.localtime(record['updated'] / 1000))
                row = QListWidgetItem(stamp + '  ' + record['title'])
                row.setData(Qt.UserRole, record['id']); items.addItem(row)
        def delete():
            row = items.currentItem()
            if row is None: return
            if QMessageBox.question(dialog, '删除恢复草稿', '确定删除选中的草稿及其上一份备份？此操作不能撤销。',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes: return
            try:
                self.service.server.drafts.delete(row.data(Qt.UserRole))
                reload()
            except (OSError, ValueError, RuntimeError) as error:
                QMessageBox.warning(dialog, TITLE, str(error))
        button = QPushButton('删除选中的草稿', dialog); button.clicked.connect(delete); layout.addWidget(button)
        reload(); dialog.exec()

    def on_loaded(self, ok):
        if self._closing:
            return
        self.statusBar().showMessage('离线运行 · 项目和题图仅在本机处理' if ok else '页面加载失败，请关闭后重新启动应用。')
        if ok and self.updater:
            from desktop.update_storage import read_state
            if read_state(self.updater.cache).get('status')=='failed':
                self.statusBar().showMessage('上次更新未通过验收，已恢复原版；草稿保留。可在“帮助”中手动检查更新。')

    def on_renderer_stopped(self, status, code):
        if not self._closing:
            self.statusBar().showMessage('编辑页面异常退出。请重新启动后点击“恢复草稿”；最后尚未写入的修改可能丢失。')
            logging.error('Editor renderer stopped: %s %s', status, code)

    def choose_save_path(self, name):
        suffix = Path(name).suffix.lower()
        filters = {'.pdf': 'PDF 文件 (*.pdf)', '.jypaper': '答题卡项目 (*.jypaper)'}
        default = (self.storage.exports if suffix == '.pdf' else self.storage.projects) if self.storage else QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        folder = self.prefs.value('pdf_directory' if suffix == '.pdf' else 'project_directory', str(default))
        path, _ = QFileDialog.getSaveFileName(self, '保存 PDF' if suffix == '.pdf' else '保存答题卡项目',
                                             str(Path(folder) / name), filters[suffix])
        if path and not path.lower().endswith(suffix):
            path += suffix
            if Path(path).exists() and QMessageBox.question(self, TITLE, '文件已存在，是否覆盖？',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return ''
        return path

    def download_result(self, url, success):
        self.page.runJavaScript(f'window.paperDesktop?.downloadFinished({json.dumps(url)},{str(success).lower()})')

    def on_download(self, item):
        url = item.url().toString()
        name = Path(item.suggestedFileName()).name
        if not url.startswith('blob:' + self.service.origin + '/') or Path(name).suffix.lower() not in {'.pdf', '.jypaper'}:
            item.cancel()
            self.download_result(url, False)
            return
        path = self.choose_save_path(name)
        if not path:
            item.cancel()
            self.download_result(url, False)
            return
        path = Path(path)
        item.setDownloadDirectory(str(path.parent))
        item.setDownloadFileName(path.name)
        self._downloads.add(item)
        finished = False

        def changed():
            nonlocal finished
            if finished or not item.isFinished():
                return
            finished = True
            self._downloads.discard(item)
            success = item.state() == QWebEngineDownloadRequest.DownloadCompleted
            self.download_result(url, success)
            if success:
                self.prefs.setValue('pdf_directory' if path.suffix.lower() == '.pdf' else 'project_directory', str(path.parent))
                self.statusBar().showMessage(f'已保存：{path}', 8000)
            else:
                self.statusBar().showMessage('文件未保存：' + item.interruptReasonString(), 10000)
        item.isFinishedChanged.connect(changed)
        item.accept()
        changed()

    def confirm_discard(self):
        box = QMessageBox(QMessageBox.Warning, TITLE, '当前答题卡尚未手动保存。退出前会尝试保存本机草稿，但草稿不能替代项目文件备份。是否退出？', parent=self)
        leave = box.addButton('不保存并退出', QMessageBox.DestructiveRole)
        cancel = box.addButton('返回编辑', QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() == leave

    def confirm_close_without_draft(self):
        box = QMessageBox(QMessageBox.Warning, TITLE,
            '本机草稿保存失败，已取消自动更新。建议返回编辑并手动保存项目。仍然退出可能丢失未保存的修改。', parent=self)
        leave = box.addButton('仍然退出，不安装更新', QMessageBox.DestructiveRole)
        cancel = box.addButton('返回编辑', QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() == leave

    def closeEvent(self, event):
        if self._shutdown_done.is_set():
            event.accept()
            return
        event.ignore()
        if self._closing or self._checking_close:
            return
        self._checking_close = True
        self._close_serial += 1
        serial = self._close_serial
        def received(payload):
            if serial == self._close_serial and self._checking_close:
                self.check_close(payload)
        # Even a crashed renderer must not trap the user in an unclosable window.
        QTimer.singleShot(3000, lambda: received(None))
        # Blur commits a score/text edit before evaluating the unsaved guard.
        self.page.runJavaScript("document.activeElement?.blur(); JSON.stringify(window.paperDesktop?.state() ?? {dirty:true,busy:false})", 0, received)

    def check_close(self, payload):
        self._checking_close = False
        if self._closing:
            return
        try:
            state = json.loads(payload or '{}')
        except (TypeError, ValueError):
            state = {'dirty': True}
        if state.get('busy') or self._downloads:
            self.statusBar().showMessage('正在生成预览或保存文件，请完成后再关闭。', 6000)
            return
        if state.get('dirty', True) and not self.confirm_discard():
            return
        if not payload:
            # A crashed renderer cannot flush; explicit discard may close, but never install an update.
            self.begin_shutdown()
            return
        self.flush_before_close()

    def flush_before_close(self):
        self._checking_close = True
        self.view.setEnabled(False)
        deadline = time.monotonic() + 15
        self.page.runJavaScript("window.__draftCloseResult=null; window.paperDesktop.flushDraft().then(()=>window.__draftCloseResult='ok').catch(e=>window.__draftCloseResult='error:'+e.message)")
        self._draft_close_timer = QTimer(self)
        def checked(value):
            if not self._checking_close:
                return
            if value == 'ok':
                self._draft_close_timer.stop()
                self._checking_close = False
                self._draft_flushed = True
                self.begin_shutdown()
            elif value or time.monotonic() > deadline:
                self._draft_close_timer.stop()
                self._checking_close = False
                self.view.setEnabled(True)
                self.statusBar().showMessage('草稿未保存，已取消退出和更新。请手动保存项目后重试。')
                if self.confirm_close_without_draft():
                    self._draft_flushed = False
                    self.begin_shutdown()
        self._draft_close_timer.timeout.connect(lambda: self.page.runJavaScript('window.__draftCloseResult', 0, checked))
        self._draft_close_timer.start(100)

    def begin_shutdown(self):
        if self._closing:
            return
        self._closing = True
        if self.updater:self.updater.stop()
        self.prefs.setValue('window_geometry', self.saveGeometry())
        self.view.setEnabled(False)
        self.view.stop()
        self.statusBar().showMessage('正在关闭本机排版服务…')
        self._shutdown_timer = QTimer(self)
        self._shutdown_timer.timeout.connect(self.finish_shutdown)
        self._shutdown_timer.start(100)
        def stop():
            try:
                self.service.stop()
            finally:
                self._shutdown_done.set()
        threading.Thread(target=stop, name='desktop-shutdown', daemon=True).start()

    def finish_shutdown(self):
        if self._shutdown_done.is_set():
            self._shutdown_timer.stop()
            self.close()


def main(argv=None, *, running=None, storage=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--smoke-test', metavar='DIRECTORY', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    app = QApplication([sys.argv[0]])
    app.setApplicationName('PaperCraftDesktop')
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName('PaperCraft')
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('PaperCraft.AnswerCard.Offline')
    from desktop.storage_layout import select_layout
    storage = storage or select_layout(sys.executable, frozen=getattr(sys, 'frozen', False),
                                       smoke=args.smoke_test, development_root=ROOT)
    data_root = storage.data
    logs = storage.logs
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / 'desktop.log', maxBytes=1_000_000, backupCount=2, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], format='%(asctime)s %(levelname)s %(message)s')
    service = None
    updater = None
    try:
        if sys.platform == 'win32' and running is None and not args.smoke_test:
            from desktop.windows_lifecycle import register_running
            running=register_running(probe=bool(args.smoke_test))
        if getattr(sys,'frozen',False) and not args.smoke_test:
            from desktop.update_storage import installation
            try:installation(Path(sys.executable).parent)
            except (ValueError,OSError):pass
            else:
                from desktop.updater import UpdateController
                updater=UpdateController(Path(sys.executable).parent,data_root,cache=storage.updates)
        install_translations(app)
        font = QFont()
        font.setFamilies(ui_families())
        font.setPointSize(9)
        app.setFont(font)
        service = LocalService(draft_root=storage.drafts).start()
        preferences = QSettings(str(storage.preferences), QSettings.IniFormat)
        if not args.smoke_test and not preferences.contains('layout_initialized'):
            old = QSettings('PaperCraft', 'OfflineAnswerCard')
            if old.contains('window_geometry'): preferences.setValue('window_geometry', old.value('window_geometry'))
            preferences.setValue('layout_initialized', True)
        window = DesktopWindow(service, settings=preferences, updater=updater, storage=storage)
        if args.smoke_test:
            from desktop.smoke import install_smoke_test
            install_smoke_test(app, window, Path(args.smoke_test))
        window.show()
        result = app.exec()
        # Delete the page before its profile (Qt WebEngine lifetime requirement).
        window.view.setPage(None)
        window.page.deleteLater()
        app.processEvents()
        if updater:
            updater.stop();updater.join()
            updater.launch_on_exit(window._draft_flushed)
        return result
    except Exception:
        logging.exception('Desktop startup failed')
        QMessageBox.critical(None, TITLE, f'启动失败，请查看日志：\n{logs / "desktop.log"}')
        return 1
    finally:
        if updater:updater.stop();updater.join()
        if service is not None:
            service.stop()
        if running:running.close()
