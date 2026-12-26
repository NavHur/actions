#!/usr/bin/env bash
# Fails unless $TAG, on $GITHUB_SHA, is PREFIX and VERSION together and its commit is on main.
# Usage: verify_tag.sh PREFIX VERSION SOURCE, where SOURCE is the file VERSION comes from.
set -euo pipefail

prefix="$1" version="$2" source="$3"
if [[ "$TAG" != "$prefix$version" ]]; then
  echo "::error::$TAG does not match $source's version $version"
  exit 1
fi
if ! git merge-base --is-ancestor "$GITHUB_SHA" origin/main; then
  echo "::error::$TAG points to $GITHUB_SHA, which is not on main"
  exit 1
fi
