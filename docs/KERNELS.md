# 优化内核与回退

**普通安装默认准备 XanMod LTS x64v1；使用 `--no-optimized-kernel` 可关闭。** 该分支的官方说明包含 Google BBRv3、Cloudflare TCP collapse 等网络补丁。它是第三方通用优化内核，不是云厂商认证的代理专用内核，也不保证吞吐提升。

## 默认行为

1. 检查可启动的 Debian/Ubuntu amd64 主机、CPU、Secure Boot、DKMS/外部模块、GRUB、磁盘空间及旧内核。
2. 通过 HTTPS 获取官方 key；固定主公钥指纹，验证 `Release.gpg` 签名与 `Packages.gz` SHA256/大小、发行版代号及索引时效。
3. 仅允许验签选出的 `linux-xanmod-lts-x64v1` 及同版本 image/headers；限制第三方源，禁止从该源替换其他软件。APT 安装前模拟，不允许移除包或修改无关包，并核对 APT 候选包与独立验签元数据。
4. 保留原内核及启动项，将原内核包标记为手动安装；备份原 GRUB 配置，校验新内核 BBR/FQ 构建配置、关键网卡/存储驱动和 initramfs。
5. 使用实际生成的 GRUB entry ID 将默认项指向新内核；再次验证默认项。**不自动重启，不卸载任何内核，不自动关闭 Secure Boot。**

同时默认应用 BBR/fq 参数，但重启前仍使用原内核提供的 BBR。只有实际启动验签目标后才能认定正在使用目标 XanMod 构建。`tcp_bbr` 模块名和 `tcp_congestion_control=bbr` 不能单独区分 BBRv1/v3；BBRv3/补丁依据是上游官方构建说明，不是测速结论。

| 状态/动作 | 含义 |
|---|---|
| `awaiting_reboot` | 已安装并设置目标启动项；尚未通过运行内核验证。 |
| `verified` | 实际运行目标内核，启动文件/关键驱动及 BBR/fq 检查通过；代理连通性仍需 `--export` 验收。 |
| `failed` | 安装事务不完整；停止后续部署，保留状态供排查，不自动卸包或猜测修复。 |
| `rolled_back` | 下次启动已指向记录的原内核；当前运行内核不会即时改变。 |

## 关闭与验收

先登录服务器：

```bash
# 跳过优化内核，仍开启当前内核的 BBR/fq。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --no-optimized-kernel
# 跳过内核与网络参数修改。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --no-optimized-kernel --no-tune-network
# 只读检查当前内核与事务状态。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --check-kernel
```

**手动重启前**：做好系统盘快照，确认云串口/救援控制台可访问，安排维护窗口。SSH 连通不等于已经具备失联救援能力。新内核可能不在云厂商支持范围内，不能将本项目检查等同于厂商认证。

重启后：

```bash
uname -r
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --verify-kernel
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --export
sudo systemctl status v2ray
sudo systemctl list-timers v2ray-cert-renew.timer
sysctl net.ipv4.tcp_congestion_control net.core.default_qdisc
ss -tin
tc qdisc show
```

必须分别复验 SSH、IPv4/IPv6、TLS/h2、真实代理出口和续期；服务器内验收不能代替外部客户端网络测试。应用实际 TCP socket 的拥塞控制和网卡 qdisc 仍需单独检查。

## 更新与回退

项目锁定每次独立验签的目标版本，普通重复安装不自动追踪上游升级。**需定期维护内核安全更新**；不要把已安装 LTS 当作永久免维护。使用升级入口重新验签最新 LTS、检查兼容性并准备新启动项，原始发行版内核始终保留：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --upgrade-kernel
# 手动重启后再次执行 --verify-kernel 和 --export。
```

回退：

```bash
# 将下次启动指向原内核；保留内核包，不自动重启。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --rollback-kernel
# 网络参数另行精确恢复；不改启动项。
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --rollback-network
```

内核回退会移除本工具的 APT 源/key/pin，保留选中原内核的 GRUB drop-in、原配置备份与事务状态。若托管文件或管理员 GRUB 配置已被修改，停止而不是覆盖。回退后默认安装不会静默重新启用优化内核；可加 `--no-optimized-kernel` 继续代理部署。

若新内核无法启动或 SSH 失联，在云控制台选择保留的原内核/救援环境，再排查；此时不能依赖 SSH 回退命令。

## 自动支持范围

- Debian `bookworm` / `trixie`，Ubuntu `noble` / `resolute`；官方源还列出其他版本，但本项目不自动套用未经纳入的发行版。每次仍验证对应签名索引是否可用。
- 已有 GRUB、发行版 generic/amd64 内核、可启动的 systemd 虚拟机或裸机；容器、专用 cloud/RT/custom 内核需人工审核。
- Secure Boot 必须已关闭且状态可确认；不操作 MOK，不自动禁用安全启动。
- 无待审核 DKMS、NVIDIA/ZFS/VirtualBox/VMware 等外部模块。关键网卡与存储驱动必须在新内核可用；不能替代所有第三方驱动认证。
- 预留 `/boot` 512 MiB、根文件系统 1536 MiB；这是项目保守检查阈值，不是内核官方最低要求。自动文件系统检查限 ext4/xfs/btrfs；加密、LVM、软件 RAID 根盘需人工审核 initramfs，自动路径停止。

状态：`/var/lib/v2kit/kernel-state.json`；原 GRUB 配置备份：`/var/lib/v2kit/kernel-backup/`；托管启动项：`/etc/default/grub.d/99-v2kit-kernel.cfg`。所有管理路径拒绝符号链接，原内核不自动删除。`--export`、网络检查/回滚和内核检查均不会安装内核。

## 其他内核

| 类别 | 用途与选择 |
|---|---|
| 发行版 generic / HWE | 保留发行版支持与硬件更新路径；关闭优化内核时使用。HWE 不等于网络加速。 |
| aws / azure / gcp 等平台内核 | 适配特定云平台；厂商要求使用时保留，不跨平台套用。 |
| lowlatency / PREEMPT_RT | 面向调度延迟与确定性截止时间；不能降低物理公网 RTT，不作为本项目默认。 |
| XanMod MAIN x64v2/x64v3 | 指令集与升级节奏不同；本项目优先兼容性更高的 LTS x64v1。 |
| Liquorix | 主要面向桌面交互/游戏/多媒体；不是本项目默认云代理内核。 |

## 官方依据与验证边界

[XanMod 官方说明与 APT 安装入口](https://xanmod.org/)在本轮实际读取。官方 key、resolute 的 Release 分离签名和压缩包索引已使用实际安装器代码验证，安装器使用 `Release.gpg` 与 `Packages.gz`。

主公钥指纹：`D38D7D1DA1349567ADED882D86F7D09EE734E623`。上游换 key 后会停止，需重新审核后更新固定值。

离线/模拟测试覆盖默认参数、签名/hash 检查、APT 候选、幂等、重启前后状态、驱动检查、失败保护和回退。**尚未在本项目服务器实际安装、重启到 XanMod，也没有 BBRv3 性能收益实测。**
