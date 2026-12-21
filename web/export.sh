#!/bin/bash
# web export for ivysly.com: ./web/export.sh NAME [OUTDIR]
# NAME must be new each time (cg472f, cg472g, ...) so browsers never mix builds.
# writes OUTDIR/index.html (touch controls shell) + OUTDIR/NAME.* (the game)
set -euo pipefail
NAME="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${2:-/run/media/sly/LUSCA/Code/ivysly.com/output/static/games/CarpetGallery/web}"
TMP="$(mktemp -d)"
godot --headless --path "$HERE/.." --export-release Web "$TMP/$NAME.html"
python3 - "$TMP/$NAME.html" <<'PY'
import re, sys
p = sys.argv[1]
s = open(p).read()
s = re.sub(r'\s*<link[^>]*rel="(manifest|icon|apple-touch-icon)"[^>]*>', '', s)
s = re.sub(r',?"(serviceWorker|ensureCrossOriginIsolationHeaders)":[^,}]*', '', s)
open(p, 'w').write(s)
PY
rm -f "$TMP"/*.service.worker.js "$TMP"/*.manifest.json "$TMP"/*.offline.html "$TMP"/*x*.png "$TMP"/*.icon.png "$TMP"/*.apple-touch-icon.png
sed "s/__BUILD__/$NAME/" "$HERE/shell.html" > "$TMP/index.html"
mkdir -p "$OUT"
rm -f "$OUT"/*
cp "$TMP"/* "$OUT"/
rm -rf "$TMP"
ls -la "$OUT"
