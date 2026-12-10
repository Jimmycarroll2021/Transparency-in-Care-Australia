#!/usr/bin/env bash
# Report which registers the weekly job could not refresh, as one open issue.
#
# OUTCOMES holds NAME=outcome pairs for the register steps (success, failure, cancelled or
# skipped). Anything but success means that register was not refreshed in this run. The
# Commonwealth register has no step, because it is saved from a browser by hand: it is listed once
# its newest saved copy is more than CTH_MAX_AGE_DAYS old.
#
# The issue title names the set of registers. While the same set is affected nothing new is
# posted; when the set changes a new issue is opened and the earlier one closed; when every
# register is refreshed the open issue is closed. An open issue is therefore always current.
# Needs GH_TOKEN, REPO (owner/name), RUN_URL and OUTCOMES. Run from the repository root.
set -euo pipefail
: "${REPO:?}" "${RUN_URL:?}" "${OUTCOMES:?}"
prefix="Registers not refreshed: "
max_age=${CTH_MAX_AGE_DAYS:-35}
today=$(date -u +%Y-%m-%d)

names=()
detail=""
for pair in $OUTCOMES; do
  name=${pair%%=*}
  outcome=${pair#*=}
  case "$outcome" in
    success) ;;
    failure)
      names+=("$name")
      detail+="- $name: the collector could not refresh it. Typical causes are an HTTP 403, a robots.txt refusal, or a page that was not the register and was refused."$'\n'
      ;;
    *)
      names+=("$name")
      detail+="- $name: not attempted in this run (step ${outcome:-not run})."$'\n'
      ;;
  esac
done

newest=$(ls data/raw/cth-ccs-enforcement/ 2> /dev/null | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}T' | sort | tail -n 1 | cut -c1-10 || true)
if [ -n "$newest" ]; then
  age=$((($(date -u +%s) - $(date -u -d "$newest" +%s)) / 86400))
  if [ "$age" -gt "$max_age" ]; then
    names+=("CTH")
    detail+="- CTH: the newest saved copy is $age days old. This register rejects scripts, so save both pages from a browser and run scrapers/parse_cth_ccs_enforcement.py with --current-file and --past-file."$'\n'
  fi
fi

issues=$(gh api --paginate "repos/$REPO/issues?state=open&per_page=100" \
  --jq '.[] | select(.pull_request == null) | "\(.number)\t\(.title)"')

# Close every open register issue whose title is not $1, with the comment $2.
close_others() {
  local number title
  while IFS=$'\t' read -r number title; do
    [ -n "$number" ] || continue
    case "$title" in "$prefix"*) ;; *) continue ;; esac
    [ "$title" = "$1" ] && continue
    gh api "repos/$REPO/issues/$number/comments" -f body="$2" > /dev/null
    gh api -X PATCH "repos/$REPO/issues/$number" -f state=closed > /dev/null
    echo "Closed issue #$number."
  done <<< "$issues"
}

if [ "${#names[@]}" -eq 0 ]; then
  echo "All registers refreshed."
  close_others "" "Every register was refreshed on $today. Run log: $RUN_URL"
  exit 0
fi

list=$(printf '%s, ' "${names[@]}")
list=${list%, }
title="$prefix$list"
echo "$title"
printf '%s' "$detail"

close_others "$title" "The registers not refreshed changed on $today: now $list. Run log: $RUN_URL"
if awk -F'\t' -v t="$title" '$2 == t {found = 1} END {exit !found}' <<< "$issues"; then
  echo "An open issue already reports this set of registers."
else
  body="The weekly job could not refresh these registers on $today:"$'\n\n'"$detail"$'\n'"Each keeps its last good snapshot, and the site shows each register's capture date. An action a regulator has removed since that date may still be shown. The step log gives the reason. This issue stays open while the same registers are affected. It is closed when the set changes or every register is refreshed."$'\n\n'"Run log: $RUN_URL"
  gh api "repos/$REPO/issues" -f title="$title" -f body="$body" > /dev/null
  echo "Opened an issue."
fi
