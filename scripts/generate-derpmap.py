#!/usr/bin/env python3
"""Generate copy-ready Tailscale derpMap JSON and client proxy DIRECT rules."""

import argparse
import hashlib
import json
import socket
import ssl
import subprocess
import sys


def fetch_live_fingerprint(ip: str, port: int, timeout: float = 5.0) -> str:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((ip, port), timeout=timeout) as raw_sock:
        with ctx.wrap_socket(raw_sock, server_hostname=ip) as tls_sock:
            cert_der = tls_sock.getpeercert(binary_form=True)
    if not cert_der:
        raise RuntimeError("Peer did not present a TLS certificate.")
    return hashlib.sha256(cert_der).hexdigest()


def fingerprint_from_cert_file(cert_path: str) -> str:
    out = subprocess.check_output(
        ["openssl", "x509", "-in", cert_path, "-outform", "DER"],
        stderr=subprocess.PIPE,
    )
    return hashlib.sha256(out).hexdigest()


def normalize_cert_name(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("sha256-raw:"):
        hex_part = raw.split(":", 1)[1].strip().lower()
    else:
        hex_part = raw.replace(":", "").strip().lower()
    if len(hex_part) != 64 or any(c not in "0123456789abcdef" for c in hex_part):
        raise ValueError(f"Expected 64-char SHA-256 hex fingerprint, got: {raw!r}")
    return f"sha256-raw:{hex_part}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Tailscale derpMap JSON and client DIRECT rules.")
    parser.add_argument("--ip", required=True, help="Public IPv4 address of the DERP server")
    parser.add_argument("--port", type=int, default=33445, help="DERP HTTPS port (default: 33445)")
    parser.add_argument("--stun-port", type=int, default=3478, help="DERP STUN UDP port (default: 3478)")
    parser.add_argument("--region-id", type=int, default=900, help="Custom RegionID (900-999, default: 900)")
    parser.add_argument("--region-code", default="cn", help="Short region code, e.g. hz, sh, bj (default: cn)")
    parser.add_argument("--region-name", default="China-Private", help="Human-readable region name")
    parser.add_argument("--node-name", default=None, help="Node name (default: <region-id>a)")
    parser.add_argument("--omit-default-regions", action="store_true", help="Set OmitDefaultRegions=true (not recommended)")

    cert_group = parser.add_mutually_exclusive_group(required=True)
    cert_group.add_argument("--cert-fingerprint", help="64-char SHA-256 hex or sha256-raw:<hex>")
    cert_group.add_argument("--cert-file", help="Path to local PEM certificate file (.crt)")
    cert_group.add_argument("--fetch-live-cert", action="store_true", help="Fetch certificate directly from https://<ip>:<port>")

    args = parser.parse_args()

    if not (900 <= args.region_id <= 999):
        print("ERROR: Tailscale requires custom RegionID to be between 900 and 999.", file=sys.stderr)
        return 1

    if args.cert_fingerprint:
        cert_name = normalize_cert_name(args.cert_fingerprint)
    elif args.cert_file:
        cert_name = f"sha256-raw:{fingerprint_from_cert_file(args.cert_file)}"
    else:
        cert_name = f"sha256-raw:{fetch_live_fingerprint(args.ip, args.port)}"

    node_name = args.node_name or f"{args.region_id}a"

    derp_map = {
        "derpMap": {
            "OmitDefaultRegions": bool(args.omit_default_regions),
            "Regions": {
                str(args.region_id): {
                    "RegionID": args.region_id,
                    "RegionCode": args.region_code,
                    "RegionName": args.region_name,
                    "Nodes": [
                        {
                            "Name": node_name,
                            "RegionID": args.region_id,
                            "HostName": args.ip,
                            "IPv4": args.ip,
                            "DERPPort": args.port,
                            "STUNPort": args.stun_port,
                            "CertName": cert_name,
                        }
                    ],
                }
            },
        }
    }

    print("=== Tailscale Access Controls (derpMap) ===")
    print("Paste the \"derpMap\" key into top-level JSON at https://login.tailscale.com/admin/acls/file:\n")
    formatted = json.dumps(derp_map, indent=2, ensure_ascii=False)
    # Strip outer { } so user can paste cleanly into existing top-level JSON object
    inner = "\n".join(formatted.splitlines()[1:-1])
    print(inner + ",\n")

    print("=== Client Proxy DIRECT Rules (Clash / Mihomo / Shadowrocket / Surge) ===")
    print(f"- DOMAIN-SUFFIX,ts.net,DIRECT")
    print(f"- IP-CIDR,{args.ip}/32,DIRECT,no-resolve")
    print(f"- IP-CIDR,100.64.0.0/10,DIRECT,no-resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
