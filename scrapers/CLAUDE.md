# Collectors, scheduled jobs and known gaps

Moved from the root `CLAUDE.md` on 2026-12-18 so it loads only when collector work is in hand.
The root file's rules (privacy, licences, raw data, release gates, hard stops) all still apply.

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

## Commands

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
