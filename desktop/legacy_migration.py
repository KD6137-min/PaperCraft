"""Installer-only portable migration. Exact released hashes, never filename deletion."""
from __future__ import annotations
import argparse
import configparser
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from desktop.storage_layout import StorageLayout, checked, remove_tree

# Original public v1.0.0 portable executable, from the verified release ZIP.
LEGACY_HASHES = {'3672be549502f86b4ed9d92b98548645db64a9841dce9add7c6041649f529f0e': 8445629}
EXE = '答题卡生成器.exe'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identify(path):
    try:
        path = checked(path)
        if path.suffix.lower() != '.exe' or path.stat().st_size not in LEGACY_HASHES.values():
            return None
        # Managed installations are upgraded by their installer, not portable cleanup.
        if (path.parent / 'installation.ini').exists(): return None
        sha = digest(path)
        if sha in LEGACY_HASHES and path.stat().st_size == LEGACY_HASHES[sha]:
            return {'path': str(path), 'sha256': sha}
    except (OSError, ValueError): pass
    return None


def processes():
    """Return process image paths; no termination, no shell, no whole-disk search."""
    class Entry(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                    ('heap', ctypes.c_size_t), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                    ('parent', wintypes.DWORD), ('priority', wintypes.LONG), ('flags', wintypes.DWORD),
                    ('name', wintypes.WCHAR * 260)]
    dll = ctypes.WinDLL('kernel32', use_last_error=True)
    dll.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    dll.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    dll.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    dll.Process32NextW.argtypes = dll.Process32FirstW.argtypes
    dll.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    dll.OpenProcess.restype = wintypes.HANDLE
    dll.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    dll.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = dll.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    result = []
    try:
        entry = Entry(); entry.size = ctypes.sizeof(entry)
        more = dll.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            path = None
            handle = dll.OpenProcess(0x1000, False, entry.pid)
            if handle:
                try:
                    value = ctypes.create_unicode_buffer(32768); size = wintypes.DWORD(len(value))
                    if dll.QueryFullProcessImageNameW(handle, 0, value, ctypes.byref(size)):
                        path = value.value
                finally: dll.CloseHandle(handle)
            result.append({'pid': entry.pid, 'name': entry.name, 'path': path})
            more = dll.Process32NextW(snapshot, ctypes.byref(entry))
    finally: dll.CloseHandle(snapshot)
    return result


def scan(previous=(), selected=None, *, images=None, destination=None):
    found = {}
    for record in previous:
        candidate = identify(record.get('path', ''))
        if candidate: found[candidate['path'].casefold()] = candidate
    if selected:
        candidate = identify(selected)
        if not candidate: raise ValueError('所选文件不是已核验的旧免安装版，未做任何删除。可以清空选择后继续安装。')
        found[candidate['path'].casefold()] = candidate
    blocked = []
    for image in processes() if images is None else images:
        path = image['path']
        if path and destination and Path(path).absolute() == Path(destination).absolute():
            continue  # The managed application's mutex is checked by Inno Setup.
        if path:
            from desktop.update_storage import installation
            try: installation(Path(path).parent)
            except (OSError, ValueError, configparser.Error): pass
            else: continue  # Managed app instances are protected by the installer's AppMutex.
        candidate = identify(path) if path else None
        if candidate:
            found[candidate['path'].casefold()] = candidate
            blocked.append(path)
        elif image['name'].casefold() == EXE.casefold():
            blocked.append(path or ('无法读取路径的进程 ' + str(image['pid'])))
    return list(found.values()), sorted(set(blocked))


def cleanup(candidates, new_exe, *, validated, images=None):
    """Only after a real new-app probe. Check hash again immediately before unlink."""
    if not validated: return [], ['新版尚未通过启动验证，保留全部旧程序。']
    new_exe = checked(new_exe)
    if not new_exe.is_file(): raise ValueError('新版程序不存在')
    active = processes() if images is None else images
    running = {str(Path(i['path']).absolute()).casefold() for i in active if i['path']}
    removed, warnings = [], []
    for record in candidates:
        path = Path(record['path'])
        if path.absolute() == new_exe: continue
        candidate = identify(path)
        if candidate != record:
            warnings.append('旧程序已变更或无法确认，保留：' + str(path)); continue
        if str(path.absolute()).casefold() in running:
            warnings.append('旧程序仍在运行，保留：' + str(path)); continue
        try:
            # Windows refuses unlink of a newly restarted executable, closing the scan/delete race.
            path.unlink()
            removed.append(str(path))
        except OSError:
            warnings.append('无法清理旧程序，请稍后手动删除：' + str(path))
    return removed, warnings


def repair_shortcuts(old_paths, new_exe):
    """Only current-user known folders and exact target matches; no link deletion."""
    if not old_paths: return
    import base64
    script = r'''
$ErrorActionPreference='Stop'
$c=Get-Content -LiteralPath $env:PAPERCRAFT_LINK_JOB -Raw -Encoding UTF8 | ConvertFrom-Json
$ws=New-Object -ComObject WScript.Shell
$roots=@([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('StartMenu'))
foreach($root in $roots) {
 if (-not $root) { continue }
 $queue=New-Object 'System.Collections.Generic.Queue[string]'; $queue.Enqueue($root)
 while($queue.Count -gt 0) {
  $dir=$queue.Dequeue()
  foreach($item in Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue) {
   if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
   if ($item.PSIsContainer) { $queue.Enqueue($item.FullName); continue }
   if ($item.Extension -ne '.lnk') { continue }
   $link=$ws.CreateShortcut($item.FullName)
   if ($c.old -contains $link.TargetPath) {
    $link.TargetPath=$c.target; $link.WorkingDirectory=Split-Path -LiteralPath $c.target
    $link.IconLocation=$c.target+',0'; $link.Save()
   }
  }
 }
}
'''
    job = checked(Path(new_exe).parent.parent / '软件数据' / '更新' / 'shortcut-job.json')
    job.parent.mkdir(parents=True, exist_ok=True)
    job.write_text(json.dumps({'old': old_paths, 'target': str(new_exe)}, ensure_ascii=False), encoding='utf-8')
    try:
        env = os.environ.copy(); env['PAPERCRAFT_LINK_JOB'] = str(job)
        shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-EncodedCommand',
                        base64.b64encode(script.encode('utf-16-le')).decode('ascii')],
                       env=env, creationflags=subprocess.CREATE_NO_WINDOW, timeout=45, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally: job.unlink(missing_ok=True)


def probe(exe, output):
    from desktop.update_runner import run_command
    output = checked(output)
    if output.exists(): remove_tree(output, output.parent)
    output.mkdir(parents=True)
    env = os.environ.copy(); env['QT_QPA_PLATFORM'] = 'offscreen'
    try:
        process = run_command([str(exe), '--smoke-test', str(output)], env=env,
                              timeout=210, creationflags=subprocess.CREATE_NO_WINDOW)
        return process.returncode == 0 and json.loads((output / 'results.json').read_text(encoding='utf-8')).get('ok') is True
    except (OSError, ValueError, subprocess.TimeoutExpired): return False
    finally:
        # This dedicated probe writes only synthetic test documents, never teacher files.
        try: remove_tree(output, output.parent)
        except (OSError, ValueError): pass


def write_status(report, message):
    ini = configparser.ConfigParser(interpolation=None)
    ini['Migration'] = {'Message': message.replace('\n', ' ')}
    target=checked(Path(report).with_suffix('.ini'))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('w', encoding='utf-16') as out: ini.write(out)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['scan', 'finish', 'prepare', 'uninstall'])
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--selected')
    args = p.parse_args(argv)
    try:
        layout = StorageLayout.at(args.root)
        if layout.root in (Path(layout.root.anchor), Path.home()): raise ValueError('请选择独立的软件文件夹')
        report = checked(args.report)
        previous = json.loads(report.read_text(encoding='utf-8')) if report.exists() else []
        if args.action == 'prepare':
            from desktop.storage_layout import installed_layout
            if layout.program.exists() and any(layout.program.iterdir()) and not installed_layout(layout.program):
                raise ValueError('程序文件目录中存在其他内容，请选择新的独立安装目录，避免覆盖。')
            layout.prepare()
            # Avoid shared writable data between different Windows accounts.
            identity = os.environ.get('USERDOMAIN', '') + '\\' + os.environ.get('USERNAME', '')
            owner = layout.preferences.parent / 'owner.txt'
            if owner.exists() and owner.read_text(encoding='utf-8') != identity:
                raise ValueError('该目录属于另一位 Windows 用户，请选择自己的安装目录')
            if not owner.exists(): owner.write_text(identity, encoding='utf-8')
            # No automatic migration of projects; existing local recovery drafts are copied safely.
            from desktop.storage_layout import migrate_drafts
            migrate_drafts(layout, Path(os.environ['LOCALAPPDATA']) / 'PaperCraft/PaperCraftDesktop')
            write_status(report, '目录检查通过'); return 0
        if args.action == 'scan':
            records, blocked = scan(previous, args.selected, destination=layout.program / EXE)
            report.write_text(json.dumps(records, ensure_ascii=False), encoding='utf-8')
            write_status(report, '检测到旧版正在运行。请先保存答题卡并关闭旧版，再点击重试。' + '；'.join(blocked)
                         if blocked else '旧程序核验完成；只在新版验证成功后清理已确认的旧 EXE。')
            return 2 if blocked else 0
        if args.action == 'finish':
            valid = probe(layout.program / EXE, layout.updates / 'migration-validation')
            removed, warnings = cleanup(previous, layout.program / EXE, validated=valid)
            if removed:
                try: repair_shortcuts(removed, layout.program / EXE)
                except (OSError, subprocess.SubprocessError): warnings.append('部分旧快捷方式无法更新，请使用新版启动入口。')
            result = {'validated': valid, 'removed': removed, 'warnings': warnings}
            (layout.updates / 'migration-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            write_status(report, '；'.join(warnings) if warnings else '安装验证完成，答题卡文件和旧版文件夹均保留。')
            return 0 if valid and not warnings else 3
        if args.action == 'uninstall':
            from desktop.storage_layout import installed_layout
            if not installed_layout(layout.program): raise ValueError('拒绝清理未核验的安装目录')
            # Only explicitly owned transient filenames. Drafts, settings and documents survive.
            from desktop.storage_layout import TempSession
            from desktop.update_storage import CacheLock
            sessions = layout.cache / 'sessions'
            if sessions.is_dir(): TempSession.cleanup(sessions)
            with CacheLock(layout.updates):
                for name in ('ready.exe', 'ready.json', 'download.part', 'rollback.zip', 'rollback.tmp',
                             'update-helper.exe', 'state.json', 'installer.log', 'updater.log', 'updater.log.1',
                             'updater.log.2', 'migration-result.json', 'validation-results.json'):
                    checked(layout.updates / name).unlink(missing_ok=True)
                runtime=layout.updates/'helper-runtime'
                if runtime.exists(): remove_tree(runtime,layout.updates)
            for name in ('desktop.log', 'desktop.log.1', 'desktop.log.2'):
                checked(layout.logs / name).unlink(missing_ok=True)
            write_status(report, '已清理软件临时文件，答题卡和草稿保留。'); return 0
    except Exception as error:
        try: write_status(args.report, str(error))
        except (OSError, ValueError): pass
        return 1


if __name__ == '__main__': raise SystemExit(main())
