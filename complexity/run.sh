#!/usr/bin/env bash
# The complexity action's body: install the pinned analyzers into a scratch HOME (a self-hosted runner's
# own ~/.local/bin stays untouched) and run the ratchet against BASE.
set -euo pipefail

if [ -z "${BASE:-}" ] || [ "$BASE" = 0000000000000000000000000000000000000000 ]; then
  echo "complexity: this event has no base commit (a new branch or a manual run); nothing to compare"
  exit 0
fi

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
# measure_js.py loads the cognitive-complexity rule from beside its scripts; oxlint-rules/ holds the rule.
mkdir -p "$skill/scripts/oxlint-plugin"
cp "$here/../oxlint-rules/pbp.mjs" "$skill/scripts/oxlint-plugin/pbp.mjs"
if git diff --name-only "$BASE" HEAD | grep -qE '\.(js|jsx|ts|tsx|mjs|cjs|mts|cts|svelte|vue|astro)$'; then
  python3 "$here/oxlint.py" "$skill"
fi

# host-check queues local validation on Pedro's hosts; a CI job is already scheduled by its runner.
HOST_CHECK_ACTIVE=1 python3 "$skill/scripts/measure_complexity.py" "$BASE" HEAD --check --over-only
