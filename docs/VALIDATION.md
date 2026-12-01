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

验收记录不保存 UUID、VMess 链接、二维码或 TLS 私钥。
