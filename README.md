# setup-tailscale-derp

**一个让 AI Coding Agent 帮你 10 分钟搭好国内私有 Tailscale DERP 的 Agent Skill —— 不用买域名、不做 ICP 备案、不占 80/443 端口，把跨网延迟从 200ms+ 压到 20ms。**

[English](README.en.md) · [完整 Skill 指令](SKILL.md) · [实踩大坑与排障](references/pitfalls-and-troubleshooting.md) · [代理分流规则](references/client-proxy-rules.md)

---

![纯 IP 国内私有 Tailscale DERP 架构图](docs/architecture.webp)

## 为什么做这个 Skill？

同局域网下 Tailscale 直连飞快，但只要设备跨网（手机 4G/5G、公司/酒店 Wi-Fi、双端对称 NAT），打洞大概率失败并回退到官方海外 DERP 中继（美西 `186~228ms`，部分线路香港/东京甚至飙到 `350~400ms`），SSH 和远程终端立刻卡顿、频繁 `keepalive` 断连。

传统自建 DERP 教程往往要求买域名、过 ICP 备案、配 Nginx/Traefik 反代和 Let's Encrypt 自动续签，动辄折腾一两个小时还容易踩反代吞 `Upgrade: derp` 的坑。

这个 Skill 封装了一套更直接的方案——**纯 IP + 10 年自签 ECDSA IP 证书 + `sha256-raw` 指纹钉扎 + 高位端口（默认 `TCP 33445` / `UDP 3478`）+ `--verify-clients` 防白嫖校验**，并把所有容易踩的坑和验证脚本一起打包进来：

- **零域名、零备案、零证书续签**：不碰国内云受备案监控的 `80/443` 端口，也不影响云主机上原有的 Caddy / Nginx / Traefik Web 服务；用 Tailscale 原生 `sha256-raw` 指纹钉扎替代不安全的 `InsecureForTests`。
- **提前绕开 5 个高频实踩坑**：
  - 覆盖 `entrypoint` 直接跑 `tailscaled --tun=userspace-networking`，根治默认 `containerboot` 60 秒超时重置登录密钥的问题；
  - `derper` 使用 `network_mode: host` + 持久化 `derper.key`，避免 Docker NAT 改写 UDP STUN 源端口；
  - 强制检查并双协议探活 `TCP 33445` + `UDP 3478`（带 RFC 5389 `FINGERPRINT` CRC32 校验），杜绝漏开 UDP 导致客户端继续选美西节点；
  - 提醒在后台关闭防白嫖节点的 180 天密钥过期（`Disable key expiry`）；
  - 附带 Clash / Mihomo / Shadowrocket / Surge 直连分流规则。
- **自带零依赖辅助脚本**：
  - `scripts/build-derper.sh`：本地交叉编译官方最新静态 `derper`（`amd64` / `arm64`，自动走国内 Go 代理，云主机零 Docker Hub 依赖）；
  - `scripts/verify-derp.py`：一键实测 TCP `HTTP 204`、直接提取实时 TLS 证书 `sha256-raw` 指纹、发送合规 RFC 5389 UDP STUN 包测 RTT；
  - `scripts/generate-derpmap.py`：一键生成可直接粘贴进 Tailscale ACLs 的 `derpMap` JSON 与客户端 `DIRECT` 规则。
- **高风险动作留确认门**：放行云安全组端口、写入云主机目录、修改客户端代理规则前都会先向你确认，且部署后必须跑通端到端 `tailscale netcheck` / `tailscale ping` 才算完成。

## 适用范围

- **云主机**：Ubuntu / Debian（或其他带 Docker Compose v2 的 Linux 主机），`amd64` 或 `arm64`，具备公网 IPv4
- **本地环境**：macOS / Linux（有 Go 工具链即可本地交叉编译，上传后云主机无需拉 Docker Hub）
- **兼容 Agent**：Claude Code、Codex、Antigravity CLI、Cursor、Pi 等所有支持 Agent Skills 规范的工具

> 边界提示：如果客户端身处严格封禁所有非 443 出口端口的企业内网，保留 `"OmitDefaultRegions": false` 可自动回退官方 443 节点，也可在免备案的香港/新加坡轻量云上再补一个 `Region 901` 走 443 端口作为备胎。

## 安装

### 方式一：使用 `skills` CLI（推荐，跨 Agent 通用）

```bash
npx skills add wuyuxiangX/setup-tailscale-derp -y
```

### 方式二：手动克隆到全局 Skills 目录

```bash
git clone https://github.com/wuyuxiangX/setup-tailscale-derp.git \
  ~/.agents/skills/setup-tailscale-derp
```

## 开始使用

装好后，在你的 AI Coding Agent（Claude Code / Codex / Antigravity / Cursor / Pi）里直接描述你的服务器环境即可触发：

```text
用 setup-tailscale-derp 帮我在这台杭州阿里云 Ubuntu 主机上搭一个国内私有 Tailscale DERP：
- SSH 别名：my-hz-vps（公网 IP：x.x.x.x，amd64，已装 Docker）
- 区域代号用 hz / Hangzhou，端口用默认 TCP 33445 和 UDP 3478
- 本机和手机都在用 Clash，最后帮我生成 derpMap 和直连分流规则并完成验收
```

Agent 会按以下节奏带着你 10 分钟走完全程：

1. **只读诊断**：检查本机 `tailscale netcheck` 与云主机架构、Docker、端口占用；
2. **本地编译 & 签发 10 年证书**：运行 `scripts/build-derper.sh` 编译最新官方 `derper`，在云主机生成极简镜像与自签 IP 证书；
3. **启动防白嫖容器**：部署已避开 `containerboot` 与 STUN NAT 坑的 `docker-compose.yml`，输出授权链接供你一键点 Connect；
4. **放行端口 & 双协议探活**：确认放行 `TCP 33445` + `UDP 3478` 后运行 `scripts/verify-derp.py` 验证 TCP 204 与 UDP STUN RTT；
5. **生成配置**：运行 `scripts/generate-derpmap.py` 输出可直接粘贴的 `derpMap` JSON 与代理 `DIRECT` 规则；
6. **端到端验收**：用 `tailscale netcheck` 与 `tailscale ping` 核实延迟已压到国内 20ms 级别。

## 单独使用内置脚本

即使不通过 Agent，你也可以直接运行仓库里的脚本排查或生成配置：

```bash
# 1. 本地交叉编译最新官方 derper（支持 amd64 / arm64）
bash scripts/build-derper.sh --arch amd64 --out /tmp/derper

# 2. 双协议探活（验证 TCP 204 + 提取 sha256-raw 指纹 + 测 UDP STUN RTT）
python3 scripts/verify-derp.py --ip <VPS_IP> --port 33445 --stun-port 3478

# 3. 直连拉取证书指纹，一键生成 derpMap JSON 和客户端 DIRECT 规则
python3 scripts/generate-derpmap.py \
  --ip <VPS_IP> \
  --port 33445 \
  --stun-port 3478 \
  --region-id 900 \
  --region-code hz \
  --region-name Hangzhou \
  --fetch-live-cert
```

## 实测效果参考

| 指标 | 优化前（官方海外 DERP） | 优化后（杭州自建私有 DERP） |
| --- | --- | --- |
| 最近 DERP 节点 | `Seattle / SFO / LAX`（`186~228ms`，香港 `387ms`） | `Hangzhou (hz)`（`~24~36ms`） |
| 默认中继归属 | 挂在 `sfo` / `lax`，频繁 `keepalive` 超时 | 全设备自动切到 `hz` |
| `tailscale ping` 实测 | `183~263ms`（偶发丢包） | **`20ms ~ 37ms`（0 丢包）** |

## 仓库结构

```text
setup-tailscale-derp/
├── SKILL.md                                 # Agent Skill 核心工作流与确认门
├── README.md / README.en.md                 # 中英文说明文档
├── docs/architecture.webp                   # 架构示意图
├── scripts/
│   ├── build-derper.sh                      # 官方 derper 静态交叉编译脚本
│   ├── verify-derp.py                       # TCP 204 + 证书指纹 + RFC 5389 UDP STUN 探活脚本
│   └── generate-derpmap.py                  # derpMap JSON 与代理 DIRECT 规则生成脚本
└── references/
    ├── pitfalls-and-troubleshooting.md      # 6 个真实踩坑与排障手册
    └── client-proxy-rules.md                # Clash / Mihomo / Shadowrocket / Surge 分流配置
```

## 协议

MIT © [wuyuxiangX](https://github.com/wuyuxiangX)
