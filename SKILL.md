---
name: setup-tailscale-derp
description: 在国内或海外 Linux 云主机上安全部署、验证并排查私有 Tailscale DERP 中继节点（纯 IP + 10 年自签 ECDSA 证书 + sha256-raw 指纹钉扎 + 高位端口 + 防白嫖 --verify-clients），无需域名、无需 ICP 备案、不占用 80/443 端口，并生成 Tailscale derpMap 与 Clash/Mihomo/Shadowrocket/Surge 客户端直连分流规则。只要用户提到 Tailscale 延迟高、跨网断连、打洞失败、自建 DERP、私有中继、derper、derpMap、STUN 3478、Tailscale 加速，或希望帮他在 VPS 上把 Tailscale 延迟压到 20ms 时，都必须使用本 Skill。
---

# Setup Tailscale DERP

这个 Skill 用来在 Linux 云主机上快速交付一个**免域名、免 ICP 备案、防白嫖、可验证**的私有 Tailscale DERP 节点，把跨网打洞失败时的中继延迟从海外 200ms+ 压到国内 20ms 左右。

核心方案是 **纯 IP + 10 年自签 ECDSA IP 证书 + `sha256-raw` 指纹钉扎 + 高位端口（默认 `TCP 33445` / `UDP 3478`）+ 同机 `tailscaled --verify-clients`**。它绕开了国内云 80/443 备案拦截、域名 DNS 依赖、Nginx/Traefik 反代不兼容 `Upgrade: derp` 和 Let's Encrypt 续签等所有常见麻烦。

## 操作红线与确认门

在尽量自动化的同时，下面几类有外部影响的动作必须先向用户确认，再执行：

- 放行云厂商安全组或宿主机防火墙端口（`TCP <derp_port>`、`UDP <stun_port>`）
- 在云主机上写入或覆盖已有 `/opt/tailscale-derp` 目录或修改已有容器
- 修改用户本机的代理规则文件（Clash / Mihomo / Surge / Shadowrocket）
- 提示用户手工在 Tailscale 后台点击节点授权与保存 `derpMap`（不要代猜或伪造用户 ACL 全文）

不要在输出或提交物里记录用户的真实私钥或未脱敏敏感凭据。不要只看 `docker ps` 显示 `Up` 就宣告完成——必须跑通端到端双协议探活与 `tailscale netcheck` / `tailscale ping` 验收。

## 适用范围

已验证环境：

- 服务端：Ubuntu / Debian（或其他带 Docker Compose v2 的 Linux 主机），`amd64` 或 `arm64`，具备公网 IPv4
- 本地构建机：macOS / Linux（有 `go` 工具链可本地交叉编译；若无 `go`，可改在能访问 Go Proxy 的机器或容器里编译）
- 客户端：macOS / Linux / iOS / iPadOS / Android 上的官方 Tailscale 或内置 `tsnet` 的终端工具

遇到以下场景先向用户说明边界：

- 客户端所在企业内网防火墙严格封禁非 443 出口端口（本方案默认走高位端口；如遇此场景，建议另起一台免备案海外/港澳台节点监听 443 作为备胎 `Region 901`）
- 云主机没有公网 IPv4（仅有 IPv6 或内网 NAT 映射）
- 目标服务器未安装 Docker（需先确认是否允许安装 Docker，或改用 systemd 直接托管 `derper` + `tailscaled`）

## 开始前先按需读取参考文档

- 遇到报错、超时、打洞异常或客户端不切节点时，读取 `references/pitfalls-and-troubleshooting.md`
- 需要给具体代理软件生成分流规则时，读取 `references/client-proxy-rules.md`

## 工作流

严格按下面 6 步推进，每步都有明确的检查点。

### Step 1：先做只读诊断与信息采集

先在用户本机执行只读诊断，确认瓶颈确实在 DERP 中继或代理分流：

```bash
tailscale status
tailscale netcheck
```

重点观察：
- `MappingVariesByDestIP: true` / `PortMapping` 为空 / `IPv6: no` → 跨网大概率打洞失败，依赖 DERP
- `Nearest DERP` 延迟是否在 `150ms+`（如 `sfo` / `lax` / `sea` / 高延迟 `hkg`）

向用户确认以下必要输入（不要猜）：
1. 云主机 SSH 连接方式（如 `ssh alias` 或 `user@ip`）与公网 IPv4 `<VPS_IP>`
2. 目标区域标识（如 RegionID 默认 `900`、RegionCode 如 `hz`/`sh`/`bj`、RegionName 如 `Hangzhou`）
3. 监听端口（默认 `TCP 33445` + `UDP 3478`；先确认云主机上这两个端口未被占用）
4. 本机/手机是否使用代理工具（Clash / Mihomo / Shadowrocket / Surge）

随后对目标云主机做一次只读体检（系统架构 `uname -m`、Docker & Compose 版本、端口占用 `ss -tulnp | grep -E ':33445|:3478'`、是否已有 `/opt/tailscale-derp`）。

### Step 2：准备 `derper` 二进制与极简镜像

国内云主机直接 `docker build` 拉 Docker Hub 容易超时。优先在本地用自带脚本交叉编译最新官方静态 `derper`（自动走国内 `GOPROXY=https://goproxy.cn,direct`，支持 `amd64` / `arm64`）：

```bash
bash scripts/build-derper.sh --arch amd64 --out /tmp/derper
scp /tmp/derper <ssh_target>:/tmp/derper
```

若目标云主机是 ARM64，把 `--arch amd64` 换成 `--arch arm64`。

随后在云主机上构建极简镜像（基于 `ghcr.io/tailscale/tailscale:stable`，同时把 `tailscaled` 镜像也拉好）并签发 **10 年期 ECDSA 自签 IP 证书**：

```bash
VPS_IP="<VPS_IP>"
sudo mkdir -p /opt/tailscale-derp/{tailscale-state,run,certs}
sudo mv /tmp/derper /opt/tailscale-derp/derper
sudo chmod +x /opt/tailscale-derp/derper

sudo tee /opt/tailscale-derp/Dockerfile >/dev/null <<'EOF'
FROM ghcr.io/tailscale/tailscale:stable
COPY derper /usr/local/bin/derper
ENTRYPOINT ["/usr/local/bin/derper"]
EOF

sudo docker pull ghcr.io/tailscale/tailscale:stable
sudo docker build -t local/tailscale-derper:latest /opt/tailscale-derp

# 文件名必须严格为 ${VPS_IP}.crt 与 ${VPS_IP}.key
sudo openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
  -keyout "/opt/tailscale-derp/certs/${VPS_IP}.key" \
  -out "/opt/tailscale-derp/certs/${VPS_IP}.crt" \
  -days 3650 \
  -subj "/CN=${VPS_IP}" \
  -addext "subjectAltName=IP:${VPS_IP}" \
  -addext "keyUsage=digitalSignature,keyEncipherment" \
  -addext "extendedKeyUsage=serverAuth"
sudo chmod 600 "/opt/tailscale-derp/certs/${VPS_IP}.key"
```

### Step 3：部署防白嫖 `docker-compose.yml` 并完成节点授权

这里有两个必须守住的配置红线（原因详见 `references/pitfalls-and-troubleshooting.md`）：
1. **`tailscaled` 必须覆盖 `entrypoint` 直接跑 `tailscaled --tun=userspace-networking`**，绝对不要用镜像默认的 `containerboot`（否则无 `TS_AUTHKEY` 时每 60 秒超时重启并重置登录密钥，授权链接会立刻失效）。
2. **`derper` 必须用 `network_mode: host` 且持久化 `-c=/var/lib/derper/certs/derper.key`**（否则 Docker bridge NAT 会改写 UDP STUN 源端口导致测速与打洞异常，容器重建也会变密钥）。

写入 `/opt/tailscale-derp/docker-compose.yml`（将 `<VPS_IP>`、`33445`、`3478` 替换成确认后的值）：

```yaml
name: tailscale-derp
services:
  tailscaled:
    image: ghcr.io/tailscale/tailscale:stable
    container_name: tailscale-derp-auth
    restart: unless-stopped
    entrypoint:
      - tailscaled
      - --tun=userspace-networking
      - --statedir=/var/lib/tailscale
      - --socket=/var/run/tailscale/tailscaled.sock
    volumes:
      - /opt/tailscale-derp/tailscale-state:/var/lib/tailscale
      - /opt/tailscale-derp/run:/var/run/tailscale

  derper:
    image: local/tailscale-derper:latest
    container_name: tailscale-derp
    restart: unless-stopped
    network_mode: host
    depends_on:
      - tailscaled
    command:
      - -hostname=<VPS_IP>
      - -a=:33445
      - -http-port=-1
      - -stun=true
      - -stun-port=3478
      - -certmode=manual
      - -certdir=/var/lib/derper/certs
      - -verify-clients
      - -c=/var/lib/derper/certs/derper.key
    volumes:
      - /opt/tailscale-derp/certs:/var/lib/derper/certs
      - /opt/tailscale-derp/run:/var/run/tailscale
```

启动容器，提取证书指纹，并触发防白嫖 `tailscaled` 登录授权：

```bash
sudo docker compose -f /opt/tailscale-derp/docker-compose.yml up -d
sudo docker logs tailscale-derp | tail -n 20

sudo docker exec -d tailscale-derp-auth \
  tailscale --socket=/var/run/tailscale/tailscaled.sock \
  up --hostname=vps-derp --accept-dns=false --accept-routes=false
sleep 3
sudo docker exec tailscale-derp-auth \
  tailscale --socket=/var/run/tailscale/tailscaled.sock status
```

把打印出的 Tailscale 登录链接交给用户在浏览器点 **Connect**（建议在 Tailscale 控制台顺手对该节点点击 **Disable key expiry**，防止 180 天后密钥过期导致 `--verify-clients` 拒绝连接）。

### Step 4：放行安全组端口并用脚本双协议探活

**确认门**：提醒用户在云厂商安全组（及宿主机 `ufw`/`firewalld`，如有启用）放行两条入方向规则（来源 `0.0.0.0/0`）；如果用户授权使用云 CLI（如 `aliyun` / `tccli`），先给命令确认后再执行：
- **`TCP 33445`**（DERP 加密中继）
- **`UDP 3478`**（STUN 延迟探测与打洞——**绝不能漏**，漏开会导致 `netcheck` 测不到延迟而继续选海外官方节点）

放行后，在用户本地执行本 Skill 自带的零依赖验证脚本，一次性测通 TCP `HTTP 204`、读取实时 TLS 证书 `sha256-raw` 指纹、并发出带 RFC 5389 `FINGERPRINT` 校验的真实 UDP STUN 包测算 RTT：

```bash
python3 scripts/verify-derp.py --ip <VPS_IP> --port 33445 --stun-port 3478
```

TCP 与 UDP 两项都显示 `OK` 才能进入下一步。

### Step 5：生成并写入 `derpMap` + 客户端代理直连规则

运行生成脚本，直接拿到格式严谨、可直接粘贴进 [Tailscale Access Controls](https://login.tailscale.com/admin/acls/file) 的 `derpMap` JSON（保留 `"OmitDefaultRegions": false` 作为海外容灾兜底）和客户端直连规则：

```bash
python3 scripts/generate-derpmap.py \
  --ip <VPS_IP> \
  --port 33445 \
  --stun-port 3478 \
  --region-id 900 \
  --region-code hz \
  --region-name Hangzhou \
  --fetch-live-cert
```

引导用户完成两项操作：
1. 打开 [Tailscale Access Controls](https://login.tailscale.com/admin/acls/file)，将生成的 `"derpMap"` 块贴入顶层 JSON（留意块末尾与下一项之间的英文逗号）并点 **Save**。
2. 如客户端挂了代理（Clash / Mihomo / Shadowrocket / Surge），按 `references/client-proxy-rules.md` 在规则靠前位置补齐 3 条 `DIRECT` 规则（`DOMAIN-SUFFIX,ts.net,DIRECT`、`IP-CIDR,<VPS_IP>/32,DIRECT,no-resolve`、`IP-CIDR,100.64.0.0/10,DIRECT,no-resolve`）。

### Step 6：端到端验收

等待 10~20 秒让客户端同步新的 DERPMap 后，在本机执行验收：

```bash
tailscale netcheck
tailscale ping <另一台目标设备的Tailscale主机名或100.x地址>
```

验收通过标准（全部满足才算交付完成）：
1. `tailscale netcheck` 的 `Nearest DERP` 已切换为自建区域（如 `Hangzhou`），延迟显著下降（国内常见 `15~45ms`）。
2. `tailscale status` 中设备默认中继（`relay`）已切到自建 `RegionCode`（如 `hz`），不再挂在 `sfo`/`lax`。
3. `tailscale ping` 往返稳定、0 丢包，手机切 4G/5G 后重连顺畅。
4. 提醒用户核对 Tailscale 后台已为 `vps-derp` 节点关闭密钥过期（`Disable key expiry`）。

## 交付总结模板

全部验收完成后，用简洁结构向用户汇报：
- 自建节点参数（RegionID / RegionCode / TCP & UDP 端口 / 指纹摘要前 12 位）
- 验收对比（优化前 vs 优化后的 `Nearest DERP` 与 `tailscale ping` RTT）
- 后续维护提示（证书有效期 10 年、重启自启策略、`Disable key expiry` 状态）
