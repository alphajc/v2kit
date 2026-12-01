import argparse
import hashlib
import io
import json
import os
import subprocess
import uuid
import zipfile
from pathlib import Path

import pytest
from v2ray_grpc import cli


def connection():
    return {'server': '34.101.64.130', 'port': 443, 'uuid': str(uuid.uuid4()), 'serviceName': 'unit_test_grpc', 'network': 'grpc', 'tls': 'tls'}


@pytest.mark.parametrize('target', ['root@127.0.0.1', 'u@10.0.0.1', 'u@169.254.169.254', 'u@224.0.0.1', '-oProxyCommand=bad@34.101.64.130', 'u@34.101.64.130;touch /tmp/pwn', 'u@::1', 'missing-user', 'a@b@c'])
def test_invalid_target(target):
    with pytest.raises(ValueError):
        cli.parse_target(target)


def test_valid_target():
    assert cli.parse_target('cloud_user@34.101.64.130') == ('cloud_user', '34.101.64.130')


def test_ssh_command_no_unrelated_includes_or_injection():
    args = argparse.Namespace(target='u@34.101.64.130', port=443, ssh_config='/dev/null', identity='/tmp/key with spaces', adopt_existing=False)
    cmd = cli.ssh_command(args, 'export')
    assert cmd[:3] == ['ssh', '-F', '/dev/null']
    assert '/tmp/key with spaces' in cmd
    assert 'IdentitiesOnly=yes' in cmd
    assert 'StrictHostKeyChecking=no' not in cmd
    assert cmd[-2] == args.target
    assert 'sudo -n bash -s -- export' in cmd[-1]


def test_share_roundtrip_and_trusted_tls():
    c = connection()
    s = cli.build_share(c)
    assert s['net'] == 'grpc' and s['tls'] == 'tls' and s['type'] == 'gun'
    assert s['path'] == c['serviceName']
    assert s['aid'] == '0'
    assert cli.connection_from_link(cli.share_link(s)) == c
    config = cli.client_config(c, 10808)
    tls = config['outbounds'][0]['streamSettings']['tlsSettings']
    assert tls['allowInsecure'] is False and tls['alpn'] == ['h2']
    assert config['inbounds'][0]['listen'] == '127.0.0.1'


@pytest.mark.parametrize('field,value', [('tls','none'),('network','ws')])
def test_no_insecure_or_wrong_transport(field, value):
    c = connection(); c[field] = value
    with pytest.raises(ValueError):
        cli.build_share(c)


def test_archive_digest_and_safe_extraction():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('v2ray', b'test-binary')
        z.writestr('../../outside', b'not-extracted')
    blob = buf.getvalue()
    assert cli.verify_archive(blob, hashlib.sha256(blob).hexdigest()) == b'test-binary'
    with pytest.raises(ValueError):
        cli.verify_archive(blob, '0' * 64)


def test_secure_file_mode_and_no_symlink(tmp_path):
    p = tmp_path / 'client.json'
    cli.secure_write(p, '{}')
    assert p.stat().st_mode & 0o777 == 0o600
    link = tmp_path / 'link'; link.symlink_to(p)
    with pytest.raises(ValueError):
        cli.secure_write(link, 'bad')
    assert p.read_text() == '{}'


def test_real_qr_decode(tmp_path):
    c = connection()
    cli.generate_files(c, tmp_path)
    assert cli.connection_from_link((tmp_path / 'vmess-grpc-tls.txt').read_text().strip()) == c
    assert (tmp_path / 'vmess-grpc-tls.png').stat().st_mode & 0o777 == 0o600
    assert (tmp_path / 'v2ray-client.json').stat().st_mode & 0o777 == 0o600


def test_shell_syntax_and_remote_safety():
    subprocess.run(['bash', '-n', str(cli.ROOT / 'run.sh'), str(cli.ROOT / 'v2ray_grpc/remote.sh')], check=True)
    text = (cli.ROOT / 'v2ray_grpc/remote.sh').read_text()
    assert 'validate_existing' in text
    assert 'credentials preserved' in text
    assert 'chmod 600 "$MARKER"' in text
    assert 'CAP_NET_BIND_SERVICE' in text
    assert 'User=v2ray' in text
    assert '--no-random-sleep-on-renew' in text
    assert 'metadata.google.internal' in text
    assert 'allowInsecure' not in text
    assert 'rm -rf' not in text


def test_manifest_pins():
    assert cli.RELEASE['version'] == '5.53.0'
    assert cli.RELEASE['certbot'] == '5.10.0'
    for asset in cli.RELEASE['assets'].values():
        assert len(asset['sha256']) == 64
        int(asset['sha256'], 16)


def test_ignored_secret_outputs():
    text = (cli.ROOT / '.gitignore').read_text()
    for item in ['output/', '.cache/', '.venv/', '*.pem', '*.key', '.env*']:
        assert item in text

def test_mihomo_ipv4_ipv6_config_has_strict_tls():
    import yaml
    for address in ('43.164.196.103','240d:c000:f0df:a700:a490:f978:c464:0'):
        c={'server':address,'port':443,'uuid':str(uuid.uuid4()),'serviceName':'test.grpc','network':'grpc','tls':'tls'}
        cfg=yaml.safe_load(cli.mihomo_config(c));p=cfg['proxies'][0]
        assert p['server']==address and p['uuid']==c['uuid']
        assert p['tls'] is True and p['skip-cert-verify'] is False
        assert p['network']=='grpc' and p['grpc-opts']['grpc-service-name']=='test.grpc'
        assert p['servername']==address and p['alpn']==['h2']
        assert p['udp'] is False and cfg['allow-lan'] is False and cfg['ipv6'] is True
        assert cfg['rules'][-1]=='MATCH,PROXY'


def test_generated_mihomo_file_permissions(tmp_path):
    import yaml
    c=connection();cli.generate_files(c,tmp_path)
    p=tmp_path/'mihomo.yaml'
    assert yaml.safe_load(p.read_text())['proxies'][0]['uuid']==c['uuid']
    assert p.stat().st_mode & 0o777==0o600
