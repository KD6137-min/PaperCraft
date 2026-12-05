import json
from pathlib import Path
import os
import tempfile
import uuid
import pytest
from desktop.storage_layout import StorageLayout, installed_layout, select_layout, TempSession, migrate_drafts, remove_tree
from desktop.update_storage import CacheLock
from desktop.drafts import DraftStore
from desktop.release_config import PRODUCT


def installed(tmp_path):
    layout=StorageLayout.at(tmp_path/'答题卡生成器').prepare()
    layout.program.mkdir()
    (layout.program/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion=1.1.0\nLayout=2',encoding='utf-8')
    return layout


def test_installed_paths_stay_inside_selected_root(tmp_path):
    layout=installed(tmp_path)
    chosen=select_layout(layout.program/'答题卡生成器.exe',frozen=True,platform='win32')
    assert chosen==layout
    for path in (layout.projects,layout.exports,layout.preferences,layout.cache,layout.logs,layout.drafts,layout.updates):
        assert path.is_relative_to(layout.root)


def test_smoke_storage_is_isolated(tmp_path):
    layout=installed(tmp_path)
    isolated=select_layout(layout.program/'答题卡生成器.exe',frozen=True,smoke=tmp_path/'probe')
    assert not isolated.root.is_relative_to(layout.root)
    assert not layout.preferences.exists()
    assert isolated.projects.is_relative_to(isolated.root)
    assert isolated.exports.is_relative_to(isolated.root)


def test_development_storage_does_not_use_system_appdata(tmp_path):
    layout=select_layout('C:/Python/python.exe',frozen=False,development_root=tmp_path)
    assert layout.root==tmp_path/'build/desktop-local'
    assert layout.data==tmp_path/'build/desktop-local/软件数据'
    assert layout.projects==tmp_path/'我的答题卡'
    assert layout.exports==tmp_path/'导出文件'


def test_temp_directory_redirect_and_active_session_protection(tmp_path):
    layout=installed(tmp_path); before=os.environ.get('TEMP')
    session=TempSession(layout.cache)
    try:
        path=session.path/'temp.bin';path.write_bytes(b'data')
        assert Path(tempfile.gettempdir())==session.path
        TempSession.cleanup(session.base)
        assert path.exists()
    finally:session.close()
    assert not session.path.exists() and os.environ.get('TEMP')==before


def test_only_marked_abandoned_sessions_are_cleaned(tmp_path):
    base=tmp_path/'sessions';base.mkdir()
    stale=base/uuid.uuid4().hex;stale.mkdir();(stale/'.papercraft-session').write_text(PRODUCT)
    (stale/'tmp.bin').write_bytes(b'temp')
    unknown=base/uuid.uuid4().hex;unknown.mkdir();(unknown/'期末.jypaper').write_bytes(b'keep')
    TempSession.cleanup(base)
    assert not stale.exists() and (unknown/'期末.jypaper').read_bytes()==b'keep'


def test_tree_cleanup_refuses_parent_and_escape(tmp_path):
    with pytest.raises(ValueError):remove_tree(tmp_path,tmp_path)
    with pytest.raises(ValueError):remove_tree(tmp_path.parent,tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows cache locks and junctions")
def test_junction_cannot_redirect_cleanup(tmp_path):
    import subprocess
    root=tmp_path/'cache';root.mkdir();outside=tmp_path/'teacher';outside.mkdir()
    paper=outside/'paper.jypaper';paper.write_bytes(b'keep')
    junction=root/'link'
    result=subprocess.run(['cmd','/c','mklink','/J',str(junction),str(outside)],capture_output=True)
    if result.returncode:pytest.skip('junction creation unavailable')
    try:
        with pytest.raises(ValueError):remove_tree(root,tmp_path)
        assert paper.read_bytes()==b'keep'
    finally:os.rmdir(junction)  # Removes the junction itself, never its target.


def test_old_drafts_are_copied_without_overwriting_conflicts(tmp_path):
    layout=installed(tmp_path);old=DraftStore(tmp_path/'old/drafts')
    document=str(uuid.uuid4());project={'subjective_questions':[], 'course_name':'旧稿'}
    old.save(document,1,project)
    new=DraftStore(layout.drafts);new.save(document,1,{'subjective_questions':[],'course_name':'新版稿'})
    migrate_drafts(layout,tmp_path/'old');migrate_drafts(layout,tmp_path/'old')
    assert len(new.list())==2
    assert new.read(document)['project']['course_name']=='新版稿'
    assert old.read(document)['project']['course_name']=='旧稿'


def test_draft_delete_is_explicit_and_protects_other_window(tmp_path):
    first=DraftStore(tmp_path);other=DraftStore(tmp_path)
    doc=str(uuid.uuid4());first.claim(doc);first.save(doc,1,{'subjective_questions':[]})
    with pytest.raises(ValueError):first.delete(doc)
    with pytest.raises(ValueError):other.delete(doc)
    first.close();other.delete(doc)
    assert not first.path(doc).exists()


def test_save_locations_are_separate(tmp_path,qapp,monkeypatch):
    from PySide6.QtCore import QSettings
    from desktop.app import DesktopWindow,QFileDialog
    from types import SimpleNamespace
    storage=installed(tmp_path)
    window=SimpleNamespace(storage=storage,prefs=QSettings(str(storage.preferences),QSettings.IniFormat))
    paths=[]
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args:(paths.append(args[2]) or '', ''))
    DesktopWindow.choose_save_path(window,'paper.jypaper')
    DesktopWindow.choose_save_path(window,'paper.pdf')
    assert Path(paths[0]).parent==storage.projects
    assert Path(paths[1]).parent==storage.exports


def test_interactive_preview_exposes_stable_teacher_folders_but_keeps_data_isolated(tmp_path):
    source=tmp_path/'PaperCraft';preview=source/'build/dev-preview-20261205'
    layout=select_layout('python.exe',frozen=False,development_root=source,preview=preview)
    assert layout.root==preview/'isolated-storage'
    assert layout.data==preview/'isolated-storage/软件数据'
    assert layout.projects==source/'我的答题卡'
    assert layout.exports==source/'导出文件'
    assert not (layout.root/'我的答题卡').exists()
    with pytest.raises(ValueError):
        select_layout('python.exe',frozen=False,development_root=source,preview=preview,smoke=source/'build/test')
    with pytest.raises(ValueError):
        select_layout('app.exe',frozen=True,preview=preview)


def test_remembered_internal_defaults_are_redirected_without_moving_files(tmp_path):
    layout=select_layout('python.exe',frozen=False,development_root=tmp_path)
    old=layout.root/'我的答题卡';old.mkdir();paper=old/'原文件.jypaper';paper.write_bytes(b'keep original')
    exports=layout.root/'导出文件';exports.mkdir()
    assert layout.document_folder(str(old))==layout.projects
    assert layout.document_folder(str(exports),pdf=True)==layout.exports
    other=tmp_path/'教师指定位置';other.mkdir()
    assert layout.document_folder(str(other))==other
    assert layout.document_folder(str(other),pdf=True)==other
    assert layout.document_folder('relative-folder')==layout.projects
    assert layout.document_folder(str(tmp_path/'missing'))==layout.projects
    assert paper.read_bytes()==b'keep original'


def test_automatic_startup_and_exit_cleanup_never_touches_teacher_files_or_drafts(tmp_path):
    layout=StorageLayout.at(tmp_path/'internal').with_documents(tmp_path/'PaperCraft').prepare()
    kept=[layout.projects/'试卷.jypaper',layout.exports/'试卷.pdf',layout.drafts/'草稿.json',layout.preferences]
    for path in kept:path.write_bytes(b'keep')
    base=layout.cache/'sessions';base.mkdir()
    abandoned=base/uuid.uuid4().hex;abandoned.mkdir()
    (abandoned/'.papercraft-session').write_text(PRODUCT)
    (abandoned/'leftover.tmp').write_bytes(b'temp')
    session=TempSession(layout.cache)
    try:
        assert not abandoned.exists()
        active=session.path/'in-use.tmp';active.write_bytes(b'active')
        TempSession.cleanup(base)
        assert active.exists()
    finally:session.close()
    assert not session.path.exists()
    assert all(path.read_bytes()==b'keep' for path in kept)


def test_cache_lock_is_cross_platform_and_exclusive(tmp_path):
    first=CacheLock(tmp_path)
    try:
        with pytest.raises(RuntimeError):CacheLock(tmp_path)
    finally:first.__exit__(None,None,None)
    with CacheLock(tmp_path):pass


def test_frozen_macos_uses_user_library_and_documents_not_app_bundle(tmp_path):
    bundle=tmp_path/'Applications/答题卡生成器.app/Contents/MacOS/答题卡生成器'
    home=tmp_path/'Users/teacher'
    layout=select_layout(bundle,frozen=True,platform='darwin',home=home)
    assert layout.root==home/'Library/Application Support/PaperCraft'
    assert layout.projects==home/'Documents/PaperCraft/我的答题卡'
    assert layout.exports==home/'Documents/PaperCraft/导出文件'
    for path in (layout.data,layout.drafts,layout.logs,layout.cache,layout.preferences):
        assert path.is_relative_to(home/'Library/Application Support/PaperCraft')
        assert not path.is_relative_to(bundle.parents[2])
