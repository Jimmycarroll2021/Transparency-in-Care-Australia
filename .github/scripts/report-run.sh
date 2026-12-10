#!/usr/bin/env bash
# Keep one open issue per failing scheduled job.
#
#   report-run.sh failed   open the issue, or add a comment to the one already open
#   report-run.sh ok       close the open issue, if there is one
#   report-run.sh status   print "open" if the issue is open, otherwise "none"
#
# A job that fails every day therefore adds a comment a day to one issue, not an issue a day, and
# an open issue always means the job is failing now.
# Needs GH_TOKEN, REPO (owner/name), TITLE (the issue title, fixed per job) and RUN_URL.
set -euo pipefail
mode=${1:?usage: report-run.sh failed|ok|status}
: "${REPO:?}" "${TITLE:?}" "${RUN_URL:?}"
today=$(date -u +%Y-%m-%d)

issues=$(gh api --paginate "repos/$REPO/issues?state=open&per_page=100" \
  --jq '.[] | select(.pull_request == null) | "\(.number)\t\(.title)"')
number=$(awk -F'\t' -v t="$TITLE" '$2 == t && !n {n = $1} END {if (n) print n}' <<< "$issues")

case "$mode" in
  failed)
    if [ -n "$number" ]; then
      gh api "repos/$REPO/issues/$number/comments" \
        -f body="Did not finish again on $today. Run log: $RUN_URL" > /dev/null
      echo "Added a comment to issue #$number."
    else
      gh api "repos/$REPO/issues" -f title="$TITLE" \
        -f body="The scheduled job did not finish on $today. The run log names the step that failed; anything an earlier step pushed stays published. Each later run that does not finish adds a comment here, and the issue is closed by the next run that succeeds. Run log: $RUN_URL" > /dev/null
      echo "Opened an issue."
    fi
    ;;
  ok)
    if [ -n "$number" ]; then
      gh api "repos/$REPO/issues/$number/comments" \
        -f body="The job succeeded on $today. Run log: $RUN_URL" > /dev/null
      gh api -X PATCH "repos/$REPO/issues/$number" -f state=closed > /dev/null
      echo "Closed issue #$number."
    else
      echo "No open issue to close."
    fi
    ;;
  status)
    if [ -n "$number" ]; then echo open; else echo none; fi
    ;;
  *)
    echo "usage: report-run.sh failed|ok|status" >&2
    exit 2
    ;;
esac
