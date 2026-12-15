# Board

The one status file. Updated with every change. Owner decisions live in `NEEDS_JIMMY.md`.

## Status (2026-12-15)
- Live: transparencyincare.org, last deploy 2026-12-15 from `main` (#34); ratings 2026-12-14; site answering.
- Gates: tests, lint, ledger, hook tests, site type check, build and browser check pass on `main`. The checks are advisory until `main` is protected (owner setting).
- Merged: #34 name rule in every spelling; #33 containment test; #32 withhold a single record.
- Waiting on Jim: see `NEEDS_JIMMY.md` (6 items; the rule for number matches is first).
- Next: #36 (jobs push with their key), then the rule on `main`; site gate in the scheduled jobs; preview audit; Commonwealth 10-row proposal.

## Register freshness (from `site/public/data/meta.json`, ratings captured 2026-12-10)
| Register | Last captured | State |
|---|---|---|
| National Registers (ratings) | 2026-12-10 | Refreshes daily |
| VIC | 2026-12-09 | Refreshes weekly |
| QLD | 2026-12-10 | Refreshes weekly |
| SA | 2026-12-10 | Refreshes weekly |
| WA | 2026-12-10 | Frozen: data host disallows automated reading |
| NSW | 2026-10-29 | Frozen: robots.txt disallows the PDFs; one action may since be removed |
| TAS | 2026-10-29 | Frozen: site answers 403 |
| CTH | 2026-10-29 | Manual browser save, about monthly; overdue |
| ACT | not collected | Regulator publishes a register |
| NT | not collected | NT points readers to Starting Blocks |

## Track 1: Trust and site (now). Gate: zero harm
- [ ] Rehearse the rollback once (Jim, on a harmless deployment).
- [ ] Site gate in the two scheduled jobs; pin the browser tool version.
- [x] Containment test: withheld person names never appear in committed tables or published site data (#33).
- [ ] Name rule: one centre's name is withheld as a service name but kept as its provider's trading name in two committed tables (found by the containment test; not on the site). Fixed by remembering a withheld name under one key for every spelling (pull request open).
- [ ] Preview audit on every site PR: phone and desktop screenshots, 5-line summary for Jim.
- [ ] Commonwealth: the 10 rows that lose their join on automated rebuilds (proposal, held for Jim's match-rule approval).
- [x] Withhold a single record: `data/withheld-records.csv` (#32).
- [x] Site gate in CI: type check, static build, browser check (#30). Corrections runbook (#31).
- [x] One board; `PROGRESS.md` retired; review checklists and the release definition in `CLAUDE.md`.
- [x] Registers not refreshed are labelled; ACT and NT gap stated (#28).
- [x] Collectors fail closed (#26). Action labels corrected (#24).

## Track 2: Media launch (next). Gate: Track 1 green, registers fresh or labelled, corrections target set
- [ ] One-page methodology and limitations brief for journalists.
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
