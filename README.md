# v2kit

V2Ray 一键部署工具 · VMess + gRPC + TLS

一条命令完成官方核心安装、可信公网 IPv4 证书、systemd 自启与续期、真实代理验证和 VMess 二维码。重复运行保留原 UUID/serviceName，不重复研究、不重写脚本。

## 使用

依赖：本机 Python 3.10+、SSH、curl；服务器 Debian/Ubuntu **amd64**，SSH 用户具有免密 sudo。原流程实测 Debian 13。云防火墙需对公网放行 **TCP 80 和 443**；若用自定义代理端口，同样放行该端口。80 必须保留用于证书续期。

### 一条命令：下载并直接执行

在本机终端运行，先把 `USER@PUBLIC_IP` 换成实际 SSH 目标。命令自动拉取项目、安装依赖并部署，无需手动进入目录：

```bash
d="$(mktemp -d)" && git -c credential.helper= -c core.sshCommand='ssh -F /dev/null' clone --depth 1 git@github.com:alphajc/v2kit.git "$d/v2kit" && bash "$d/v2kit/run.sh" deploy --target USER@PUBLIC_IP --output "$PWD/v2kit-output"
```

仓库为私有仓库，本机需已有 GitHub SSH 访问授权。源码与依赖保存在临时目录；二维码、导入链接和验证报告写入运行命令时所在目录的 `v2kit-output/`，不随临时源码丢失。已有节点仅验证和重新生成二维码，将命令中的 `deploy` 换成 `export`，不修改服务器。

### 下载后长期复用

```bash
git -c credential.helper= -c core.sshCommand='ssh -F /dev/null' clone git@github.com:alphajc/v2kit.git
cd v2kit
bash run.sh deploy --target USER@PUBLIC_IP
```

以下命令在项目目录内执行。已有节点重新验证并出二维码（**不修改服务器**）：

```bash
bash run.sh export --target USER@PUBLIC_IP
```

首次接管此次已部署的兼容节点，显式加 `--adopt-existing`。无需接管也能直接 export。

```bash
bash run.sh deploy --target USER@PUBLIC_IP --adopt-existing
bash run.sh renew-test --target USER@PUBLIC_IP
```

可选：`--identity ~/.ssh/KEY`、`--port 8443`、`--client-binary /path/to/v2ray`、`--output /absolute/path`。默认忽略 SSH 全局 Include；依赖特定配置时显式 `--ssh-config ~/.ssh/config`。禁止通过关闭主机密钥检查或复制私钥来绕过权限。

## 产物

一条命令下载执行时，以下文件位于当前目录的 `v2kit-output/`；在已下载项目内运行且未指定 `--output` 时，默认位于项目 `output/`。

- `output/vmess-grpc-tls.png`：扫码导入，已本地反解匹配实际配置。
- `output/vmess-grpc-tls.txt`：VMess 导入链接。
- `output/v2ray-client.json`：核心配置，本机 SOCKS5 监听 127.0.0.1:10808。
- `output/verification.json`：TLS/h2、出口 IP、HTTPS 与证书到期时间的验证结果。

以上产物、缓存和虚拟环境均忽略入库。**二维码、链接和客户端配置都是连接凭据，不要公开分享。** 新部署不发送 UUID 到控制台，不上传 TLS 私钥。

## 安装与验收流程

1. 校验 SSH 目标与权限；使用已授权的本机密钥。已有非本项目配置默认拒绝覆盖。
2. 安装锁定的官方 V2Ray **5.53.0**，验证发布文件 SHA256；Certbot **5.10.0** 安装到独立虚拟环境。版本与 SHA256 单一来源：`v2ray_grpc/releases.json`。
3. 通过 HTTP-01 申请 Let’s Encrypt `shortlived` 公网 IP 证书；不需要域名，不使用自签证书。IP 证书有效期 160 小时。
4. 生成 VMess AEAD（alterId=0）+ gRPC + TLS 配置；TLS ALPN=h2，独立非 root systemd 服务。代理出口禁止访问私网/云 metadata。
5. 设置开机自启与每六小时续期检查；成功续期后复制证书并校验/重启服务。
6. 本机验证证书链与 IP SAN、TLS 和 h2；通过真实 VMess/gRPC 客户端访问 ipify，出口必须等于目标公网 IP，再访问 HTTPS 返回 200。
7. 用与验收一致的字段生成 VMess 链接、二维码，并本地反解确认一致。任何验证失败均不报告部署成功。

服务文件：`/etc/v2ray/config.json`、`/etc/v2ray/tls/`、`/etc/systemd/system/v2ray.service`、`/etc/systemd/system/v2ray-cert-renew.{service,timer}`。Certbot 原证书：`/etc/letsencrypt/live/v2ray-ip/`。

## GitHub 提交

源码提交后运行：

```bash
bash scripts/publish.sh alphajc/v2kit
```

已有仓库直接 SSH 推送；仅在有已授权 GitHub CLI 时自动创建私有仓库，否则给出空仓库创建入口。不会借用 CNB 等其他平台的凭据，不会强推或覆盖远端历史。

## 边界与维护

- 不自动修改云防火墙、SSH 设置或既有 Web 服务；80 被占用时停止，由管理员处理。
- 本机自动下载支持 macOS arm64、Linux amd64；其他平台需提供可信核心。
- 不实现卸载、自动升级或无提示重置用户；修改版本前更新官方 SHA256 并重新验收。
- `renew-test` 进行真实 ACME staging 验证并运行部署 hook；会重启 V2Ray，已有连接可能短暂中断。
- 测试：`python -m pip install -r requirements-dev.txt && python -m pytest -q`。CI 仅离线测试，不访问真实服务器。
- 排障：[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)；给 AI 的最短复用规则：[AGENTS.md](AGENTS.md)。

官方依据：
- https://www.v2fly.org/en_US/v5/config/stream/grpc.html
- https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/
- https://letsencrypt.org/2026/03/11/shorter-certs-certbot
- https://github.com/v2fly/v2ray-core/releases/tag/v5.53.0

本项目仅用于你有权管理的服务器和网络连接，请遵守适用法律及平台条款。
