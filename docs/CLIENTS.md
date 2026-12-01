# 客户端使用

**先选地址族，再导入节点，然后开启代理。** 导入成功不代表应用流量已经经过代理；IPv6节点要求客户端当前网络本身能访问公网IPv6。

## 取得节点

安装完成后，服务器终端直接显示二维码，也保存到`/var/lib/v2kit/output/`。双栈主机的第二套节点位于`ipv6/`或`ipv4/`子目录。

```bash
# 在服务器上读取主节点链接；包含凭据，勿公开粘贴。
sudo cat /var/lib/v2kit/output/vmess-grpc-tls.txt
# 读取IPv6节点链接（存在该子目录时）。
sudo cat /var/lib/v2kit/output/ipv6/vmess-grpc-tls.txt
```

通过自己可信的终端/文件传输将链接、PNG或配置复制到客户端；默认文件仅root可读，不要为方便下载改成公开Web目录，也不要把UUID/二维码提交到GitHub。

## 桌面：v2rayN

官方提供Windows、Linux、macOS版本。用官方项目页面的Download入口安装适合系统和CPU架构的版本。

1. 复制整个`vmess://...`链接，在客户端使用“从剪贴板导入”的能力；或导入/扫描PNG二维码。不同版本菜单名称可能不同。
2. 选择导入的节点，核对传输为gRPC、TLS开启、alterId=0；不要启用跳过证书验证。
3. 开启客户端系统代理，并选择适合你的路由模式。系统代理只覆盖遵循系统代理设置的应用，不等于整机所有流量接管。
4. 需要透明接管应用流量时，可按该客户端官方文档启用TUN；通常涉及管理员权限、路由和DNS，不应同时启用多个代理软件的TUN。
5. 用浏览器或命令行访问出口验证地址，确认IP是对应服务器地址；停用时关闭系统代理/TUN，避免应用继续指向已退出的客户端。

若所选客户端核心不支持当前VMess/gRPC组合，换该客户端已支持的兼容核心，不要通过关闭TLS或修改服务端协议掩盖问题。

## Android：v2rayNG

从官方项目的发行入口安装当前版本，使用剪贴板链接或扫描二维码导入。选择节点后启动VPN模式，首次启动接受Android系统的VPN授权。系统已有其他VPN时可能冲突；确认当前网络支持选中的地址族。

菜单和核心能力以客户端当前版本文档为准，本项目提供VMess通用导入链接，不绑定特定UI版本。其他手机客户端必须明确支持VMess AEAD + gRPC + TLS；不将“支持VMess”直接等同于支持gRPC。

## Mihomo / Clash兼容客户端

项目同时生成`mihomo.yaml`，适用于**使用Mihomo核心且支持gRPC的客户端**。不要假定历史Clash核心或任意Clash壳都支持本传输。

在客户端以“本地配置文件”的方式导入`mihomo.yaml`，并在`PROXY`组选择`v2kit`。配置已填入真实IP、UUID、gRPC服务名和可信TLS参数，不需要手工拼节点。IPv6使用对应子目录的YAML。

默认混合HTTP/SOCKS端口`7890`，只监听本机、不允许LAN共享；路由先放行本地/私网，其余匹配`PROXY`。未默认启用TUN、DNS接管或UDP代理；需要这些能力时按所用客户端文档单独配置并验证。

```bash
# 若直接使用Mihomo核心：先验证配置，再启动。
mihomo -t -f mihomo.yaml
mihomo -f mihomo.yaml
# 新终端测试本机SOCKS代理（默认混合端口7890）。
curl --noproxy '' --socks5-hostname 127.0.0.1:7890 https://api.ipify.org
```

字段使用`network: grpc`、`grpc-opts.grpc-service-name`、`tls: true`、`skip-cert-verify: false`、`alpn: [h2]`。此YAML已经生成并离线校验字段；本轮没有安装Mihomo进行跨核心互通实测。

## 官方V2Ray核心（命令行）

把生成的`v2ray-client.json`复制到本机；它绑定`127.0.0.1:10808`，不对局域网开放：

```bash
v2ray test -c v2ray-client.json
v2ray run -c v2ray-client.json
```

保持运行，再开另一个终端：

```bash
# IPv4出口验证；此端点只提供IPv4。
curl --noproxy '' --socks5-hostname 127.0.0.1:10808 https://api.ipify.org
# IPv6出口验证；需要服务端IPv6出口和客户端IPv6入口均可用。
curl --noproxy '' --socks5-hostname 127.0.0.1:10808 https://api6.ipify.org
# HTTPS验证。
curl --noproxy '' --socks5-hostname 127.0.0.1:10808 -I https://example.com
```

不想设置系统代理时，单个应用可直接配置SOCKS5`127.0.0.1:10808`。图形客户端的本地代理端口以它自己的设置为准，不能照搬核心配置端口。

## 手动核对项

| 项目 | 设置 |
|---|---|
| 协议 | VMess，alterId=0，加密auto |
| 地址/端口 | 对应IPv4或IPv6，默认443 |
| gRPC serviceName | 与导出的链接`path`一致，不用HTTP路径替代 |
| TLS | 开启，服务器名为证书覆盖的IP，ALPN=h2 |
| 证书验证 | 保持开启；IP证书不需要临时自签例外 |
| UUID | 使用自己的生成值，禁止示例UUID或公开共享 |

IPv6的JSON/YAML地址字段是裸IPv6地址；只有手工URL如`https://[IPv6]:443/`需要方括号。二维码已处理正确的字段。

## 连接问题

- IPv4可用而IPv6不通：检查客户端网络是否有公网IPv6和路由，再检查服务器IPv6的80/443放行。服务器有IPv6不代表手机网络也有。
- TLS失败：检查系统时间、IP SAN、证书有效期和续期timer；不要开启allowInsecure/skip-cert-verify。
- 扫码成功但浏览器不走代理：选择节点、开启系统代理/VPN/TUN，确认浏览器与应用是否采用代理；检查代理软件冲突。
- 很慢但服务正常：按[网络调优](NETWORK.md)测量丢包、RTT、带宽与CPU；不要一开始就换内核。
- 导出文件不见：对已经部署节点用`--export`重新验证并生成；不要重置UUID，见README。

## 官方资料

- [v2rayN桌面客户端与下载入口](https://github.com/2dust/v2rayN)
- [v2rayNG Android客户端](https://github.com/2dust/v2rayNG)
- [Mihomo VMess字段](https://wiki.metacubex.one/en/config/proxies/vmess/)
- [Mihomo gRPC传输字段](https://wiki.metacubex.one/en/config/proxies/transport/)

客户端UI可能随版本变化；本项目提供的是通用节点和严格TLS核心配置，不承诺所有客户端、所有核心或TUN模式均已实测。
