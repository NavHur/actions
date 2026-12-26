#!/usr/bin/env bash
# Runs a command whose output names files, with workflow commands turned off: a file name may hold a newline and `::`.
set -uo pipefail

exec 2>&1
resume="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
echo "::stop-commands::$resume"
"$@"
status=$?
# On a line of its own even after a command that died partway through one.
printf '\n::%s::\n' "$resume"
exit "$status"
