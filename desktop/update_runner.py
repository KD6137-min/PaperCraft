"""Standalone helper: verified installation only after all app processes have exited."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import time
from desktop.release_key import PUBLIC_KEY
from desktop.update_manifest import verify_manifest,verify_package
from desktop.update_storage import CacheLock,installation,read_state,write_state,snapshot,restore,clear_validation,remove_obsolete
from desktop.windows_lifecycle import descendant_pids,register_update,wait_process


def run_command(args, *, timeout=None, **kwargs):
    process=subprocess.Popen(args,**kwargs)
    try:return subprocess.CompletedProcess(args,process.wait(timeout=timeout))
    except subprocess.TimeoutExpired:
        # Only the isolated validation subprocess is time-limited, never a teacher window or installer.
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        process.wait(timeout=30)
        raise


def execute(root,cache,*,run=run_command):
    root,old_version=installation(root);cache=Path(cache).resolve()
    with CacheLock(cache):
        data=verify_manifest((cache/'ready.json').read_bytes(),PUBLIC_KEY,old_version)
        verify_package(cache/'ready.exe',data)
        with register_update():
            state=read_state(cache);state.update(status='installing',updated=int(time.time()),version=data['version'])
            write_state(cache,state)
            snapshot(root,cache)
            try:
                # The installer also checks the global app mutex and owns the startup gate.
                from desktop.storage_layout import installed_layout
                layout=installed_layout(root)
                target=layout.root if layout else root
                args=[str(cache/'ready.exe'),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
                      '/UPDATER=1','/DIR='+str(target),'/LOG='+str(cache/'installer.log')]
                completed=run(args,creationflags=subprocess.CREATE_NO_WINDOW)
                if completed.returncode not in (0,3010):raise RuntimeError('安装器返回错误 '+str(completed.returncode))
                if installation(root)[1]!=data['version']:raise RuntimeError('安装后的版本不符')
                # Smoke test uses its OWN data/profile, never opens a teacher project.
                clear_validation(cache)
                probe=cache/'validation';probe.mkdir(exist_ok=True)
                (probe/'results.json').unlink(missing_ok=True)
                env=os.environ.copy();env['QT_QPA_PLATFORM']='offscreen'
                checked=run([str(root/'答题卡生成器.exe'),'--smoke-test',str(probe)],env=env,timeout=210,creationflags=subprocess.CREATE_NO_WINDOW)
                result=json.loads((probe/'results.json').read_text(encoding='utf-8'))
                (cache/'validation-results.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
                if checked.returncode or not result.get('ok'):raise RuntimeError('新版启动验收失败')
                remove_obsolete(root,cache)
                state.update(status='installed',version=data['version'],updated=int(time.time()),failed_version=None)
                write_state(cache,state)
                (cache/'ready.exe').unlink(missing_ok=True)
                return 0
            except Exception:
                logging.exception('Install/probe failed; restoring previous owned files')
                restored=restore(root,cache)
                state.update(status='failed',version=restored,failed_version=data['version'],updated=int(time.time()))
                write_state(cache,state)
                raise
            finally:
                try:clear_validation(cache)
                except (OSError,ValueError):logging.warning('Validation cleanup deferred')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True,type=Path);p.add_argument('--cache',required=True,type=Path)
    p.add_argument('--parent',required=True,type=int)
    args=p.parse_args(argv);args.cache.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(handlers=[RotatingFileHandler(args.cache/'updater.log',maxBytes=1_000_000,backupCount=2,encoding='utf-8')],level=logging.INFO)
    try:
        # Capture child PIDs before the parent is gone, then wait without killing them.
        for pid in descendant_pids(args.parent):wait_process(pid)
        return execute(args.root,args.cache)
    except Exception as error:
        logging.exception('Update deferred or failed')
        try:
            with CacheLock(args.cache):
                state=read_state(args.cache)
                if state.get('status')=='launching':state.update(status='ready',message=str(error))
                elif state.get('status')=='installing':state.update(status='failed',failed_version=state.get('version'))
                write_state(args.cache,state)
        except Exception:pass
        return 1


if __name__=='__main__':raise SystemExit(main())
