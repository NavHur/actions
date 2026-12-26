#!/usr/bin/env bash
# The file-size action's body, which the checks action also runs.
set -euo pipefail

if [ -z "${BASE:-}" ] || [ "$BASE" = 0000000000000000000000000000000000000000 ]; then
  echo "file-size: this event has no base commit (a new branch or a manual run); nothing to compare"
  exit 0
fi

here="$(dirname "$0")"
exec bash "$here/../checks/plain_output.sh" python3 "$here/file_size.py" check --base "$BASE"
