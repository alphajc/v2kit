import importlib.util
import json
from pathlib import Path
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('tune_network',ROOT/'scripts/tune-network.py')
tune=importlib.util.module_from_spec(spec);spec.loader.exec_module(tune)


def fake_host(monkeypatch,tmp_path):
    monkeypatch.setattr(tune,'CONFIG',tmp_path/'etc/99-v2kit-network.conf')
    monkeypatch.setattr(tune,'BACKUP',tmp_path/'state/network-backup.json')
    monkeypatch.setattr(tune.os,'geteuid',lambda:0)
    values={'net.core.default_qdisc':'fq_codel','net.ipv4.tcp_congestion_control':'cubic','net.ipv4.tcp_available_congestion_control':'reno cubic bbr','net.ipv4.tcp_mtu_probing':'0'}
    writes=[]
    monkeypatch.setattr(tune,'read_sysctl',lambda key:values[key])
    def write(key,value):writes.append((key,value));values[key]=value
    monkeypatch.setattr(tune,'write_sysctl',write)
    commands=[]
    def run(argv,check=True):commands.append(argv);return subprocess.CompletedProcess(argv,0,'','')
    monkeypatch.setattr(tune,'run',run)
    monkeypatch.setattr(tune,'operator_conflicts',lambda v:[])
    return values,writes,commands


def test_profile_only_bbr_and_fq_default():
    v=tune.profile('reno bbr cubic')
    assert v=={'net.core.default_qdisc':'fq','net.ipv4.tcp_congestion_control':'bbr'}
    assert tune.profile('bbr',True)['net.ipv4.tcp_mtu_probing']=='1'
    with pytest.raises(RuntimeError):tune.profile('reno cubic')


def test_apply_original_backup_and_idempotence(monkeypatch,tmp_path):
    vals,writes,commands=fake_host(monkeypatch,tmp_path)
    tune.apply()
    before=json.loads(tune.BACKUP.read_text())['before']
    assert before=={'net.core.default_qdisc':'fq_codel','net.ipv4.tcp_congestion_control':'cubic'}
    assert vals['net.ipv4.tcp_mtu_probing']=='0'
    assert tune.CONFIG.stat().st_mode & 0o777==0o600
    assert tune.BACKUP.stat().st_mode & 0o777==0o600
    count=len(writes);tune.apply()
    assert len(writes)==count and json.loads(tune.BACKUP.read_text())['before']==before
    assert all(c[0]!='systemctl' for c in commands)


def test_exact_rollback(monkeypatch,tmp_path):
    vals,_,_=fake_host(monkeypatch,tmp_path)
    tune.apply(mtu=True);tune.rollback()
    assert vals['net.core.default_qdisc']=='fq_codel'
    assert vals['net.ipv4.tcp_congestion_control']=='cubic'
    assert vals['net.ipv4.tcp_mtu_probing']=='0'
    assert not tune.CONFIG.exists() and tune.BACKUP.exists()
    tune.rollback()


def test_conflicting_existing_file_not_overwritten(monkeypatch,tmp_path):
    _,writes,_=fake_host(monkeypatch,tmp_path)
    tune.CONFIG.parent.mkdir(parents=True);tune.CONFIG.write_text('admin config')
    with pytest.raises(RuntimeError):tune.apply()
    assert tune.CONFIG.read_text()=='admin config' and writes==[]


def test_other_operator_config_not_overwritten(monkeypatch,tmp_path):
    _,writes,_=fake_host(monkeypatch,tmp_path)
    monkeypatch.setattr(tune,'operator_conflicts',lambda v:['other-admin.conf'])
    with pytest.raises(RuntimeError):tune.apply()
    assert writes==[] and not tune.CONFIG.exists()


def test_modified_runtime_rollback_refused(monkeypatch,tmp_path):
    vals,writes,_=fake_host(monkeypatch,tmp_path);tune.apply()
    vals['net.ipv4.tcp_congestion_control']='reno';count=len(writes)
    with pytest.raises(RuntimeError):tune.rollback()
    assert len(writes)==count and tune.CONFIG.exists()


def test_modified_managed_file_rollback_refused(monkeypatch,tmp_path):
    _,writes,_=fake_host(monkeypatch,tmp_path);tune.apply()
    tune.CONFIG.write_text('new administrator value');count=len(writes)
    with pytest.raises(RuntimeError):tune.rollback()
    assert len(writes)==count and tune.CONFIG.exists()


def test_apply_failure_restores_runtime(monkeypatch,tmp_path):
    vals,writes,_=fake_host(monkeypatch,tmp_path)
    def fail(key,value):
        if key=='net.ipv4.tcp_congestion_control' and value=='bbr':raise RuntimeError('simulated failure')
        vals[key]=value;writes.append((key,value))
    monkeypatch.setattr(tune,'write_sysctl',fail)
    with pytest.raises(RuntimeError):tune.apply()
    assert vals['net.core.default_qdisc']=='fq_codel' and vals['net.ipv4.tcp_congestion_control']=='cubic'
    assert not tune.CONFIG.exists()
    assert json.loads(tune.BACKUP.read_text())['status']=='rolled_back'


def test_different_profile_needs_rollback(monkeypatch,tmp_path):
    fake_host(monkeypatch,tmp_path);tune.apply()
    with pytest.raises(RuntimeError):tune.apply(mtu=True)


def test_readonly_check_does_not_modprobe_or_write(monkeypatch,tmp_path):
    vals,writes,commands=fake_host(monkeypatch,tmp_path)
    monkeypatch.setattr(tune,'read_sysctl',lambda key:vals.get(key,'0'))
    tune.check()
    assert writes==[] and not tune.CONFIG.exists() and not tune.BACKUP.exists()
    assert not any(c[0] in ('modprobe','systemctl') or '-w' in c for c in commands)


def test_entry_default_bbr_and_explicit_options():
    text=(ROOT/'install.sh').read_text()
    assert 'NETWORK_ACTION=auto' in text
    assert 'if [ "$MODE" = install ]; then NETWORK_ACTION=apply; else NETWORK_ACTION=none; fi' in text
    assert '--no-tune-network)' in text
    assert 'if [ "$NETWORK_ACTION" = apply ]; then run_network apply; fi' in text
    assert '--check-network)' in text and '--rollback-network)' in text
    assert 'tc qdisc replace' not in text and 'sysctl --system' not in text.replace('# Do not run sysctl --system','')
    assert 'disable_ipv6=' not in text


def test_pipe_tuner_help():
    p=subprocess.run(['python3','-','--help'],input=(ROOT/'scripts/tune-network.py').read_text(),capture_output=True,text=True,check=True)
    assert '--check' in p.stdout and '--rollback' in p.stdout

def test_incomplete_backup_not_overwritten(monkeypatch,tmp_path):
    _,writes,_=fake_host(monkeypatch,tmp_path)
    tune.BACKUP.parent.mkdir(parents=True);tune.BACKUP.write_text(json.dumps({'status':'pending'}))
    with pytest.raises(RuntimeError):tune.apply()
    assert writes==[] and json.loads(tune.BACKUP.read_text())['status']=='pending'

@pytest.mark.parametrize('args,expected',[
    ([], 'install apply'),
    (['--no-tune-network'], 'install none'),
    (['--export'], 'export none'),
    (['--export','--tune-network'], 'export apply'),
    (['--tune-network','--export'], 'export apply'),
    (['--export','--no-tune-network'], 'export none'),
    (['--check-network'], 'install check'),
    (['--rollback-network'], 'install rollback'),
    (['--ipv6'], 'install apply'),
])
def test_actual_shell_flag_default_resolution(args,expected):
    text=(ROOT/'install.sh').read_text()
    prefix=text.split('[ "$(id -u)" -eq 0 ]',1)[0]
    prefix += '\nprintf "%s %s" "$MODE" "$NETWORK_ACTION"\n'
    p=subprocess.run(['bash','-s','--',*args],input=prefix,text=True,capture_output=True,check=True)
    assert p.stdout==expected


@pytest.mark.parametrize('args',[
    ['--tune-network','--no-tune-network'],
    ['--no-tune-network','--tune-network'],
    ['--check-network','--tune-network'],
    ['--rollback-network','--no-tune-network'],
])
def test_conflicting_network_flags_stop_before_mutation(args):
    text=(ROOT/'install.sh').read_text().split('[ "$(id -u)" -eq 0 ]',1)[0]
    p=subprocess.run(['bash','-s','--',*args],input=text,text=True,capture_output=True)
    assert p.returncode==2
