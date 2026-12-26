#!/usr/bin/env bash
# Runs each `name=command` line of $COMMANDS in its own shell with pipefail, all at once, and waits for every lane.
# Each lane's output is printed in a log group; a failing lane gets an error annotation. Exits 1 when any lane
# failed, 2 when $COMMANDS is malformed or empty.
set -uo pipefail

if ! scratch=$(mktemp -d); then
  echo "::error title=run-parallel::could not create a scratch directory"
  exit 2
fi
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
  if [[ ${trimmed#*=} != *[![:space:]]* ]]; then
    echo "::error title=run-parallel::lane without a command, expected name=command: $trimmed"
    exit 2
  fi
  names+=("${trimmed%%=*}")
  commands+=("${trimmed#*=}")
done <<<"${COMMANDS:-}"

if ((${#names[@]} == 0)); then
  echo "::error title=run-parallel::no commands given"
  exit 2
fi

pids=()
for i in "${!names[@]}"; do
  (
    start=$SECONDS
    bash -o pipefail -c "${commands[$i]}" >"$scratch/$i.log" 2>&1
    status=$?
    echo "$status $((SECONDS - start))" >"$scratch/$i.status"
  ) &
  pids+=("$!")
done

# A lane whose subshell died, or whose status file is missing or garbled, failed: nothing proves it passed.
failed=0
for i in "${!names[@]}"; do
  wait "${pids[$i]}"
  lane_exit=$?
  status=""
  elapsed="?"
  if ((lane_exit != 0)) || ! read -r status elapsed 2>/dev/null <"$scratch/$i.status" ||
    [[ ! $status =~ ^[0-9]+$ || ! $elapsed =~ ^[0-9]+$ ]]; then
    status="unknown, lane exited $lane_exit without a result"
  fi
  echo "::group::${names[$i]} (exit $status, ${elapsed}s)"
  if [[ -f $scratch/$i.log ]]; then
    if cat "$scratch/$i.log" && last_byte=$(tail -c 1 "$scratch/$i.log" | od -An -tu1); then
      [[ -n $last_byte && ${last_byte//[[:space:]]/} != 10 ]] && echo
    else
      status="log read failed"
      echo
    fi
  else
    status="missing log"
    echo "(no log)"
  fi
  echo "::endgroup::"
  if [[ $status != 0 ]]; then
    title=${names[$i]}
    title=${title//%/%25}; title=${title//$'\r'/%0D}; title=${title//$'\n'/%0A}
    title=${title//:/%3A}; title=${title//,/%2C}
    echo "::error title=$title failed::exit $status; expand its group above for the output"
    failed=1
  fi
done
exit "$failed"
