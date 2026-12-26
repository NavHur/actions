#!/usr/bin/env bash
# Install analyzers under a scratch HOME to protect self-hosted runners.
set -euo pipefail

# git and the repository's lint plugins run under this script and could read GH_TOKEN from its environment.
# So it restarts without it, and only the download gets it back.
if [ "${1:-}" != --token-on-stdin ]; then
  exec env -u GH_TOKEN bash "$0" --token-on-stdin < <(printf '%s\n' "${GH_TOKEN:-}")
fi
unset download_token # an inherited variable of this name would stay exported
IFS= read -r download_token

scope="${SCOPE-diff}"
case "$scope" in
  diff)
    if [ -z "${BASE:-}" ] || [ "$BASE" = 0000000000000000000000000000000000000000 ]; then
      echo "complexity: this event has no base commit (a new branch or a manual run); nothing to compare"
      exit 0
    fi
    base="$BASE"
    measured_files() { git diff --name-only --diff-filter=d -z "$BASE" HEAD; }
    ;;
  tree)
    # measure_complexity.py's EMPTY compares HEAD with the empty tree, so every tracked file counts as changed.
    base=EMPTY
    measured_files() { git ls-tree -r --name-only -z HEAD; }
    ;;
  *)
    echo "::error title=complexity::unknown scope '$scope'; use diff or tree"
    exit 1
    ;;
esac

here="$(cd "$(dirname "$0")" && pwd)"
scratch="${RUNNER_TEMP:-$(mktemp -d)}/complexity"
rm -rf "$scratch"
mkdir -p "$scratch/home"
measured_files >"$scratch/files"

GH_TOKEN="$download_token" HOME="$scratch/home" python3 "$here/binaries.py" "$here/binaries.json" "$scratch/backup" --apply
export PBP_COMPLEXITY="$scratch/home/.local/bin/pbp-complexity"
export PBP_GODOT_GUARD="$scratch/home/.local/bin/godot-guard"

# The skill's own oxlint, which scores every JS and TS file, whatever the repository installs. It installs
# into a scratch copy, so the action's directory (shared by a self-hosted runner's jobs) stays clean.
skill="$scratch/skill"
cp -R "$here/skill" "$skill"
export PBP_OXLINT_PLUGIN="$here/../oxlint-rules/pbp.mjs"
if grep -zqE '\.(js|jsx|ts|tsx|mjs|cjs|mts|cts|svelte|vue|astro)$' "$scratch/files"; then
  python3 "$here/oxlint.py" "$skill"
else
  status=$?
  [ "$status" -eq 1 ] || exit "$status"
fi

# host-check queues local validation on Pedro's hosts; a CI job is already scheduled by its runner.
exec env HOST_CHECK_ACTIVE=1 bash "$here/../checks/plain_output.sh" \
  python3 "$skill/scripts/measure_complexity.py" "$base" HEAD --check --over-only
