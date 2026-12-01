"""Deterministic VMess/gRPC/TLS deployment. Never log credentials."""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import shlex
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
import zipfile
import io

ROOT = Path(__file__).resolve().parents[1]
RELEASE = json.loads((Path(__file__).parent / 'releases.json').read_text())


def public_ip(value):
    address = ipaddress.ip_address(value.strip().removeprefix('[').removesuffix(']'))
    if '%' in str(address) or not address.is_global or address.is_multicast or getattr(address, 'ipv4_mapped', None):
        raise ValueError('A public IPv4 or IPv6 address is required')
    return str(address)


def certificate_addresses(path):
    cert = ssl._ssl._test_decode_cert(str(path))
    return [public_ip(value) for kind, value in cert.get('subjectAltName', []) if kind == 'IP Address']


def choose_addresses(detected, explicit='', prefer_ipv6=False, ipv4_only=False, additional=(), covered=None):
    addresses = [public_ip(value) for value in detected if value]
    if explicit:
        addresses = [public_ip(explicit)]
    addresses += [public_ip(value) for value in additional if value]
    addresses = list(dict.fromkeys(addresses))
    if ipv4_only:
        if explicit and ipaddress.ip_address(public_ip(explicit)).version != 4:
            raise ValueError('--ipv4-only conflicts with an IPv6 --ip')
        addresses = [a for a in addresses if ipaddress.ip_address(a).version == 4]
    if covered is not None:
        known = {public_ip(a) for a in covered}
        if any(public_ip(a) not in known for a in ([explicit] if explicit else []) + list(additional)):
            raise ValueError('Existing certificate does not cover the requested address; no service or certificate changed')
        addresses = [a for a in addresses if a in known]
    if explicit and not prefer_ipv6:
        primary = public_ip(explicit)
    elif prefer_ipv6:
        primary = next((a for a in addresses if ipaddress.ip_address(a).version == 6), None)
        if primary is None:
            raise ValueError('No verified public IPv6 endpoint is available or covered by the existing certificate')
    else:
        primary = next((a for a in addresses if ipaddress.ip_address(a).version == 4), addresses[0] if addresses else None)
    if primary is None:
        raise ValueError('No public IP detected; use --ip to set the server public IPv4/IPv6 explicitly')
    return [primary] + [a for a in addresses if a != primary]


def parse_target(target):
    if target.count('@') != 1:
        raise ValueError('target must be USER@PUBLIC_IP')
    user, host = target.split('@')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', user):
        raise ValueError('Invalid SSH user')
    host = host.removeprefix('[').removesuffix(']')
    if '%' in host:
        raise ValueError('Scoped IPv6 addresses are not public endpoints')
    address = ipaddress.ip_address(host)
    if not address.is_global or address.is_multicast or getattr(address, 'ipv4_mapped', None):
        raise ValueError('A publicly routable IPv4 or IPv6 address is required')
    return user, str(address)


def ssh_command(args, mode):
    user, host = parse_target(args.target)
    argv = ['ssh', '-F', args.ssh_config, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o', 'ServerAliveInterval=10']
    if args.identity:
        argv += ['-i', str(Path(args.identity).expanduser()), '-o', 'IdentitiesOnly=yes']
    remote = ['sudo', '-n', 'bash', '-s', '--', mode, host, str(args.port), str(args.adopt_existing).lower(), RELEASE['version'], RELEASE['assets']['Linux-x86_64']['sha256'], RELEASE['certbot']]
    return argv + [f'{user}@{host}', shlex.join(remote)]


def remote_action(args, mode, capture=False):
    script = (Path(__file__).parent / 'remote.sh').read_bytes()
    result = subprocess.run(ssh_command(args, mode), input=script, stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None, timeout=1800)
    if result.returncode:
        if capture and result.stderr:
            print(result.stderr.decode(errors='replace'), file=sys.stderr)
        raise RuntimeError(f'Remote {mode} failed. See docs/TROUBLESHOOTING.md; credentials were not reset.')
    return result.stdout.decode() if capture else ''


def secure_write(path, content):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f'Refusing symlink output: {path}')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(content)


def build_share(connection):
    uuid.UUID(connection['uuid'])
    if connection['network'] != 'grpc' or connection['tls'] != 'tls':
        raise ValueError('Only VMess gRPC with trusted TLS is supported')
    return {'v': '2', 'ps': f"VMess-gRPC-TLS-{connection['server']}", 'add': connection['server'], 'port': str(connection['port']), 'id': connection['uuid'], 'aid': '0', 'scy': 'auto', 'net': 'grpc', 'type': 'gun', 'host': '', 'path': connection['serviceName'], 'tls': 'tls', 'sni': connection['server'], 'alpn': 'h2'}


def share_link(share):
    return 'vmess://' + base64.b64encode(json.dumps(share, separators=(',', ':')).encode()).decode()


def connection_from_link(link):
    if not link.startswith('vmess://'):
        raise ValueError('Invalid VMess link')
    s = json.loads(base64.b64decode(link[8:], validate=True))
    if s['net'] != 'grpc' or s['tls'] != 'tls' or s['aid'] != '0':
        raise ValueError('Unexpected VMess transport or TLS setting')
    return {'server': s['add'], 'port': int(s['port']), 'uuid': s['id'], 'serviceName': s['path'], 'network': s['net'], 'tls': s['tls']}


def client_config(connection, socks_port):
    return {'log': {'access': 'none', 'loglevel': 'warning'}, 'inbounds': [{'listen': '127.0.0.1', 'port': socks_port, 'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}}], 'outbounds': [{'protocol': 'vmess', 'settings': {'vnext': [{'address': connection['server'], 'port': connection['port'], 'users': [{'id': connection['uuid'], 'alterId': 0, 'security': 'auto'}]}]}, 'streamSettings': {'network': 'grpc', 'security': 'tls', 'tlsSettings': {'serverName': connection['server'], 'allowInsecure': False, 'alpn': ['h2']}, 'grpcSettings': {'serviceName': connection['serviceName']}}}]}


def verify_archive(blob, expected):
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError('Official V2Ray release SHA256 mismatch; refusing execution')
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        return archive.read('v2ray')


def get_client_binary(explicit=None):
    if explicit:
        binary = Path(explicit).expanduser().resolve()
        if not binary.is_file():
            raise ValueError('Specified V2Ray binary does not exist')
        return binary
    key = f'{platform.system()}-{platform.machine()}'
    if key not in RELEASE['assets']:
        raise ValueError(f'Unsupported local platform {key}; use --client-binary')
    asset = RELEASE['assets'][key]
    directory = ROOT / '.cache' / f"v2ray-{RELEASE['version']}-{key}"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    binary = directory / 'v2ray'
    digest_file = directory / 'binary.sha256'
    if binary.is_file() and digest_file.is_file() and hashlib.sha256(binary.read_bytes()).hexdigest() == digest_file.read_text().strip():
        return binary
    url = f"https://github.com/v2fly/v2ray-core/releases/download/v{RELEASE['version']}/{asset['file']}"
    print(f"Downloading official V2Ray {RELEASE['version']} for {key}; checking SHA256")
    with urllib.request.urlopen(url, timeout=180) as response:
        executable = verify_archive(response.read(), asset['sha256'])
    binary.write_bytes(executable)
    binary.chmod(0o700)
    secure_write(digest_file, hashlib.sha256(executable).hexdigest() + '\n')
    return binary


def verify_connection(connection, binary, output):
    context = ssl.create_default_context()
    context.set_alpn_protocols(['h2'])
    with socket.create_connection((connection['server'], connection['port']), timeout=15) as raw:
        with context.wrap_socket(raw, server_hostname=connection['server']) as tls:
            cert = tls.getpeercert()
            if tls.selected_alpn_protocol() != 'h2':
                raise RuntimeError('Server did not negotiate ALPN h2')
            tls_version = tls.version()
    # Temporary secrets stay outside the repository and are removed automatically.
    with tempfile.TemporaryDirectory(prefix='v2ray-client-') as directory:
        path = Path(directory) / 'config.json'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        secure_write(path, json.dumps(client_config(connection, port)))
        subprocess.run([str(binary), 'test', '-c', str(path)], check=True, capture_output=True)
        proc = subprocess.Popen([str(binary), 'run', '-c', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                if proc.poll() is not None:
                    raise RuntimeError('V2Ray test client exited')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError('SOCKS test listener did not start')
            curl = ['curl', '--noproxy', '', '--fail', '--silent', '--show-error', '--max-time', '30', '--socks5-hostname', f'127.0.0.1:{port}']
            family = ipaddress.ip_address(connection['server']).version
            endpoint = 'https://api6.ipify.org' if family == 6 else 'https://api.ipify.org'
            egress = subprocess.run(curl + [endpoint], check=True, capture_output=True, text=True).stdout.strip()
            if ipaddress.ip_address(egress) != ipaddress.ip_address(connection['server']):
                raise RuntimeError(f'Proxy egress IP mismatch: {egress}')
            https = subprocess.run(curl + ['-o', os.devnull, '-w', 'HTTP=%{http_code} TLS_VERIFY=%{ssl_verify_result}', 'https://example.com'], check=True, capture_output=True, text=True).stdout
            if https != 'HTTP=200 TLS_VERIFY=0':
                raise RuntimeError(f'HTTPS test failed: {https}')
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    report = {'tls_verified': True, 'tls_version': tls_version, 'alpn': 'h2', 'exit_ip': egress, 'https': https, 'certificate_expires': cert['notAfter']}
    secure_write(output / 'verification.json', json.dumps(report, indent=2) + '\n')
    print(f'TLS verified ({tls_version}, h2); exit IP={egress}; HTTPS=200')
    return report


def mihomo_config(connection):
    quote = json.dumps
    return ('mixed-port: 7890\nallow-lan: false\nipv6: true\nmode: rule\nlog-level: warning\n'
            'proxies:\n  - name: "v2kit"\n    type: vmess\n'
            '    server: ' + quote(connection['server']) + '\n'
            '    port: ' + str(connection['port']) + '\n'
            '    uuid: ' + quote(connection['uuid']) + '\n'
            '    alterId: 0\n    cipher: auto\n    udp: false\n    tls: true\n'
            '    servername: ' + quote(connection['server']) + '\n'
            '    skip-cert-verify: false\n    alpn: ["h2"]\n    network: grpc\n'
            '    grpc-opts:\n      grpc-service-name: ' + quote(connection['serviceName']) + '\n'
            'proxy-groups:\n  - name: "PROXY"\n    type: select\n    proxies: ["v2kit", "DIRECT"]\n'
            'rules:\n  - "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve"\n'
            '  - "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve"\n'
            '  - "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve"\n'
            '  - "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve"\n'
            '  - "IP-CIDR6,::1/128,DIRECT,no-resolve"\n'
            '  - "IP-CIDR6,fc00::/7,DIRECT,no-resolve"\n'
            '  - "IP-CIDR6,fe80::/10,DIRECT,no-resolve"\n'
            '  - "MATCH,PROXY"\n')


def generate_files(connection, output):
    import qrcode
    import zxingcpp
    from PIL import Image
    share = build_share(connection)
    link = share_link(share)
    image_path = output / 'vmess-grpc-tls.png'
    if image_path.is_symlink():
        raise ValueError('Refusing symlink QR output')
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=4)
    qr.add_data(link)
    qr.make(fit=True)
    qr.make_image(fill_color='black', back_color='white').save(image_path)
    image_path.chmod(0o600)
    decoded = zxingcpp.read_barcode(Image.open(image_path))
    if decoded is None or decoded.text != link or connection_from_link(decoded.text) != connection:
        raise RuntimeError('QR decode validation failed')
    secure_write(output / 'vmess-grpc-tls.txt', link + '\n')
    secure_write(output / 'v2ray-client.json', json.dumps(client_config(connection, 10808), indent=2) + '\n')
    secure_write(output / 'mihomo.yaml', mihomo_config(connection))
    print(f'QR decoded and matched deployed configuration. Files: {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['deploy', 'export', 'renew-test', 'check'])
    parser.add_argument('--target', required=True, help='SSH USER@PUBLIC_IP (IPv4 or IPv6, optional brackets)')
    parser.add_argument('--port', type=int, default=443)
    parser.add_argument('--identity', help='Existing SSH private-key path; never uploaded')
    parser.add_argument('--ssh-config', default='/dev/null', help='Explicit SSH config if needed; default ignores unrelated Includes')
    parser.add_argument('--adopt-existing', action='store_true', help='Adopt a compatible existing installation without resetting credentials')
    parser.add_argument('--client-binary', help='Use an existing trusted local V2Ray binary')
    parser.add_argument('--output', type=Path, default=ROOT / 'output')
    args = parser.parse_args()
    try:
        _, host = parse_target(args.target)
        if not 1 <= args.port <= 65535 or args.port in (22, 80):
            raise ValueError('Choose TCP port 1..65535 excluding SSH 22 and ACME 80')
        if args.action == 'check':
            print(remote_action(args, 'check', capture=True).strip())
            return
        if args.action == 'renew-test':
            remote_action(args, 'renew-test')
            return
        if args.action == 'deploy':
            print(f'Installing/validating {host}:{args.port}; public TCP 80 is required for certificate renewal')
            remote_action(args, 'install')
        connection = json.loads(remote_action(args, 'export', capture=True))
        if connection['server'] != host or connection['port'] != args.port:
            raise ValueError('Unexpected exported server or port')
        args.output = args.output.expanduser().resolve()
        if args.output == ROOT or ROOT in args.output.parents and args.output != ROOT / 'output' and ROOT / 'output' not in args.output.parents:
            raise ValueError('Use output/ (gitignored) or an external directory, never a source directory')
        args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
        args.output.chmod(0o700)
        # Verify the exact fields that the QR link will import.
        imported = connection_from_link(share_link(build_share(connection)))
        verify_connection(imported, get_client_binary(args.client_binary), args.output)
        generate_files(connection, args.output)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, KeyError, AssertionError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
