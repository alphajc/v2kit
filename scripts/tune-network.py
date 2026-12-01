#!/usr/bin/env python3
"""Explicit, reversible host-wide TCP tuning. Default action is read-only."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CONFIG = Path('/etc/sysctl.d/99-v2kit-network.conf')
BACKUP = Path('/var/lib/v2kit/network-backup.json')
INSPECT_KEYS = [
    'net.core.default_qdisc', 'net.ipv4.tcp_congestion_control',
    'net.ipv4.tcp_available_congestion_control', 'net.ipv4.tcp_mtu_probing',
    'net.ipv4.tcp_rmem', 'net.ipv4.tcp_wmem',
    'net.core.rmem_max', 'net.core.wmem_max', 'net.core.somaxconn',
    'net.core.netdev_max_backlog', 'net.ipv4.tcp_max_syn_backlog',
    'net.ipv4.tcp_syncookies', 'net.ipv4.tcp_tw_reuse',
    'net.ipv4.tcp_sack', 'net.ipv4.tcp_window_scaling',
]


def run(argv, check=True):
    return subprocess.run(argv, capture_output=True, text=True, check=check)


def read_sysctl(key):
    return run(['sysctl', '-n', key]).stdout.strip()


def write_sysctl(key, value):
    run(['sysctl', '-w', key + '=' + str(value)])


def safe_write(path, text):
    if path.is_symlink():
        raise RuntimeError('Refusing symlink: ' + str(path))
    path.parent.mkdir(mode=0o700 if path==BACKUP else 0o755, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
        tmp=Path(f.name);os.fchmod(f.fileno(),0o600);f.write(text)
    os.replace(tmp,path)


def profile(available, mtu=False):
    if 'bbr' not in available.split():
        raise RuntimeError('BBR is unavailable in this running kernel; no sysctl changes made. Use the vendor-supported kernel first.')
    values={'net.core.default_qdisc':'fq','net.ipv4.tcp_congestion_control':'bbr'}
    if mtu: values['net.ipv4.tcp_mtu_probing']='1'
    return values


def operator_conflicts(values):
    paths=list(Path('/etc/sysctl.d').glob('*.conf'))+[Path('/etc/sysctl.conf')]
    conflicts=[]
    for path in paths:
        if path==CONFIG or not path.is_file():continue
        for line in path.read_text().splitlines():
            line=line.split('#',1)[0].split(';',1)[0].strip()
            if '=' not in line:continue
            key,value=[p.strip() for p in line.split('=',1)]
            key=key.lstrip('-').replace('/','.')
            if key in values and value!=values[key]:conflicts.append(str(path)+': '+key+'='+value)
    return conflicts


def check():
    print('Read-only network inspection; no module loaded, no sysctl changed.')
    print('Kernel:',run(['uname','-r']).stdout.strip())
    for key in INSPECT_KEYS:
        r=run(['sysctl','-n',key],check=False)
        print(key+' = '+(r.stdout.strip() if r.returncode==0 else '(unavailable)'))
    r=run(['modinfo','tcp_bbr'],check=False)
    print('tcp_bbr module:', 'present (not necessarily loaded)' if r.returncode==0 else 'not found / may be built-in')
    r=run(['tc','qdisc','show'],check=False)
    print('Actual interface qdisc:\n'+r.stdout.strip())
    print('Note: default_qdisc does not replace existing interface queues; tcp_bbr alone does not identify BBRv3.')


def apply(mtu=False):
    if os.geteuid()!=0:raise RuntimeError('Run --apply as root.')
    if CONFIG.is_symlink() or BACKUP.is_symlink():raise RuntimeError('Refusing symlink config/backup.')
    if BACKUP.exists():
        state=json.loads(BACKUP.read_text())
        if state.get('status') not in ('applied','rolled_back'):
            raise RuntimeError('Previous tuning transaction is incomplete; inspect the original backup before retrying.')
        if state.get('status')=='applied':
            requested={'net.core.default_qdisc':'fq','net.ipv4.tcp_congestion_control':'bbr'}
            if mtu:requested['net.ipv4.tcp_mtu_probing']='1'
            if state['desired']!=requested:raise RuntimeError('Profile already applied; roll back before changing options.')
            if not CONFIG.exists() or CONFIG.read_text()!=state['written']:raise RuntimeError('Managed config changed; refusing overwrite.')
            if any(read_sysctl(k)!=v for k,v in requested.items()):raise RuntimeError('Runtime values changed by another administrator; inspect before reapplying.')
            print('Already applied; original backup preserved. No service restart.')
            return
    if CONFIG.exists():raise RuntimeError('Existing config is not an active managed profile; refusing overwrite.')
    # Load only the official modules shipped with the running kernel, never install kernels.
    available=read_sysctl('net.ipv4.tcp_available_congestion_control')
    if 'bbr' not in available.split():
        run(['modprobe','tcp_bbr'],check=False)
        available=read_sysctl('net.ipv4.tcp_available_congestion_control')
    values=profile(available,mtu)
    conflicts=operator_conflicts(values)
    if conflicts:raise RuntimeError('Conflicting administrator sysctl config (not overwritten): '+', '.join(conflicts))
    run(['modprobe','sch_fq'],check=False)
    before={k:read_sysctl(k) for k in values}
    text='# Managed by v2kit; host-wide, explicit opt-in. See docs/NETWORK.md.\n'+''.join(k+' = '+v+'\n' for k,v in values.items())
    state={'status':'pending','before':before,'desired':values,'written':text}
    safe_write(BACKUP,json.dumps(state,indent=2)+'\n')
    try:
        # Do not run sysctl --system: that would also apply unrelated administrator files.
        for k,v in values.items():write_sysctl(k,v)
        if any(read_sysctl(k)!=v for k,v in values.items()):raise RuntimeError('Runtime verification failed')
        safe_write(CONFIG,text)
        state['status']='applied';safe_write(BACKUP,json.dumps(state,indent=2)+'\n')
    except Exception:
        for k,v in before.items():write_sysctl(k,v)
        if CONFIG.exists() and CONFIG.read_text()==text:CONFIG.unlink()
        state['status']='rolled_back';safe_write(BACKUP,json.dumps(state,indent=2)+'\n')
        raise
    print('Applied explicit BBR + fq profile. Original runtime values:',BACKUP)
    print('Persistence:',CONFIG)
    print('No active TCP connection, interface qdisc, firewall, route, SSH setting, kernel or service was replaced.')
    print('New TCP sockets use the default congestion control; existing listeners/connections may retain the old algorithm.')


def rollback():
    if os.geteuid()!=0:raise RuntimeError('Run --rollback as root.')
    if CONFIG.is_symlink() or BACKUP.is_symlink():raise RuntimeError('Refusing symlink config/backup.')
    if not BACKUP.exists():raise RuntimeError('No original backup exists; refusing guessed rollback.')
    state=json.loads(BACKUP.read_text())
    if state.get('status')=='rolled_back':print('Already rolled back.');return
    if not CONFIG.exists() or CONFIG.read_text()!=state['written']:raise RuntimeError('Managed file changed; refusing to delete another administrator configuration.')
    for k,v in state['desired'].items():
        if read_sysctl(k)!=v:raise RuntimeError('Runtime changed after tuning; refusing to overwrite administrator changes.')
    for k,v in state['before'].items():write_sysctl(k,v)
    if any(read_sysctl(k)!=v for k,v in state['before'].items()):raise RuntimeError('Rollback verification failed')
    CONFIG.unlink()
    state['status']='rolled_back';safe_write(BACKUP,json.dumps(state,indent=2)+'\n')
    print('Original runtime values restored; managed config removed; backup retained:',BACKUP)
    print('No service restart. Existing TCP sockets may keep their original algorithm until recreated.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    g.add_argument('--check',action='store_true')
    g.add_argument('--apply',action='store_true')
    g.add_argument('--rollback',action='store_true')
    p.add_argument('--enable-mtu-probing',action='store_true',help='With --apply only: enable probing after detected ICMP black holes')
    a=p.parse_args()
    if a.enable_mtu_probing and not a.apply:p.error('--enable-mtu-probing requires --apply')
    try:
        if a.apply:apply(a.enable_mtu_probing)
        elif a.rollback:rollback()
        else:check()
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
        print('ERROR:',exc,file=sys.stderr);raise SystemExit(1)


if __name__=='__main__':main()
