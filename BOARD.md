# Board

The one status file. Updated with every change. Owner decisions live in `NEEDS_JIMMY.md`.

## Status (2026-12-12)
- Live: transparencyincare.org, last deploy 2026-12-12 from `main` (#28); new wording confirmed served.
- Gates: tests, lint, ledger and hook tests pass on `main`. Site build, browser check and link check are not in CI yet (Track 1).
- Merged: #28 not-refreshed labels, ACT and NT note, project contact address; #26 collector round two.
- Waiting on Jim: see `NEEDS_JIMMY.md` (7 items; the NSW action check is first).
- Next: site gate in CI, then the corrections runbook.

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
- [ ] Site gate in CI: type check, static build, browser check of the sacred flows, link check; fix `npm run lint`.
- [ ] Corrections runbook (`docs/ops/CORRECTIONS-RUNBOOK.md`) with a rehearsed rollback note.
- [ ] Containment test: withheld personal details never appear in committed or published files.
- [ ] Preview audit on every site PR: phone and desktop screenshots, 5-line summary for Jim.
- [ ] Commonwealth: the 10 rows that lose their join on automated rebuilds (proposal, held for Jim's match-rule approval).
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
- NSW, WA, TAS refresh: owner decision (`NEEDS_JIMMY.md` item 3).

## Log
- 2026-12-12: #28 merged and live. Board consolidated.
- 2026-12-11: Repo checked for secrets and private files; public. #26 merged after independent review. Operating mode and hard-stops hook installed (#27).
- 2026-12-10: #24 merged and rebuilt; corrected labels confirmed live. Weekly job ran end to end; issue #25 lists registers not refreshed.
