"""Opt-in blue/green switch. Start the candidate first; never recreate the gateway.

Leaves the previous backend running when draining cannot be proven complete.
Does not build/upload releases, remove data, or change the current symlink.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time


def command(args):
    return subprocess.check_output(args, text=True, timeout=100).strip()


def validate_backend(container, run=command):
    info=json.loads(run(['docker','inspect',container]))[0]
    labels=info['Config'].get('Labels') or {}
    if (labels.get('com.docker.compose.service')!='paperdesign'
            or not re.fullmatch(r'papercraft-[a-z0-9-]+',labels.get('com.docker.compose.project',''))):
        raise ValueError('拒绝操作非答题卡容器')
    if not info['State']['Running']:raise ValueError('目标容器没有运行')
    return info


def worker_pids(gateway, run=command):
    result=run(['docker','exec',gateway,'ps','-o','pid,args'])
    return {line.split()[0] for line in result.splitlines() if 'nginx: worker process' in line}


def wait_for_drain(gateway, old_workers, *, timeout=180, run=command, clock=time.monotonic, sleep=time.sleep):
    if not old_workers: raise ValueError('无法确认旧网关工作进程，禁止停止旧后端')
    deadline=clock()+timeout
    while True:
        if not (worker_pids(gateway,run) & old_workers):return True
        if clock()>=deadline:return False
        sleep(1)


def switch(candidate, backend, old, gateway, config, backups, *, static=False, run=command, drain=wait_for_drain):
    if candidate==old:raise ValueError('新旧容器不能相同')
    if not re.fullmatch(r'papercraft-[a-z0-9-]+:8080',backend):raise ValueError('后端地址无效')
    current=validate_backend(candidate,run);previous=validate_backend(old,run)
    if current['Id']==previous['Id']:raise ValueError('新旧容器不能相同')
    alias=backend.split(':')[0]
    if any(alias in (n.get('Aliases') or []) for n in previous['NetworkSettings']['Networks'].values()):
        raise ValueError('新旧后端不能共享网络别名')
    if not any(alias in (n.get('Aliases') or []) for n in current['NetworkSettings']['Networks'].values()):
        raise ValueError('候选容器没有独立网络别名')
    # Warm up the real renderer, not merely the TCP listener.
    health="import json,urllib.request as u; p=json.load(u.urlopen('http://127.0.0.1:8080/api/default'))['project']; r=u.urlopen(u.Request('http://127.0.0.1:8080/api/render',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'}),timeout=75); assert json.load(r)['pages']"
    run(['docker','exec',candidate,'python','-c',health])
    run(['docker','exec',gateway,'wget','-q','-O','-','http://'+backend+'/health'])
    workers=worker_pids(gateway,run)
    if not workers:raise ValueError('无法确认网关工作进程，未切换')
    args=[sys.executable,str(Path(__file__).with_name('install_cloud_route.py')),
          '--config',str(config),'--container',gateway,'--backups',str(backups),'--backend',backend]
    if static:args.append('--static')
    run(args)
    if not drain(gateway,workers,run=run):
        return False  # Conservative: an old request/connection may still need this backend.
    run(['docker','stop','--time','30',old])
    return True


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('candidate','backend','old','gateway','config','backups'):p.add_argument('--'+name,required=True)
    p.add_argument('--static',action='store_true')
    args=p.parse_args()
    done=switch(args.candidate,args.backend,args.old,args.gateway,args.config,args.backups,static=args.static)
    print('切换完成，旧后端已排空停止' if done else '已切换；旧连接尚未排空，保留旧后端，不强制停止')


if __name__=='__main__':main()
