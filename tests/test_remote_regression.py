from v2ray_grpc.cli import ROOT


def test_os_release_does_not_overwrite_core_version():
    text=(ROOT/'v2ray_grpc/remote.sh').read_text()
    assert 'V2RAY_VERSION=$5' in text
    assert '$VERSION' not in text
    assert '/v$V2RAY_VERSION/v2ray-linux-64.zip' in text
