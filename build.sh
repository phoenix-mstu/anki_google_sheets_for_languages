#!/usr/bin/env bash
# Build the .ankiaddon zip for AnkiWeb upload.
# Run from inside the addon/ directory.
set -euo pipefail

cd "$(dirname "$0")"

# Strip pyc caches before zipping.
find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find . -name "*.pyc" -delete

OUT="${1:-../sheets_for_languages.ankiaddon}"
rm -f "$OUT"

zip -qr "$OUT" . \
  -x '.git/*' \
  -x '.gitignore' \
  -x 'build.sh' \
  -x 'requirements.txt' \
  -x 'README.md' \
  -x 'LICENSE' \
  -x 'meta.json' \
  -x '*.ankiaddon'

echo "Built: $OUT ($(du -h "$OUT" | cut -f1))"
