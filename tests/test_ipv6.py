import argparse
import ipaddress
import json
import uuid
from v2ray_grpc import cli
import pytest

V6='240d:c000:f0df:a700:a490:f978:c464:0'
V4='43.164.196.103'

@pytest.mark.parametrize('host',[V6,'['+V6+']','240d:c000:f0df:a700:a490:f978:c464:0000'])
def test_ipv6_ssh_target(host):
    assert cli.parse_target('ubuntu@'+host)==('ubuntu',V6)

@pytest.mark.parametrize('ip',['::1','fe80::1','fe80::1%eth0','fd00::1','ff02::1','::ffff:43.164.196.103'])
def test_nonpublic_ipv6_rejected(ip):
    with pytest.raises(ValueError):cli.public_ip(ip)


def test_ipv6_link_and_client_roundtrip():
    c={'server':V6,'port':443,'uuid':str(uuid.uuid4()),'serviceName':'ipv6_test','tls':'tls','network':'grpc'}
    share=cli.build_share(c)
    assert share['add']==V6 and share['sni']==V6
    assert cli.connection_from_link(cli.share_link(share))==c
    conf=cli.client_config(c,10808)
    outbound=conf['outbounds'][0]
    assert outbound['settings']['vnext'][0]['address']==V6
    assert outbound['streamSettings']['tlsSettings']['allowInsecure'] is False


def test_ssh_ipv6_single_safe_argument():
    a=argparse.Namespace(target='ubuntu@['+V6+']',port=443,identity=None,ssh_config='/dev/null',adopt_existing=False)
    argv=cli.ssh_command(a,'export')
    assert argv[-2]=='ubuntu@'+V6
    assert V6 in argv[-1]


def test_dual_stack_default_and_prefer_ipv6():
    assert cli.choose_addresses([V4,V6])==[V4,V6]
    assert cli.choose_addresses([V4,V6],prefer_ipv6=True)==[V6,V4]
    assert cli.choose_addresses([V4,V6],ipv4_only=True)==[V4]
    assert cli.choose_addresses([V6])==[V6]


def test_explicit_ipv6_and_additional_ip():
    assert cli.choose_addresses([V4],explicit='['+V6+']')==[V6]
    assert cli.choose_addresses([],explicit=V6,additional=[V4])==[V6,V4]


def test_existing_ipv4_not_silently_reissued():
    assert cli.choose_addresses([V4,V6],covered=[V4])==[V4]
    with pytest.raises(ValueError):cli.choose_addresses([V4,V6],prefer_ipv6=True,covered=[V4])
    with pytest.raises(ValueError):cli.choose_addresses([],explicit=V6,covered=[V4])
    with pytest.raises(ValueError):cli.choose_addresses([V4],additional=[V6],covered=[V4])


def test_ipv6_request_without_network_fails():
    with pytest.raises(ValueError):cli.choose_addresses([V4],prefer_ipv6=True)
    with pytest.raises(ValueError):cli.choose_addresses([V6],ipv4_only=True)
    with pytest.raises(ValueError):cli.choose_addresses([],explicit=V6,ipv4_only=True)
    with pytest.raises(ValueError):cli.choose_addresses([])


def test_canonical_existing_san_matching():
    padded='240d:c000:f0df:a700:a490:f978:c464:0000'
    assert cli.choose_addresses([V6],covered=[padded])==[V6]


def test_remote_dualstack_and_multi_san():
    text=(cli.ROOT/'v2ray_grpc/remote.sh').read_text()
    assert 'cert_args+=(--ip-address' in text
    assert 'socket.IPV6_V6ONLY,0' in text
    assert "listen='::'" in text
    assert 'Every requested IP needs public TCP 80' in text
    generated=(cli.ROOT/'install.sh').read_text()
    assert '--ipv6)' in generated and '--ipv4-only)' in generated and '--add-ip)' in generated
    assert "'ipv6' if ipaddress.ip_address(endpoint).version==6" in generated
    assert 'ENDPOINT_FAILED:' in generated and 'PARTIAL_OR_FAILED:' in generated
    assert "'endpoints.json'" in generated
    assert 'https://api6.ipify.org' in generated
