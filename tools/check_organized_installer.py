"""Isolated installer acceptance; never uses the production AppId or shortcuts."""
from pathlib import Path
import json, os, subprocess, sys, uuid, shutil, hashlib, time, winreg
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import APP_VERSION
from desktop.storage_layout import StorageLayout
from desktop.legacy_migration import identify, EXE
from desktop.update_storage import registry_snapshot

def run(args, log, timeout=420, env=None):
    with Path(log).open('w',encoding='utf-8') as stream:
        r=subprocess.run(list(map(str,args)),cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,
                         timeout=timeout,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode:raise RuntimeError(f'{args[0]} returned {r.returncode}; see {log}')

stamp=time.strftime('%Y%m%d-%H%M%S')
out=ROOT/'build'/('layout-acceptance-'+stamp);out.mkdir()
report={'ok':False,'checks':[], 'note':'AppId, mutexes and external shortcut names isolated; application payload unchanged.'}
production_before=registry_snapshot()
identity=str(uuid.uuid4()).upper()
source=(ROOT/'deploy/windows/answer-card.iss').read_text(encoding='utf-8-sig')
source=source.replace('1F9B6A57-048B-4DDD-A7EF-94781039E126',identity)
source=source.replace('Global\\PaperCraft.AnswerCard.', 'Local\\PaperCraft.Acceptance.'+identity+'.')
source=source.replace('AppName=答题卡生成器\n','AppName=答题卡生成器（隔离验收）\n')
source=source.replace('Name: "{autoprograms}\\答题卡生成器"','Name: "{autoprograms}\\答题卡生成器-验收-'+identity+'"')
source=source.replace('Name: "{autodesktop}\\答题卡生成器"','Name: "{autodesktop}\\答题卡生成器-验收-'+identity+'"')
source=source.replace('MessagesFile: "ChineseSimplified.isl"','MessagesFile: "'+str(ROOT/'deploy/windows/ChineseSimplified.isl')+'"')
script=out/'acceptance.iss';script.write_text(source,encoding='utf-8-sig')
layout=StorageLayout.at(out/'安装目录')
installer=out/'packages'/('answer-card-'+APP_VERSION+'-windows-x64.exe')
env=os.environ.copy();env['LOCALAPPDATA']=str(out/'isolated-profile');env['QT_QPA_PLATFORM']='offscreen'
(out/'isolated-profile').mkdir()
try:
    run([ROOT/'build/installer-tools/InnoSetup/ISCC.exe','/DAppVersion='+APP_VERSION,
         '/DSourceDir='+str(ROOT/'dist/答题卡生成器'),'/DOutputDir='+str(out/'packages'),script],out/'compile.log')
    report['checks'].append('isolated-installer-compiles')
    command=[installer,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/DIR='+str(layout.root),'/TASKS=', '/LOG='+str(out/'install.log')]
    run(command,out/'install-process.log',env=env)
    state=json.loads((layout.updates/'migration-result.json').read_text(encoding='utf-8'))
    assert state['validated'],state
    assert (layout.program/EXE).is_file() and (layout.root/'答题卡生成器.lnk').exists()
    assert set(p.name for p in layout.root.iterdir())=={'程序文件','软件数据','我的答题卡','导出文件','答题卡生成器.lnk'}
    report['checks'].append('real-custom-directory-install-and-frozen-probe')
    preserved=[layout.projects/'期末.jypaper',layout.exports/'期末.pdf',layout.drafts/'teacher.json',layout.program/'老师另存.jypaper']
    for p in preserved:p.write_bytes(b'teacher-data-must-survive')
    # Same installation identity and directory; no extra uninstall entry.
    run(command,out/'reinstall-process.log',env=env)
    assert all(p.read_bytes()==b'teacher-data-must-survive' for p in preserved)
    key=r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{'+identity+'}_is1'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as h:
        assert Path(winreg.QueryValueEx(h,'InstallLocation')[0]).resolve()==layout.root
    report['checks'].append('in-place-reinstall-keeps-documents-and-identity')
    # Known legacy bytes are copied into an expendable test folder, never use the original directly.
    original=ROOT/'build/installer-baseline/答题卡生成器'/EXE
    if original.is_file():
        old=out/'旧便携版';old.mkdir()
        shutil.copy2(original,old/EXE)
        (old/'教师答题卡.jypaper').write_bytes(b'keep');(old/'题图.png').write_bytes(b'keep')
        candidate=identify(old/EXE);assert candidate
        migration_report=out/'migration.json';migration_report.write_text(json.dumps([candidate],ensure_ascii=False),encoding='utf-8')
        run([layout.program/'update-helper.exe','--migration','finish','--root',layout.root,'--report',migration_report],out/'migration.log',env=env)
        assert not (old/EXE).exists()
        assert (old/'教师答题卡.jypaper').read_bytes()==b'keep' and (old/'题图.png').read_bytes()==b'keep'
        assert not (layout.updates/'migration-validation').exists()
        report['checks'].append('real-frozen-migration-removes-only-known-old-exe')
    else:
        report.setdefault('skipped',[]).append('legacy-portable-migration: verified 1.0.0 baseline exe unavailable')
    uninstaller=next(layout.program.glob('unins*.exe'))
    run([uninstaller,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LOG='+str(out/'uninstall.log')],out/'uninstall-process.log',env=env)
    assert 'Process exit code: 0' in (out/'uninstall.log').read_text(encoding='utf-8-sig')
    assert not (layout.program/EXE).exists()
    assert all(p.read_bytes()==b'teacher-data-must-survive' for p in preserved)
    assert not (layout.root/'答题卡生成器.lnk').exists()
    try:winreg.OpenKey(winreg.HKEY_CURRENT_USER,key)
    except FileNotFoundError:pass
    else:raise AssertionError('test uninstall entry not removed')
    report['checks'].append('real-uninstall-keeps-projects-pdf-drafts-and-extra-files')
    assert registry_snapshot()==production_before
    report['checks'].append('production-installation-registry-untouched')
    report['ok']=True
finally:
    (out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(out)
