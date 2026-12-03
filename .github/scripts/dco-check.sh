#!/usr/bin/env bash
# Fails if any non-merge commit in the PR lacks a "Signed-off-by: Name <email>" trailer whose
# email matches the commit's author or committer email (the DCO app's rule).
# Fails closed: an unresolvable range is an error, never a pass.
# The workflow reads this file from the base commit by path; do not move it without a transition.
set -euo pipefail

base="${1:?usage: dco-check.sh <base-sha> <head-sha>}"
head="${2:?usage: dco-check.sh <base-sha> <head-sha>}"

for rev in "$base" "$head"; do
  git cat-file -e "${rev}^{commit}" || { echo "::error::Cannot resolve commit $rev"; exit 1; }
done

# Merge-base as the lower bound, so upstream commits merged into the PR branch are not blamed on it.
lower="$(git merge-base "$base" "$head")"
commits="$(git rev-list --no-merges "$lower..$head")"

failed=0
while IFS= read -r sha; do
  [ -z "$sha" ] && continue
  author_email="$(git log -1 --format='%ae' "$sha")"
  committer_email="$(git log -1 --format='%ce' "$sha")"
  signoffs="$(git log -1 --format='%(trailers:key=Signed-off-by,valueonly)' "$sha")"

  signed=0
  while IFS= read -r line; do
    [[ "$line" =~ ^.+\ \<([^<>]+)\>[[:space:]]*$ ]] || continue
    email="${BASH_REMATCH[1]}"
    if [ "$email" = "$author_email" ] || [ "$email" = "$committer_email" ]; then
      signed=1
    fi
  done <<< "$signoffs"

  if [ "$signed" -eq 0 ]; then
    echo "::error::Commit ${sha:0:12} has no matching Signed-off-by (author: $author_email)."
    failed=1
  fi
done <<< "$commits"

if [ "$failed" -ne 0 ]; then
  echo "Sign off with 'git commit -s', or add it to existing commits with 'git rebase --signoff'."
  echo "See CONTRIBUTING.md#licensing-and-sign-off."
  exit 1
fi
echo "All commits are signed off."
