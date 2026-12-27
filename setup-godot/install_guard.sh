#!/usr/bin/env bash
# Install the godot-guard release pinned in complexity/binaries.json into .venv/bin.
set -euo pipefail

# -I keeps a json.py in the checkout from being imported.
pinned=$(python3 -I -c 'import json,sys; e=json.load(open(sys.argv[1]))["binaries"]["godot-guard"]
print(e["tag"][1:], e["sha256"][sys.argv[2]])' "$BINARIES" "$TARGET")
read -r pinned_version expected <<<"$pinned"
asset="godot-guard-$TARGET.tar.gz"
archive="$RUNNER_TEMP/$asset"
curl -sSfL --retry 3 -o "$archive" \
  "https://github.com/NavHur/godot-guard/releases/download/v$pinned_version/$asset"
echo "$expected  $archive" | sha256sum -c -
mkdir -p .venv/bin
tar -xzf "$archive" -C .venv/bin godot-guard
chmod +x .venv/bin/godot-guard
rm "$archive"
