"""Explicit local Windows upgrade acceptance. Requires a preinstalled 1.0.0 test baseline.

No cloud calls. Uses an isolated update cache and never touches teacher drafts.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import winreg
from desktop.release_config import APP_GUID
from desktop.update_storage import installation,write_state,read_state
from desktop.update_manifest import verify_manifest,verify_package
from desktop.release_key import PUBLIC_KEY


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--release',type=Path,default=Path('dist/releases/1.1.0'))
    p.add_argument('--output',type=Path,default=Path('build/windows-upgrade-smoke'))
    args=p.parse_args();output=args.output.resolve();output.mkdir(parents=True,exist_ok=True)
    root=Path(os.environ['LOCALAPPDATA'])/'Programs/PaperCraft/AnswerCard'
    _,old_version=installation(root)
    if old_version!='1.0.0':raise ValueError('验收要求先安装独立的1.0.0基线，拒绝覆盖未知版本')
    raw=(args.release/'stable.json').read_bytes();data=verify_manifest(raw,PUBLIC_KEY,old_version)
    package=args.release/('answer-card-'+data['version']+'-windows-x64.exe');verify_package(package,data)
    cache=output/'updates';cache.mkdir(exist_ok=True)
    shutil.copy2(package,cache/'ready.exe');(cache/'ready.json').write_bytes(raw)
    helper=cache/'update-helper.exe';shutil.copy2(Path('dist/答题卡生成器/update-helper.exe'),helper)
    kept=root/'升级验收保留项目.jypaper'
    if kept.exists():raise ValueError('测试文件已存在，拒绝覆盖')
    kept.write_text('{"acceptance":"keep teacher files"}',encoding='utf-8');before=digest(kept)
    write_state(cache,{'status':'launching','updated':int(time.time())})
    report={'ok':False,'checks':[]}
    try:
        parent=subprocess.Popen([sys.executable,'-c','import time;time.sleep(5)'],creationflags=subprocess.CREATE_NO_WINDOW)
        process=subprocess.Popen([str(helper),'--root',str(root),'--cache',str(cache),'--parent',str(parent.pid)],creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(2)
        assert installation(root)[1]=='1.0.0';report['checks'].append('waits-for-parent-before-install')
        parent.wait();code=process.wait(timeout=420)
        assert code==0,(code,read_state(cache),(cache/'updater.log').read_text(encoding='utf-8') if (cache/'updater.log').exists() else '')
        assert installation(root)[1]==data['version'];report['checks'].append('real-in-place-version-upgrade')
        assert digest(root/'答题卡生成器.exe')==digest('dist/答题卡生成器/答题卡生成器.exe')
        assert digest(kept)==before;report['checks'].append('teacher-file-preserved')
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Uninstall'+chr(92)+APP_GUID+'_is1') as handle:
            assert winreg.QueryValueEx(handle,'DisplayVersion')[0]==data['version']
            assert Path(winreg.QueryValueEx(handle,'InstallLocation')[0]).resolve()==root.resolve()
        report['checks'].append('same-app-id-and-install-location')
        assert (Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/答题卡生成器.lnk').exists()
        assert (Path.home()/'Desktop/答题卡生成器.lnk').exists();report['checks'].append('stable-shortcuts')
        assert read_state(cache)['status']=='installed'
        assert (cache/'rollback.zip').exists() and not (cache/'ready.exe').exists()
        assert json.loads((cache/'validation/results.json').read_text(encoding='utf-8'))['ok']
        report['checks'].append('isolated-new-version-validation-and-bounded-rollback')
        report['ok']=True
    finally:
        # Remove only the exact dummy document created above, not any teacher file.
        if kept.exists() and digest(kept)==before:kept.unlink()
        (output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
