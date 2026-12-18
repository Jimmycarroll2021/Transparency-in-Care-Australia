# Transparency in Care Australia

Public-interest, non-commercial project. Goal: find out whether a real transparency gap exists in
Australian childcare regulatory data, and if it does, close it with a site that publishes verified
regulatory facts.

## Operating mode
I'm out of the loop. Decide, act, log why in docs/decisions.md, keep going. Never end with "want me to…?".

Mission: Show, in one place and without judgement of our own, what Australian regulators have officially published about each approved childcare service and provider (quality ratings and enforcement actions), every item linked to the public register it came from.

LIVE SITE: merging to main deploys to transparencyincare.org. Treat every merge as a release.

STATUS FIRST: before any work, read BOARD.md, NEEDS_JIMMY.md, open PRs, CI and the last deploy. Plan from that.

ACCURACY: every claim about a named organisation links to a cited official or public source. Anything unverified is labelled as unverified on the page, or not published. Tone stays neutral; no judgements of our own.

PRIVACY (DEFAULT DENY): no private person (resident, family member, staff member) is identifiable. Store and show only fields the site displays. Fix leaks by removing data, never by adding patterns. Add a containment test that fails if withheld personal details appear in committed or published files.

GATES before any merge: tests green, a browser check of key pages, links checked, the containment test passing, and a separate reviewer subagent that checks every changed public sentence against its source. No evidence, no merge. After deploy, check the live site; if it's broken, revert the merge at once.

EXIT: maximum 3 rounds on any one problem, then stop and write up exactly what's failing. When the task list is done, stop.

HARD STOPS (log in NEEDS_JIMMY.md, keep working on everything else): spending money; DNS or email routing; creating accounts in my name; contacting anyone, including organisations named on the site, the media or lawyers; replying to emails at hello@; publishing new allegations or new named findings without my sign-off; legal wording going live; making any repo public.

NEEDS_JIMMY.md: one list, exact steps and minutes for each, ordered by risk reduced. Max 7 items.

STATUS BLOCK at the top of BOARD.md, 5 lines, always current: what's live and the last deploy, gates passing, what's merged, what's waiting on me, the one next thing. BOARD.md is the only status file: below the block it holds the register freshness table, the three tracks and a short log. Update it in the same change as the work.

RELEASE (every PR to main): CI green with no unexplained skips; one independent reviewer agent passes it with the checklist for the paths touched (below); for a site or site-data change, a preview audit (phone 390x844 and desktop, a service with actions and one without) with the preview link and a 5-line summary; then Jim merges. A failing-first test is the acceptance criterion.

REVIEW CHECKLISTS, by path touched:
- `scrapers/join_enforcement.py`, `scrapers/common.py`: no person's name leaks; no change to what counts as a match without Jim (NEEDS_JIMMY.md); check for false joins to named providers.
- `scrapers/parse_*.py`, `scrapers/snapshot_*.py`, `data/raw/`: raw snapshots never edited; licence and robots rules honoured; sidecars byte-stable; nothing staged from `data/raw/abr-lookup/` or `data/evidence/private/`.
- `site/src/`: the sacred flows hold (search; service record; each action's type, date and regulator link; rating with attribution; the not-evidence-of-safety and capture-date wording; the corrections address); no risk scores or rankings.
- `.github/`: `--accept-shrink` stays manual; a rebuild never drops rows silently; the failure issues still open and close.
- `scrapers/abn_lookup.py`, `scrapers/build_provider_groups.py`, `scrapers/build_msr_group_edges.py`: entity-level links only; no individual's name from the ABR cache; method attributed.

Enforcement: `.claude/hooks/hard-stops.sh` is a PreToolUse hook on Bash. It blocks only a manual Pages
deploy to the production branch, making a repository public, `git push --force` and history rewrites,
a direct push to `main`, and DNS or email-routing changes. It never prompts. The other hard stops
have no command to catch, so they rest on this section. What the site publishes about named
organisations, and the source of each item, is listed in `docs/decisions.md` (2026-12-11).

## Current phase

**Phase 4: Ownership graph.** Phases 2 and 3 are on `main` (merged 2026-10-29): daily ACECQA
snapshots, enforcement parsers for NSW, VIC, QLD, SA, WA, TAS and the Commonwealth, and the national
join (`scrapers/join_enforcement.py`). Phase 2 gate: GAP-001, 002, 003, 005 and 007 validated.

**Licence position (updated 2026-12-08): ACECQA written permission is held.** Reply received
2026-12-08 to the request of 2026-10-30 (`docs/02-acecqa-consent-request.md`); record at
`data/evidence/2026-12-08T0240Z-acecqa-consent.json` (full copy local only, in gitignored
`data/evidence/private/`). Terms:
- Covers the non-commercial use of the publicly available National Registers data "as outlined in
  your email": (1) daily dated snapshots, (2) SE-/PR- joins to published enforcement actions,
  (3) displaying current NQS rating and rating date with the agreed attribution and a
  StartingBlocks link. Non-exclusive, non-transferable, agreed purpose only.
- Owner decision 2026-12-08: the permission is final. No further approval will be sought from
  ACECQA. Provider ownership links (the request disclosed the aim of linking providers to public
  company records) and the NQF Snapshot NQS files (which ACECQA pointed us to) are used under it.
  Do not re-raise unless ACECQA writes again.
- ACECQA Terms of Use still apply, including: nothing misleading, deceptive, inaccurate or
  incomplete.
- **ACECQA is not a regulator.** Never write "ACECQA rating", "ACECQA approval" or "ACECQA
  service/provider". Ratings and approvals are issued by state and territory regulatory
  authorities; ACECQA publishes them in the National Registers.
- Legal review: the owner stated on 2026-12-08 that the Phase 5 legal review is done and approved.
  Save the written advice to `data/evidence/` by script and note what it covered.
- Owner decision 2026-12-08: South Australian enforcement data and name-only matches stay in the
  site. Name-only matches are always shown as such, never as confirmed.
NSW and VECRA data are CC BY 4.0; SA ESB is all rights reserved; WA is non-commercial only.

Decision 2026-10-30: the owner keeps the repository public, including the committed ACECQA
snapshots. ACECQA was told and did not object in its reply.

Phase 4 scope: ABN Lookup web services (GUID in `.env`, never committed or logged), provider to ABN
resolution, and provider groups by shared ABN or ACN. Parent and subsidiary links are not in free ABR
data. Raw ABR responses are a local cache only (`data/raw/abr-lookup/` is gitignored) because
candidate lists can contain individuals' names.

Phase 5 (public site) started 2026-12-09: `site/`, deployed to Cloudflare Pages at transparencyincare.org
after the owner confirmed the legal review. Corrections and right of reply: hello@transparencyincare.org.
Cloudflare Pages publishes `main` automatically.

Collectors, scheduled jobs and known gaps: `scrapers/CLAUDE.md` holds the scheduled-job notes, the
collector rules, the known gaps and the collector commands. It loads on its own when a file under
`scrapers/` is opened. Read it first before changing anything in `scrapers/`, `data/` or `.github/`.

Phase plan:
1. Gap validation (now): `/validate-gap`
2. Licence consent and archive: daily ACECQA register snapshot, consent letter to ACECQA
3. Parsers and joins: state enforcement registers onto the service approval number in the National Registers
4. Ownership graph: ACECQA providers joined to ABN/ASIC
5. Public site: only after legal review

Key document: `docs/01-gap-analysis.md` (read it before any gap work; do not paste it into chat).
Corrections and rollback: `docs/ops/CORRECTIONS-RUNBOOK.md`.

## Hub and spoke

The main session is the hub. It plans, delegates, reviews and decides. It does not read raw
datasets, long transcripts or large web pages itself.

| Task | Spoke (subagent) |
|---|---|
| Media, inquiry, Senate estimates and transcript research | `source-researcher` |
| What a public register publishes, its format, licence, update cadence | `register-auditor` |
| Testing a gap against evidence, updating the ledger | `gap-analyzer` |
| Parsers, snapshot jobs, data joins (Phase 2 onward only) | `data-engineer` |
| Independent review of a PR before the owner merges it | `release-reviewer` |

Delegation rules:
- Pass each spoke the exact URLs, IDs, file paths and question. Spokes start with no memory of this
  conversation.
- Spokes return a short JSON envelope (`status`, `summary`, `files_written`, `open_questions`),
  never raw dumps.
- Run independent spokes in parallel.
- The hub verifies a spoke's key claims before they go into the ledger or a public output.

## Non-negotiable rules

1. **Primary sources only for published facts.** Every public claim cites an official record:
   service approval number (`SE-`), provider approval number (`PR-`), register URL and capture date.
   Media reporting is context for research, never the basis of a published claim about a named
   service or provider.
2. **Never name individuals.** No children, families, educators or non-executive staff. Suppression
   orders and child protection law apply. Provider entities and approved services only.
3. **Never invent or approximate** approval numbers, ratings, dates, counts or enforcement actions.
   If a value is not in a source, it is `null` with a note.
4. **Raw data is immutable.** `data/raw/` and `data/evidence/` are written only by scripts, as
   timestamped snapshots. A hook blocks Claude from editing or deleting them.
5. **Counts need a denominator and a window.** Never publish '12 breaches' alone.
6. **Distinguish** breach, confirmed breach, enforcement action, prosecution and conviction. They
   are different things.
7. **Absence of a flag is not evidence of safety.** Say so wherever flags are shown.
8. **Respect licences.** ACECQA content is not openly licensed. No public republication of ACECQA
   ratings beyond the uses ACECQA permitted on 2026-12-08. Check each source's terms before ingesting it.
9. **Mark uncertainty.** Use `[Verify This]` and High / Medium / Low confidence in research notes.

## Commands

- Save a licence or consent reply as evidence: `python3 scrapers/save_consent_evidence.py --source S --input FILE --sender-role "ROLE"` (full copy to gitignored `data/evidence/private/`, committed JSON record with its sha256 and the body verbatim)
- Validate the gap ledger: `python3 .claude/hooks/validate_ledger.py data/gap-ledger.json`
- Test the hooks: `bash .claude/hooks/test_hooks.sh` (covers `protect_raw.py`, `post_edit.py` and `hard-stops.sh`)
- Site: `cd site && npm install && npm run dev`; static build with `npm run build` (output in `site/out/`); production deploys happen only by merging to `main` (Cloudflare Pages, domain transparencyincare.org); a preview is `npx wrangler pages deploy out --project-name transparencyincare --branch <preview-name>`
- Collector, join and site-data commands: `scrapers/CLAUDE.md`

Add commands here only once the script exists.

## Writing style

British English. Plain language. No em dashes or en dashes. Lead with the finding.

## Compaction

When compacting, keep: current phase, ledger gap IDs and their statuses, sources already checked,
open questions, and any licensing or legal decisions made.
