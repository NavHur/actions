#!/usr/bin/env bash
# Runs a command whose output names files, with workflow commands turned off: a file name may hold a newline and `::`.
set -uo pipefail

exec 2>&1
if ! resume="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')" || [[ ! $resume =~ ^[0-9a-f]{32}$ ]]; then
  echo "::error title=plain-output::could not generate the marker that turns workflow commands back on"
  exit 1
fi
echo "::stop-commands::$resume"
"$@"
status=$?
# On a line of its own even after a command that died partway through one.
printf '\n::%s::\n' "$resume"
exit "$status"
