# Transparency in Care Australia

Public-interest, non-commercial project. Goal: find out whether a real transparency gap exists in
Australian childcare regulatory data, and if it does, close it with a site that publishes verified
regulatory facts.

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
Cloudflare Pages publishes `main` automatically. `.github/workflows/snapshot-acecqa.yml` snapshots
the National Registers daily and, when they changed, rebuilds the join and site data (ratings at most a
day old). `.github/workflows/refresh-site.yml` re-reads the state registers and rebuilds weekly. Either
job opens a GitHub issue when it fails, and the weekly job opens one issue naming any register it
could not refresh. Every register collector checks a fetched page before archiving it. A page that
is not the register, is cut short or cannot be parsed is never written to `data/raw/`. A page with
under half the rows of the last good copy is refused unless rerun with `--accept-shrink` (only after
checking the live register). In either case the collector rebuilds its outputs from the last good
snapshot and exits 4. `--skip-fetch` parses the newest usable snapshot and skips bad ones with a
warning and a provenance note. Tests never read `data/processed/` and pin raw inputs by file name,
so new data cannot break them. Known gaps (2026-12-10): TAS answers
403; CTH needs a manual browser save; 10 CTH rows need the local ABN Lookup cache. The WA register's
paging is broken on its side, so the WA collector reads it in slices through the search form (about
500 searches, 17 minutes) and writes only when the slices add up to the register's reported total.

Phase plan:
1. Gap validation (now): `/validate-gap`
2. Licence consent and archive: daily ACECQA register snapshot, consent letter to ACECQA
3. Parsers and joins: state enforcement registers onto the service approval number in the National Registers
4. Ownership graph: ACECQA providers joined to ABN/ASIC
5. Public site: only after legal review

Key document: `docs/01-gap-analysis.md` (read it before any gap work; do not paste it into chat).

## Hub and spoke

The main session is the hub. It plans, delegates, reviews and decides. It does not read raw
datasets, long transcripts or large web pages itself.

| Task | Spoke (subagent) |
|---|---|
| Media, inquiry, Senate estimates and transcript research | `source-researcher` |
| What a public register publishes, its format, licence, update cadence | `register-auditor` |
| Testing a gap against evidence, updating the ledger | `gap-analyzer` |
| Parsers, snapshot jobs, data joins (Phase 2 onward only) | `data-engineer` |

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
- Test the hooks: `bash .claude/hooks/test_hooks.sh`
- Snapshot ACECQA registers: `python3 scrapers/snapshot_acecqa_registers.py`
- Parse VECRA enforcement actions: `python3 scrapers/parse_vecra_enforcement.py`
- Profile providers: `python3 scrapers/profile_providers.py`
- Parse Queensland enforcement register: `python3 scrapers/parse_qld_enforcement.py`
- Parse Commonwealth CCS enforcement register: `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G` (education.gov.au drops non-browser clients: save both pages from a browser; `--skip-fetch` re-parses the newest snapshots)
- Parse NSW enforcement register: `python3 scrapers/parse_nsw_enforcement.py`
- Join enforcement onto the National Registers spine: `python3 scrapers/reparse_offline.py` (re-parses every register offline and joins in one process, so that service names withheld by the name rule can be matched in memory). `python3 scrapers/join_enforcement.py` alone stops before writing when such names cannot be restored, or when withheld ABR business names cannot be restored from the local cache `data/raw/abr-lookup/` for the ABN entity stage; `--allow-unrestored` (on either script) writes anyway with fewer joins and records the counts in the join report
- Parse SA enforcement register: `python3 scrapers/parse_sa_enforcement.py`
- Parse WA enforcement register: `python3 scrapers/parse_wa_enforcement.py` (needs `pip install playwright && playwright install chromium`, or `CHROMIUM_EXECUTABLE` pointing at an installed browser; the ECRU register is a Caspio search form with no static page; takes about 17 minutes; if the register cannot be read in full, nothing is written to `data/raw/` and the outputs are rebuilt from the last good snapshot with exit 4, or nothing is written and it exits 1 when no usable snapshot exists)
- Resolve ABNs (needs ABN_LOOKUP_GUID in .env): `python3 scrapers/abn_lookup.py` (stage A: Commonwealth ABNs to `abn-details.csv`; `abn <ABN>` or `name "<name>" --state NSW` for single lookups; `--offline` uses the local cache)
- Build provider groups: `python3 scrapers/build_provider_groups.py` (stage B providers to ABN, capped by `--max-calls`, default 1500; `--skip-lookup` rebuilds groups from `provider-abn.csv`)
- Build group edges from the Modern Slavery Register: `python3 scrapers/build_msr_group_edges.py` (statement pages at least 2 s apart; raw MSR files stay in gitignored `data/raw/msr/`; `--no-fetch` rebuilds from local snapshots; `--refresh` re-snapshots pages; exit 2 leaves outputs unchanged when a page is missing)

- Fetch ABS boundaries for the site map (CC BY 4.0; static, committed, so only needed once): `python3 scrapers/fetch_abs_boundaries.py`
- Snapshot the StartingBlocks sitemap (links only, gitignored raw): `python3 scrapers/fetch_startingblocks_sitemap.py`
- Build the site map data: `python3 scrapers/build_site_data.py` (writes `site/public/data/`; with no sitemap snapshot it carries forward the links in `data/processed/startingblocks-links.csv`)
- Site: `cd site && npm install && npm run dev`; static build with `npm run build` (output in `site/out/`); deploy with `npx wrangler pages deploy out --project-name transparencyincare` (Cloudflare Pages, domain transparencyincare.org)

Add commands here only once the script exists.

## Writing style

British English. Plain language. No em dashes or en dashes. Lead with the finding.

## Compaction

When compacting, keep: current phase, ledger gap IDs and their statuses, sources already checked,
open questions, and any licensing or legal decisions made.
