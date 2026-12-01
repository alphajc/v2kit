#!/bin/bash
set -euo pipefail
MODE=$1
IP=$2
PORT=$3
ADOPT=$4
V2RAY_VERSION=$5
DIGEST=$6
CERTBOT_VERSION=$7
IPS=${8:-$IP}
export IP IPS PORT
CONFIG=/etc/v2ray/config.json
MARKER=/etc/v2ray/.grpc-tls-managed
CERT=/etc/letsencrypt/live/v2ray-ip

validate_existing() {
  python3 - <<'PY'
import json,os,pathlib
c=json.loads(pathlib.Path('/etc/v2ray/config.json').read_text())
a=c['inbounds']; assert len(a)==1, 'Multiple inbounds: refusing adoption'
b=a[0]; s=b['streamSettings']; users=b['settings']['clients']
assert b['protocol']=='vmess' and b['port']==int(os.environ['PORT'])
assert s['network']=='grpc' and s['security']=='tls'
assert len(users)==1 and users[0].get('alterId',0)==0
assert s['grpcSettings']['serviceName']
assert 'h2' in s['tlsSettings'].get('alpn',[])
certs=s['tlsSettings']['certificates']
assert certs[0]['certificateFile']=='/etc/v2ray/tls/fullchain.pem'
assert certs[0]['keyFile']=='/etc/v2ray/tls/privkey.pem'
print('Existing VMess gRPC TLS configuration is compatible; credentials preserved')
PY
  IFS=, read -r -a cert_ips <<< "$IPS"
  for endpoint in "${cert_ips[@]}"; do
    openssl x509 -in /etc/v2ray/tls/fullchain.pem -noout -checkip "$endpoint"
  done
  /usr/local/bin/v2ray test -c "$CONFIG"
}

if [ "$MODE" = check ]; then
  python3 - <<'PY'
import json,platform,pathlib
print(json.dumps({'system':platform.system(),'arch':platform.machine(),'existing':pathlib.Path('/etc/v2ray/config.json').exists(),'managed':pathlib.Path('/etc/v2ray/.grpc-tls-managed').exists()}))
PY
  exit 0
fi

if [ "$MODE" = export ]; then
  python3 - <<'PY'
import json,pathlib,os,uuid
c=json.loads(pathlib.Path('/etc/v2ray/config.json').read_text()); b=c['inbounds'][0]; s=b['streamSettings']; u=b['settings']['clients'][0]
assert b['protocol']=='vmess' and s['network']=='grpc' and s['security']=='tls'
assert b['port']==int(os.environ['PORT']) and u.get('alterId',0)==0
uuid.UUID(u['id'])
print(json.dumps({'server':os.environ['IP'],'port':b['port'],'uuid':u['id'],'serviceName':s['grpcSettings']['serviceName'],'tls':s['security'],'network':s['network']}))
PY
  exit 0
fi

if [ "$MODE" = renew-test ]; then
  validate_existing
  /opt/v2ray-certbot/bin/certbot renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew --cert-name v2ray-ip
  systemctl is-active v2ray
  exit 0
fi

[ "$MODE" = install ] || { echo 'Unknown remote action' >&2; exit 1; }
[ "$(uname -m)" = x86_64 ] || { echo 'Only Debian/Ubuntu amd64 server supported' >&2; exit 1; }
. /etc/os-release
case "$ID" in debian|ubuntu) ;; *) echo 'Only Debian/Ubuntu supported' >&2; exit 1;; esac

if [ -e "$CONFIG" ]; then
  if [ ! -e "$MARKER" ] && [ "$ADOPT" != true ]; then
    echo 'Existing configuration is not managed by this project. Use --adopt-existing only after review.' >&2; exit 1
  fi
  validate_existing
  [ -e "$CERT/fullchain.pem" ] && [ -e "$CERT/privkey.pem" ]
  [ -x /etc/letsencrypt/renewal-hooks/deploy/v2ray-certificates ]
  systemctl is-active v2ray
  systemctl is-enabled v2ray-cert-renew.timer
  printf '%s\n' "$IP:$PORT" > "$MARKER"; chmod 600 "$MARKER"
  echo 'Already deployed; no UUID, serviceName or certificate changed.'
  exit 0
fi

# Refuse to replace an unrelated installation or existing certificate lineage.
if [ -x /usr/local/bin/v2ray ]; then
  /usr/local/bin/v2ray version | head -n 1 | grep -F "V2Ray $V2RAY_VERSION " >/dev/null || { echo 'Existing V2Ray version differs; refusing replacement.' >&2; exit 1; }
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-venv ca-certificates curl openssl
if [ ! -x /opt/v2ray-certbot/bin/python ]; then python3 -m venv /opt/v2ray-certbot; fi
/opt/v2ray-certbot/bin/python -m pip -q install "certbot==$CERTBOT_VERSION"
if [ ! -x /usr/local/bin/v2ray ]; then
  work=$(mktemp -d /tmp/v2ray-install.XXXXXX)
  curl -fL --retry 3 --max-time 180 -o "$work/v2ray.zip" "https://github.com/v2fly/v2ray-core/releases/download/v$V2RAY_VERSION/v2ray-linux-64.zip"
  echo "$DIGEST  $work/v2ray.zip" | sha256sum -c -
  python3 - "$work/v2ray.zip" <<'PY'
import sys,zipfile,pathlib,os
with zipfile.ZipFile(sys.argv[1]) as z:
 p=pathlib.Path('/usr/local/bin/v2ray'); p.write_bytes(z.read('v2ray')); os.chmod(p,0o755)
PY
fi
if ! id v2ray >/dev/null 2>&1; then useradd --system --user-group --no-create-home --shell /usr/sbin/nologin v2ray; fi
install -d -o root -g v2ray -m 750 /etc/v2ray /etc/v2ray/tls
# Every requested IP needs public TCP 80 for ACME and renewal.
IFS=, read -r -a cert_ips <<< "$IPS"
cert_args=()
for endpoint in "${cert_ips[@]}"; do
  if [ -e "$CERT/fullchain.pem" ]; then
    openssl x509 -in "$CERT/fullchain.pem" -noout -checkip "$endpoint" || { echo "Existing certificate does not cover requested IP; refusing unconfirmed replacement." >&2; exit 1; }
  fi
  cert_args+=(--ip-address "$endpoint")
done
/opt/v2ray-certbot/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email --standalone --preferred-profile shortlived "${cert_args[@]}" --cert-name v2ray-ip
install -o root -g v2ray -m 640 "$CERT/fullchain.pem" /etc/v2ray/tls/fullchain.pem
install -o root -g v2ray -m 640 "$CERT/privkey.pem" /etc/v2ray/tls/privkey.pem
python3 - <<'PY'
import json,uuid,secrets,pathlib,os,grp,socket
# Use the IPv6 wildcard with an explicitly checked dual-stack socket when available.
try:
 s=socket.socket(socket.AF_INET6,socket.SOCK_STREAM);s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0);s.bind(('::',0));s.close();listen='::'
except OSError:
 if ':' in os.environ['IPS']:raise RuntimeError('IPv6 endpoint requested but IPv6 sockets are unavailable')
 listen='0.0.0.0'
c={'log':{'access':'none','loglevel':'warning'},'inbounds':[{'tag':'vmess-grpc-tls','listen':listen,'port':int(os.environ['PORT']),'protocol':'vmess','settings':{'clients':[{'id':str(uuid.uuid4()),'alterId':0}]},'streamSettings':{'network':'grpc','security':'tls','tlsSettings':{'minVersion':'1.2','alpn':['h2'],'certificates':[{'certificateFile':'/etc/v2ray/tls/fullchain.pem','keyFile':'/etc/v2ray/tls/privkey.pem'}]},'grpcSettings':{'serviceName':'v2ray_'+secrets.token_hex(12)}}}], 'outbounds':[{'tag':'direct','protocol':'freedom','settings':{}},{'tag':'blocked','protocol':'blackhole','settings':{}}], 'routing':{'domainStrategy':'IPOnDemand','rules':[{'type':'field','domain':['full:localhost','full:metadata.google.internal'],'outboundTag':'blocked'},{'type':'field','ip':['0.0.0.0/8','10.0.0.0/8','127.0.0.0/8','169.254.0.0/16','172.16.0.0/12','192.168.0.0/16','224.0.0.0/4','::1/128','fc00::/7','fe80::/10','ff00::/8'],'outboundTag':'blocked'}]}}
p=pathlib.Path('/etc/v2ray/config.json');p.write_text(json.dumps(c,indent=2)+'\n');os.chmod(p,0o640);os.chown(p,0,grp.getgrnam('v2ray').gr_gid)
print('VMess AEAD / gRPC / TLS configuration created; credentials not logged')
PY
cat > /etc/systemd/system/v2ray.service <<'UNIT'
[Unit]
Description=V2Ray VMess over gRPC with TLS
After=network-online.target
Wants=network-online.target
[Service]
User=v2ray
Group=v2ray
ExecStart=/usr/local/bin/v2ray run -c /etc/v2ray/config.json
Restart=on-failure
RestartSec=3
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
LimitNOFILE=1048576
[Install]
WantedBy=multi-user.target
UNIT
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/v2ray-certificates <<'HOOK'
#!/bin/sh
set -eu
[ "${RENEWED_LINEAGE:-}" = /etc/letsencrypt/live/v2ray-ip ] || exit 0
install -o root -g v2ray -m 640 "$RENEWED_LINEAGE/fullchain.pem" /etc/v2ray/tls/fullchain.pem
install -o root -g v2ray -m 640 "$RENEWED_LINEAGE/privkey.pem" /etc/v2ray/tls/privkey.pem
/usr/local/bin/v2ray test -c /etc/v2ray/config.json
systemctl restart v2ray.service
HOOK
chmod 750 /etc/letsencrypt/renewal-hooks/deploy/v2ray-certificates
cat > /etc/systemd/system/v2ray-cert-renew.service <<'UNIT'
[Unit]
Description=Renew V2Ray IP TLS certificate
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/opt/v2ray-certbot/bin/certbot renew --quiet --no-random-sleep-on-renew
UNIT
cat > /etc/systemd/system/v2ray-cert-renew.timer <<'UNIT'
[Unit]
Description=Check V2Ray certificate renewal every six hours
[Timer]
OnCalendar=*-*-* 00,06,12,18:00:00
RandomizedDelaySec=300
Persistent=true
[Install]
WantedBy=timers.target
UNIT
/usr/local/bin/v2ray test -c "$CONFIG"
systemctl daemon-reload
systemctl enable --now v2ray.service v2ray-cert-renew.timer
systemctl is-active v2ray.service
printf '%s\n' "$IP:$PORT" > "$MARKER"; chmod 600 "$MARKER"
openssl x509 -in /etc/v2ray/tls/fullchain.pem -noout -issuer -dates -checkip "$IP"
