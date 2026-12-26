#!/usr/bin/env bash
# Attaches dist/*.tar.gz and their SHA256SUMS to $TAG's release, which it creates when there is none.
# An asset already published stays: consumers pin its checksum, so a rerun reuses it instead of a rebuild.
set -euo pipefail

tag_sha="$(gh api "repos/$GH_REPO/commits/refs%2Ftags%2F$TAG" --jq .sha)"
if [[ "$tag_sha" != "$GITHUB_SHA" ]]; then
  echo "::error::$TAG now points to $tag_sha, not the built $GITHUB_SHA"
  exit 1
fi
if ! release="$(gh release view "$TAG" --json body,assets)"; then
  gh release create "$TAG" --verify-tag --title "$TAG" --notes ""
  release="$(gh release view "$TAG" --json body,assets)"
fi
assets="$(jq -r '.assets[] | select(.state == "uploaded") | .name' <<< "$release")"
starters="$(jq -r '.assets[] | select(.state == "starter") | .name' <<< "$release")"
notes="$(jq -r '.body' <<< "$release")"
missing=()
for archive in dist/*.tar.gz; do
  if grep -Fxq "${archive##*/}" <<< "$assets"; then
    gh release download "$TAG" --pattern "${archive##*/}" --dir dist --clobber
  else
    missing+=("$archive")
  fi
done
(cd dist && sha256sum *.tar.gz > SHA256SUMS)
if [[ -n "$notes" && "$notes" != "$(cat dist/SHA256SUMS)" ]]; then
  echo "::error::Archives cannot satisfy existing release notes"
  exit 1
fi
if grep -Fxq SHA256SUMS <<< "$assets"; then
  gh release download "$TAG" --pattern SHA256SUMS --output published-sums
  diff -u published-sums dist/SHA256SUMS
fi
# An interrupted upload leaves a "starter" asset that blocks a new upload of the same name.
for file in "${missing[@]}" dist/SHA256SUMS; do
  if grep -Fxq "${file##*/}" <<< "$starters"; then
    gh release delete-asset "$TAG" "${file##*/}" --yes
  fi
done
if (( ${#missing[@]} )); then
  gh release upload "$TAG" "${missing[@]}"
fi
if ! grep -Fxq SHA256SUMS <<< "$assets"; then
  gh release upload "$TAG" dist/SHA256SUMS
fi
if [[ -z "$notes" ]]; then
  gh release edit "$TAG" --notes-file dist/SHA256SUMS
fi
