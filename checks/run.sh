#!/usr/bin/env bash
# Tree scope measures all of HEAD for complexity. File size compares against BASE when a base commit exists.
set -uo pipefail

# complexity runs the repository's own lint plugins while this script waits for it, and they could read this
# process's environment. So the script restarts without GH_TOKEN and leaves it on a pipe for complexity to read.
if [ "${1:-}" != --token-on-stdin ]; then
  exec env -u GH_TOKEN bash "$0" --token-on-stdin < <(printf '%s\n' "${GH_TOKEN:-}")
fi

run_check() {
  if [ "$1" = complexity ]; then
    (read -r GH_TOKEN && export GH_TOKEN && exec bash "$actions/$1/run.sh" </dev/null)
  else
    bash "$actions/$1/run.sh" </dev/null
  fi
}

scope="${SCOPE-diff}"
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
  if run_check "$check"; then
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
