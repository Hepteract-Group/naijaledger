#!/usr/bin/env bash
# Fails if any non-merge commit in BASE..HEAD lacks a Signed-off-by trailer whose
# email matches the commit's author or committer email (the DCO app's rule).
set -euo pipefail

base="${1:?usage: dco-check.sh <base-sha> <head-sha>}"
head="${2:?usage: dco-check.sh <base-sha> <head-sha>}"

failed=0
while IFS= read -r sha; do
  [ -z "$sha" ] && continue
  author_email="$(git log -1 --format='%ae' "$sha")"
  committer_email="$(git log -1 --format='%ce' "$sha")"
  signoffs="$(git log -1 --format='%(trailers:key=Signed-off-by,valueonly)' "$sha")"

  signed=0
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    email="${line##*<}"
    email="${email%%>*}"
    if [ "$email" = "$author_email" ] || [ "$email" = "$committer_email" ]; then
      signed=1
    fi
  done <<< "$signoffs"

  if [ "$signed" -eq 0 ]; then
    echo "::error::Commit ${sha:0:12} has no matching Signed-off-by (author: $author_email)."
    failed=1
  fi
done < <(git rev-list --no-merges "$base..$head")

if [ "$failed" -ne 0 ]; then
  echo "Sign off with 'git commit -s', or add it to existing commits with 'git rebase --signoff'."
  echo "See CONTRIBUTING.md#licensing-and-sign-off."
  exit 1
fi
echo "All commits are signed off."
