# 内核选型

**V2Ray不需要“专用代理内核”。** 优先保留发行版/云镜像支持的内核，确认当前内核有BBR、FQ和安全更新即可；网络带宽和跨网路线通常不能靠换内核解决。

| 类别 | 代表 | 对云代理的建议 |
|---|---|---|
| 通用与硬件更新内核 | Ubuntu generic、generic-hwe | 首选稳定、受支持的版本。HWE用于更新硬件支持，不是自动加速网络。 |
| 云平台专用内核 | Ubuntu aws、azure、gcp/gke | 针对对应云平台配置/驱动；使用云厂商官方镜像和推荐flavour。不要把gcp内核装到其他云只因为名字叫cloud。 |
| 低延迟内核 | Ubuntu lowlatency / lowlatency-hwe | 面向声音处理等调度延迟敏感负载，不等于公网RTT更低；不是V2Ray默认选择。 |
| 实时内核 | Real-time Ubuntu / PREEMPT_RT | 用于确定性截止时间、工业/电信等场景。官方已说明Ubuntu26.04起提供实时内核，但本项目不安装或切换。公网代理没有明确实时调度需求时不建议。 |
| 第三方通用优化内核 | XanMod | 官方列出BBRv3和网络相关补丁；可作为有测试/回退能力的实验选项。须核对发行版支持、x86-64指令集等级、驱动/DKMS和Secure Boot，不承诺一定更快。 |
| 第三方桌面交互内核 | Liquorix | 官方侧重游戏、多媒体和交互响应，且说明部分调优以吞吐/功耗为代价；虽列出BBR3，不应当作云代理的通用升级路径。 |

## BBR版本与能力核实

`tcp_available_congestion_control`只有已注册的算法列表；模块存在但未加载时可能看不到`bbr`。项目显式调优会尝试加载当前内核随附的`tcp_bbr`模块，不引入第三方内核。

`tcp_congestion_control=bbr`或`modinfo tcp_bbr`**不能单独判断是BBRv1还是BBRv3**。应核对该内核包的厂商变更记录或源码。Google BBRv3官方分支用于研究协作和更广泛测试，不能把编译测试内核直接当成所有发行版已内置的稳定特性。

## 切换内核前的检查

- 核对官方支持周期、包签名、Secure Boot及云厂商支持范围。
- 检查虚拟网卡/存储驱动、initramfs、磁盘空间、DKMS及CPU指令集要求。
- 做实例/系统盘快照，保留原内核和可用的启动项，确认云串口/救援控制台可访问。
- 安排重启窗口，预先验证可回退；切换后复验SSH、IPv4/IPv6、TLS、代理、续期和性能。
- 不自动添加第三方APT源、改GRUB、卸载原内核或重启机器。本项目`--tune-network`仅操作当前内核提供的运行参数。

Debian等其他发行版的cloud/RT包名、支持周期与平台兼容性应以对应版本官方包索引和云镜像说明核对，不直接套用Ubuntu包名。

## 官方依据

- [Ubuntu内核变体](https://ubuntu.com/kernel/variants)
- [Real-time Ubuntu](https://ubuntu.com/real-time)
- [Google BBRv3发布说明](https://github.com/google/bbr/blob/v3/README.md)
- [XanMod官方说明](https://xanmod.org/)
- [Liquorix官方说明](https://liquorix.net/)

以上来源在2026-12-01实际读取；第三方网站的性能宣传不等于本项目的实测结论，安装兼容性需要单独验证。
