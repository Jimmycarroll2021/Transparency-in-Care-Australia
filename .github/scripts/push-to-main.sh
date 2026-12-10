#!/usr/bin/env bash
# Bring in main, replay any commit this job made on top of it, and push.
#
# The job stops here, having pushed nothing, when main changed a file this run also rewrote.
# `git pull --rebase --autostash` exits 0 even when putting uncommitted changes back conflicts,
# and leaves conflict markers in the files, so that state is checked for and refused.
set -euo pipefail

git pull --rebase --autostash origin main
if [ -n "$(git ls-files --unmerged)" ] || [ -n "$(git stash list)" ]; then
  echo "::error::main changed files this run also rewrote. Nothing was pushed; run the job again."
  exit 1
fi
git push
