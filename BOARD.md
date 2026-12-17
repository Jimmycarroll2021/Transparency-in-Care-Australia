# Board

The one status file. Updated with every change. Owner decisions live in `NEEDS_JIMMY.md`.

## Status (2026-12-17)
- Live: transparencyincare.org, last release 2026-12-15 from `main` (#40); ratings 2026-12-16 (daily job); site, method and corrections pages answering.
- Gates: tests, lint, ledger, hook tests, site type check, build and browser check pass on `main`. The checks are advisory until #36 is merged and the rule is switched on.
- Merged: #40 method and corrections pages, audit fixes; #39 five wrong-service actions withheld; #38 one NSW action withheld; #35 journalist brief.
- Waiting on Jim: see `NEEDS_JIMMY.md` (6 items; the rule for number matches is first; "merge 36" is fifth).
- Next: #36, then the rule on `main`; the number-match rule (held for Jim); site gate in the scheduled jobs; Tasmania's newer actions.

## Register freshness (from `site/public/data/meta.json`, ratings captured 2026-12-16)
| Register | Last captured | State |
|---|---|---|
| National Registers (ratings) | 2026-12-16 | Refreshes daily |
| VIC | 2026-12-15 | Refreshes weekly |
| QLD | 2026-12-15 | Refreshes weekly |
| SA | 2026-12-15 | Refreshes weekly |
| WA | 2026-12-10 | Frozen: data host disallows automated reading |
| NSW | 2026-10-29 | Frozen: robots.txt disallows the PDFs; the one action NSW removed is withheld |
| TAS | 2026-10-29 | Frozen: site answered 403 to the collector; the live page lists newer actions |
| CTH | 2026-10-29 | Manual browser save, about monthly; overdue |
| ACT | not collected | Regulator publishes a register |
| NT | not collected | NT points readers to Starting Blocks |

## Track 1: Trust and site (now). Gate: zero harm
- [ ] Rehearse the rollback once (Jim, on a harmless deployment).
- [ ] Site gate in the two scheduled jobs; pin the browser tool version.
- [x] Containment test: withheld person names never appear in committed tables or published site data (#33).
- [x] Name rule: a withheld name is withheld in every spelling (#34).
- [ ] Preview audit on every site PR: phone and desktop screenshots, 5-line summary for Jim.
- [ ] Commonwealth: the 10 rows that lose their join on automated rebuilds (proposal, held for Jim's match-rule approval).
- [x] Withhold a single record: `data/withheld-records.csv` (#32).
- [x] Site gate in CI: type check, static build, browser check (#30). Corrections runbook (#31).
- [x] One board; `PROGRESS.md` retired; review checklists and the release definition in `CLAUDE.md`.
- [x] Registers not refreshed are labelled; ACT and NT gap stated (#28).
- [x] Collectors fail closed (#26). Action labels corrected (#24).

## Track 2: Media launch (next). Gate: Track 1 green, registers fresh or labelled, corrections target set
- [x] Method page, corrections page and the journalist brief (`docs/media-brief.md`), checked claim by claim against the registers (#35, #40).
- [ ] Jim sends: Four Corners, then The Parenthood, then wider media (hard stop: only Jim contacts anyone).

## Track 3: Graph and gaps (later). Gate: Jim approves the match rule
- [ ] ACT enforcement actions register.
- [ ] NT: confirm what is published.
- [ ] NSW Early Learning Commission as a possible NSW source.
- [ ] Ownership graph: provider groups by shared ABN or ACN (entities only, never individuals).
- [ ] "Why the regulator acted" text and section of law, where a register prints them.

## Blocked
- NSW, WA, TAS refresh: owner decision (`NEEDS_JIMMY.md` item 2).

## Log
- 2026-12-17: #39 and #40 merged 2026-12-15 and confirmed live; daily job green on the 16th and 17th. #36 brought up to date with `main`.
- 2026-12-15: Method and corrections pages built; register total, Tasmanian date, earlier-provider note and the journalist brief corrected after the source audit. Corrections target 48 hours.
- 2026-12-15: Source audit: five actions (four WA, one SA) were on the wrong services; withheld, with tests for a wrong state and for a number that nothing else printed supports. #35 merged.
- 2026-12-15: One NSW action withheld: NSW's current Q3 2024-25 file no longer lists it (Jim's browser copy, 165 rows against 166).
- 2026-12-15: #34 merged and live (one withheld trading name removed from two public tables). NSW Q3 old-address copy still matches ours; the 165-row copy needs a browser save. Corrections address confirmed reaching Jim.
- 2026-12-13: #33 merged; checks green on `main` and the daily job rebuilt on top of it. Name-rule fix written: one trading name withheld, site data unchanged.
- 2026-12-12: #32 merged and live. Containment test written: no withheld person name found in the site data or the derived tables.
- 2026-12-12: #29, #30, #31 merged; checks green on `main`; live site confirmed.
- 2026-12-12: #28 merged and live. Board consolidated.
- 2026-12-11: Repo checked for secrets and private files; public. #26 merged after independent review. Operating mode and hard-stops hook installed (#27).
- 2026-12-10: #24 merged and rebuilt; corrected labels confirmed live. Weekly job ran end to end; issue #25 lists registers not refreshed.
