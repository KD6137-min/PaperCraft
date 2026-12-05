"""Local fault injection: intentionally broken signed fixture, NEVER a release artifact."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from desktop.update_storage import installation,write_state,read_state
from desktop.windows_lifecycle import register_running


def main():
    root=Path(os.environ['LOCALAPPDATA'])/'Programs/PaperCraft/AnswerCard'
    assert installation(root)[1]=='1.1.0'
    old_hash=hashlib.sha256((root/'答题卡生成器.exe').read_bytes()).hexdigest()
    output=Path('build/windows-rollback-smoke').resolve();cache=output/'updates';cache.mkdir(parents=True,exist_ok=True)
    shutil.copy2('build/broken-update-package/answer-card-1.1.1-windows-x64.exe',cache/'ready.exe')
    shutil.copy2('build/broken-update-package/test-only.json',cache/'ready.json')
    shutil.copy2('build/updater-bin/update-helper.exe',cache/'update-helper.exe')
    def launch():
        write_state(cache,{'status':'launching','updated':int(time.time())})
        parent=subprocess.Popen([sys.executable,'-c','import time;time.sleep(1)'],creationflags=subprocess.CREATE_NO_WINDOW)
        process=subprocess.Popen([str(cache/'update-helper.exe'),'--root',str(root),'--cache',str(cache),'--parent',str(parent.pid)],creationflags=subprocess.CREATE_NO_WINDOW)
        parent.wait();return process.wait(timeout=360)
    with register_running():
        assert launch()!=0
        assert read_state(cache)['status']=='ready'
        assert installation(root)[1]=='1.1.0'
    assert launch()!=0  # New fixture intentionally cannot start the editor.
    state=read_state(cache)
    assert state['status']=='failed' and state['failed_version']=='1.1.1'
    assert installation(root)[1]=='1.1.0'
    assert hashlib.sha256((root/'答题卡生成器.exe').read_bytes()).hexdigest()==old_hash
    result={'ok':True,'checks':['another-open-instance-defers-install','broken-signed-update-is-rolled-back','previous-executable-restored-byte-for-byte','failed-version-recorded-to-prevent-loop']}
    (output/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':main()
