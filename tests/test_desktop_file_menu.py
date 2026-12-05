from PySide6.QtWidgets import QMainWindow
from desktop.app import DesktopWindow
from desktop.storage_layout import StorageLayout


def test_file_menu_is_flat_and_exposes_only_teacher_actions(qapp,tmp_path):
    window=QMainWindow()
    window.storage=StorageLayout.at(tmp_path/'PaperCraft').prepare()
    commands=[];folders=[]
    window.editor_command=commands.append
    window.open_document_folder=folders.append
    try:
        files=DesktopWindow.build_editor_menus(window)
        actions=[a for a in files.actions() if not a.isSeparator()]
        assert [a.text() for a in actions]==['新建','打开…','保存','另存为…','导出 PDF…','恢复自动草稿…','打开我的答题卡','打开导出文件']
        assert all(a.menu() is None for a in actions)
        assert 'saveDraft' not in window.editor_actions
        window.editor_actions['save'].trigger()
        window.editor_actions['recoverDraft'].trigger()
        assert commands==['save','recoverDraft']
        window.folder_actions['projects'].trigger();window.folder_actions['exports'].trigger()
        assert folders==[window.storage.projects,window.storage.exports]
    finally:window.close()


def test_title_only_shows_document_name_and_unsaved_marker(qapp, tmp_path):
    from types import SimpleNamespace
    window = QMainWindow()
    window.storage = None
    window.editor_command = lambda command: None
    window.editor_commands = SimpleNamespace(current_path=None)
    try:
        DesktopWindow.build_editor_menus(window)
        for path, dirty, expected in (
            (None, False, '未命名答题卡 — 答题卡生成器'),
            (None, True, '未命名答题卡 * — 答题卡生成器'),
            (tmp_path / '期末.jypaper', False, '期末.jypaper — 答题卡生成器'),
            (tmp_path / '期末.jypaper', True, '期末.jypaper * — 答题卡生成器'),
        ):
            window.editor_commands.current_path = path
            DesktopWindow.refresh_editor_actions(window, {'dirty': dirty})
            assert window.windowTitle() == expected
    finally:
        window.close()
