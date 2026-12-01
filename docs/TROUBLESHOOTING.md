# 排障

| 情况 | 处理 |
|---|---|
| SSH Include 文件权限拒绝 | 默认已用 -F /dev/null 排除无关配置；如需密钥访问，由用户授权，不复制私钥。 |
| id_rsa Operation not permitted | 给当前执行环境授权 ~/.ssh 的读取；不是服务器拒绝。 |
| Permission denied (publickey) | 用 --identity 指定已有密钥，先确认 SSH 能登录。不要重新生成/重置服务器密钥。 |
| ACME connection timeout | 云防火墙/安全组放行公网 TCP 80 和代理端口；80 要对所有 CA 验证来源可达。检查组织级拒绝规则。 |
| TCP connect 成功但 HTTP Empty reply | 不能当成公网可达；必须验证真正的 HTTP 响应或实际 ACME 签发成功。 |
| GCP insufficient authentication scopes | 不反复尝试云 API；让有权限用户在 Cloud Shell 放行防火墙。 |
| 80 被占用 | standalone 签发不能抢占既有服务；本工具停止，不关闭用户服务。需要另行配置 webroot。 |
| 已有非本项目配置 | 默认拒绝覆盖；确认配置一致后使用 --adopt-existing。 |
| 非 Debian/Ubuntu amd64 服务器 | 当前未验证，脚本停止；不要盲目套用安装。 |
| 本机核心平台未支持 | 使用 --client-binary 指定可信 V2Ray 5.53.0。 |
| 双栈只有一条链路成功 | 查看output/endpoints.json；确认对应地址族的云防火墙允许80/443、默认路由与公网IP。只出站IPv6不代表入站已开放。不要关闭TLS校验。 |
| 现有证书不含IPv6 | 不自动重签或覆盖；默认只导出已覆盖地址。明确迁移计划后另行扩展证书，保留原UUID/serviceName。 |
| TLS 验证失败 | 检查证书 SAN、有效期、系统时钟和服务证书路径；禁止关闭校验。 |
| 续期测试看似停住 | certbot renew 默认会随机等待，本工具通过 --no-random-sleep-on-renew 禁用等待。 |

服务端检查：

```bash
sudo systemctl status v2ray
sudo journalctl -u v2ray -n 50 --no-pager
sudo systemctl list-timers v2ray-cert-renew.timer
sudo tail -n 50 /var/log/letsencrypt/letsencrypt.log
```

本次已验证事实：Debian 13 amd64 / V2Ray 5.53.0 / Certbot 5.10.0；公网 IP 可信证书，gRPC、TLS1.3、ALPN h2，真实代理 HTTPS 请求与续期 hook 演练均成功。客户端二维码已通过本地反解验证。
