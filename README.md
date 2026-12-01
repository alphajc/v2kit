# v2kit

V2Ray 一键部署 · VMess + gRPC + 可信 TLS · 自动续期 · VMess 二维码

## 一条命令

**先登录目标服务器，再执行：**

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash
```

已是 root 时，末尾用 `bash` 即可。仓库为公开仓库，无需 GitHub 令牌、Git 或 SSH 拉取权限。

- 安装入口直接经管道在 Bash 中执行，**不克隆仓库、不保存入口脚本，不需要远程登录参数**。
- 自动识别当前服务器公网 IPv4，默认使用 TCP 443；自动安装官方核心、申请可信 IP 证书、设置自启和续期。
- 安装后验证 TLS/h2 和真实 VMess gRPC 代理出口，再生成终端二维码与 PNG。
- 软件、服务配置、证书及二维码需要保存在服务器磁盘；“内存执行”只指安装入口脚本不落盘，不是将整个服务部署在内存里。

## 运行条件

- Debian / Ubuntu **amd64**；原安装实测 Debian 13。
- root 或具备 sudo 权限；服务器能访问 GitHub、Python 包源及 Let’s Encrypt。
- 云防火墙对公网放行 **TCP 80、443**。80 必须保留用于证书自动续期。
- 已有其他配置默认拒绝覆盖；重复执行本项目管理的节点保留原 UUID、serviceName 和证书。

## 常用参数

只验证已有服务并重新生成二维码，不重装或重启 V2Ray：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --export
```

首次接管已部署的兼容节点，保留原凭据：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --adopt-existing
```

自动识别地址不符合实际入站 IP 时使用 `--ip 公网IPv4`；其他参数：`--port 8443`、`--output /绝对路径`、`--help`。自定义端口也需在云防火墙放行。

## 结果

默认保存到服务器 **`/var/lib/v2kit/output/`**，仅 root 可读：

| 文件 | 用途 |
|---|---|
| `vmess-grpc-tls.png` | VMess 二维码，终端也直接显示 |
| `vmess-grpc-tls.txt` | VMess 导入链接 |
| `v2ray-client.json` | 客户端核心配置，SOCKS5 127.0.0.1:10808 |
| `verification.json` | TLS、h2、代理出口与 HTTPS 验证结果 |

**二维码、链接和客户端配置都是连接凭据，不要公开分享。** 生成前用与导入链接一致的参数验证真实连接，二维码生成后本地反解核对。

服务器内的验收不能代替其他客户端网络的公网连通性验收；外部连接仍取决于云防火墙和客户端网络。

## 服务与维护

- 官方核心 **V2Ray 5.53.0**，校验官方发布 SHA256；证书工具 **Certbot 5.10.0**。
- Let’s Encrypt 公网 IP 证书（`shortlived`，160 小时），无需域名，客户端保持 TLS 校验开启。
- 独立非 root 服务，VMess AEAD（alterId=0）、gRPC、ALPN=h2；禁止代理访问私网和云 metadata。
- 每六小时检查续期，成功后校验证书/配置并重启；不自动修改云防火墙或关闭既有 Web 服务。
- 配置：`/etc/v2ray/config.json`；服务证书：`/etc/v2ray/tls/`；ACME 原证书：`/etc/letsencrypt/live/v2ray-ip/`。

```bash
sudo systemctl status v2ray
sudo systemctl list-timers v2ray-cert-renew.timer
# 模拟续期会执行部署 hook 并重启服务，已有连接可能短暂中断。
sudo /opt/v2ray-certbot/bin/certbot renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew --cert-name v2ray-ip
```

排障：[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)；验收：[docs/VALIDATION.md](docs/VALIDATION.md)。

## 开发

`install.sh` 是单文件发布入口，由 `scripts/build-installer.py` 从已验证的安装核心及验收函数生成，避免两套代码漂移。修改源文件后重新生成：

```bash
python3 scripts/build-installer.py
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -q
bash -n install.sh run.sh v2ray_grpc/remote.sh
```

保留原 Python/SSH 工具作为高级运维入口，主使用路径只需上方服务器本地命令。源码、依赖及测试可克隆用于开发，但部署不需要。

官方依据：[gRPC](https://www.v2fly.org/en_US/v5/config/stream/grpc.html) · [公网 IP 证书](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/) · [Certbot 支持](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) · [官方核心发布](https://github.com/v2fly/v2ray-core/releases/tag/v5.53.0)

仅用于你有权管理的服务器与网络连接，请遵守适用法律和平台条款。
