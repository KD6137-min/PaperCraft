"""Portable retirement never removes documents, unknown programs or active copies."""
import hashlib
import json
from pathlib import Path
import os
import pytest
from desktop import legacy_migration as migration
from desktop.storage_layout import StorageLayout

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows installer lifecycle")


@pytest.fixture
def old(tmp_path, monkeypatch):
    exe = tmp_path / '旧版' / migration.EXE
    exe.parent.mkdir(); exe.write_bytes(b'trusted old executable')
    monkeypatch.setattr(migration, 'LEGACY_HASHES', {hashlib.sha256(exe.read_bytes()).hexdigest(): exe.stat().st_size})
    return exe


def new(tmp_path):
    exe = tmp_path / '新版' / '程序文件' / migration.EXE
    exe.parent.mkdir(parents=True); exe.write_bytes(b'new')
    return exe


def test_running_legacy_is_recorded_before_exit(old):
    records, blocked = migration.scan(images=[{'pid': 1, 'path': str(old), 'name': old.name}])
    assert blocked == [str(old)] and records[0]['path'] == str(old)
    again, blocked = migration.scan(records, images=[])
    assert not blocked and again == records and old.exists()


def test_manual_closed_copy_is_detected(old):
    records, blocked = migration.scan(selected=old, images=[])
    assert records == [migration.identify(old)] and not blocked


def test_renamed_known_executable_is_detected(old):
    renamed = old.with_name('老师改过名字.exe'); old.rename(renamed)
    assert migration.scan(images=[{'pid': 1, 'name': renamed.name, 'path': str(renamed)}])[1]


def test_unknown_same_name_blocks_but_is_never_deleted(tmp_path):
    path = tmp_path / migration.EXE; path.write_bytes(b'unknown')
    records, blocked = migration.scan(images=[{'pid': 1, 'path': str(path), 'name': path.name}])
    assert blocked and not records
    with pytest.raises(ValueError): migration.scan(selected=path, images=[])
    assert path.exists()


def test_unreadable_same_name_process_blocks():
    records, blocked = migration.scan(images=[{'pid': 123, 'name': migration.EXE, 'path': None}])
    assert blocked and not records


def test_only_exact_verified_exe_removed_after_success(old, tmp_path):
    papers = [old.parent / name for name in ('期末.jypaper', '答题卡.pdf', '图片.png', 'unknown.exe', 'notes.txt')]
    for path in papers: path.write_bytes(b'important')
    records = [migration.identify(old)]
    removed, warnings = migration.cleanup(records, new(tmp_path), validated=True, images=[])
    assert removed == [str(old)] and not warnings and not old.exists()
    assert old.parent.is_dir() and all(p.read_bytes() == b'important' for p in papers)


@pytest.mark.parametrize('mode', ['failed-probe', 'running', 'changed'])
def test_cleanup_keeps_unsafe_or_unverified_old_copy(old, tmp_path, mode):
    records = [migration.identify(old)]
    if mode == 'changed': old.write_bytes(b'something else')
    images = [{'pid': 1, 'path': str(old), 'name': old.name}] if mode == 'running' else []
    removed, warnings = migration.cleanup(records, new(tmp_path), validated=mode != 'failed-probe', images=images)
    assert old.exists() and not removed and warnings


def test_managed_installation_is_not_portable(old):
    (old.parent / 'installation.ini').write_text('[Installation]')
    assert migration.identify(old) is None


def test_finish_failure_retains_old_exe(old, tmp_path, monkeypatch):
    layout = StorageLayout.at(tmp_path / 'install').prepare()
    report = tmp_path / 'report.json'; report.write_text(json.dumps([migration.identify(old)]))
    monkeypatch.setattr(migration, 'probe', lambda *a: False)
    assert migration.main(['finish', '--root', str(layout.root), '--report', str(report)]) == 3
    assert old.exists()


def test_prepare_refuses_unknown_program_directory(tmp_path):
    layout = StorageLayout.at(tmp_path / 'install')
    layout.program.mkdir(parents=True); (layout.program / 'teacher.jypaper').write_bytes(b'keep')
    assert migration.main(['prepare', '--root', str(layout.root), '--report', str(tmp_path / 'r.json')]) == 1
    assert (layout.program / 'teacher.jypaper').read_bytes() == b'keep'


def test_uninstall_keeps_projects_drafts_and_unknown_files(tmp_path):
    layout = StorageLayout.at(tmp_path / 'install').prepare()
    from desktop.release_config import PRODUCT
    layout.program.mkdir()
    (layout.program/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion=1.1.0\nLayout=2',encoding='utf-8')
    preserved = [layout.projects / '期末.jypaper', layout.exports / '试卷.pdf', layout.drafts / 'draft.json',
                 layout.updates / '老师放这里.jypaper', layout.logs / '老师说明.txt']
    for path in preserved: path.write_bytes(b'keep')
    for path in (layout.updates / 'ready.exe', layout.updates / 'rollback.zip', layout.logs / 'desktop.log'):
        path.write_bytes(b'disposable')
    assert migration.main(['uninstall', '--root', str(layout.root), '--report', str(tmp_path / 'r.json')]) == 0
    assert all(p.read_bytes() == b'keep' for p in preserved)
    assert not (layout.updates / 'ready.exe').exists()
    assert not (layout.logs / 'desktop.log').exists()


def test_native_process_enumeration_includes_self():
    assert any(p['pid'] == os.getpid() and p['path'] for p in migration.processes())


def test_managed_process_is_left_to_installer_mutex(old):
    from desktop.release_config import PRODUCT
    (old.parent/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion=1.0.0')
    assert migration.scan(images=[{'pid':1,'path':str(old),'name':old.name}]) == ([],[])


def test_status_report_parent_can_be_missing(tmp_path):
    migration.write_status(tmp_path/'new-temp'/'report.json','ok')
    assert (tmp_path/'new-temp/report.ini').exists()


def test_unwritable_status_does_not_raise_hidden_gui_exception(tmp_path, monkeypatch):
    def denied(*a): raise PermissionError('disk denied')
    monkeypatch.setattr(migration,'write_status',denied)
    assert migration.main(['prepare','--root',str(tmp_path.anchor),'--report',str(tmp_path/'r.json')])==1
