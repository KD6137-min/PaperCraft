"""Bundle offline instructions, dependency licenses and matching application sources."""
from pathlib import Path
from importlib.metadata import distribution
import zipfile
import json
from tools.version_metadata import metadata
from desktop.release_config import PRODUCT


def main():
    root=Path(__file__).resolve().parents[1]
    target=root/'dist'/'答题卡生成器'
    if not (target/'答题卡生成器.exe').is_file():
        raise RuntimeError('先运行 build_desktop.ps1 生成应用')
    (target/'版本信息.json').write_text(json.dumps(metadata(),ensure_ascii=False,indent=2),encoding='utf-8')
    (target/'使用说明.txt').write_text((root/'docs/桌面离线版.md').read_text(encoding='utf-8'),encoding='utf-8-sig')
    licenses=target/'第三方许可';licenses.mkdir(exist_ok=True)
    for name in ['PySide6','PySide6_Addons','PySide6_Essentials','shiboken6','PyMuPDF','qrcode','cryptography','cffi','pycparser']:
        dist=distribution(name)
        for item in dist.files or []:
            if any(token in item.name.lower() for token in ['license','copying','notice']) and not item.name.endswith(('.py','.pyc')):
                source=Path(dist.locate_file(item))
                if source.is_file():
                    dest=licenses/name/str(item)
                    # Metadata paths may use ../; never copy outside this bundle.
                    if not dest.resolve().is_relative_to(licenses.resolve()):continue
                    dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(source.read_bytes())
    (licenses/'InnoSetup-LICENSE.txt').write_bytes((root/'deploy/windows/InnoSetup-LICENSE.txt').read_bytes())
    for source in (root/'app/resources/fonts').glob('LICENSE*'):
        (licenses/source.name).write_bytes(source.read_bytes())
    paths=[root/n for n in ['tools/package_desktop.py','tools/version_metadata.py','tools/release_signing.py','run_updater.py','build_installer.ps1','tools/update_answer_card_ppt.py','pytest.ini','run_desktop.py','requirements.txt','requirements-desktop.txt','requirements-dev.txt','build_desktop.ps1','README.md','docs/桌面离线版.md']]
    for folder in ['app','web','desktop','deploy','tests','docs/schema','docs/teacher-guide']:
        paths.extend(p for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix not in {'.pyc','.pem','.key','.dpapi','.pfx','.p12'} and '.env' not in p.name)
    with zipfile.ZipFile(target/'对应源码.zip','w',zipfile.ZIP_DEFLATED) as out:
        for path in sorted(paths):
            if path.is_file():out.write(path,path.relative_to(root).as_posix())
    owned=sorted(p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file() and p.name!='installation-files.json')
    (target/'installation-files.json').write_text(json.dumps({'product':PRODUCT,'files':owned},ensure_ascii=False,indent=2),encoding='utf-8')
    print(target)


if __name__=='__main__':main()
