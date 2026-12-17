# 实踩大坑与排障手册

本文整理了部署自建纯 IP Tailscale DERP 时最常撞上的 6 个真实故障与定位手段。

## 1. `tailscaled` 登录链接点开秒失效（`containerboot` 60 秒重置）

- **现象**：用 `ghcr.io/tailscale/tailscale:stable` 默认入口启动校验容器，终端刚打印出 `https://login.tailscale.com/a/...`，复制到浏览器点 Connect 时提示过期或容器已重启。
- **根因**：官方镜像默认入口是 `containerboot`。在未提供一次性 `TS_AUTHKEY` 时，等待登录超过约 60 秒会触发超时退出、容器自动重启并重置登录密钥。
- **根治**：在 `docker-compose.yml` 里显式覆盖 `entrypoint`，直接运行：
  ```yaml
  entrypoint:
    - tailscaled
    - --tun=userspace-networking
    - --statedir=/var/lib/tailscale
    - --socket=/var/run/tailscale/tailscaled.sock
  ```
  再用 `docker exec -d tailscale-derp-auth tailscale --socket=/var/run/tailscale/tailscaled.sock up --hostname=vps-derp --accept-dns=false --accept-routes=false` 登录。

## 2. Docker bridge 端口映射导致 STUN 测速或打洞异常

- **现象**：TCP 33445 通了，但 `tailscale netcheck` 延迟不稳定、显示奇怪端口映射，或打洞始终异常。
- **根因**：Docker 默认 bridge 模式会对进出的 UDP 3478 数据包做 NAT，改写客户端真实源端口，导致 STUN 返回的 `XOR-MAPPED-ADDRESS` 失真。
- **根治**：`derper` 容器必须配置 `network_mode: host`，且不要再用 `ports:` 映射。

## 3. 安全组漏开 `UDP 3478`，客户端死活不切自建节点

- **现象**：`curl https://<VPS_IP>:33445/generate_204` 返回 `204`，`derpMap` 也保存成功，但 `tailscale netcheck` 里的自建区域延迟为空，客户端继续选美西官方 DERP（`sfo`/`lax`）。
- **根因**：Tailscale 靠 **UDP STUN** 探测每个 Region 的往返延迟。安全组未放行 `UDP 3478`（或 `derpMap` 里误填了 `STUNPort: -1`）时，客户端测不到该区域 RTT，便不会把它选为 `Nearest DERP`。
- **排查**：运行 `python3 scripts/verify-derp.py --ip <VPS_IP> --port 33445 --stun-port 3478`，确认 TCP 与 UDP 两项均为 `[OK]`。注意 Tailscale `derper` 会校验 RFC 5389 `FINGERPRINT`，普通的 `nc -u` 无法触发回包，必须用合规 STUN 请求包验证。

## 4. 本机代理把 DERP 或 `.ts.net` 绕去海外

- **现象**：`tailscale netcheck` 延迟很高，或者访问 `https://<host>.<tailnet>.ts.net` 报 `EOF` / TLS 握手超时。
- **根因**：Clash / Mihomo / Shadowrocket / Surge 未配置直连规则，流量落入 `MATCH,PROXY` 绕行海外代理节点。
- **根治**：在代理规则顶部（且位于任何针对特定 `100.x` 规则之后）补齐 3 条 `DIRECT` 规则，详见 `references/client-proxy-rules.md`。

## 5. 运行 180 天后突然连不上（防白嫖节点密钥过期）

- **现象**：自建 DERP 稳定跑了几个月后突然全部客户端掉回官方海外中继，`docker logs tailscale-derp` 出现 client verify rejected 相关报错。
- **根因**：用于 `--verify-clients` 鉴权的 `vps-derp` 节点默认 180 天密钥过期，过期后无法拉取最新 Tailnet 设备列表。
- **根治**：在 [Tailscale Machines 控制台](https://login.tailscale.com/admin/machines) 找到 `vps-derp` 节点，菜单中勾选 **Disable key expiry**。

## 6. 极严格企业 Wi-Fi 封禁高位端口（可选兜底）

- **现象**：在 4G/5G、家里宽带、酒店 Wi-Fi 全程 20ms，唯独在某家只放行 `TCP 80/443` 出口的公司内网里连不上自建高位端口 `33445`。
- **解决**：保留 `"OmitDefaultRegions": false` 时 Tailscale 会自动回退到官方 443 节点兜底；如果高频在该环境办公，可在免备案的香港或新加坡轻量云上再加一个 `Region 901` 监听 `TCP 443` 作为第二顺位备胎。
