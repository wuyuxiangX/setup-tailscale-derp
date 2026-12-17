# setup-tailscale-derp

**An Agent Skill that deploys and verifies a self-hosted private Tailscale DERP relay in ~10 minutes — no domain name, no ICP filing, no port 80/443 conflict, cutting cross-network latency from 200ms+ down to ~20ms.**

[中文说明](README.md) · [SKILL.md](SKILL.md) · [Pitfalls & Troubleshooting](references/pitfalls-and-troubleshooting.md) · [Client Proxy Rules](references/client-proxy-rules.md)

---

![Self-hosted pure-IP Tailscale DERP architecture](docs/architecture.webp)

## Why This Skill?

Tailscale direct P2P connections feel instantaneous on a LAN, but across cellular networks, hotel Wi-Fi, or symmetric NATs, hole-punching often fails and falls back to official overseas DERP servers (`180–400ms` from mainland China), causing sluggish SSH/terminal sessions and frequent `keepalive` timeouts.

Traditional DERP guides ask you to buy a domain, complete ICP filing, configure Nginx/Traefik reverse proxies (often breaking `Upgrade: derp`), and maintain Let's Encrypt certificate renewals.

This Skill automates a far cleaner, production-tested pattern: **pure IP + 10-year self-signed ECDSA IP cert + `sha256-raw` fingerprint pinning + high port (`TCP 33445` / `UDP 3478`) + `--verify-clients` access control**:

- **Zero domain, zero port 80/443 collision, zero cert renewal**: Uses native Tailscale `CertName: "sha256-raw:..."` pinning (far safer than `InsecureForTests: true`) and never disturbs existing Caddy/Nginx/Traefik services.
- **Avoids 5 classic deployment pitfalls out of the box**:
  - Overrides the default `containerboot` entrypoint with `tailscaled --tun=userspace-networking` so auth links don't reset every 60 seconds.
  - Runs `derper` with `network_mode: host` and persistent `derper.key` so Docker bridge NAT never rewrites UDP STUN source ports.
  - Verifies **both** TCP `/generate_204` and UDP `3478` STUN with RFC 5389 `FINGERPRINT` CRC32 so clients actually measure RTT and switch to your relay.
  - Reminds you to enable **Disable key expiry** on the auth container node in Tailscale Admin.
  - Generates client `DIRECT` bypass rules for Clash, Mihomo, Shadowrocket, and Surge.
- **Ships zero-dependency helper scripts**:
  - `scripts/build-derper.sh` — cross-compiles a static official `derper` binary (`linux/amd64` or `linux/arm64`) locally.
  - `scripts/verify-derp.py` — probes HTTPS `/generate_204`, extracts the live `sha256-raw` cert fingerprint, and sends an RFC 5389 STUN probe to measure real UDP RTT.
  - `scripts/generate-derpmap.py` — outputs ready-to-paste `derpMap` JSON and proxy `DIRECT` rules.

## Install

```bash
npx skills add wuyuxiangX/setup-tailscale-derp -y
```

Or clone manually into your global skills directory:

```bash
git clone https://github.com/wuyuxiangX/setup-tailscale-derp.git \
  ~/.agents/skills/setup-tailscale-derp
```

## Quick Start

Ask your AI coding agent (Claude Code, Codex, Antigravity CLI, Cursor, Pi):

```text
Use setup-tailscale-derp to deploy a private Tailscale DERP node on my Ubuntu VPS:
- SSH target: my-vps (public IPv4: x.x.x.x, amd64, Docker installed)
- Region: 900 / hz / Hangzhou, ports TCP 33445 + UDP 3478
- Generate the derpMap JSON and Clash DIRECT rules, then verify with netcheck & ping.
```

## Standalone Script Usage

```bash
# 1. Cross-compile official derper binary locally
bash scripts/build-derper.sh --arch amd64 --out /tmp/derper

# 2. Verify both TCP DERP (/generate_204 + cert fingerprint) and UDP STUN RTT
python3 scripts/verify-derp.py --ip <VPS_IP> --port 33445 --stun-port 3478

# 3. Generate copy-ready Tailscale derpMap JSON and proxy DIRECT rules
python3 scripts/generate-derpmap.py \
  --ip <VPS_IP> \
  --port 33445 \
  --stun-port 3478 \
  --region-id 900 \
  --region-code hz \
  --region-name Hangzhou \
  --fetch-live-cert
```

## License

MIT © [wuyuxiangX](https://github.com/wuyuxiangX)
