# Board

The one status file. Updated with every change. Owner decisions live in `NEEDS_JIMMY.md`.

## Status (2026-12-20)
- Live: transparencyincare.org, last release 2026-12-18 from `main` (#47); ratings 2026-12-16 (daily job); NSW and WA captured 2026-12-18; site, method and corrections pages answering.
- Gates: `main` refuses any change unless the `checks` and `site` jobs pass (ruleset on 2026-12-17). The scheduled jobs publish with their own key and now build and browser-check the site first (#42).
- Merged: #52 `AUTONOMY.md`, loaded from `CLAUDE.md`; #51 `CLAUDE.md` rewritten by the owner, detail moved to `docs/ops/AGENT-RUNBOOK.md`; #50 the agent merges once the release gates pass; #47 WA import (948 actions, two newer ones added); #46 NSW import (1,736 rows, two no longer published removed, links to www.nsw.gov.au); #41 number-match rule; #43 Tasmania; #42 site gate in the jobs.
- Waiting on Jim: see `NEEDS_JIMMY.md` (first: the push that removes the address from the repo's history, now built and checked; then send the drafted emails).
- Next: the plan below, top to bottom.

## Plan (2026-12-20, owner's standing order: the agent owns the outcome, an accurate and current site)
Worked top to bottom. Each milestone ends with its release checks green. Owner-only steps are batched in `NEEDS_JIMMY.md`; nothing here waits on them.

| # | Milestone | Done when | State |
|---|---|---|---|
| 1 | Address out of the repo's history | Rewritten copy built and checked; push script ready for the owner | Agent's part done 2026-12-20 (351 commits, 0 carry the address, 192 saved request records changed, nothing else). The push is the owner's |
| 2 | Outreach ready to send | Every email on the owner's list drafted in Gmail and in one local file; the brief's figures current | Brief done (#54); drafts in progress |
| 3 | ACT enforcement register | Collector, parser, tests and site wiring pass every check on a branch | In progress; publishing a new register waits for the owner's go |
| 4 | Commonwealth register current | A copy newer than 2026-10-29 imported | Blocked on a hand save: the department's site refuses automated readers (403, robots.txt included), a second automated route (Gemini) was refused too, and no download, dataset or feed was found on 2026-12-20. Access request drafted |
| 5 | Weekly registers stay current (VIC, QLD, SA, TAS) | Weekly job green each Tuesday; a miss is fixed the same day | Watching; last run 2026-12-15 |
| 6 | NSW and WA monthly import | Imported the day the saved files arrive (next about 2027-01-01) | Waiting for the files |
| 7 | NT register | Read what the NT regulator publishes (a register document is linked from its site) and decide whether it can be collected | Not started; the NT site refused robots.txt to an automated reader on 2026-12-20 |
| 8 | Freshness wording | The site says when a register was last checked, not only when it last changed | Not started |
| 9 | Commonwealth 10 rows that lose their join on rebuild | Proposal written up with evidence | Proposal held: a matching-rule change is the owner's |
| 10 | Rollback rehearsed once | Rehearsal done on a harmless deployment | Owner's: a manual production deployment |
| 11 | Ownership graph; "why the regulator acted" text; NSW Early Learning Commission as a source | Scoped after milestones 3 to 8 | Later |

Closed: Tasmanian name-rule item (checked 2026-12-19, no change: the provider is a likely individual, so the row stays withheld).

## Register freshness (from `site/public/data/meta.json`, ratings captured 2026-12-16)
| Register | Last captured | State |
|---|---|---|
| National Registers (ratings) | 2026-12-16 | Refreshes daily |
| VIC | 2026-12-15 | Refreshes weekly |
| QLD | 2026-12-15 | Refreshes weekly |
| SA | 2026-12-15 | Refreshes weekly |
| WA | 2026-12-18 | Imported from pages a scheduled Gemini task saves to Drive (owner decision 2026-12-18); the collector itself still does not read WA |
| NSW | 2026-12-18 | Imported from files a scheduled Gemini task saves to Drive (owner decision 2026-12-18); the collector itself still does not fetch NSW |
| TAS | 2026-12-17 | Read by hand 2026-12-17; the weekly job shows whether it can read it |
| CTH | 2026-10-29 | Manual browser save, about monthly; overdue |
| ACT | not collected | Regulator publishes a register |
| NT | not collected | NT points readers to Starting Blocks |

## Track 1: Trust and site (now). Gate: zero harm
- [ ] Rehearse the rollback once (Jim, on a harmless deployment).
- [x] Site gate in the two scheduled jobs; browser tool pinned (#42).
- [x] A printed number is not enough on its own: the cause of the five wrong-service actions (#41).
- [x] Name rule, one Tasmanian row: checked 2026-12-19, no change. The provider's legal name on the National Registers has no legal form or business word and the provider tables mark it a likely individual, so withholding is correct. The earlier note calling it an organisation had no evidence behind it.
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
- NSW and WA refresh: owner decision (`NEEDS_JIMMY.md` item 2).

## Log
- 2026-12-17: #36 merged. Daily job run by hand: it published with its key and the checks started on its commit. Ruleset switched on; job run again and it published through the rule. #41, #42, #43 opened, each passed by an independent reviewer, then merged on Jim's word and confirmed live.
- 2026-12-17: #39 and #40 merged 2026-12-15 and confirmed live; daily job green on the 16th and 17th. #36 brought up to date with `main`.
- 2026-12-15: Method and corrections pages built; register total, Tasmanian date, earlier-provider note and the journalist brief corrected after the source audit. Corrections target 48 hours.
- 2026-12-15: Source audit: five actions (four WA, one SA) were on the wrong services; withheld, with tests for a wrong state and for a number that nothing else printed supports. #35 merged.
- 2026-12-18: WA imported from the Drive folder: 64 pages, 948 actions (946 before); two newer actions added, none lost.
- 2026-12-18: NSW imported from the Drive folder: 20 files, 1,736 rows (1,738 before). Two actions NSW no longer publishes are gone, the hand-withheld list is empty, and NSW source links point at www.nsw.gov.au.
- 2026-12-15: One NSW action withheld: NSW's current Q3 2024-25 file no longer lists it (Jim's browser copy, 165 rows against 166).
- 2026-12-15: #34 merged and live (one withheld trading name removed from two public tables). NSW Q3 old-address copy still matches ours; the 165-row copy needs a browser save. Corrections address confirmed reaching Jim.
- 2026-12-13: #33 merged; checks green on `main` and the daily job rebuilt on top of it. Name-rule fix written: one trading name withheld, site data unchanged.
- 2026-12-12: #32 merged and live. Containment test written: no withheld person name found in the site data or the derived tables.
- 2026-12-12: #29, #30, #31 merged; checks green on `main`; live site confirmed.
- 2026-12-12: #28 merged and live. Board consolidated.
- 2026-12-11: Repo checked for secrets and private files; public. #26 merged after independent review. Operating mode and hard-stops hook installed (#27).
- 2026-12-10: #24 merged and rebuilt; corrected labels confirmed live. Weekly job ran end to end; issue #25 lists registers not refreshed.
- 2026-12-19: Tasmanian name-rule item: tried to narrow the rule for the one row; discarded, because nothing in the registers shows the provider is an organisation. Rule and data unchanged.
- 2026-12-19: Ratings date check: the daily job read the National Registers on 2026-12-18 and the files were byte-identical to the 2026-12-16 snapshot, so the capture date of 2026-12-16 is correct; the job is healthy.
- 2026-12-19: Journalist brief figures refreshed to the 2026-12-18 build and the NSW, TAS and WA copies; recomputed by script from the committed site data.
- 2026-12-20: Owner's standing order recorded (long-horizon work; see `docs/decisions.md`). Backlog planned above. Address-removal script fixed (one line could stop it silently) and run: all six checks as wanted, nothing pushed. Official routes for the Commonwealth, ACT and NT registers researched: ACT publishes a register under CC BY 4.0; no second route for the Commonwealth.
