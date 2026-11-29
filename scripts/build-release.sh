#!/usr/bin/env bash
# Builds dist/HostSwap-<version>-windows-amd64.zip containing hostswap.exe,
# frpc.exe (checksum-verified against frp's published checksums) and the README.
# Usage: scripts/build-release.sh [version]
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-0.1.0}"
FRP_VERSION="0.72.0"
OUT="dist/HostSwap"
ZIP="dist/HostSwap-${VERSION}-windows-amd64.zip"
CACHE="dist/.cache"

command -v go >/dev/null || export PATH="$HOME/.local/go/bin:$PATH"
rm -rf "$OUT" "$ZIP"
mkdir -p "$OUT" "$CACHE"

echo "==> tests"
go test ./...

echo "==> hostswap.exe ${VERSION}"
# -H windowsgui: no console window (HostSwap lives in your browser; quit it from there).
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath \
  -ldflags "-H windowsgui -s -w -X main.version=${VERSION}" -o "$OUT/hostswap.exe" .

echo "==> frpc.exe ${FRP_VERSION}"
FRP_ZIP="frp_${FRP_VERSION}_windows_amd64.zip"
BASE="https://github.com/fatedier/frp/releases/download/v${FRP_VERSION}"
[ -f "$CACHE/$FRP_ZIP" ] || curl -fsSL -o "$CACHE/$FRP_ZIP" "$BASE/$FRP_ZIP"
curl -fsSL -o "$CACHE/frp_sums.txt" "$BASE/frp_sha256_checksums.txt"
WANT="$(grep " ${FRP_ZIP}\$" "$CACHE/frp_sums.txt" | cut -d' ' -f1)"
GOT="$(sha256sum "$CACHE/$FRP_ZIP" | cut -d' ' -f1)"
if [ -z "$WANT" ] || [ "$WANT" != "$GOT" ]; then
  echo "frp checksum mismatch (want '$WANT', got '$GOT')" >&2
  exit 1
fi
python3 - "$CACHE/$FRP_ZIP" "$OUT" "$FRP_VERSION" <<'EOF'
import sys, zipfile, shutil, os
src, out, ver = sys.argv[1:]
with zipfile.ZipFile(src) as z:
    for name in (f"frp_{ver}_windows_amd64/frpc.exe", f"frp_{ver}_windows_amd64/LICENSE"):
        target = os.path.join(out, "frpc.exe" if name.endswith(".exe") else "frp-LICENSE.txt")
        with z.open(name) as s, open(target, "wb") as d:
            shutil.copyfileobj(s, d)
EOF

cp README.md "$OUT/README.md"
mkdir -p "$OUT/relay" && cp relay/* "$OUT/relay/"
(cd dist && python3 -c "import shutil; shutil.make_archive('HostSwap-${VERSION}-windows-amd64', 'zip', '.', 'HostSwap')")
echo "==> $ZIP"
ls -la "$OUT"
