# 网络参数与 TCP 调优

**一键安装默认启用当前内核的BBR + fq，自动备份原值。** `--export`默认不调优，独立调优脚本默认只读。需要保留系统网络参数时使用`--no-tune-network`，这不会关闭已经开启的BBR。 gRPC 使用 HTTP/2/TCP；优先确认云带宽、客户端路线、RTT、丢包、CPU和内存瓶颈，再试拥塞控制。BBR不能突破云厂商带宽上限，也不会消除链路的物理时延。TCP拥塞控制由发送端执行：只改服务器不代表客户端上传方向也改成BBR。

## 安装、跳过与回滚

登录目标服务器后，只读检查（不加载模块、不修改参数、不重启服务）：


```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --check-network
```

普通安装默认应用同样的保守调优；`--tune-network`仍作为显式开关保留，普通安装仍会准备优化内核；若只调参数可与`--export`组合要求调优再验收：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --export --tune-network
```

跳过网络参数修改但继续安装：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --no-tune-network
```

`--no-tune-network`不跳过优化内核，也不是禁用BBR，恢复原参数需执行下方回滚命令。检查和回滚命令不会继续安装；冲突的网络动作参数会直接报错。

**这会改变整台主机的TCP默认行为，而不只V2Ray。** 参数调优只使用正在运行的内核提供的BBR；不可用时停止。普通安装另有默认优化内核准备阶段，安装不等于已经运行，详见[优化内核](KERNELS.md)。只改变两个参数：

| 参数 | 目标值 | 作用与边界 |
|---|---|---|
| `net.ipv4.tcp_congestion_control` | `bbr` | 新TCP socket的默认拥塞控制；已存在连接/监听socket可能保留原算法。也作用于IPv6 TCP，不存在对应的tcp_ipv6_bbr开关。 |
| `net.core.default_qdisc` | `fq` | 设置默认排队策略；**不会自动替换已存在网卡的队列**，多队列网卡根仍可能是mq。 |

持久化文件：`/etc/sysctl.d/99-v2kit-network.conf`；首次原值备份：`/var/lib/v2kit/network-backup.json`。重复执行保留原备份；遇到已有管理员冲突配置停止。独立调优不会运行全局`sysctl --system`，不会改SSH、路由、防火墙、IPv6开关、网卡根队列或安装内核。需要同时跳过普通安装的内核变更，加`--no-optimized-kernel`。

回滚：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/install.sh | sudo bash -s -- --rollback-network
```

回滚恢复首次记录的运行值，并移除本工具的持久化文件，保留备份。若参数或文件已被其他管理员改动，停止而不是覆盖。已有连接不会被切换或强制断开，服务不会自动重启。回滚不卸载已经加载的内核模块，以免影响其他服务。

只应用网络参数、不运行安装或二维码流程：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/scripts/tune-network.py | sudo python3 - --apply
```

## 按实际问题调整

以下不是自动应用的“万能模板”。数值应根据实际RTT、带宽、并发和可用内存测算。

| 项目 | 适用情况 | 建议 |
|---|---|---|
| TCP收发缓冲：`tcp_rmem/tcp_wmem`、`rmem_max/wmem_max` | 大带宽、高RTT且窗口受限 | 按带宽延迟积 BDP=带宽(bit/s)×RTT(s)÷8 估算所需窗口，检查自动调节和应用socket选项。只提升必要上限，不把每连接默认缓冲都放大。内存较小的机器尤其要观察并发内存。 |
| `somaxconn`、`tcp_max_syn_backlog` | 正常连接高峰出现listen队列溢出 | 先观察ListenOverflows/ListenDrops及应用accept能力；单纯调大不解决CPU不足。SYN cookies仅fallback，不是正常容量方案。 |
| `netdev_max_backlog` | NIC输入速度超过CPU处理且softnet丢包增长 | 先看CPU/softirq、网卡多队列与驱动。盲目加长队列可能增加时延，不是越大越快。 |
| `tcp_mtu_probing=1` | MTU/ICMP黑洞导致小请求正常、大传输挂起 | 仅在有症状时启用，检测到黑洞后才探测；不全局修改网卡MTU，不默认设置强制探测模式。 |
| `TCP Fast Open` | 有明确应用与链路支持 | 不自动启用；仅改sysctl不足以让普通应用获得TFO，且中间盒可能不兼容。 |
| keepalive / HTTP2 ping | 空闲连接经常被中间设备关闭 | 核对客户端gRPC心跳和应用是否设置SO_KEEPALIVE；只改系统默认值不代表连接真的启用。 |
| 文件描述符 | 高并发文件数不足 | 服务已设置`LimitNOFILE=1048576`；这是容量上限，不是预分配内存，也不代表机器能承载对应并发。 |

有MTU黑洞症状时，可明确应用带探测的配置：

```bash
curl -fsSL https://raw.githubusercontent.com/alphajc/v2kit/main/scripts/tune-network.py | sudo python3 - --apply --enable-mtu-probing
```

已应用不带MTU选项的profile时，先回滚再更改，避免丢失原值。

**不要默认修改** `tcp_tw_reuse`、`tcp_fin_timeout`、`tcp_timestamps`、`tcp_sack`、`tcp_window_scaling`；`tcp_fin_timeout`不是TIME_WAIT时间。不要禁用IPv6或ICMPv6，IPv6的邻居发现和路径MTU依赖它们；不要盲目改rp_filter、conntrack或IP转发。

## 验证和回退

```bash
uname -r
sysctl net.ipv4.tcp_congestion_control net.ipv4.tcp_available_congestion_control net.core.default_qdisc
tc qdisc show
ss -tin
nstat -az | grep -E 'Retrans|ListenOverflows|ListenDrops|SynRetrans'
cat /proc/net/softnet_stat
free -h
sudo systemctl show v2ray -p LimitNOFILE
```

变更前后用相同客户端、地址族、路线和负载对比吞吐、重传、RTT、CPU及内存；不要用不同时间/不同服务器的测速直接宣称提升。已经运行的监听socket可能仍用旧算法；维护窗口内手动重启V2Ray后用`ss -tin`观察新连接，但重启会短暂中断已有连接。

实际网卡qdisc也需要单独观察。项目不自动执行`tc qdisc replace`，避免破坏云镜像的多队列/整形；`default_qdisc=fq`不等于当前NIC已经变成fq。若需网卡队列改造，先按驱动与队列拓扑制定独立方案。

已部署Ubuntu主机使用发行版`generic`内核，当前已开启BBR；实际网卡仍是`mq`加`pfifo_fast`叶队列，没有由本工具替换。BBR并不保证更快，性能收益仍需相同路线和负载的重复测量，不将短时测速作为长期提升承诺。

## 官方依据

本轮实际核对：

- [Linux IP sysctl](https://docs.kernel.org/networking/ip-sysctl.html)：TCP拥塞控制、缓冲、MTU探测、SYN cookies和TIME_WAIT边界。
- [Linux network sysctl](https://docs.kernel.org/admin-guide/sysctl/net.html)：qdisc、socket缓冲和输入backlog。
- [Google BBR](https://github.com/google/bbr)：算法与官方发布入口。
- [专用内核选型](KERNELS.md)：不要把普通`tcp_bbr`名称直接等同于BBRv3。
