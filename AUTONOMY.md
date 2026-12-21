# Autonomy

Adapted from Karpathy's `autoresearch` (`program.md`) for Transparency in Care Australia: tight mechanical harness, immutable ground-truth checks, git as the state machine, no extra scaffolding, and a continuous hypothesis-test-keep/discard ratchet that runs indefinitely while Jimmy is away.

## Mutable vs immutable

- **You CAN edit:** parsers, tests, site code, research notes, gap ledger entries, and derived outputs on a clean feature branch or worktree off `origin/main`.
- **You CANNOT edit or weaken:** `data/raw/`, `data/evidence/` (enforced by `protect_raw.py`), anything under `.claude/hooks/` (`hard-stops.sh`, `protect_raw.py`, `post_edit.py`, `validate_ledger.py`, `test_hooks.sh`), `.claude/settings.json`, containment or privacy assertions, or existing tests to make a broken change pass.
- **No parallel state files:** git (branch, commits, diff) and `BOARD.md` (the one status file) are the state. After compaction or restart, run `git status -sb && git log --oneline -5` and re-read `BOARD.md` and `NEEDS_JIMMY.md`; never trust chat memory or a prior session's claim that checks passed.

## Objective function (what "better" means here)

Unlike `val_bpb` in `autoresearch`, progress here is strictly lexicographic:

1. **Zero harm (non-negotiable floor):** zero private person leaks (`tests/test_containment.py`, `tests/test_person_names.py`), zero false joins onto named services or providers, zero edits to immutable snapshots or guard hooks, zero unapproved changes to match rules, legal wording or publication of new named findings. Any regression here is an immediate discard.
2. **Measurable truthfulness and coverage:** fresher official registers collected within robots and licence rules; fewer unexplained rows in `data/processed/enforcement-join-report.json` (`unmatched_residual`) fixed via parser or fixture bugs (never by loosening match rules); open `hypothesis` items in `data/gap-ledger.json` tested against primary records; stronger fail-closed and site checks.
3. **Simplicity (*via negativa*):** all else being equal, simpler is better. Deleting code or dead branches while keeping every check green is a keep; ugly complexity or single-caller helpers for a marginal gain is a discard.

## Setup and baseline (first step of every run)

Before editing anything on a new branch, record the baseline directly from the repo (never from memory):

```bash
git status -sb && git log --oneline -5
python3 -c '
import json
jr = json.load(open("data/processed/enforcement-join-report.json"))
meta = json.load(open("site/public/data/meta.json"))
gl = json.load(open("data/gap-ledger.json"))
print("join:", jr.get("overall"))
print("captured:", meta.get("captured"))
print("open_gaps:", [g["id"] for g in gl.get("gaps", []) if g.get("status") == "hypothesis"])
'
```

## The fixed check (our `prepare.py` equivalent)

Every candidate is judged by the exact CI gate from `.github/workflows/checks.yml`, run on the **merged tree** (latest `origin/main` merged into the feature branch), always redirected to a log file so stdout never floods the context window:

```bash
{
  ruff check scrapers tests &&
  ruff format --check scrapers tests &&
  python3 .claude/hooks/validate_ledger.py data/gap-ledger.json &&
  bash .claude/hooks/test_hooks.sh &&
  pytest -q
} > /tmp/tica-check.log 2>&1; echo "EXIT=$?"
```

When `site/` or `site/public/data/` changes, also run:

```bash
{
  npm --prefix site run typecheck &&
  npm --prefix site run build &&
  SITE_SMOKE_REQUIRED=1 pytest -q tests/test_site_smoke.py
} > /tmp/tica-site.log 2>&1; echo "EXIT=$?"
```

Site or site-data changes also require the desktop and 390 x 844 phone preview audit, preview URL and five-line result from `CLAUDE.md` Release gate 5. If preview or independent review could not run, label the candidate `not release-ready` and do not merge.

Read only `EXIT=$?` and, on failure, `tail -n 50 /tmp/tica-check.log` (or `/tmp/tica-site.log`). Never pipe full test or build output into chat.

## The autonomous loop

LOOP UNTIL JIMMY STOPS YOU:

1. **Pick one concrete hypothesis or board item** (one vertical slice, clean feature branch or worktree off `origin/main`).
2. **Write the failing-first check** (regression test, fixture, or primary-source falsification check) that proves the hypothesis or bug.
3. **Make the smallest surgical change** that passes it, then `git commit`.
4. **Measure against baseline on the merged tree:** merge latest `origin/main` into the branch, run the fixed check redirected to `/tmp/tica-*.log`, and compare before/after counts by jurisdiction (`enforcement-join-report.json`, `site/public/data/meta.json`).
5. **Keep (advance):** if the fixed check exits `0`, zero-harm holds, any required site preview audit passes, and a fresh read-only `release-reviewer` passes `git diff origin/main...HEAD`:
   - **Live session (with GitHub access):** if the change touches no owner-only publication gate, push the feature branch, open the PR with exact commit, before/after counts, evidence, residual risk and rollback plan, wait for `checks` and `site` CI green, merge on green, verify served pages and downloads on `transparencyincare.org`, log one `keep` line in `BOARD.md`, and immediately start the next iteration. If it introduces new named findings, match-rule changes or legal wording, leave the PR open or log the owner step in `NEEDS_JIMMY.md` and move on.
   - **Offline sandbox (`/mnt/ai/tools/claude-unattended/run.py start care`):** stop with the reviewed patch and `verdict.json`; do not push or merge.
6. **Discard or crash (rewind):** if the check fails, the metric or privacy floor regresses, or the reviewer finds a flaw you cannot fix cleanly within 3 distinct attempts (changing one cause per attempt), `git reset` or discard the branch cleanly, log one `discard` or `crash` line in `BOARD.md` (short SHA, status, what was tried and why), and move straight to the next idea.
7. Optionally keep a scratch untracked TSV (`/tmp/tica-experiments.tsv`: `commit\tstatus\titem\tdelta_or_reason`) during long runs to track near-misses without polluting `git status`.

## Where to find the next iteration (never run dry)

Work in this order so the loop keeps compounding even when some board items wait on Jimmy:

1. **Unblocked `BOARD.md` items** (Track 1 trust and site gates first, then Track 3 research and non-publishing prep: e.g. ACT enforcement register capture, parser and fixture tests without publishing new named findings until Jimmy approves; NT verification; NSW Early Learning Commission check; statutory sections and "why the regulator acted" text where registers print them; entity-only ownership links).
2. **Open gap hypotheses (`data/gap-ledger.json`):** pick any entry whose status is `hypothesis`, try to disprove it against official primary records (`source-researcher` + `register-auditor` + `gap-analyzer`), record dated evidence in `research/`, and update the ledger.
3. **Join and parser forensics (`data/processed/enforcement-join-report.json`):** inspect `unmatched_residual` (`other`, `ambiguous_name`, `no_key_no_name_match`) and per-jurisdiction outputs for genuine parser extraction bugs (missed printed `SE-`/`PR-` keys, broken pagination, mislabelled action categories, truncated-page edge cases). Fix only parser or fixture bugs with failing-first tests; never loosen match rules without Jimmy.
4. **Adversarial audit of public outputs:** probe `site/public/data/`, committed CSVs, search indexes, `docs/media-brief.md` and `site/src/` for leaked personal names, stale capture dates, broken regulator links, "ACECQA rating/approval" wording slips, em/en dashes, or untested fail-closed paths. Turn every real defect or gap into a permanent regression test.
5. **Simplification passes (*via negativa*):** simplify brittle code in `scrapers/` or `site/` (never `.claude/hooks/`, `.claude/settings.json` or privacy/containment tests) while keeping every check green and every output byte-stable.

## Timeouts, hard stops and NEVER STOP

- **Timeout:** any command taking twice its usual time (or hitting the shell timeout) is a crash. Kill it, revert if needed, log `crash` and try a different approach.
- **Hard stops still hold:** unattended mode and permission settings loosen none of `CLAUDE.md`'s hard stops or owner-only gates: no spending money, creating accounts, external outreach, replying from the corrections inbox, DNS or email-routing changes, changing repository visibility, direct pushes to `main`, force-pushes, history rewrites, manual production deploys, dispatching or changing scheduled jobs, destructive deletions, mutating production data, editing `data/raw/`, `data/evidence/` or `.claude/hooks/`, naming individuals, changing matching rules, or publishing new named findings or legal wording without Jimmy's approval. Hitting one never pauses the loop: add one concise item to `NEEDS_JIMMY.md` (max 7 active, highest risk first) and move immediately to the next item.
- **Unclear non-critical detail:** pick the conservative, reversible default that upholds privacy and primary-source rules, record it in `docs/decisions.md` or `BOARD.md`, and carry on.
- **NEVER STOP:** once the loop has started, do not pause to ask Jimmy whether to continue or whether this is a good stopping point. He may be asleep. If stuck on one item, combine near-misses, re-read the code and runbook, or switch to the next vein above.
- **Turn-end line:** end every unattended turn with `STATUS: DONE <what finished>`, `STATUS: CONTINUING <next item>` or `STATUS: BLOCKED <item logged in NEEDS_JIMMY.md>`.
