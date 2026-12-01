import gzip
import importlib.util
import json
from pathlib import Path
import subprocess
from email.utils import format_datetime
from datetime import datetime, timezone
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('optimized_kernel', ROOT/'scripts/optimized-kernel.py')
kernel = importlib.util.module_from_spec(spec); spec.loader.exec_module(kernel)
NL = chr(10)
OLD = '7.0.0-30-generic'
NEW = '6.18.66-x64v1-xanmod1'
PACKAGES = {
    kernel.META: {'Package': kernel.META, 'Version': '6.18.66-xanmod1-0', 'Architecture': 'amd64', 'SHA256': 'a'*64,
                  'Depends': 'linux-headers-'+NEW+', linux-image-'+NEW},
    'linux-image-'+NEW: {'Package': 'linux-image-'+NEW, 'Version': '6.18.66-x64v1-xanmod1-0', 'Architecture': 'amd64', 'SHA256': 'b'*64},
    'linux-headers-'+NEW: {'Package': 'linux-headers-'+NEW, 'Version': '6.18.66-x64v1-xanmod1-0', 'Architecture': 'amd64', 'SHA256': 'c'*64},
}


def metadata(packages=PACKAGES):
    return (NL*2).join(NL.join(k+': '+v for k,v in p.items()) for p in packages.values()) + NL*2


def signed_index():
    data = gzip.compress(metadata().encode())
    release = ('Codename: resolute'+NL+'Date: '+format_datetime(datetime.now(timezone.utc))+NL+'SHA256:'+NL+
               ' '+kernel.digest(data)+' '+str(len(data))+' main/binary-amd64/Packages.gz'+NL)
    return release, data


def menu(default=None):
    lines = ['submenu '+"'Advanced options' $menuentry_id_option 'gnulinux-advanced-disk' {"]
    for version in (OLD,NEW):
        for mode in ('advanced','recovery'):
            lines.append('  menuentry '+"'Linux "+version+"' $menuentry_id_option 'gnulinux-"+version+'-'+mode+"-disk' {")
            lines.append('  }')
    lines.append('}')
    if default: lines.append('set default="'+default+'"')
    return NL.join(lines)+NL


def fake_host(monkeypatch, tmp_path):
    host = tmp_path/'host'; commands = []
    real_path = Path
    def mapped(value):
        value = str(value)
        if any(value == p or value.startswith(p+'/') for p in ('/etc','/boot','/lib','/sys','/proc','/run','/var')):
            return host/value.lstrip('/')
        return real_path(value)
    monkeypatch.setattr(kernel,'Path',mapped)
    for name in ('STATE','BACKUPS','KEY','SOURCE','PIN','GRUB','CFG','GRUB_MAIN'):
        monkeypatch.setattr(kernel,name,mapped(getattr(kernel,name)))
    def put(name, text='x'):
        p=mapped(name); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text); return p
    put('/etc/os-release','ID=ubuntu'+NL+'VERSION_CODENAME=resolute'+NL)
    put('/proc/cpuinfo','flags : fpu cx8 cmov mmx fxsr sse sse2 lm syscall'+NL)
    put('/proc/modules','')
    mapped('/run/systemd/system').mkdir(parents=True)
    mapped('/sys/class/block/vda1').mkdir(parents=True)
    put('/etc/default/grub','GRUB_DEFAULT=0'+NL)
    put('/boot/grub/grub.cfg',menu())
    for version in (OLD,NEW):
        put('/boot/vmlinuz-'+version); put('/boot/initrd.img-'+version)
    put('/boot/config-'+NEW,'CONFIG_TCP_CONG_BBR=y'+NL+'CONFIG_NET_SCH_FQ=m'+NL)
    put('/lib/modules/'+NEW+'/modules.builtin','kernel/fs/ext4/ext4.ko'+NL)
    monkeypatch.setattr(kernel.os,'geteuid',lambda:0)
    monkeypatch.setattr(kernel.platform,'machine',lambda:'x86_64')
    monkeypatch.setattr(kernel.platform,'release',lambda:OLD)
    monkeypatch.setattr(kernel.shutil,'which',lambda n:'/usr/bin/'+n)
    monkeypatch.setattr(kernel.shutil,'disk_usage',lambda n:type('Usage',(),{'free':4*1024**3})())
    values={'net.ipv4.tcp_congestion_control':'bbr','net.core.default_qdisc':'fq'}
    def run(argv, check=True):
        commands.append(argv)
        out=''; rc=0
        if argv[0]=='systemd-detect-virt':rc=1
        elif argv[0]=='findmnt':out='/dev/vda1' if 'SOURCE' in argv else 'ext4'
        elif argv[:2]==['dpkg-query','-S']:out='linux-image-'+OLD+': /boot/vmlinuz-'+OLD
        elif argv[:2]==['dpkg-query','-W']:out='install ok installed '+PACKAGES[argv[-1]]['Version']
        elif argv[0]=='apt-cache':out=metadata({argv[-1].split('=')[0]:PACKAGES[argv[-1].split('=')[0]]})
        elif '--simulate' in argv:out=NL.join('Inst '+p+' (version XanMod)' for p in PACKAGES)
        elif argv[0]=='update-grub':
            entry=None
            if kernel.GRUB.exists():entry=kernel.GRUB.read_text().split('GRUB_DEFAULT="',1)[1].split('"',1)[0]
            kernel.CFG.write_text(menu(entry))
        elif argv[0]=='sysctl':out=values[argv[-1]]
        return subprocess.CompletedProcess(argv,rc,out,'')
    monkeypatch.setattr(kernel,'run',run)
    monkeypatch.setattr(kernel,'verified_repository',lambda tmp,code:(b'public-key',NEW,PACKAGES))
    return commands,values,put


def test_cpu_all_cores_and_legacy_compatibility():
    flags='flags : fpu cx8 cmov mmx fxsr sse sse2 lm syscall'
    assert kernel.cpu_compatible(flags)
    assert not kernel.cpu_compatible(flags+NL+'flags : fpu')
    assert not kernel.cpu_compatible('')


def test_primary_fingerprint_strict():
    text='pub:::::::::'+NL+'fpr:::::::::'+kernel.FINGERPRINT+':'+NL+'sub:::::::::'+NL+'fpr:::::::::OTHER:'
    kernel.validate_key(text)
    with pytest.raises(RuntimeError):kernel.validate_key(text.replace(kernel.FINGERPRINT,'0'*40))
    with pytest.raises(RuntimeError):kernel.validate_key(text+NL+'pub:::::::::'+NL+'fpr:::::::::OTHER:')


def test_signed_index_and_dependencies():
    release,data=signed_index()
    target,selected=kernel.validate_index(release,data,'resolute')
    assert target==NEW and selected==PACKAGES
    with pytest.raises(RuntimeError):kernel.validate_index(release,data+b'corrupt','resolute')
    with pytest.raises(RuntimeError):kernel.validate_index(release,data,'noble')


def test_release_stale_and_wrong_arch():
    release,data=signed_index()
    old=release.split('Date: ',1)[1].split(NL,1)[0]
    with pytest.raises(RuntimeError):kernel.validate_index(release.replace(old,'Tue, 01 Jan 2019 00:00:00 +0000'),data,'resolute')
    packages=json.loads(json.dumps(PACKAGES));packages[kernel.META]['Architecture']='arm64'
    bad=gzip.compress(metadata(packages).encode())
    release=release.replace(kernel.digest(data),kernel.digest(bad)).replace(str(len(data)),str(len(bad)))
    with pytest.raises(RuntimeError):kernel.validate_index(release,bad,'resolute')


def test_apt_simulation_refuses_unrelated_changes():
    kernel.validate_simulation('Inst '+kernel.META,set(PACKAGES))
    for text in ('Remv linux-image-generic','Inst libc6 (new version)'):
        with pytest.raises(RuntimeError):kernel.validate_simulation(text,set(PACKAGES))


def test_grub_exact_non_recovery_entry():
    entry=kernel.grub_entry(menu(),NEW)
    assert entry=='gnulinux-advanced-disk>gnulinux-'+NEW+'-advanced-disk'
    with pytest.raises(RuntimeError):kernel.grub_entry(menu(),NEW+'-missing')
    with pytest.raises(RuntimeError):kernel.grub_entry(menu()+menu(),NEW)
    kernel.validate_boot_default(menu(entry),entry)
    with pytest.raises(RuntimeError):kernel.validate_boot_default(menu(),entry)


def test_install_pending_reboot_preserves_original(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path);kernel.install()
    state=kernel.load()
    assert state['status']=='awaiting_reboot' and state['original_kernel']==OLD and state['target_kernel']==NEW
    assert kernel.GRUB.read_text().count('GRUB_DEFAULT=')==1 and NEW in kernel.GRUB.read_text()
    assert 'https://deb.xanmod.org' in kernel.SOURCE.read_text()
    assert 'Pin-Priority: -1' in kernel.PIN.read_text()
    assert ['apt-mark','manual','linux-image-'+OLD] in commands
    assert any('--simulate' in c for c in commands)
    assert all(c[0] not in ('reboot','shutdown','systemctl') for c in commands)
    assert kernel.STATE.stat().st_mode & 0o777==0o600
    assert list(kernel.BACKUPS.iterdir())
    before=len(commands);kernel.install()
    assert not any(c[0]=='apt-get' for c in commands[before:])
    assert kernel.load()['original_kernel']==OLD


def test_verify_requires_actual_new_kernel(monkeypatch,tmp_path):
    commands,values,_=fake_host(monkeypatch,tmp_path);kernel.install()
    with pytest.raises(RuntimeError):kernel.verify()
    monkeypatch.setattr(kernel.platform,'release',lambda:NEW)
    kernel.verify();assert kernel.load()['status']=='verified'
    values['net.ipv4.tcp_congestion_control']='cubic'
    with pytest.raises(RuntimeError):kernel.verify()


def test_rollback_selects_original_kernel_keeps_packages(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path);kernel.install();before=len(commands)
    kernel.rollback()
    assert kernel.load()['status']=='rolled_back' and OLD in kernel.GRUB.read_text()
    assert not kernel.SOURCE.exists() and not kernel.KEY.exists() and not kernel.PIN.exists()
    assert kernel.BACKUPS.exists()
    assert all(c[0] not in ('apt-get','reboot','shutdown','systemctl') for c in commands[before:])
    kernel.rollback()
    with pytest.raises(RuntimeError):kernel.install()


def test_rollback_modified_file_prechecks_all(monkeypatch,tmp_path):
    _,_,_=fake_host(monkeypatch,tmp_path);kernel.install()
    kernel.PIN.write_text('administrator change')
    with pytest.raises(RuntimeError):kernel.rollback()
    assert kernel.SOURCE.exists() and kernel.KEY.exists() and NEW in kernel.GRUB.read_text()


def test_changed_grub_configuration_refused(monkeypatch,tmp_path):
    fake_host(monkeypatch,tmp_path);kernel.install();kernel.GRUB_MAIN.write_text('new administrator settings')
    with pytest.raises(RuntimeError):kernel.rollback()
    with pytest.raises(RuntimeError):kernel.install()
    assert kernel.SOURCE.exists()


def test_partial_apt_failure_never_sets_new_default(monkeypatch,tmp_path):
    _,_,_=fake_host(monkeypatch,tmp_path);real=kernel.run
    def fail(argv,check=True):
        if argv[:2]==['apt-get','install'] and '-y' in argv:raise subprocess.CalledProcessError(100,argv,output='full error log',stderr='dpkg failed')
        return real(argv,check)
    monkeypatch.setattr(kernel,'run',fail)
    with pytest.raises(subprocess.CalledProcessError):kernel.install()
    assert kernel.load()['status']=='failed' and not kernel.GRUB.exists()
    with pytest.raises(RuntimeError):kernel.install()
    kernel.rollback();assert kernel.load()['status']=='rolled_back'


def test_candidate_hash_mismatch_refuses_install(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path);real=kernel.run
    def wrong(argv,check=True):
        r=real(argv,check)
        if argv[0]=='apt-cache':r.stdout=r.stdout.replace('a'*64,'f'*64)
        return r
    monkeypatch.setattr(kernel,'run',wrong)
    with pytest.raises(RuntimeError):kernel.install()
    assert not any('-y' in c and c[0]=='apt-get' for c in commands)
    assert not kernel.GRUB.exists()


@pytest.mark.parametrize('case',['secure_boot','dkms','cloud_kernel','no_space','bad_cpu','unsupported','unmanaged','symlink'])
def test_preflight_failures_do_not_add_repository(monkeypatch,tmp_path,case):
    commands,_,put=fake_host(monkeypatch,tmp_path)
    if case=='secure_boot':monkeypatch.setattr(kernel,'secure_boot',lambda:True)
    elif case=='dkms':put('/var/lib/dkms/vendor/1.0/status')
    elif case=='cloud_kernel':monkeypatch.setattr(kernel.platform,'release',lambda:'7.0-gcp')
    elif case=='no_space':monkeypatch.setattr(kernel.shutil,'disk_usage',lambda n:type('U',(),{'free':1})())
    elif case=='bad_cpu':put('/proc/cpuinfo','flags : fpu')
    elif case=='unsupported':put('/etc/os-release','ID=ubuntu'+NL+'VERSION_CODENAME=unknown')
    elif case=='unmanaged':kernel.SOURCE.parent.mkdir(parents=True);kernel.SOURCE.write_text('admin source')
    elif case=='symlink':kernel.KEY.parent.mkdir(parents=True);kernel.KEY.symlink_to(tmp_path/'missing')
    with pytest.raises(RuntimeError):kernel.install()
    assert not kernel.STATE.exists() and not kernel.GRUB.exists()
    assert not any(c[0]=='apt-get' for c in commands)


def test_artifact_missing_driver_refused(monkeypatch,tmp_path):
    fake_host(monkeypatch,tmp_path);state=kernel.preflight();state['target_kernel']=NEW;state['network_modules']=['vendor_net']
    real=kernel.run
    def missing(argv,check=True):
        if argv[0]=='modinfo':return subprocess.CompletedProcess(argv,1,'','missing module')
        return real(argv,check)
    monkeypatch.setattr(kernel,'run',missing)
    with pytest.raises(RuntimeError):kernel.validate_artifacts(state)


def test_check_is_readonly(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path);kernel.check()
    assert commands==[] and not kernel.STATE.exists()


@pytest.mark.parametrize('args,expected',[
    ([], 'install apply install'),
    (['--no-optimized-kernel'], 'install apply none'),
    (['--no-optimized-kernel','--no-tune-network'], 'install none none'),
    (['--no-tune-network'], 'install none install'),
    (['--export'], 'export none none'),
    (['--export','--tune-network'], 'export apply none'),
    (['--check-network'], 'install check none'),
    (['--rollback-network'], 'install rollback none'),
    (['--check-kernel'], 'install none check'),
    (['--upgrade-kernel'], 'install none upgrade'),
    (['--verify-kernel'], 'install none verify'),
    (['--rollback-kernel'], 'install none rollback'),
])
def test_actual_shell_kernel_default_resolution(args,expected):
    prefix=(ROOT/'install.sh').read_text().split('[ "$(id -u)" -eq 0 ]',1)[0]
    prefix+=NL+'printf "%s %s %s" "$MODE" "$NETWORK_ACTION" "$KERNEL_ACTION"'+NL
    p=subprocess.run(['bash','-s','--',*args],input=prefix,text=True,capture_output=True,check=True)
    assert p.stdout==expected


@pytest.mark.parametrize('args',[
    ['--optimized-kernel','--no-optimized-kernel'],['--no-optimized-kernel','--optimized-kernel'],
    ['--export','--optimized-kernel'],['--optimized-kernel','--check-network'],
    ['--rollback-kernel','--tune-network'],['--verify-kernel','--export'],
    ['--check-kernel','--rollback-kernel'],
])
def test_action_conflicts_stop_before_mutation(args):
    prefix=(ROOT/'install.sh').read_text().split('[ "$(id -u)" -eq 0 ]',1)[0]
    p=subprocess.run(['bash','-s','--',*args],input=prefix,text=True,capture_output=True)
    assert p.returncode==2

def test_upgrade_requires_existing_management(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path)
    with pytest.raises(RuntimeError):kernel.install(upgrade=True)
    assert commands==[] and not kernel.STATE.exists()


def test_upgrade_latest_target_is_noop(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path);kernel.install();before=len(commands)
    kernel.install(upgrade=True)
    assert not any(c[0]=='apt-get' for c in commands[before:])
    assert kernel.load()['target_kernel']==NEW


def test_upgrade_new_target_preserves_first_original(monkeypatch,tmp_path):
    import sys
    commands,_,put=fake_host(monkeypatch,tmp_path);kernel.install()
    oldnew=NEW; newer='6.18.67-x64v1-xanmod1'
    monkeypatch.setattr(kernel.platform,'release',lambda:oldnew)
    updated={n.replace(oldnew,newer):{k:v.replace(oldnew,newer).replace('6.18.66-xanmod1','6.18.67-xanmod1') for k,v in p.items()} for n,p in PACKAGES.items()}
    monkeypatch.setattr(sys.modules[__name__],'NEW',newer)
    monkeypatch.setattr(sys.modules[__name__],'PACKAGES',updated)
    put('/boot/vmlinuz-'+newer);put('/boot/initrd.img-'+newer)
    put('/boot/config-'+newer,'CONFIG_TCP_CONG_BBR=y'+NL+'CONFIG_NET_SCH_FQ=y'+NL)
    put('/lib/modules/'+newer+'/modules.builtin','kernel/fs/ext4/ext4.ko'+NL)
    kernel.install(upgrade=True)
    assert kernel.load()['target_kernel']==newer and kernel.load()['original_kernel']==OLD
    assert newer in kernel.GRUB.read_text() and kernel.load()['status']=='awaiting_reboot'


def test_upgrade_failure_restores_previous_boot_dropin(monkeypatch,tmp_path):
    import sys
    _,_,put=fake_host(monkeypatch,tmp_path);kernel.install();before=kernel.GRUB.read_bytes()
    newer='6.18.67-x64v1-xanmod1';oldnew=NEW
    updated={n.replace(oldnew,newer):{k:v.replace(oldnew,newer).replace('6.18.66-xanmod1','6.18.67-xanmod1') for k,v in p.items()} for n,p in PACKAGES.items()}
    monkeypatch.setattr(sys.modules[__name__],'NEW',newer);monkeypatch.setattr(sys.modules[__name__],'PACKAGES',updated)
    real=kernel.run
    def fail(argv,check=True):
        if argv[:2]==['apt-get','install'] and '-y' in argv:raise subprocess.CalledProcessError(100,argv)
        return real(argv,check)
    monkeypatch.setattr(kernel,'run',fail)
    with pytest.raises(subprocess.CalledProcessError):kernel.install(upgrade=True)
    assert kernel.GRUB.read_bytes()==before and kernel.load()['status']=='failed'
    assert kernel.load()['original_kernel']==OLD


def test_crypt_root_refused(monkeypatch,tmp_path):
    fake_host(monkeypatch,tmp_path);real=kernel.run
    def encrypted(argv,check=True):
        if argv==['findmnt','-n','-o','SOURCE','/']:return subprocess.CompletedProcess(argv,0,'/dev/mapper/root','')
        return real(argv,check)
    monkeypatch.setattr(kernel,'run',encrypted)
    with pytest.raises(RuntimeError):kernel.preflight()
    assert not kernel.STATE.exists()


def test_signed_repository_failure_does_not_mutate_host(monkeypatch,tmp_path):
    commands,_,_=fake_host(monkeypatch,tmp_path)
    def bad(tmp,code):raise subprocess.CalledProcessError(1,['gpgv'],stderr='BAD signature')
    monkeypatch.setattr(kernel,'verified_repository',bad)
    with pytest.raises(subprocess.CalledProcessError):kernel.install()
    assert not kernel.STATE.exists() and not kernel.SOURCE.exists()
    assert not any(c[0]=='apt-get' for c in commands)
