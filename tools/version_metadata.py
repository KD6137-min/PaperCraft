"""Generate Windows metadata from the same version used by the app and web feed."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from app import APP_VERSION


def metadata():
    git=shutil.which('git')
    if not git and Path('C:/Program Files/Git/cmd/git.exe').is_file():git='C:/Program Files/Git/cmd/git.exe'
    result={'version':APP_VERSION,'release':False,'commit':None,'dirty':None}
    if git:
        try:
            def run(*args):return subprocess.check_output([git,*args],text=True,stderr=subprocess.DEVNULL).strip()
            result.update(commit=run('rev-parse','HEAD'),dirty=bool(run('status','--porcelain')))
            try:result['release']=run('describe','--tags','--exact-match')=='v'+APP_VERSION and not result['dirty']
            except subprocess.CalledProcessError:pass
        except subprocess.CalledProcessError:pass
    return result


def windows_resource():
    parts=tuple(map(int,APP_VERSION.split('.')))+(0,)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts!r}, prodvers={parts!r}, mask=0x3f, flags=0, OS=0x40004, fileType=0x1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('080404B0',[
    StringStruct('CompanyName','PaperCraft'),
    StringStruct('FileDescription','答题卡生成器'),
    StringStruct('FileVersion','{APP_VERSION}'),
    StringStruct('ProductName','答题卡生成器'),
    StringStruct('ProductVersion','{APP_VERSION}'),
    StringStruct('OriginalFilename','答题卡生成器.exe')])]),
    VarFileInfo([VarStruct('Translation',[2052,1200])])])
"""


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=Path('build/windows-version.txt'))
    p.add_argument('--check-tag')
    args=p.parse_args()
    if args.check_tag and args.check_tag!='v'+APP_VERSION:raise SystemExit('标签与应用版本号不一致')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(windows_resource(),encoding='utf-8')
    args.output.with_suffix('.json').write_text(json.dumps(metadata(),ensure_ascii=False,indent=2),encoding='utf-8')
    print(APP_VERSION)


if __name__=='__main__':main()
