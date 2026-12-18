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

RELEASE (every PR to main): CI green with no unexplained skips; one independent reviewer agent passes it with the checklist for the paths touched (below); for a site or site-data change, a preview audit (phone 390x844 and desktop, a service with actions and one without) with the preview link and a 5-line summary; then the agent merges once the checks have passed. A failing-first test is the acceptance criterion.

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

Scheduled jobs. Both commit to `main`, so both publish:
- Both push with the `scheduled-jobs` deploy key (secret `JOBS_DEPLOY_KEY`) and stop at once
  if it is not in use. Deploy keys are the bypass of the ruleset that requires the `checks` and
  `site` jobs on `main`. The ruleset is switched on only after a job has pushed with the key;
  `BOARD.md` says whether it is on.
- `.github/workflows/snapshot-acecqa.yml`, daily: snapshots the National Registers. When they
  changed, it rebuilds the join and site data (ratings at most a day old). On a day with no change
  it commits nothing. A download with under 95% of the rows of the last snapshot is refused and
  nothing is rebuilt; `--accept-shrink` overrides it, only after checking the live register.
- `.github/workflows/refresh-site.yml`, weekly: re-reads the state registers, then rebuilds.
- Each job keeps one open issue while it is failing: later failures are comments, the next good
  run closes it, and the daily job retries an unfinished rebuild while it is open.
- The weekly job keeps one open issue naming the registers it could not refresh. It posts only
  when that set changes and closes the issue when every register is refreshed. CTH is listed once
  its newest saved copy is over 35 days old.
- The jobs' shell steps are in `.github/scripts/`, tested by `tests/test_ci_scripts.py`.

Collector rules, for the state and Commonwealth enforcement collectors:
- robots.txt is honoured as RFC 9309 reads it, on every Python version: `scrapers/_robotparser.py` is
  CPython 3.13's parser, vendored because the jobs run Python 3.12, whose parser misread
  www.nsw.gov.au and acecqa.gov.au. A robots.txt that answers 5xx or cannot be reached means
  everything is disallowed; a 4xx answer means there is nothing to honour. `common.fetch` checks the
  address asked for and every address a redirect goes through. A collector that reads a page some
  other way, such as through a browser, asks `common.robots_allows` before it starts. A refusal is
  treated like a page that could not be fetched.
- A fetched page is checked before it is archived. A page that is not the register, is cut short
  or cannot be parsed is never written to `data/raw/`. A page with under half the rows of the last
  good copy is refused unless rerun with `--accept-shrink` (only after checking the live register).
- When a page is refused or cannot be fetched, the collector rebuilds its outputs from the last
  good snapshots and exits 4. Exit 0 means every page of the register was fetched and parsed.
  With nothing usable it writes nothing and exits with another non-zero code.
- `--skip-fetch` parses the newest usable snapshot and skips bad ones with a warning and a
  provenance note. When a page has snapshots but none is usable, the run stops and writes nothing.
- The reason for a refusal is in the job log. Committed provenance records skipped files only,
  because `reparse_offline` rewrites every output after the collectors run.
- The snapshot-safety tests never read `data/processed/` and pin raw inputs by file name, so new
  data cannot break them. A few other tests check the real outputs on purpose (no repeated record
  ids, the consolidated table matches the parsers, site counts agree with the listed actions), as a
  gate before a job publishes.

Known gaps (2026-12-10). Only VIC, QLD and SA refresh on their own:
- NSW moved to www.nsw.gov.au, whose robots.txt disallows the folder holding the register's PDFs,
  so the collector does not fetch NSW and the weekly job still lists it. From 2026-12-18 (owner
  decision, `docs/decisions.md`) a scheduled Gemini task saves the register page and its PDFs to
  the owner's Drive folder and they are imported with `--import-dir` (first import 2026-12-18:
  20 files, 1,736 rows). The parser reads only the documents the newest complete register page
  links, so the copies of 2026-10-29 taken at the old education.nsw.gov.au address are kept but
  no longer read, and NSW source links point at www.nsw.gov.au.
- WA: the register's rows are served by a Caspio host whose robots.txt disallows every address.
  The collector honours that from 2026-12-10 and reads nothing, so the weekly job still lists WA.
  From 2026-12-18 (owner decision, `docs/decisions.md`) the scheduled Gemini task saves the
  register's result pages to the owner's Drive folder and they are imported with `--import-dir`
  (first import 2026-12-18: 64 pages, 948 actions against 946 held). An import is refused unless
  its pages run from record 1 to the reported total with no gap or overlap, its rows equal that
  total, no row is printed more often than in the last good copy, and no more than one in fifty
  rows of that copy is absent. The capture date
  shown is the day of the import, so import a save on the day it is made. The four snapshots of 29 October, 9 December and 10 December 2026 (two complete reads)
  were read through that host before the check existed.
- NSW, WA and the Commonwealth: the owner is asking each regulator for permission or a data
  file (drafted 2026-12-18; save any reply with `save_consent_evidence.py`).
- TAS answered 403 to the collector in the weekly job until at least 2026-12-10. It answered 200
  from the owner's machine on 2026-12-17 and that copy is held. Whether the weekly job can read
  it is shown by the weekly issue.
- CTH needs a manual browser save about monthly.
- 10 CTH rows need the local ABN Lookup cache. A join restored on the owner's machine lasts only
  until the next rebuild by either job.
- The WA register's paging is broken on its side, so the WA collector reads it in slices through
  the search form (about 500 searches, 17 minutes) and writes only when the slices add up to the
  register's reported total.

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
| Independent review of a PR before it is merged | `release-reviewer` |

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

## Code changes

- Change only what the task needs. Don't reformat, rename or tidy nearby code, data files or wording, and match the style already there. Note anything else in BOARD.md.
- Keep scripts as simple as the test allows: no options, layers or helpers with a single caller, and no handling for cases that can't happen.
- Remove only what your own change left unused. Every changed line should trace to the task.

## Layout

```
docs/                 Research briefs (01-gap-analysis.md is the baseline)
research/             Spoke outputs: dated notes, one topic per file
data/raw/             Immutable source snapshots (scripts only)
data/evidence/        Immutable saved copies of primary records (scripts only)
data/processed/       Derived, reproducible outputs
data/schemas/         JSON schemas
data/gap-ledger.json  The gap register; schema in data/schemas/gap-ledger.schema.json
scrapers/             Collection scripts (Phase 2 onward)
.claude/              Agents, skills, rules, hooks, settings
```

## Commands

- Save a licence or consent reply as evidence: `python3 scrapers/save_consent_evidence.py --source S --input FILE --sender-role "ROLE"` (full copy to gitignored `data/evidence/private/`, committed JSON record with its sha256 and the body verbatim)
- Validate the gap ledger: `python3 .claude/hooks/validate_ledger.py data/gap-ledger.json`
- Test the hooks: `bash .claude/hooks/test_hooks.sh` (covers `protect_raw.py`, `post_edit.py` and `hard-stops.sh`)
- Snapshot ACECQA registers: `python3 scrapers/snapshot_acecqa_registers.py` (`--no-fetch` rebuilds the tables from the newest snapshot; a download with under 95% of the last snapshot's rows exits 2 and writes nothing unless `--accept-shrink` is given)
- Parse VECRA enforcement actions: `python3 scrapers/parse_vecra_enforcement.py`
- Profile providers: `python3 scrapers/profile_providers.py`
- Parse Queensland enforcement register: `python3 scrapers/parse_qld_enforcement.py`
- Parse Commonwealth CCS enforcement register: `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G` (education.gov.au drops non-browser clients: save both pages from a browser; `--skip-fetch` re-parses the newest snapshots)
- Parse NSW enforcement register: `python3 scrapers/parse_nsw_enforcement.py` (`--import-dir DIR` reads the register page and its PDFs from a folder of files saved from the website, with every check a fetched page gets; a folder missing a linked file archives nothing)
- Join enforcement onto the National Registers spine: `python3 scrapers/reparse_offline.py` (re-parses every register offline and joins in one process, so that service names withheld by the name rule can be matched in memory). `python3 scrapers/join_enforcement.py` alone stops before writing when such names cannot be restored, or when withheld ABR business names cannot be restored from the local cache `data/raw/abr-lookup/` for the ABN entity stage; `--allow-unrestored` (on either script) writes anyway with fewer joins and records the counts in the join report
- Parse SA enforcement register: `python3 scrapers/parse_sa_enforcement.py`
- Parse WA enforcement register: `python3 scrapers/parse_wa_enforcement.py` (`--import-dir DIR` reads a folder of result pages saved from the website in place of the search form, with the same checks; needs `pip install playwright && playwright install chromium`, or `CHROMIUM_EXECUTABLE` pointing at an installed browser; the ECRU register is a Caspio search form with no static page; takes about 17 minutes; it first asks the Caspio host's robots.txt, which disallowed every address on 2026-12-10, and then reads nothing; if the register is not read in full, nothing is written to `data/raw/` and the outputs are rebuilt from the last good snapshot with exit 4, or nothing is written and it exits 1 when no usable snapshot exists)
- Resolve ABNs (needs ABN_LOOKUP_GUID in .env): `python3 scrapers/abn_lookup.py` (stage A: Commonwealth ABNs to `abn-details.csv`; `abn <ABN>` or `name "<name>" --state NSW` for single lookups; `--offline` uses the local cache)
- Build provider groups: `python3 scrapers/build_provider_groups.py` (stage B providers to ABN, capped by `--max-calls`, default 1500; `--skip-lookup` rebuilds groups from `provider-abn.csv`)
- Build group edges from the Modern Slavery Register: `python3 scrapers/build_msr_group_edges.py` (statement pages at least 2 s apart; raw MSR files stay in gitignored `data/raw/msr/`; `--no-fetch` rebuilds from local snapshots; `--refresh` re-snapshots pages; exit 2 leaves outputs unchanged when a page is missing)

- Fetch ABS boundaries for the site map (CC BY 4.0; static, committed, so only needed once): `python3 scrapers/fetch_abs_boundaries.py`
- Snapshot the StartingBlocks sitemap (links only, gitignored raw): `python3 scrapers/fetch_startingblocks_sitemap.py`
- Build the site map data: `python3 scrapers/build_site_data.py` (writes `site/public/data/`; with no sitemap snapshot it carries forward the links in `data/processed/startingblocks-links.csv`; records listed in `data/withheld-records.csv` are left out, see `docs/ops/CORRECTIONS-RUNBOOK.md`)
- Site: `cd site && npm install && npm run dev`; static build with `npm run build` (output in `site/out/`); production deploys happen only by merging to `main` (Cloudflare Pages, domain transparencyincare.org); a preview is `npx wrangler pages deploy out --project-name transparencyincare --branch <preview-name>`

Add commands here only once the script exists.

## Writing style

British English. Plain language. No em dashes or en dashes. Lead with the finding.

## Compaction

When compacting, keep: current phase, ledger gap IDs and their statuses, sources already checked,
open questions, and any licensing or legal decisions made.
