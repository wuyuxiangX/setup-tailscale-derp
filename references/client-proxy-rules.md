# 客户端代理工具直连分流规则

如果客户端（Mac / iPhone / iPad / Windows / Android）同时开启了代理工具，务必将 Tailscale 控制面、私网段与自建 DERP 公网 IP 设为 `DIRECT`，否则流量落入 `MATCH,PROXY` 绕去海外代理，不仅延迟暴涨，还常导致 `tsnet` 连接报 `EOF`。

将下面的 `<VPS_IP>` 替换为你的自建 DERP 公网 IPv4。

## Clash / Mihomo / Clash Verge Rev / Clash Party

在配置文件 `rules:` 列表最上方（若有针对特定 `100.x` 地址的单独代理规则，则放在其后面）添加：

```yaml
rules:
  - DOMAIN-SUFFIX,ts.net,DIRECT
  - IP-CIDR,<VPS_IP>/32,DIRECT,no-resolve
  - IP-CIDR,100.64.0.0/10,DIRECT,no-resolve
```

如果开启了 TUN 模式，同时建议在 `tun.route-exclude-address` 中排除 Tailscale CGNAT 网段（避免与 Tailscale 虚拟网卡争抢路由）：

```yaml
tun:
  route-exclude-address:
    - 100.64.0.0/10
```

## Shadowrocket（小火箭）

在「配置」→ 编辑当前配置 → `[Rule]` 段顶部添加：

```ini
DOMAIN-SUFFIX,ts.net,DIRECT
IP-CIDR,<VPS_IP>/32,DIRECT,no-resolve
IP-CIDR,100.64.0.0/10,DIRECT,no-resolve
```

## Surge（macOS / iOS）

在 `[Rule]` 顶部添加：

```ini
DOMAIN-SUFFIX,ts.net,DIRECT
IP-CIDR,<VPS_IP>/32,DIRECT,no-resolve
IP-CIDR,100.64.0.0/10,DIRECT,no-resolve
```

并在 `[General]` 中确认 `skip-proxy` 包含 Tailscale 网段：

```ini
skip-proxy = 127.0.0.1, 192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12, 100.64.0.0/10, localhost, *.local, *.ts.net
```

## 验证规则是否生效

配置保存并重载代理后，执行：

```bash
tailscale netcheck
```

若 `Nearest DERP` 正常显示你的自建国内区域且延迟落在 `15~45ms`，即表示直连分流生效。
