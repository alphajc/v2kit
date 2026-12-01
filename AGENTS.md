# 固定执行路径

- 本项目已经完成实机验证。不要重新研究 V2Ray/gRPC/TLS 或重新写安装脚本。
- 首选：登录目标服务器后 `curl -fsSL https://raw.githubusercontent.com/solstyx/v2kit/main/install.sh | sudo bash`。脚本流式执行，不克隆仓库、不要求USER@PUBLIC_IP；自动识别公网IPv4/IPv6，新安装双栈自动双SAN证书与双二维码。`--ipv6`优先IPv6、`--ipv4-only`仅IPv4，已有证书不自动重签。
- `install.sh`由`scripts/build-installer.py`从已验证核心和验收函数生成，禁止单独修改造成漂移。
- 原SSH部署保留作高级入口：`bash run.sh deploy --target USER@PUBLIC_IP`。
- 已部署节点仅验证与重新出二维码：`bash run.sh export --target USER@PUBLIC_IP`。
- 首次接管本次已有节点：deploy 加 `--adopt-existing`；已有匹配配置永不重置 UUID/serviceName。
- 续期验证：`bash run.sh renew-test --target USER@PUBLIC_IP`。
- SSH 默认使用 `-F /dev/null`，不加载无关 Include。仅在明确需要时使用 `--ssh-config`；权限拒绝时先请求授权，不绕过。
- 失败按 docs/TROUBLESHOOTING.md 排查；禁止切换自签证书或 allowInsecure。
- 用户确认一键安装默认开启BBR+fq；生成入口安装模式默认调优，`--no-tune-network`跳过，`--export`默认保持网络不变。`--tune-network`显式覆盖导出模式；`--check-network`只读，`--rollback-network`精确回滚。冲突参数拒绝执行，BBR不可用或管理员配置冲突则停止。网络调优本身不换内核、不重启、不替换网卡qdisc或扩大缓冲。
- 用户确认普通安装默认准备XanMod LTS x64v1（官方BBRv3/网络补丁），`--no-optimized-kernel`跳过；与`--no-tune-network`组合才能同时保留内核/网络。签名指纹、Release.gpg、Packages.gz、APT候选与启动文件必须校验，保留原内核与GRUB备份，不自动重启或关闭Secure Boot。
- 内核实现源文件scripts/optimized-kernel.py；`--check-kernel`只读、`--verify-kernel`核实实际启动目标、`--upgrade-kernel`受控重新验签准备更新、`--rollback-kernel`将下次启动指向原内核但不卸包。导出/网络检查与回滚不装内核，独立内核动作不能混用。重复安装不自动升级，定期安全维护用升级入口；重启前不得声称BBRv3正在运行。失败事务和管理员变更必须停止，不猜测覆盖。
- 客户端文档在docs/CLIENTS.md，内核/网络文档在docs/KERNELS.md、docs/NETWORK.md；所有客户端保持严格TLS。新导出包含mihomo.yaml，不入库。
- output/、.cache/、.venv/、任何 UUID 导入链接/二维码/私钥不入库。
- GitHub 推送必须强制 credential.helper 为空，避免用户全局 CNB helper 将其他平台凭据发给 GitHub；优先 SSH。
- 改代码后：`python -m pytest -q`、`bash -n run.sh v2ray_grpc/remote.sh`，再跑只读 export。
