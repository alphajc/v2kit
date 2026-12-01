#!/usr/bin/env python3
"""Signed XanMod LTS x64v1 installation; preserve old kernel; never reboot."""
import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

META = 'linux-xanmod-lts-x64v1'
FINGERPRINT = 'D38D7D1DA1349567ADED882D86F7D09EE734E623'
REPO = 'https://deb.xanmod.org'
KEY_URL = 'https://dl.xanmod.org/archive.key'
SUPPORTED = {'debian': {'bookworm', 'trixie'}, 'ubuntu': {'noble', 'resolute'}}
STATE = Path('/var/lib/v2kit/kernel-state.json')
BACKUPS = STATE.parent / 'kernel-backup'
KEY = Path('/etc/apt/keyrings/v2kit-xanmod.gpg')
SOURCE = Path('/etc/apt/sources.list.d/v2kit-xanmod.list')
PIN = Path('/etc/apt/preferences.d/v2kit-xanmod')
GRUB = Path('/etc/default/grub.d/99-v2kit-kernel.cfg')
CFG = Path('/boot/grub/grub.cfg')
GRUB_MAIN = Path('/etc/default/grub')


def run(argv, check=True):
    return subprocess.run(argv, check=check, text=True, capture_output=True,
                          env=dict(os.environ, DEBIAN_FRONTEND='noninteractive', NEEDRESTART_MODE='l', LC_ALL='C'))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def refuse_symlinks(path):
    for p in [path, *path.parents]:
        if p.is_symlink(): raise RuntimeError('Refusing symlink managed path: ' + str(p))


def atomic_write(path, data, mode=0o600):
    refuse_symlinks(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700 if path.is_relative_to(STATE.parent) else 0o755)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name); os.fchmod(f.fileno(), mode)
        f.write(data.encode() if isinstance(data, str) else data)
    os.replace(tmp, path)


def save(state):
    atomic_write(STATE, json.dumps(state, indent=2) + '\n')


def load():
    refuse_symlinks(STATE)
    return json.loads(STATE.read_text()) if STATE.exists() else None


def grub_environment():
    paths = [GRUB_MAIN, *sorted(GRUB_MAIN.parent.joinpath('grub.d').glob('*.cfg'))]
    return {str(p): digest(p.read_bytes()) for p in paths if p != GRUB and p.is_file()}


def secure_boot():
    efi = Path('/sys/firmware/efi')
    if not efi.exists(): return False
    variables = list((efi / 'efivars').glob('SecureBoot-*'))
    if len(variables) != 1: raise RuntimeError('UEFI Secure Boot state unknown.')
    data = variables[0].read_bytes()
    if len(data) < 5 or data[4] not in (0, 1): raise RuntimeError('Invalid Secure Boot variable.')
    return data[4] == 1


def cpu_compatible(text):
    required = {'fpu', 'cx8', 'cmov', 'mmx', 'fxsr', 'sse', 'sse2', 'lm', 'syscall'}
    flags = [set(line.split(':', 1)[1].split()) for line in text.splitlines()
             if line.partition(':')[0].strip() == 'flags']
    return bool(flags) and all(required <= f for f in flags)


def boot_files(release):
    for prefix in ('vmlinuz-', 'initrd.img-'):
        p = Path('/boot') / (prefix + release)
        if not p.is_file() or not p.stat().st_size: raise RuntimeError('Missing boot artifact: ' + str(p))


def critical_modules():
    net, storage = set(), set()
    root_source = run(['findmnt', '-n', '-o', 'SOURCE', '/']).stdout.strip().split('[', 1)[0]
    root_name = Path(root_source).resolve().name
    if '/mapper/' in root_source or root_name.startswith(('dm-', 'md', 'loop')):
        raise RuntimeError('Encrypted/LVM/RAID root requires a manual initramfs review.')
    if not root_source.startswith('/dev/'):
        raise RuntimeError('Cannot identify a local root block device: ' + root_source)
    root_device = Path('/sys/class/block') / root_name
    if not root_device.exists():
        raise RuntimeError('Root device not visible in sysfs: ' + root_name)
    # Inspect only the root storage path, not unrelated optical/removable devices.
    paths = [(p.resolve(), net) for p in Path('/sys/class/net').glob('*/device')]
    paths.append((root_device.resolve(), storage))
    for current, output in paths:
        while current != current.parent and str(current).startswith('/sys/devices/'):
            module = current / 'driver/module'
            if module.exists(): output.add(module.resolve().name)
            elif (current / 'driver').exists(): output.add((current / 'driver').resolve().name.replace('-', '_'))
            current = current.parent
    rootfs = run(['findmnt', '-n', '-o', 'FSTYPE', '/']).stdout.strip()
    if rootfs not in ('ext4', 'xfs', 'btrfs'): raise RuntimeError('Unsupported root filesystem: ' + rootfs)
    storage.add(rootfs)
    return sorted(net), sorted(storage)


def preflight(existing=None):
    if os.geteuid() != 0 or platform.machine() != 'x86_64': raise RuntimeError('Root on amd64 required.')
    info = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    info = {k: v.strip('"') for k, v in info.items()}
    codename = info.get('VERSION_CODENAME', '')
    if codename not in SUPPORTED.get(info.get('ID'), set()): raise RuntimeError('Unsupported optimized-kernel distribution.')
    if not Path('/run/systemd/system').exists(): raise RuntimeError('Bootable systemd VM/bare-metal host required.')
    if run(['systemd-detect-virt', '--container'], check=False).returncode == 0: raise RuntimeError('Containers cannot replace host kernel.')
    if secure_boot(): raise RuntimeError('Secure Boot enabled; not disabled automatically.')
    if not cpu_compatible(Path('/proc/cpuinfo').read_text()): raise RuntimeError('CPU does not satisfy x86-64-v1.')
    running = platform.release()
    if not re.fullmatch(r'[A-Za-z0-9.+_-]+', running): raise RuntimeError('Unexpected kernel name.')
    vendor_kernel = running.endswith(('-generic', '-amd64')) and '-cloud-' not in running and '-rt-' not in running
    if not vendor_kernel and not (existing and running == existing['target_kernel']): raise RuntimeError('Custom/cloud/RT kernel; keep vendor kernel.')
    dkms = Path('/var/lib/dkms')
    if dkms.exists() and any(p.name not in ('mok.key', 'mok.pub') for p in dkms.iterdir()): raise RuntimeError('DKMS modules require manual review.')
    modules = {line.split()[0] for line in Path('/proc/modules').read_text().splitlines()}
    if any(n.startswith(('nvidia', 'vbox', 'vmnet', 'vmmon')) or n == 'zfs' for n in modules): raise RuntimeError('External/GPU/ZFS modules require review.')
    for cmd in ('update-grub', 'grub-editenv', 'findmnt', 'modinfo', 'lsinitramfs', 'apt-mark', 'dpkg-query'):
        if not shutil.which(cmd): raise RuntimeError('Missing required host command: ' + cmd)
    if not CFG.is_file() or not GRUB_MAIN.is_file(): raise RuntimeError('Existing GRUB configuration required.')
    if 'next_entry=' in run(['grub-editenv', '/boot/grub/grubenv', 'list']).stdout: raise RuntimeError('Administrator one-shot boot already scheduled.')
    boot_files(running)
    grub_entry(CFG.read_text(), running)
    if shutil.disk_usage('/boot').free < 512*1024*1024 or shutil.disk_usage('/').free < 1536*1024*1024: raise RuntimeError('Reserve 512 MiB in /boot and 1536 MiB on /.')
    for p in (STATE, BACKUPS, KEY, SOURCE, PIN, GRUB): refuse_symlinks(p)
    for p in (KEY, SOURCE, PIN, GRUB):
        if p.exists() and not existing: raise RuntimeError('Unmanaged file exists: ' + str(p))
    for p in [Path('/etc/apt/sources.list'), *Path('/etc/apt/sources.list.d').glob('*')]:
        if p.is_file() and 'deb.xanmod.org' in p.read_text() and not (existing and p == SOURCE): raise RuntimeError('Existing XanMod repository requires review.')
    owner = run(['dpkg-query', '-S', '/boot/vmlinuz-' + running]).stdout.strip().partition(': ')[0]
    if not re.fullmatch(r'linux-image-[A-Za-z0-9.+_-]+', owner): raise RuntimeError('Cannot identify original kernel package.')
    net, storage = critical_modules()
    return {'codename': codename, 'original_kernel': running, 'original_package': owner,
            'network_modules': net, 'storage_modules': storage, 'grub_environment': grub_environment()}


def download(url, output):
    run(['curl', '--proto', '=https', '--proto-redir', '=https', '--tlsv1.2', '-fLSs',
         '--connect-timeout', '15', '--max-time', '120', '-o', str(output), url])


def validate_key(text):
    primary, waiting = [], False
    for line in text.splitlines():
        f = line.split(':')
        if f[0] == 'pub': waiting = True
        elif f[0] == 'fpr' and waiting: primary.append(f[9]); waiting = False
    if primary != [FINGERPRINT]: raise RuntimeError('Official archive key fingerprint mismatch.')


def paragraphs(text):
    result = {}
    for paragraph in text.split('\n\n'):
        fields = dict(line.split(': ', 1) for line in paragraph.splitlines() if ': ' in line and not line.startswith(' '))
        if 'Package' in fields: result[fields['Package']] = fields
    return result


def validate_index(release, data, codename):
    fields = dict(line.split(': ', 1) for line in release.splitlines() if ': ' in line)
    if fields.get('Codename') != codename: raise RuntimeError('Signed codename mismatch.')
    issued = parsedate_to_datetime(fields['Date'])
    if issued.tzinfo is None: raise RuntimeError('Release Date lacks timezone.')
    age = datetime.now(timezone.utc) - issued
    if not -timedelta(days=1) <= age <= timedelta(days=14): raise RuntimeError('Stale/future signed Release; check clock/repository.')
    entries = [s.split() for s in release.split('SHA256:\n', 1)[1].splitlines() if len(s.split()) == 3]
    expected = next(e for e in entries if e[2] == 'main/binary-amd64/Packages.gz' and len(e[0]) == 64)
    if digest(data) != expected[0] or len(data) != int(expected[1]): raise RuntimeError('Signed index hash/size mismatch.')
    index = paragraphs(gzip.decompress(data).decode()); meta = index[META]
    names = [v.strip().split()[0] for v in meta['Depends'].split(',')]
    if len(names) != 2 or len(set(names)) != 2: raise RuntimeError('Unexpected LTS dependencies.')
    image = next(n for n in names if n.startswith('linux-image-')); target = image.removeprefix('linux-image-')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+-x64v1-xanmod[0-9]+', target): raise RuntimeError('Expected LTS x64v1 kernel.')
    if set(names) != {'linux-image-' + target, 'linux-headers-' + target}: raise RuntimeError('Image/headers mismatch.')
    selected = {n: index[n] for n in [META, *names]}
    for name, package in selected.items():
        if package['Architecture'] != 'amd64' or not re.fullmatch(r'[0-9a-f]{64}', package['SHA256']): raise RuntimeError('Invalid metadata: ' + name)
    return target, selected


def verified_repository(tmp, codename):
    home = tmp / 'gnupg'; home.mkdir(mode=0o700)
    key, keyring = tmp / 'archive.key', tmp / 'archive.gpg'
    download(KEY_URL, key)
    validate_key(run(['gpg', '--homedir', str(home), '--batch', '--with-colons', '--show-keys', str(key)]).stdout)
    run(['gpg', '--homedir', str(home), '--batch', '--yes', '--dearmor', '-o', str(keyring), str(key)])
    for suffix, name in [('Release', 'Release'), ('Release.gpg', 'Release.gpg'), ('main/binary-amd64/Packages.gz', 'Packages.gz')]:
        download(REPO + '/dists/' + codename + '/' + suffix, tmp / name)
    run(['gpgv', '--homedir', str(home), '--keyring', str(keyring), str(tmp / 'Release.gpg'), str(tmp / 'Release')])
    target, packages = validate_index((tmp / 'Release').read_text(), (tmp / 'Packages.gz').read_bytes(), codename)
    return keyring.read_bytes(), target, packages


def validate_simulation(text, allowed):
    for line in text.splitlines():
        if line.startswith('Remv '): raise RuntimeError('APT would remove packages.')
        if line.startswith('Inst ') and line.split()[1].split(':', 1)[0] not in allowed: raise RuntimeError('APT would change unrelated package: ' + line)


def validate_boot_default(text, entry):
    if 'set default="' + entry + '"' not in text:
        raise RuntimeError('Generated GRUB default does not select the recorded kernel.')


def grub_entry(text, release):
    submenu, matches = None, []
    for line in text.splitlines():
        if not line.lstrip().startswith(('submenu ', 'menuentry ')): continue
        tokens = shlex.split(line.lstrip())
        try: entry = tokens[tokens.index('$menuentry_id_option') + 1]
        except (ValueError, IndexError): continue
        if not re.fullmatch(r'[A-Za-z0-9_.+-]+', entry): raise RuntimeError('Unexpected GRUB ID.')
        if tokens[0] == 'submenu': submenu = entry
        elif 'gnulinux-' + release + '-advanced-' in entry and submenu: matches.append(submenu + '>' + entry)
    if len(matches) != 1: raise RuntimeError('No unique non-recovery GRUB entry for ' + release)
    return matches[0]


def module_builtin(release, module):
    p = Path('/lib/modules') / release / 'modules.builtin'
    return p.exists() and any(Path(s).name.split('.ko')[0].replace('-', '_') == module.replace('-', '_') for s in p.read_text().splitlines())


def validate_artifacts(state):
    release = state['target_kernel']; boot_files(release); boot_files(state['original_kernel'])
    text = (Path('/boot') / ('config-' + release)).read_text().splitlines()
    if 'CONFIG_TCP_CONG_BBR=y' not in text or not {'CONFIG_NET_SCH_FQ=y', 'CONFIG_NET_SCH_FQ=m'} & set(text): raise RuntimeError('BBR built-in/FQ config missing.')
    initrd = run(['lsinitramfs', '/boot/initrd.img-' + release]).stdout
    for module in set(state['network_modules'] + state['storage_modules']):
        builtin = module_builtin(release, module)
        if not builtin and run(['modinfo', '-k', release, module], check=False).returncode: raise RuntimeError('Critical driver missing: ' + module)
        if module in state['storage_modules'] and not builtin:
            pattern = r'/' + re.escape(module).replace('_', '[_-]') + r'\.ko(?:\.(?:xz|gz|zst))?(?:\n|$)'
            if not re.search(pattern, initrd): raise RuntimeError('Storage driver missing in initramfs: ' + module)
    grub_entry(CFG.read_text(), state['original_kernel'])
    return grub_entry(CFG.read_text(), release)


def managed_matches(state):
    for name, expected in state['managed'].items():
        p = Path(name); refuse_symlinks(p)
        if not p.is_file() or digest(p.read_bytes()) != expected: raise RuntimeError('Managed file changed: ' + name)
    if grub_environment() != state['grub_environment']: raise RuntimeError('Administrator GRUB settings changed.')


def install(upgrade=False):
    state = load()
    previous = state
    previous_grub = None
    if state:
        if state['status'] not in ('awaiting_reboot', 'verified'): raise RuntimeError('Previous transaction needs review; inspect kernel-state.json.')
        managed_matches(state); validate_artifacts(state)
        previous_grub = GRUB.read_bytes()
        if not upgrade:
            if platform.release() == state['target_kernel']: verify()
            else: print('KERNEL_AWAITING_REBOOT:', state['target_kernel'], '; current:', platform.release())
            return
    elif upgrade:
        raise RuntimeError('No managed kernel to upgrade; run normal install first.')
    state = preflight(previous)
    if previous:
        state['original_kernel'] = previous['original_kernel']
        state['original_package'] = previous['original_package']
    for cmd in ('gpg', 'gpgv', 'curl'):
        if not shutil.which(cmd): raise RuntimeError('Missing ' + cmd + '; install distro gnupg gpgv curl ca-certificates first.')
    with tempfile.TemporaryDirectory(prefix='v2kit-kernel-') as directory: key, target, packages = verified_repository(Path(directory), state['codename'])
    if previous and previous['target_kernel'] == target:
        print('Latest signed LTS target is already prepared:', target); return
    state.update(status='preparing', target_kernel=target, packages=packages, managed={})
    if previous_grub is not None:
        state['managed'][str(GRUB)] = digest(previous_grub)
    refuse_symlinks(BACKUPS); BACKUPS.mkdir(parents=True, mode=0o700, exist_ok=True)
    for i, name in enumerate(state['grub_environment']): atomic_write(BACKUPS / (str(i) + '-' + Path(name).name), Path(name).read_bytes())
    save(state)
    try:
        source = 'deb [arch=amd64 signed-by=' + str(KEY) + '] ' + REPO + ' ' + state['codename'] + ' main\n'
        pin = ('Package: ' + ' '.join(packages) + '\nPin: origin "deb.xanmod.org"\nPin-Priority: 600\n\n'
               'Package: *\nPin: origin "deb.xanmod.org"\nPin-Priority: -1\n')
        for p, data in ((KEY, key), (SOURCE, source), (PIN, pin)):
            state['managed'][str(p)] = digest(data.encode() if isinstance(data, str) else data); save(state); atomic_write(p, data, 0o644)
        run(['apt-get', 'update', '-o', 'Dir::Etc::sourcelist=' + str(SOURCE), '-o', 'Dir::Etc::sourceparts=-',
             '-o', 'APT::Get::List-Cleanup=0', '-o', 'APT::Update::Error-Mode=any'])
        source_options = ['-o', 'Dir::Etc::sourcelist=' + str(SOURCE), '-o', 'Dir::Etc::sourceparts=-']
        for name, fields in packages.items():
            metadata = run(['apt-cache', *source_options, 'show', name + '=' + fields['Version']]).stdout
            candidates = list(paragraphs(metadata).values())
            if len(candidates) != 1 or candidates[0].get('SHA256') != fields['SHA256']:
                raise RuntimeError('APT candidate differs from independently verified signed metadata: ' + name)
        wanted = [name + '=' + fields['Version'] for name, fields in packages.items()]
        args = ['apt-get', 'install', *source_options, '--no-install-recommends', '--no-remove', *wanted]
        validate_simulation(run([*args[:2], '--simulate', *args[2:]]).stdout, set(packages))
        run(['apt-mark', 'manual', state['original_package']]); run([*args[:2], '-y', *args[2:]])
        for name, fields in packages.items():
            actual = run(['dpkg-query', '-W', '-f=$' + '{Status} $' + '{Version}', name]).stdout.strip()
            if actual != 'install ok installed ' + fields['Version']: raise RuntimeError('Installed package mismatch: ' + name)
        run(['update-grub']); entry = validate_artifacts(state)
        if grub_environment() != state['grub_environment']: raise RuntimeError('GRUB settings changed during install.')
        text = '# Managed by v2kit; old kernel preserved.\nGRUB_DEFAULT="' + entry + '"\n'
        state['entry'] = entry; state['managed'][str(GRUB)] = digest(text.encode()); save(state); atomic_write(GRUB, text, 0o644)
        run(['update-grub'])
        if grub_entry(CFG.read_text(), target) != entry: raise RuntimeError('GRUB entry verification failed.')
        validate_boot_default(CFG.read_text(), entry)
        state['status'] = 'awaiting_reboot'; save(state)
    except Exception:
        state['status'] = 'failed'; save(state)
        if GRUB.exists() and str(GRUB) in state['managed'] and digest(GRUB.read_bytes()) == state['managed'][str(GRUB)]:
            if previous_grub is None:
                GRUB.unlink(); state['managed'].pop(str(GRUB))
            else:
                atomic_write(GRUB, previous_grub, 0o644); state['managed'][str(GRUB)] = digest(previous_grub)
            save(state); run(['update-grub'], check=False)
        raise
    print('KERNEL_AWAITING_REBOOT:', target, '; current:', platform.release())
    print('Old recovery kernel retained and marked manual:', state['original_kernel'])
    print('GRUB selects XanMod next boot. No automatic reboot. Snapshot/rescue console required before manual reboot.')
    print('BBRv3 is not active just because installed. After reboot run --verify-kernel, then --export.')


def check():
    state = load()
    print('Read-only kernel inspection; no APT, module load, boot changes or reboot.')
    print('Running:', platform.release(), '; managed status:', state['status'] if state else 'not managed')
    if state: print('Target:', state['target_kernel'], '; recovery:', state['original_kernel'])
    print('Selected official XanMod LTS has vendor-declared BBRv3/network patches; tcp_bbr name alone is not version evidence.')


def verify():
    state = load()
    if not state or state['status'] not in ('awaiting_reboot', 'verified'): raise RuntimeError('No managed prepared kernel.')
    managed_matches(state)
    if platform.release() != state['target_kernel']: raise RuntimeError('Still running ' + platform.release() + '; expected ' + state['target_kernel'])
    validate_artifacts(state)
    validate_boot_default(CFG.read_text(), state['entry'])
    for key, value in [('net.ipv4.tcp_congestion_control', 'bbr'), ('net.core.default_qdisc', 'fq')]:
        if run(['sysctl', '-n', key]).stdout.strip() != value: raise RuntimeError('Kernel booted but network profile not active: ' + key)
    state['status'] = 'verified'; save(state)
    print('KERNEL_VERIFIED:', state['target_kernel'], '; TCP default bbr + fq.')
    print('BBRv3 provenance is official LTS package; no performance gain implied. Recheck SSH/renewal and --export.')


def rollback():
    state = load()
    if not state: raise RuntimeError('No original state; refusing guessed rollback.')
    if state['status'] == 'rolled_back': print('Boot policy already restored; kernels retained.'); return
    if grub_environment() != state['grub_environment']: raise RuntimeError('Administrator GRUB settings changed; rollback refused.')
    boot_files(state['original_kernel'])
    for name, expected in state['managed'].items():
        p = Path(name); refuse_symlinks(p)
        if p.exists() and digest(p.read_bytes()) != expected: raise RuntimeError('Managed file changed; rollback refused: ' + name)
    entry = grub_entry(CFG.read_text(), state['original_kernel'])
    text = '# Managed by v2kit; select original recovery kernel.\nGRUB_DEFAULT="' + entry + '"\n'
    for name in list(state['managed']):
        if name == str(GRUB): continue
        p = Path(name)
        if p.exists(): p.unlink()
    state['managed'] = {str(GRUB): digest(text.encode())}; state['status'] = 'rolling_back'; save(state)
    atomic_write(GRUB, text, 0o644); run(['update-grub'])
    validate_boot_default(CFG.read_text(), entry)
    state['status'] = 'rolled_back'; save(state)
    print('GRUB selects original kernel; managed repository/key/pin removed. No kernel uninstall, no reboot.')
    print('Running:', platform.release(), '; next boot selects original recovery kernel:', state['original_kernel'])
    print('BBR sysctl unchanged; --rollback-network is separate.')


def main():
    p = argparse.ArgumentParser(description=__doc__); g = p.add_mutually_exclusive_group()
    for action in ('install', 'upgrade', 'check', 'verify', 'rollback'): g.add_argument('--' + action, action='store_true')
    a = p.parse_args()
    try:
        if (a.install or a.upgrade or a.verify or a.rollback) and os.geteuid() != 0: raise RuntimeError('Modifying action requires root.')
        if a.install: install()
        elif a.upgrade: install(upgrade=True)
        elif a.verify: verify()
        elif a.rollback: rollback()
        else: check()
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError) as exc:
        print('ERROR:', exc, file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError): print(exc.stdout or '', exc.stderr or '', file=sys.stderr)
        print('Use --no-optimized-kernel to retain vendor kernel; review partial transactions before retrying.', file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__': main()