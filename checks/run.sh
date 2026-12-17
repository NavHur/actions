#!/usr/bin/env bash
# Runs both checks' bodies so one job reports each failure; either failure fails the job.
# SCOPE `diff` (the default) checks what changed since BASE; `tree` measures every tracked file's
# complexity, with or without a base, while file-size still compares against BASE.
set -uo pipefail

scope="${SCOPE:-diff}"
case "$scope" in
  diff | tree) ;;
  *)
    echo "::error title=checks::unknown scope '$scope'; use diff or tree"
    exit 1
    ;;
esac

checks="file-size complexity"
if [ -z "${BASE:-}" ] || [ "$BASE" = 0000000000000000000000000000000000000000 ]; then
  if [ "$scope" = diff ]; then
    echo "checks: this event has no base commit (a new branch or a manual run); nothing to compare"
    exit 0
  fi
  echo "checks: this event has no base commit (a new branch or a manual run); file-size has nothing to compare"
  checks=complexity
fi

actions="$(cd "$(dirname "$0")/.." && pwd)"
export SCOPE="$scope"
failed=""
for check in $checks; do
  echo "── $check"
  if bash "$actions/$check/run.sh"; then
    echo "$check: passed"
  else
    echo "::error title=$check::$check failed; its output is above"
    failed="$failed $check"
  fi
done

if [ -n "$failed" ]; then
  echo "checks: failed:$failed"
  exit 1
fi
