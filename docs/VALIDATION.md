# 验收记录

2026-12-01：

- 原始完整安装已在 Debian 13 amd64 服务器完成：官方 V2Ray 5.53.0、Certbot 5.10.0、公网 IP 证书、非 root systemd 服务、六小时续期定时器。
- 整理后项目通过 20 项离线测试与 Bash 语法检查。
- 新项目 `run.sh export` 已对现有服务器实测：TLS1.3、ALPN h2、IP SAN/证书链校验通过，真实 VMess gRPC 代理出口匹配服务器公网 IP，HTTPS 返回 200。
- 默认客户端下载路径已实测，官方发布文件 SHA256 校验通过，后续可使用缓存。
- 新项目 `run.sh renew-test` 已实测：ACME staging 模拟续期成功，部署 hook 校验配置并重启服务，重启后真实代理复验通过。
- 二维码已本地反解验证；重新导出的 UUID/serviceName 与原安装一致，没有重置凭据。
- 本次封装后未另开第二台空白服务器测试，参数化的新安装分支基于已成功的原始完整安装流程，覆盖语法与离线检查。

新增服务器本地入口：

- `install.sh`直接送入服务器Bash标准输入执行，不创建源码脚本文件、不克隆仓库、不使用SSH目标参数。
- 服务器内自动识别公网IPv4、受信任TLS/h2、真实VMess gRPC代理HTTPS200、终端QR与PNG输出已通过实机验证，输出路径`/var/lib/v2kit/output/`。
- 原V2Ray服务配置及UUID/serviceName未改；测试使用`--export`，新增二维码运行依赖保存在`/opt/v2kit-qr/`。
- 24项离线测试覆盖生成入口不漂移、管道执行help、错误参数拒绝与原安全检查；匿名读取公开仓库README返回HTTP200。

IPv6 / 双栈新增验收：

- 在 Ubuntu 26.04 amd64 新主机使用生成入口完成全新双栈安装；公网 IPv4 与 IPv6 在同一可信证书中均有 IP SAN，非 root 服务以 IPv6 通配地址监听，真实 IPv4/IPv6 均可连接。
- 两个地址分别在服务器内及外部 macOS 官方客户端完成 TLS1.3、ALPN h2、真实 VMess gRPC 出口与 HTTPS200 验证，QR反解匹配对应地址。
- 双地址 ACME staging 续期及部署 hook 演练成功，服务重启后外部双栈代理复验通过。
- 43项离线测试通过，覆盖IPv6 SSH/链接规范化、IPv6-only/双栈选择、证书SAN筛选、旧IPv4节点不静默重签、生成入口不漂移、全部嵌入Python编译。
- 新安装实测修复了Ubuntu os-release的VERSION覆盖核心下载版本变量问题，新增回归测试。
- 每个地址独立验收；任一失败生成endpoints.json并以非零退出码标记部分失败，其他已通过链路仍可用。

网络调优与客户端文档验收：

- 59项离线测试通过：显式BBR+fq配置、原值备份与重复执行、精确回滚、管理员冲突拒绝、异常恢复、未完成事务保护、全部生成Python代码及文档Bash语法。调优写操作使用隔离模拟，不操作真实主机。
- 在Ubuntu26.04服务器执行`--check-network`，确认不加载BBR、不改变sysctl、不创建调优文件。
- 新生成入口`--export`实机完成双栈TLS1.3/h2、真实VMess代理HTTPS200和二维码反解，并生成IPv4/IPv6两套`mihomo.yaml`；服务配置哈希和网络参数均未变。
- Mihomo YAML离线解析与字段校验通过；本轮未安装Mihomo、未做跨核心互通测试，也未实际应用网络调优或测量性能提升。
- 网络/内核/客户端文档依据已回源Linux、Ubuntu、GoogleBBR和对应客户端官方说明，不将第三方内核宣传作为实测性能结论。

验收记录不保存 UUID、VMess 链接、二维码或 TLS 私钥。
默认BBR策略验收：

- 安装默认BBR+fq；--no-tune-network跳过，--export默认不变，显式--tune-network可与--export组合；检查和回滚独立执行。
- 72项离线测试通过，新增真实Bash参数解析测试验证默认、跳过、导出与动作冲突；原值备份/幂等/回滚保护不变。
- 本次仅修改项目默认行为，没有对原GCP机器应用网络参数，也未重启现有服务。
默认优化内核策略验收：

- 普通安装默认准备XanMod LTS x64v1；--no-optimized-kernel跳过，--no-tune-network单独跳过网络参数；导出和独立检查/回滚不触发内核安装。新增--upgrade-kernel受控升级入口，普通重复安装不自动升级。
- 120项离线测试通过，覆盖签名key指纹、索引SHA256/时效/代号、APT候选与模拟变更、Secure Boot/DKMS/空间/CPU/加密根盘保护、实际Bash参数、重启前后状态、升级失败和回退；所有生成Python编译与Bash脚本逐文件语法检查通过。
- 使用实际安装器verified_repository读取官方HTTPS源，验证Release.gpg签名与Packages.gz哈希，确认LTS x64v1、匹配image/headers。官方内核image下载后按签名索引SHA256校验，读取配置确认BBR内置、默认bbr及fq支持。
- 对现有Ubuntu26.04主机运行只读preflight：GRUB、原generic内核/启动文件、CPU、Secure Boot、磁盘空间与根盘/网卡驱动检查通过。没有添加APT源、安装内核或重启。
- 新生成入口--export在现有主机通过IPv4/IPv6的TLS1.3/h2、真实VMess出口与HTTPS200/TLS_VERIFY=0；服务及续期timer active，运行内核仍为7.0.0-30-generic，网络仍bbr/fq，没有创建kernel-state.json。
- XanMod的实际APT安装、initramfs生成、切换内核后的启动与外部连接尚未实机执行；不存在BBRv3性能提升实测。离线模拟及厂商补丁声明不能代替这些验收。
