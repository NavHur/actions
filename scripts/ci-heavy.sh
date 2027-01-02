#!/usr/bin/env bash
# Everything the Test workflow runs, from a fresh full clone. buildbox runs it when main has changed, under
# host-check, and sets CI_HEAVY_BASE to the last commit that passed. Exits 0 only if every step passed.
set -euo pipefail
cd "$(dirname "$0")/.."
workflow=.github/workflows/test.yml

if [ "$(git rev-parse --is-shallow-repository)" != false ]; then
  echo "ci-heavy: needs a full clone, to compare with an earlier commit" >&2
  exit 1
fi

# The workflow holds the pins, so this run and the hosted one use the same versions.
# Jobs may repeat a pin; different values for one pin fail.
pin() {
  local value
  value=$(sed -nE "s/^[^#]*$1.*/\1/p" "$workflow" | sort -u)
  if [ -z "$value" ] || [[ $value == *$'\n'* ]]; then
    echo "ci-heavy: cannot read one version from $workflow with: $1" >&2
    return 1
  fi
  echo "$value"
}
python=$(pin 'python-version: "([0-9.]+)"')
ruff=$(pin '(ruff==[0-9.]+)')
ty=$(pin '(ty==[0-9.]+)')
pyyaml=$(pin '(pyyaml==[0-9.]+)')
pnpm=$(pin ' version: ([0-9.]+)')

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

uv venv --quiet --python "$python" "$scratch/venv"
uv pip install --quiet --python "$scratch/venv" "$ruff" "$ty" "$pyyaml"
export VIRTUAL_ENV="$scratch/venv" PATH="$scratch/venv/bin:$PATH"
(cd oxlint-rules/max-props && npx --yes "pnpm@$pnpm" install --frozen-lockfile)

# The scorer installs under a scratch HOME, where gh would not find its sign-in.
export GH_CONFIG_DIR="${GH_CONFIG_DIR:-$HOME/.config/gh}"
HOME="$scratch/scorer" python3 complexity/binaries.py complexity/binaries.json "$scratch/backup" --apply

first_commit=$(git rev-list --max-parents=0 HEAD | tail -n 1)
export SCORER="$scratch/scorer/.local/bin/pbp-complexity" CHECKS_BASE="${CI_HEAVY_BASE:-$first_commit}"
export CHECKS_TEMP="$scratch/checks"
# Every lane finishes even when one fails. Only `make test` uses the released scorer; parity tests the one it builds.
COMMANDS='gate=ruff format --check . && make lint typecheck
checks=BASE="$CHECKS_BASE" SCOPE=diff RUNNER_TEMP="$CHECKS_TEMP" bash checks/run.sh
test=PBP_COMPLEXITY="$SCORER" make -k -j3 test
scorer=make -k rust parity
rules=make -k max-props plugin-typecheck rules' bash run-parallel/run.sh
echo 'ci-heavy: passed'
