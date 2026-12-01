# v2kit

V2Ray 一键部署 · VMess + gRPC + 可信 TLS · IPv4/IPv6 · XanMod LTS / BBRv3 · 自动续期 · 二维码

## 一条命令

**先登录目标服务器，再执行：**

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash
```

已是 root 时，末尾用 `bash` 即可。仓库为公开仓库，无需 GitHub 令牌、Git 或 SSH 拉取权限。

- 安装入口直接经管道在 Bash 中执行，**不克隆仓库、不保存入口脚本，不需要远程登录参数**。
- 自动识别当前服务器公网 IPv4 / IPv6；新部署有双栈时，为两个 IP 一起申请可信证书并监听 TCP 443。IPv6-only 主机也可使用。
- 默认准备 **XanMod LTS x64v1 优化内核**，官方列出 BBRv3 与 Cloudflare TCP 网络补丁；校验签名、包哈希、驱动及启动项，保留原内核，将 GRUB 默认项指向新内核。**不自动重启；安装完成不代表已经运行 BBRv3。**
- 同时启用当前运行内核的 **BBR + fq**，备份原网络参数并持久化；再安装官方核心、设置自启和续期。原有 IPv4 节点不会因新增 IPv6 地址而被自动重置或重签证书。
- `--no-optimized-kernel` 跳过优化内核，仍默认开启当前内核的 BBR；`--no-tune-network` 单独跳过参数修改。两者一起使用可保留现有内核与网络参数。兼容性、签名或管理员配置检查失败时停止，不静默降级。
- 安装后验证 TLS/h2 和真实 VMess gRPC 代理出口，再生成终端二维码与 PNG。
- 软件、服务配置、证书及二维码需要保存在服务器磁盘；“内存执行”只指安装入口脚本不落盘，不是将整个服务部署在内存里。

## 运行条件

- Debian / Ubuntu **amd64**。优化内核自动路径限定 Debian 12/13（bookworm/trixie）、Ubuntu 24.04/26.04（noble/resolute）以及已有 GRUB 的可启动主机。其他版本可加 `--no-optimized-kernel` 保留发行版内核。
- 默认内核变更要求 Secure Boot 关闭、无待审核 DKMS/外部驱动、CPU 满足 x86-64-v1，并有足够磁盘空间。**手动重启前请准备系统盘快照与云救援/串口控制台**；镜像若要求专用云内核，应关闭该选项。
- root 或具备 sudo 权限；服务器能访问 GitHub、Python 包源及 Let’s Encrypt。
- 云防火墙对公网放行 **TCP 80、443**，双栈需同时允许 IPv4 与 IPv6 来源。证书包含的每个 IP 都需能被 ACME 访问，80 必须保留用于自动续期。
- IPv6 需配置全球单播地址及可用默认路由；只有内网/链路本地 IPv6 不会被当成公网节点。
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

### IPv6 与双栈

默认新部署自动探测两类地址；优先输出 IPv4 二维码，IPv6 二维码另存到 `output/ipv6/`。仅有 IPv6 时直接以 IPv6 为主地址。

优先 IPv6（必须有真实公网 IPv6，且现有节点证书已包含该地址）：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --ipv6
```

只配置 IPv4，例如暂未放行 IPv6 防火墙：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --ipv4-only
```

自动识别地址不符合实际入站 IP 时，用 `--ip 公网IPv4或IPv6` 指定主地址；可用 `--add-ip 另一公网IP` 为新安装添加第二个证书地址。IPv6 参数、VMess 地址与 TLS SAN 使用完整地址，不加 URL 方括号；SSH 高级入口接受带或不带方括号的 IPv6 目标。

已有节点仅导出原证书覆盖的地址，不会自动重签；若显式请求未覆盖的地址会停止，避免静默改变服务。双栈主机的每个入口和对应地址族的出口分别验收。IPv6 出口会访问只提供 IPv6 的验证端点，不误用 IPv4 出口判断 IPv6 不可用。

其他参数：`--port 8443`、`--output /绝对路径`、`--help`。自定义端口也需在云防火墙放行。

## 客户端使用

桌面v2rayN或Android v2rayNG可导入VMess链接/二维码，选择节点后开启系统代理/VPN；Mihomo客户端可直接导入生成的`mihomo.yaml`。IPv6节点需要客户端网络能访问公网IPv6，所有客户端保持TLS证书校验开启。

完整导入、路由、命令行验证和故障处理见[客户端使用](docs/CLIENTS.md)。

## 网络与内核

普通安装默认准备 **XanMod LTS x64v1 + BBR/fq**；内核需要手动重启后生效。默认不调整缓冲/backlog、不替换已有网卡队列。关闭选项只跳过本次操作，不卸载已经安装的内核，也不关闭已生效的 BBR。


```bash
# 不安装优化内核，保留发行版内核；仍默认开启当前内核的 BBR。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --no-optimized-kernel
# 同时跳过内核和网络变更。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --no-optimized-kernel --no-tune-network
# 只读检查，不触发安装。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --check-kernel
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --check-network
# 维护窗口手动重启后，核实运行内核、BBR/fq，再验收双栈代理。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --verify-kernel
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --export
```


```bash
# 为已管理节点重新验签并准备最新 LTS；不自动重启。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --upgrade-kernel
# 将下次启动指向记录的原内核，保留全部内核包；不自动重启。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --rollback-kernel
# 独立恢复首次记录的网络参数；不改变内核启动项。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --rollback-network
```

`--export`、网络检查与网络回滚均不安装内核。内核检查、升级、验证、回退是独立动作；不能与导出或网络写动作混用。既有节点重复安装保留已验签的内核目标，安全更新通过 `--upgrade-kernel` 在维护窗口单独处理。普通 `bbr` 名称不能单独证明 BBRv3；版本依据来自官方内核包，性能收益需要实测。

详见[优化内核与回退](docs/KERNELS.md)和[网络调优](docs/NETWORK.md)。

## 结果

默认保存到服务器 **`/var/lib/v2kit/output/`**，仅 root 可读：

| 文件 | 用途 |
|---|---|
| `vmess-grpc-tls.png` | VMess 二维码，终端也直接显示 |
| `vmess-grpc-tls.txt` | VMess 导入链接 |
| `v2ray-client.json` | 客户端核心配置，SOCKS5 127.0.0.1:10808 |
| `mihomo.yaml` | 使用Mihomo核心的客户端可直接导入，混合代理端口7890，仅本机可访问 |
| `verification.json` | 主地址的 TLS、h2、对应地址族出口与 HTTPS 验证结果 |
| `ipv6/` 或 `ipv4/` | 第二地址的独立二维码、链接、配置与验收结果（双栈时） |
| `endpoints.json` | 每个入口的独立验收状态；部分失败时返回非零退出码，不把单栈成功当成双栈成功 |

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