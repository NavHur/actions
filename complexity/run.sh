#!/usr/bin/env bash
# The complexity action's body: install the pinned analyzers into a scratch HOME (a self-hosted runner's
# own ~/.local/bin stays untouched) and measure HEAD. SCOPE picks what is measured: `diff` (the default)
# runs the ratchet against BASE; `tree` measures every tracked file and needs no BASE.
set -euo pipefail

scope="${SCOPE:-diff}"
case "$scope" in
  diff)
    if [ -z "${BASE:-}" ] || [ "$BASE" = 0000000000000000000000000000000000000000 ]; then
      echo "complexity: this event has no base commit (a new branch or a manual run); nothing to compare"
      exit 0
    fi
    base="$BASE"
    measured_files() { git diff --name-only "$BASE" HEAD; }
    ;;
  tree)
    # measure_complexity.py's EMPTY compares HEAD with the empty tree, so every tracked file counts as changed.
    base=EMPTY
    measured_files() { git ls-files; }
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

HOME="$scratch/home" python3 "$here/binaries.py" "$here/binaries.json" "$scratch/backup" --apply
export PBP_COMPLEXITY="$scratch/home/.local/bin/pbp-complexity"
export PBP_GODOT_GUARD="$scratch/home/.local/bin/godot-guard"

# The skill's own oxlint, for JS and TS files whose repository has none installed in this job. It installs
# into a scratch copy, so the action's directory (shared by a self-hosted runner's jobs) stays clean.
skill="$scratch/skill"
cp -R "$here/skill" "$skill"
export PBP_OXLINT_PLUGIN="$here/../oxlint-rules/pbp.mjs"
# grep reads a process substitution, so its early exit cannot fail the listing under pipefail.
if grep -qE '\.(js|jsx|ts|tsx|mjs|cjs|mts|cts|svelte|vue|astro)$' < <(measured_files); then
  python3 "$here/oxlint.py" "$skill"
fi

# host-check queues local validation on Pedro's hosts; a CI job is already scheduled by its runner.
HOST_CHECK_ACTIVE=1 python3 "$skill/scripts/measure_complexity.py" "$base" HEAD --check --over-only
