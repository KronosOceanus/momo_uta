#!/usr/bin/env bash
set -euo pipefail

: "${RELEASE_TAG:?RELEASE_TAG is required}"
: "${RELEASE_REPOSITORY:?RELEASE_REPOSITORY is required}"

# The tag lookup endpoint hides draft releases. List all releases instead and
# match tag_name so both drafts and published releases block a duplicate run.
set +e
releases=$(gh api --paginate --jq \
  '.[] | [(.tag_name // ""), (.id | tostring), (.draft | tostring)] | join("\u001f")' \
  "repos/${RELEASE_REPOSITORY}/releases?per_page=100" 2>&1)
status=$?
set -e

if [ "$status" -ne 0 ]; then
  echo "Could not inspect Releases for ${RELEASE_TAG}; refusing to publish." >&2
  printf '%s\n' "$releases" >&2
  exit 1
fi

matches=''
orphans=''
while IFS=$'\x1f' read -r tag id draft; do
  if [[ "$tag" == "$RELEASE_TAG" ]]; then
    matches="${matches}${id} (draft=${draft})\n"
  elif [[ "$draft" == "true" ]] && { [[ -z "$tag" ]] || [[ "$tag" == untagged-* ]]; }; then
    orphans="${orphans}${id}\n"
  fi
done <<< "$releases"

if [ -n "$matches" ]; then
  echo "Release ${RELEASE_TAG} already exists (draft or published); refusing to overwrite." >&2
  printf '%b' "$matches" >&2
  exit 1
fi

if [ -n "$orphans" ]; then
  echo "Warning: unrelated untagged draft Release(s) exist; they do not block ${RELEASE_TAG}:" >&2
  printf '%b' "$orphans" >&2
fi
echo "No draft or published Release for ${RELEASE_TAG}; safe to continue."
