#!/usr/bin/env bash
# Runs each `name=command` line of $COMMANDS in its own subshell, all at once, and waits for every lane.
# Each lane's output is printed in a log group; a failing lane gets an error annotation. Exits 1 when any lane
# failed, 2 when $COMMANDS is malformed or empty.
set -uo pipefail

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

names=()
commands=()
while IFS= read -r line || [[ -n $line ]]; do
  trimmed="${line#"${line%%[![:space:]]*}"}"
  [[ -z $trimmed || $trimmed == \#* ]] && continue
  if [[ $trimmed != *=* || -z ${trimmed%%=*} ]]; then
    echo "::error title=run-parallel::malformed line, expected name=command: $trimmed"
    exit 2
  fi
  names+=("${trimmed%%=*}")
  commands+=("${trimmed#*=}")
done <<<"${COMMANDS:-}"

if ((${#names[@]} == 0)); then
  echo "::error title=run-parallel::no commands given"
  exit 2
fi

for i in "${!names[@]}"; do
  (
    start=$SECONDS
    bash -c "${commands[$i]}" >"$scratch/$i.log" 2>&1
    status=$?
    echo "$status $((SECONDS - start))" >"$scratch/$i.status"
  ) &
done
wait

failed=0
for i in "${!names[@]}"; do
  read -r status elapsed <"$scratch/$i.status"
  echo "::group::${names[$i]} (exit $status, ${elapsed}s)"
  cat "$scratch/$i.log"
  echo "::endgroup::"
  if ((status != 0)); then
    echo "::error title=${names[$i]} failed::exit $status; expand its group above for the output"
    failed=1
  fi
done
exit "$failed"
