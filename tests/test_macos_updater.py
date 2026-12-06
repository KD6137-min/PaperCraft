from pathlib import Path
import base64
import hashlib
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desktop.updater_macos import APP_NAME, MacUpdateController, installed_app
from desktop.update_storage import read_state, write_state
from desktop.update_manifest import PRODUCT, DOWNLOAD_ROOT


def app_at(root):
    executable=root/'Contents/MacOS/答题卡生成器'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'executable')
    return executable


def test_only_installed_bundle_is_eligible(tmp_path):
    home=tmp_path/'home';system=tmp_path/'system-applications'
    for root in (home/'Applications'/APP_NAME,system/APP_NAME):
        executable=app_at(root)
        assert installed_app(executable,home=home,applications=system)==root
    source=app_at(tmp_path/'build'/APP_NAME)
    assert installed_app(source,home=home,applications=system) is None
    mounted=app_at(tmp_path/'Volumes'/APP_NAME)
    assert installed_app(mounted,home=home,applications=system) is None


def test_symlinked_installation_is_not_replaced(tmp_path):
    home=tmp_path/'home';source=app_at(tmp_path/'source'/APP_NAME)
    target=home/'Applications'/APP_NAME;target.parent.mkdir(parents=True)
    try:
        target.symlink_to(source.parent.parent.parent,target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows 用户缺少创建符号链接权限；macOS 上仍需运行此回归")
        raise
    assert installed_app(target/'Contents/MacOS/答题卡生成器',home=home) is None


def test_macos_controller_respects_interval_and_draft_gate(tmp_path,monkeypatch):
    root=tmp_path/'Applications'/APP_NAME;cache=tmp_path/'cache'
    controller=MacUpdateController(root,cache)
    write_state(cache,{'next_check':2**62})
    monkeypatch.setattr('desktop.updater_macos.fetch_manifest',lambda **kw:pytest.fail('must not poll'))
    controller._check(False)
    assert read_state(cache)['next_check']==2**62
    monkeypatch.setattr('desktop.updater_macos.subprocess.Popen',lambda *a,**kw:pytest.fail('must not install'))
    assert controller.launch_on_exit(False) is False


def test_read_only_install_never_downloads(tmp_path,monkeypatch):
    controller=MacUpdateController(tmp_path/'Applications'/APP_NAME,tmp_path/'cache')
    messages=[];controller.message.connect(messages.append)
    monkeypatch.setattr('desktop.updater_macos.os.access',lambda *args:False)
    controller.check(manual=True)
    assert controller.thread is None
    assert messages==['应用程序目录不可写；请手动安装新版 DMG']


def test_verified_dmg_is_handed_to_exit_helper(tmp_path,monkeypatch):
    from desktop import updater_macos
    root=tmp_path/'Applications'/APP_NAME;root.parent.mkdir()
    cache=tmp_path/'cache';cache.mkdir()
    controller=MacUpdateController(root,cache)
    key=Ed25519PrivateKey.generate()
    monkeypatch.setattr(updater_macos,'PUBLIC_KEY',key.public_key().public_bytes_raw())
    stamp=int(time.time());payload=b'dmg bytes'
    data=dict(schema=1,product=PRODUCT,platform='macos-arm64',channel='stable',version='1.2.0',
              minimum_version='1.1.0',issued=stamp-10,expires=stamp+86400,
              url=DOWNLOAD_ROOT+'answer-card-1.2.0-macos-arm64.dmg',size=len(payload),
              sha256=hashlib.sha256(payload).hexdigest())
    raw=json.dumps(data).encode()
    envelope=json.dumps({'payload':base64.b64encode(raw).decode(),
                         'signature':base64.b64encode(key.sign(raw)).decode()}).encode()
    (cache/'ready-macos.json').write_bytes(envelope)
    (cache/'ready.dmg').write_bytes(payload)
    write_state(cache,{'status':'ready'})
    source=tmp_path/'bundle'/ 'desktop';source.mkdir(parents=True)
    (source/'macos_update_helper.sh').write_text('#!/bin/bash\n')
    monkeypatch.setattr(updater_macos.sys,'_MEIPASS',str(source.parent),raising=False)
    calls=[]
    monkeypatch.setattr(updater_macos.subprocess,'Popen',lambda args,**kwargs:calls.append((args,kwargs)))
    assert controller.launch_on_exit(True) is True
    assert calls[0][0][0]=='/bin/bash'
    assert calls[0][0][2:4]==[str(root),str(cache)]
    assert calls[0][0][-2:]==['1.2.0',data['sha256']]
    assert read_state(cache)['status']=='launching'
