#!/usr/bin/env bash
# Tests for the project hooks. Run from the repo root: bash .claude/hooks/test_hooks.sh
set -u
cd "$(dirname "$0")/../.."
export CLAUDE_PROJECT_DIR="$PWD"
pass=0; fail=0

expect() { # expect <exit-code> <description> <hook> <json>
  local want=$1 desc=$2 hook=$3 json=$4 got
  echo "$json" | python3 ".claude/hooks/$hook" >/dev/null 2>&1; got=$?
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS  $desc";
  else fail=$((fail+1)); echo "FAIL  $desc (wanted exit $want, got $got)"; fi
}

P=protect_raw.py
expect 2 "block Write to data/raw"            $P '{"tool_name":"Write","tool_input":{"file_path":"data/raw/x.csv"}}'
expect 2 "block Edit to data/evidence (abs)"  $P "{\"tool_name\":\"Edit\",\"tool_input\":{\"file_path\":\"$PWD/data/evidence/a.pdf\"}}"
expect 2 "block path traversal into raw"      $P '{"tool_name":"Write","tool_input":{"file_path":"data/processed/../raw/x.csv"}}'
expect 0 "allow Write to data/processed"      $P '{"tool_name":"Write","tool_input":{"file_path":"data/processed/x.csv"}}'
expect 0 "allow Write to data/rawish"         $P '{"tool_name":"Write","tool_input":{"file_path":"data/rawish/x.csv"}}'
expect 2 "block rm in data/raw"               $P '{"tool_name":"Bash","tool_input":{"command":"rm data/raw/x.csv"}}'
expect 2 "block sed -i in data/evidence"      $P '{"tool_name":"Bash","tool_input":{"command":"sed -i s/a/b/ data/evidence/x.txt"}}'
expect 2 "block redirect into data/raw"       $P '{"tool_name":"Bash","tool_input":{"command":"echo hi > data/raw/x.csv"}}'
expect 0 "allow reading data/raw"             $P '{"tool_name":"Bash","tool_input":{"command":"head -5 data/raw/x.csv"}}'
expect 0 "allow ls data/raw with redirect out" $P '{"tool_name":"Bash","tool_input":{"command":"ls data/raw > /tmp/list.txt"}}'
expect 0 "allow scraper writing to data/raw"  $P '{"tool_name":"Bash","tool_input":{"command":"python3 scrapers/acecqa.py --out data/raw/acecqa"}}'
expect 0 "ignore unrelated tool"              $P '{"tool_name":"Read","tool_input":{"file_path":"data/raw/x.csv"}}'

V=post_edit.py
expect 0 "valid ledger passes"                $V '{"tool_name":"Write","tool_input":{"file_path":"data/gap-ledger.json"}}'
tmp=$(mktemp -d); mkdir -p "$tmp/data" "$tmp/.claude/hooks"
cp .claude/hooks/validate_ledger.py "$tmp/.claude/hooks/"
echo '{"last_updated":"2026-10-28","gaps":[{"id":"GAP-1","status":"validated","evidence":[]}]}' > "$tmp/data/gap-ledger.json"
CLAUDE_PROJECT_DIR="$tmp" expect 2 "invalid ledger is rejected" $V '{"tool_name":"Write","tool_input":{"file_path":"data/gap-ledger.json"}}'
rm -rf "$tmp"

# hard-stops.sh: the hard stops from CLAUDE.md "Operating mode". Only these are blocked.
hs() { # hs <exit-code> <description> <command>
  local want=$1 desc=$2 got json
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","cwd":sys.argv[2],"tool_input":{"command":sys.argv[1]}}))' "$3" "${4:-$PWD}")
  echo "$json" | bash .claude/hooks/hard-stops.sh >/dev/null 2>&1; got=$?
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS  $desc";
  else fail=$((fail+1)); echo "FAIL  $desc (wanted exit $want, got $got)"; fi
}
onmain=$(mktemp -d); git -C "$onmain" init -q -b main
onbranch=$(mktemp -d); git -C "$onbranch" init -q -b fix-typo

hs 2 "block production pages deploy"          'npx wrangler pages deploy out --project-name transparencyincare --branch main'
hs 2 "block pages deploy from main, no flag"  'wrangler pages deploy out --project-name transparencyincare' "$onmain"
hs 0 "allow preview pages deploy"             'npx wrangler pages deploy out --project-name transparencyincare --branch preview-fix'
hs 0 "allow pages deploy from a branch"       'wrangler pages deploy out --project-name transparencyincare' "$onbranch"
hs 2 "block gh repo edit visibility"          'gh repo edit --visibility public --accept-visibility-change-consequences'
hs 2 "block gh repo create --public"          'gh repo create new-thing --public'
hs 2 "block gh api making a repo public"      'gh api -X PATCH repos/o/r -F private=false'
hs 0 "allow gh repo create --private"         'gh repo create new-thing --private'
hs 0 "allow gh repo edit description"         'gh repo edit --description "Public records"'
hs 2 "block git push --force"                 'git push --force origin fix-typo'
hs 2 "block git push -f"                      'git push -f'
hs 2 "block git push --force-with-lease"      'git push --force-with-lease origin fix-typo'
hs 2 "block forced refspec"                   'git push origin +fix-typo'
hs 2 "block push -f inside bash -c"           'bash -c "git push -f origin fix-typo"'
hs 2 "block git filter-repo"                  'git filter-repo --path data --invert-paths'
hs 2 "block git filter-branch"                'git filter-branch --tree-filter "rm -f x" HEAD'
hs 2 "block push to main"                     'git push origin main'
hs 2 "block push HEAD:main"                   'git add -A && git commit -m x && git push origin HEAD:main'
hs 2 "block bare push while on main"          'git push' "$onmain"
hs 2 "block push -u origin HEAD on main"      'git push -u origin HEAD' "$onmain"
hs 0 "allow bare push on a branch"            'git push' "$onbranch"
hs 0 "allow push to a branch"                 'git push -u origin fix-typo'
hs 0 "allow push main:branch (dest is branch)" 'git push origin main:backup-of-main'
hs 0 "allow git stash push"                   'git stash push -m wip' "$onmain"
hs 0 "allow commit message naming a stop"     'git commit -m "docs: never run git push --force or push to main"'
hs 0 "allow heredoc text naming a stop"       "$(printf 'gh pr create --body "$(cat <<EOF\ngit push --force origin main\nEOF\n)"')"
hs 0 "allow gh pr merge"                      'gh pr merge 26 --squash'
hs 0 "allow merge through the API"            'gh api -X PUT repos/o/r/pulls/26/merge -f merge_method=squash'
hs 0 "allow tests"                            '.venv/bin/python -m pytest -q'
hs 0 "allow git commit"                       'git commit -am "fix"'
hs 2 "block wrangler dns change"              'wrangler dns records create example.org --type A'
hs 2 "block wrangler email routing change"    'npx wrangler email routing rules create example.org'
hs 2 "block Cloudflare API DNS write"         'curl -X POST https://api.cloudflare.com/client/v4/zones/z/dns_records -d @r.json'
hs 2 "block Cloudflare API email routing"     'curl -X PUT https://api.cloudflare.com/client/v4/zones/z/email/routing/rules/1 --data @r.json'
hs 0 "allow reading DNS records"              'curl -s https://api.cloudflare.com/client/v4/zones/z/dns_records'
hs 0 "allow wrangler pages project list"      'wrangler pages project list'
hs 0 "allow curl of the live site"            'curl -s https://transparencyincare.org/data/meta.json'
rm -rf "$onmain" "$onbranch"

echo; echo "$pass passed, $fail failed"
[ "$fail" = 0 ]
