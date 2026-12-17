#!/usr/bin/env python3
"""Verify a self-hosted Tailscale DERP node over both TCP (HTTPS) and UDP (STUN).

Zero third-party dependencies (Python 3 standard library only):
  1. Direct TCP TLS probe to https://<ip>:<port>/generate_204 (bypasses HTTP proxy)
     - Verifies HTTP 204 response
     - Measures total round-trip latency
     - Extracts exact `sha256-raw:<64-hex>` certificate fingerprint for Tailscale `derpMap`
  2. Direct UDP STUN Binding Request to <ip>:<stun-port> with RFC 5389 FINGERPRINT CRC32
     - Verifies STUN response and measures RTT
     - Decodes XOR-MAPPED-ADDRESS when present
"""

import argparse
import hashlib
import socket
import ssl
import struct
import sys
import time
import os
import zlib

STUN_MAGIC_COOKIE = 0x2112A442


def probe_tcp_derp(ip: str, port: int, timeout: float) -> tuple[bool, dict]:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    t0 = time.monotonic()
    with socket.create_connection((ip, port), timeout=timeout) as raw_sock:
        with ctx.wrap_socket(raw_sock, server_hostname=ip) as tls_sock:
            cert_der = tls_sock.getpeercert(binary_form=True)
            fingerprint = hashlib.sha256(cert_der).hexdigest() if cert_der else ""
            req = (
                f"GET /generate_204 HTTP/1.1\r\n"
                f"Host: {ip}:{port}\r\n"
                f"User-Agent: setup-tailscale-derp-verify/1.0\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii")
            tls_sock.sendall(req)
            resp = tls_sock.recv(1024).decode("iso-8859-1", errors="replace")
    elapsed_ms = (time.monotonic() - t0) * 1000.0

    status_line = resp.splitlines()[0].strip() if resp else ""
    parts = status_line.split()
    status_code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    ok = status_code == 204
    return ok, {
        "status_code": status_code,
        "status_line": status_line,
        "rtt_ms": elapsed_ms,
        "cert_name": f"sha256-raw:{fingerprint}" if fingerprint else "",
    }


def parse_xor_mapped_address(payload: bytes) -> str | None:
    if len(payload) < 20:
        return None
    msg_len = struct.unpack("!H", payload[2:4])[0]
    offset = 20
    end = min(len(payload), 20 + msg_len)
    while offset + 4 <= end:
        attr_type, attr_len = struct.unpack("!HH", payload[offset : offset + 4])
        val = payload[offset + 4 : offset + 4 + attr_len]
        if attr_type == 0x0020 and len(val) >= 8:  # XOR-MAPPED-ADDRESS
            family = val[1]
            xport = struct.unpack("!H", val[2:4])[0] ^ (STUN_MAGIC_COOKIE >> 16)
            if family == 0x01:  # IPv4
                xaddr = struct.unpack("!I", val[4:8])[0] ^ STUN_MAGIC_COOKIE
                ip_str = socket.inet_ntoa(struct.pack("!I", xaddr))
                return f"{ip_str}:{xport}"
        padded = (attr_len + 3) & ~3
        offset += 4 + padded
    return None


def probe_udp_stun(ip: str, stun_port: int, timeout: float) -> tuple[bool, dict]:
    txid = os.urandom(12)
    attr_sw = struct.pack("!HH", 0x8022, 8) + b"tailnode"
    # Length covers SOFTWARE (12 bytes) + FINGERPRINT (8 bytes) = 20 bytes
    header = struct.pack("!HHI", 0x0001, len(attr_sw) + 8, STUN_MAGIC_COOKIE) + txid + attr_sw
    fp_val = (zlib.crc32(header) ^ 0x5354554E) & 0xFFFFFFFF
    packet = header + struct.pack("!HHI", 0x8028, 4, fp_val)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        t0 = time.monotonic()
        sock.sendto(packet, (ip, stun_port))
        resp, addr = sock.recvfrom(1024)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
    finally:
        sock.close()

    if len(resp) < 20:
        return False, {"error": f"Truncated STUN response ({len(resp)} bytes)"}
    msg_type, _, cookie = struct.unpack("!HHI", resp[:8])
    resp_txid = resp[8:20]
    ok = (msg_type == 0x0101) and (cookie == STUN_MAGIC_COOKIE) and (resp_txid == txid)
    return ok, {
        "from": f"{addr[0]}:{addr[1]}",
        "rtt_ms": elapsed_ms,
        "mapped": parse_xor_mapped_address(resp),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify self-hosted Tailscale DERP TCP & UDP STUN reachability.")
    parser.add_argument("--ip", required=True, help="Public IPv4 address of the DERP server")
    parser.add_argument("--port", type=int, default=33445, help="DERP HTTPS TCP port (default: 33445)")
    parser.add_argument("--stun-port", type=int, default=3478, help="DERP STUN UDP port (default: 3478)")
    parser.add_argument("--timeout", type=float, default=5.0, help="Probe timeout in seconds (default: 5.0)")
    args = parser.parse_args()

    all_ok = True

    try:
        tcp_ok, tcp_info = probe_tcp_derp(args.ip, args.port, args.timeout)
        if tcp_ok:
            print(f"[OK]   TCP DERP  https://{args.ip}:{args.port}/generate_204 -> HTTP {tcp_info['status_code']} ({tcp_info['rtt_ms']:.1f}ms)")
            if tcp_info["cert_name"]:
                print(f"       CertName: {tcp_info['cert_name']}")
        else:
            all_ok = False
            print(f"[FAIL] TCP DERP  https://{args.ip}:{args.port}/generate_204 -> {tcp_info['status_line'] or 'no status'}")
    except Exception as exc:
        all_ok = False
        print(f"[FAIL] TCP DERP  https://{args.ip}:{args.port}/generate_204 -> {exc}")

    try:
        udp_ok, udp_info = probe_udp_stun(args.ip, args.stun_port, args.timeout)
        if udp_ok:
            mapped_note = f", mapped={udp_info['mapped']}" if udp_info.get("mapped") else ""
            print(f"[OK]   UDP STUN  {args.ip}:{args.stun_port} -> rtt={udp_info['rtt_ms']:.1f}ms{mapped_note}")
        else:
            all_ok = False
            print(f"[FAIL] UDP STUN  {args.ip}:{args.stun_port} -> {udp_info.get('error', 'invalid STUN response')}")
    except Exception as exc:
        all_ok = False
        print(f"[FAIL] UDP STUN  {args.ip}:{args.stun_port} -> {exc}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
