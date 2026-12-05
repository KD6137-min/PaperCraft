"""Bounded update cache and rollback of installer-owned files only."""
import configparser
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile
from desktop.drafts import atomic_write
from desktop.release_config import PRODUCT, APP_GUID

OWNED='installation-files.json'


def installation(root):
    root=Path(root).resolve()
    config=configparser.ConfigParser();config.read(root/'installation.ini',encoding='utf-8-sig')
    if config.get('Installation','Product',fallback='')!=PRODUCT:raise ValueError('不是受管理的答题卡安装目录')
    if root==Path(root.anchor) or root==Path.home().resolve():raise ValueError('安装目录不安全')
    return root,config.get('Installation','Version')


def safe_file(root,name):
    if not isinstance(name,str) or '\\' in name or ':' in name:raise ValueError('文件路径无效')
    relative=PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts:raise ValueError('文件路径越界')
    target=Path(root)/name
    if not target.resolve().is_relative_to(Path(root).resolve()):raise ValueError('文件路径越界')
    # Junctions/symlinks cannot turn an installer-owned file into a teacher-data target.
    if target.is_symlink() or any(p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()) for p in (target,*target.parents) if p!=Path(root).parent):
        raise ValueError('拒绝链接路径')
    return target


def owned_files(root):
    manifest=json.loads((Path(root)/OWNED).read_text(encoding='utf-8'))
    names=manifest['files']
    if manifest.get('product')!=PRODUCT or not isinstance(names,list) or len(names)>20000:raise ValueError('安装文件清单无效')
    for name in names:safe_file(root,name)
    return set(names)|{OWNED,'installation.ini'}|{p.name for p in Path(root).glob('unins*.???') if p.suffix in ('.exe','.dat','.msg')}


def read_state(cache):
    try:return json.loads((Path(cache)/'state.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}


def write_state(cache,state):
    Path(cache).mkdir(parents=True,exist_ok=True)
    atomic_write(Path(cache)/'state.json',json.dumps(state,ensure_ascii=False).encode('utf-8'))


class CacheLock:
    def __init__(self,cache):
        Path(cache).mkdir(parents=True,exist_ok=True)
        self.stream=(Path(cache)/'update.lock').open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                if os.fstat(self.stream.fileno()).st_size==0:self.stream.write(b'0');self.stream.flush()
                self.stream.seek(0);msvcrt.locking(self.stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:self.stream.close();raise RuntimeError('另一个窗口正在处理更新')
    def __enter__(self):return self
    def __exit__(self,*args):
        if os.name == 'nt':
            import msvcrt
            self.stream.seek(0);msvcrt.locking(self.stream.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(self.stream.fileno(),fcntl.LOCK_UN)
        self.stream.close()


def registry_snapshot():
    import winreg
    key=r'Software\Microsoft\Windows\CurrentVersion\Uninstall'+chr(92)+APP_GUID+'_is1'
    result={}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as handle:
            for i in range(winreg.QueryInfoKey(handle)[1]):
                name,value,kind=winreg.EnumValue(handle,i)
                if kind in (winreg.REG_SZ,winreg.REG_EXPAND_SZ,winreg.REG_DWORD):result[name]=[value,kind]
    except FileNotFoundError:pass
    return result


def restore_registry(values):
    import winreg
    key=r'Software\Microsoft\Windows\CurrentVersion\Uninstall'+chr(92)+APP_GUID+'_is1'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,key) as handle:
        for name,(value,kind) in values.items():winreg.SetValueEx(handle,name,0,kind,value)


def snapshot(root,cache):
    root,old_version=installation(root);cache=Path(cache).resolve();cache.mkdir(parents=True,exist_ok=True)
    names=sorted(name for name in owned_files(root) if safe_file(root,name).is_file())
    needed=sum(safe_file(root,n).stat().st_size for n in names)
    if shutil.disk_usage(cache).free<needed+200*1024*1024:raise OSError('磁盘空间不足以保留更新回退副本')
    target=cache/'rollback.zip';temporary=cache/'rollback.tmp'
    try:
        with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_STORED) as archive:
            for name in names:archive.write(safe_file(root,name),'files/'+name)
            archive.writestr('snapshot.json',json.dumps({'root':str(root),'version':old_version,'files':names,'registry':registry_snapshot()},ensure_ascii=False))
        os.replace(temporary,target)
    finally:temporary.unlink(missing_ok=True)
    return target


def restore(root,cache):
    root=Path(root).resolve();archive_path=Path(cache)/'rollback.zip'
    with zipfile.ZipFile(archive_path) as archive:
        info=json.loads(archive.read('snapshot.json'))
        if Path(info['root']).resolve()!=root:raise ValueError('回退副本属于其他安装目录')
        names=set(info['files'])
        for name in names:safe_file(root,name)
        try:current=owned_files(root)
        except (OSError,ValueError,KeyError):current=set()
        for name in current-names:
            safe_file(root,name).unlink(missing_ok=True)
        for name in sorted(names):
            target=safe_file(root,name);target.parent.mkdir(parents=True,exist_ok=True)
            temporary=None
            try:
                with archive.open('files/'+name) as source,tempfile.NamedTemporaryFile(prefix='.papercraft-restore-',dir=target.parent,delete=False) as output:
                    temporary=Path(output.name);shutil.copyfileobj(source,output);output.flush();os.fsync(output.fileno())
                os.replace(temporary,target)
            finally:
                if temporary is not None:temporary.unlink(missing_ok=True)
        restore_registry(info['registry'])
    return info['version']


def clear_validation(cache):
    cache=Path(cache).resolve();target=cache/'validation'
    if not target.exists():return
    if target.resolve()!=target or not target.resolve().is_relative_to(cache):raise ValueError('验证目录越界')
    # This is only the updater's isolated smoke-test directory, never teacher data.
    if any(p.is_symlink() or (p.lstat().st_file_attributes & 0x400) for p in [target,*target.rglob('*')]):
        raise ValueError('验证目录中含有链接，拒绝清理')
    shutil.rmtree(target)


def remove_obsolete(root,cache):
    with zipfile.ZipFile(Path(cache)/'rollback.zip') as archive:old=set(json.loads(archive.read('snapshot.json'))['files'])
    new=owned_files(root)
    for name in old-new:safe_file(root,name).unlink(missing_ok=True)
