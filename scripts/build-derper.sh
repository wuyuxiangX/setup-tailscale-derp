#!/usr/bin/env bash
set -euo pipefail

ARCH="amd64"
OUT="/tmp/derper"
GOPROXY_URL="${GOPROXY:-https://goproxy.cn,direct}"
VERSION="latest"

usage() {
  cat <<'EOF'
Cross-compile the official static Tailscale derper binary for Linux.

Usage:
  bash scripts/build-derper.sh [options]

Options:
  --arch <amd64|arm64>   Target Linux CPU architecture (default: amd64)
  --out <path>           Output binary path (default: /tmp/derper)
  --proxy <url>          Go module proxy (default: https://goproxy.cn,direct)
  --version <ver>        tailscale.com/cmd/derper version (default: latest)
  -h, --help             Show this help
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --arch)
      ARCH="$2"
      shift 2
      ;;
    --out)
      OUT="$2"
      shift 2
      ;;
    --proxy)
      GOPROXY_URL="$2"
      shift 2
      ;;
    --version)
      VERSION="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

case "$ARCH" in
  amd64|arm64) ;;
  *)
    echo "Unsupported --arch '$ARCH'. Use 'amd64' or 'arm64'." >&2
    exit 1
    ;;
esac

if ! command -v go >/dev/null 2>&1; then
  echo "ERROR: 'go' is not installed on this machine. Install Go 1.22+ first." >&2
  exit 1
fi

TMP_GOPATH="$(mktemp -d /tmp/derper-build.XXXXXX)"
cleanup() {
  rm -rf "$TMP_GOPATH"
}
trap cleanup EXIT

echo "==> Cross-compiling tailscale.com/cmd/derper@${VERSION} for linux/${ARCH}"
echo "==> GOPROXY=${GOPROXY_URL}"

unset GOBIN
CGO_ENABLED=0 GOOS=linux GOARCH="$ARCH" \
  GOPROXY="$GOPROXY_URL" \
  GOPATH="$TMP_GOPATH" \
  go install "tailscale.com/cmd/derper@${VERSION}"

BUILT_BIN="$TMP_GOPATH/bin/linux_${ARCH}/derper"
if [ ! -f "$BUILT_BIN" ]; then
  # When host OS/arch already matches target (linux/amd64 or linux/arm64), go install writes to bin/derper
  BUILT_BIN="$TMP_GOPATH/bin/derper"
fi

if [ ! -f "$BUILT_BIN" ]; then
  echo "ERROR: Built derper binary not found under $TMP_GOPATH/bin" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"
cp "$BUILT_BIN" "$OUT"
chmod +x "$OUT"

echo "==> Saved static binary: $OUT"
if command -v file >/dev/null 2>&1; then
  file "$OUT"
fi
ls -lh "$OUT"
