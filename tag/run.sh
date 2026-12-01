#!/usr/bin/env bash
set -euo pipefail

head_tags=$(git tag --points-at HEAD --list 'v[0-9]*')
if [ -n "$head_tags" ]; then
  echo "HEAD is already tagged: $head_tags"
  exit 0
fi

# Select the highest stable version without closing the tag listing early.
latest=$(git tag --list 'v[0-9]*' --sort=-v:refname |
  awk '/^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/ && !found { print; found=1 }')
if [ -z "$latest" ]; then
  echo "::error::no vX.Y.Z tag to bump; tag the first version by hand"
  exit 1
fi

if ! git merge-base --is-ancestor "refs/tags/$latest" HEAD; then
  echo "::error::cannot establish $latest as an ancestor of HEAD; refusing to tag a stale or divergent commit"
  exit 1
fi

IFS=. read -r major minor patch <<<"${latest#v}"
next="v${major}.${minor}.$((patch + 1))"
head=$(git rev-parse HEAD)
git tag "$next" "$head"
git push origin "refs/tags/$next"
echo "Tagged $head as $next (after $latest)"
