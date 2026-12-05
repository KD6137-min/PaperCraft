import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import pytest
from desktop import updater, update_runner, update_storage
from desktop.release_config import PRODUCT

pytestmark=pytest.mark.skipif(sys.platform!="win32",reason="Windows installer lifecycle")


def installed(root,version='1.0.0'):
    root.mkdir(exist_ok=True)
    (root/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion='+version,encoding='utf-8')
    (root/'program.bin').write_bytes(b'old program')
    (root/'installation-files.json').write_text(json.dumps({'product':PRODUCT,'files':['program.bin']}),encoding='utf-8')
    return root


def manifest(content=b'package'):
    return {'version':'1.1.0','size':len(content),'sha256':hashlib.sha256(content).hexdigest(),'url':'https://example.test/package'}


def test_download_checks_length_hash_and_cancellation(tmp_path):
    payload=b'package';data=manifest(payload)
    target=updater.download(data,tmp_path,lambda:False,opener=lambda _:io.BytesIO(payload))
    assert target.read_bytes()==payload
    target.unlink()
    for bad in (b'x',b'evil!!!',b'x'*100):
        with pytest.raises(ValueError):updater.download(data,tmp_path,lambda:False,opener=lambda _:io.BytesIO(bad))
        assert not (tmp_path/'download.part').exists() and not target.exists()
    with pytest.raises(InterruptedError):updater.download(data,tmp_path,lambda:True,opener=lambda _:io.BytesIO(payload))


def test_redirects_and_plain_http_are_rejected():
    with pytest.raises(ValueError):updater.NoRedirect().redirect_request(None)
    with pytest.raises(ValueError):updater.network_open('http://example.test')


def test_snapshot_restores_owned_files_but_not_teacher_files(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');cache=tmp_path/'cache'
    monkeypatch.setattr(update_storage,'registry_snapshot',lambda:{})
    monkeypatch.setattr(update_storage,'restore_registry',lambda _:None)
    teacher=root/'我的项目.jypaper';teacher.write_bytes(b'keep')
    update_storage.snapshot(root,cache)
    (root/'program.bin').write_bytes(b'new program');(root/'new.dll').write_bytes(b'new')
    (root/'installation-files.json').write_text(json.dumps({'product':PRODUCT,'files':['program.bin','new.dll']}))
    assert update_storage.restore(root,cache)=='1.0.0'
    assert (root/'program.bin').read_bytes()==b'old program'
    assert not (root/'new.dll').exists() and teacher.read_bytes()==b'keep'
    assert len(list(cache.glob('rollback.zip')))==1


@pytest.mark.parametrize('name',['../outside','/outside','C:/Windows/test','a/../../outside','a\\outside'])
def test_owned_paths_never_escape(tmp_path,name):
    with pytest.raises(ValueError):update_storage.safe_file(tmp_path,name)


def test_failed_new_version_validation_rolls_back(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');cache=tmp_path/'cache';cache.mkdir()
    (cache/'ready.json').write_bytes(b'fixture');(cache/'ready.exe').write_bytes(b'package')
    monkeypatch.setattr(update_runner,'verify_manifest',lambda *a:manifest())
    monkeypatch.setattr(update_runner,'register_update',contextlib.nullcontext)
    monkeypatch.setattr(update_storage,'registry_snapshot',lambda:{})
    monkeypatch.setattr(update_storage,'restore_registry',lambda _:None)
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        if len(calls)==1:
            (root/'program.bin').write_bytes(b'broken new')
            (root/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion=1.1.0')
            return subprocess.CompletedProcess(args,0)
        (cache/'validation'/'results.json').write_text('{"ok":false}')
        return subprocess.CompletedProcess(args,1)
    with pytest.raises(RuntimeError):update_runner.execute(root,cache,run=run)
    assert (root/'program.bin').read_bytes()==b'old program'
    assert update_storage.installation(root)[1]=='1.0.0'
    state=update_storage.read_state(cache)
    assert state['status']=='failed' and state['failed_version']=='1.1.0'


def test_bad_signature_never_launches_installer(tmp_path):
    root=installed(tmp_path/'app');cache=tmp_path/'cache';cache.mkdir()
    (cache/'ready.json').write_text('{}')
    calls=[]
    with pytest.raises(Exception):update_runner.execute(root,cache,run=lambda *a,**kw:calls.append(a))
    assert not calls and (root/'program.bin').read_bytes()==b'old program'


def test_automatic_checks_are_rate_limited(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');controller=updater.UpdateController(root,tmp_path/'data')
    update_storage.write_state(controller.cache,{'next_check':int(time.time())+3600})
    monkeypatch.setattr(updater,'fetch_manifest',lambda:pytest.fail('should not poll'))
    controller._check(False)


def test_failed_version_never_loops_without_manual_retry(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');controller=updater.UpdateController(root,tmp_path/'data')
    update_storage.write_state(controller.cache,{'failed_version':'1.2.0'})
    monkeypatch.setattr(updater,'fetch_manifest',lambda:b'fixture')
    monkeypatch.setattr(updater,'verify_manifest',lambda *a,**kw:{'version':'1.2.0'})
    monkeypatch.setattr(updater,'download',lambda *a:pytest.fail('must not retry automatically'))
    controller._check(False)


def test_no_exit_handoff_without_successful_draft_flush(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');controller=updater.UpdateController(root,tmp_path/'data')
    monkeypatch.setattr(updater.subprocess,'Popen',lambda *a,**kw:pytest.fail('must not install'))
    assert not controller.launch_on_exit(False)


def test_all_instances_block_update_and_update_blocks_launch(monkeypatch):
    import uuid
    from desktop import windows_lifecycle
    for name in ('INSTALL_GATE','RUNNING_MUTEX','UPDATING_MUTEX'):
        monkeypatch.setattr(windows_lifecycle,name,'Local\\PaperCraft.Test.'+uuid.uuid4().hex)
    from desktop.windows_lifecycle import register_running,register_update
    with register_running():
        with pytest.raises(RuntimeError):register_update()
    with register_update():
        with pytest.raises(RuntimeError):register_running()
        with register_running(probe=True):pass


def test_invalid_cached_manifest_is_not_reported_ready_forever(tmp_path,monkeypatch):
    root=installed(tmp_path/'app');controller=updater.UpdateController(root,tmp_path/'data')
    update_storage.write_state(controller.cache,{'status':'ready','next_check':int(time.time())+86400})
    (controller.cache/'ready.json').write_text('{}')
    calls=[]
    def fetch():calls.append(True);raise OSError('offline')
    monkeypatch.setattr(updater,'fetch_manifest',fetch)
    controller._check(False)
    assert calls and update_storage.read_state(controller.cache)['status']=='stale'


def test_organized_layout_update_targets_base_and_keeps_documents(tmp_path, monkeypatch):
    from desktop.storage_layout import StorageLayout
    layout=StorageLayout.at(tmp_path/'install').prepare()
    root=installed(layout.program)
    with (root/'installation.ini').open('a',encoding='utf-8') as out:out.write('\nLayout=2\n')
    cache=layout.updates
    (cache/'ready.json').write_bytes(b'fixture');(cache/'ready.exe').write_bytes(b'package')
    (layout.projects/'teacher.jypaper').write_bytes(b'keep')
    monkeypatch.setattr(update_runner,'verify_manifest',lambda *a:manifest())
    monkeypatch.setattr(update_runner,'register_update',contextlib.nullcontext)
    monkeypatch.setattr(update_storage,'registry_snapshot',lambda:{})
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        if len(calls)==1:
            assert '/DIR='+str(layout.root) in args
            assert '/UPDATER=1' in args
            (root/'installation.ini').write_text('[Installation]\nProduct='+PRODUCT+'\nVersion=1.1.0\nLayout=2')
        else:(cache/'validation/results.json').write_text('{"ok":true}')
        return subprocess.CompletedProcess(args,0)
    assert update_runner.execute(root,cache,run=run)==0
    assert (layout.projects/'teacher.jypaper').read_bytes()==b'keep'
    assert not (cache/'validation').exists()
    assert (cache/'rollback.zip').exists() and not (cache/'ready.exe').exists()


@pytest.mark.parametrize('manual', [False, True])
def test_network_failure_is_silent_unless_manually_requested(tmp_path, monkeypatch, manual):
    controller = updater.UpdateController(installed(tmp_path / 'app'), tmp_path / 'data')
    messages = []
    controller.message.connect(messages.append)
    calls = []
    def offline():
        calls.append(True)
        raise OSError('private network diagnostic')
    monkeypatch.setattr(updater, 'fetch_manifest', offline)
    controller._check(manual)
    if manual:
        assert messages == ['正在检查更新…', '暂时无法检查更新，请稍后重试；不影响编辑和保存。']
    else:
        assert messages == []
    state = update_storage.read_state(controller.cache)
    assert state['failures'] == 1 and state['next_check'] > time.time()
    controller._check(False)
    assert len(calls) == 1  # No repeated network requests during backoff.


@pytest.mark.parametrize('manual', [False, True])
def test_current_version_only_notifies_manual_checks(tmp_path, monkeypatch, manual):
    controller = updater.UpdateController(installed(tmp_path / 'app'), tmp_path / 'data')
    messages = []
    controller.message.connect(messages.append)
    monkeypatch.setattr(updater, 'fetch_manifest', lambda: b'fixture')
    monkeypatch.setattr(updater, 'verify_manifest', lambda *a, **kw: {'version': updater.APP_VERSION})
    controller._check(manual)
    assert messages == (['正在检查更新…', '当前已是最新版本 ' + updater.APP_VERSION] if manual else [])
    assert update_storage.read_state(controller.cache)['status'] == 'current'


@pytest.mark.parametrize('fails', [False, True])
def test_automatic_update_only_notifies_after_successful_download(tmp_path, monkeypatch, fails):
    controller = updater.UpdateController(installed(tmp_path / 'app'), tmp_path / 'data')
    messages = []
    controller.message.connect(messages.append)
    monkeypatch.setattr(updater, 'fetch_manifest', lambda: b'verified fixture')
    monkeypatch.setattr(updater, 'verify_manifest', lambda *a, **kw: {'version': '1.2.0'})
    def download(*args):
        if fails:
            raise OSError('connection interrupted')
        (controller.cache / 'ready.exe').write_bytes(b'package')
    monkeypatch.setattr(updater, 'download', download)
    monkeypatch.setattr(updater.subprocess, 'Popen', lambda *a, **kw: pytest.fail('must not install while editing'))
    controller._check(False)
    if fails:
        assert messages == []
        assert update_storage.read_state(controller.cache).get('status') != 'ready'
    else:
        assert messages == ['新版 1.2.0 已下载；正常退出后安装，不影响当前编辑']
        assert update_storage.read_state(controller.cache)['status'] == 'ready'
        assert (controller.cache / 'ready.json').read_bytes() == b'verified fixture'
