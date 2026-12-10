#!/usr/bin/env bash
# Bring in main, replay any commit this job made on top of it, and push.
#
# The job stops here, having pushed nothing, when main changed a file this run also changed
# (committed or not). Git would merge edits to different lines of the same file without a
# conflict, and the result would be a file that neither side built, so the file sets are
# compared first. As a second guard, `git pull --rebase --autostash` exits 0 even when putting
# uncommitted changes back conflicts, so that state is checked for and refused too.
set -euo pipefail

refuse() {
  echo "::error::main changed files this run also changed. Nothing was pushed; run the job again."
  [ -n "${1:-}" ] && printf '%s\n' "$1" | head -n 20
  exit 1
}

git fetch --quiet origin main
base=$(git merge-base HEAD FETCH_HEAD)
theirs=$(git diff --name-only "$base" FETCH_HEAD | sort -u)
ours=$({
  git diff --name-only "$base" HEAD
  git diff --name-only HEAD
  git ls-files --others --exclude-standard
} | sort -u)
overlap=$(comm -12 <(printf '%s\n' "$theirs") <(printf '%s\n' "$ours") | sed '/^$/d')
[ -z "$overlap" ] || refuse "$overlap"

git pull --rebase --autostash origin main
if [ -n "$(git ls-files --unmerged)" ] || [ -n "$(git stash list)" ]; then
  refuse ""
fi
git push
