# Board

The one status file. Updated with every change. Owner decisions live in `NEEDS_JIMMY.md`.

## Status (2026-12-22)
- Live: transparencyincare.org serves the data build of 2026-12-22 from `main`; home, method and corrections pages answering. Ratings 2026-12-16: the daily job ran green on schedule on the 22nd (01:21 UTC) and found the National Registers files unchanged since that snapshot. The weekly job ran green on schedule on the 22nd (02:23 UTC) and refreshed Queensland and Victoria; South Australia stays the copy of 2026-12-15 and Tasmania that of 2026-12-17. Issue #25 is kept by the weekly job and is still open.
- Gates: `main` refuses any change unless the `checks` and `site` jobs pass (ruleset on 2026-12-17). The scheduled jobs publish with their own key and build and browser-check the site first (#42). The unattended loop and its limits are in `AUTONOMY.md` (#56).
- Merged: join residuals traced and six parser faults fixed (this change); #59 icons, share card and accessibility; #58 public-output audit; #57 board and owner list brought up to 2026-12-22; #56 unattended loop and project permission settings; #54 journalist brief refreshed to the 2026-12-18 build; #53 Tasmanian name-rule item closed with no change; #52 `AUTONOMY.md`; #51 `CLAUDE.md` rewritten by the owner; #50 the agent merges once the release gates pass; #47 WA import; #46 NSW import. #55 (backlog plan of 2026-12-20) closed unmerged: superseded by #56 and #57.
- Waiting on Jim: see `NEEDS_JIMMY.md` (first: push the rewritten history that removes the address; then the Commonwealth hand save). No pull request is open.
- Next: the ACT register collector, parser and tests to an open pull request (item 1 under "Now").

## Now (ordered, 2026-12-22)
1. ACT register: collector, parser, fixtures and tests to an open pull request. No ACT finding is published without the owner's go.
2. NT register and NSW Early Learning Commission: dated research notes. Then test GAP-004 and GAP-006.
3. Rebuild the address-removal copy against the final `main`, so the owner's push script accepts it.
4. After any change to the site data, re-check `docs/media-brief.md` and the drafted emails against it (the weekly job changes the data and does not touch either).

## Register freshness (from `site/public/data/meta.json`, ratings captured 2026-12-16)
| Register | Last captured | State |
|---|---|---|
| National Registers (ratings) | 2026-12-16 | Refreshes daily |
| VIC | 2026-12-22 | Refreshes weekly |
| QLD | 2026-12-22 | Refreshes weekly |
| SA | 2026-12-15 | Refreshes weekly; the weekly job of 2026-12-22 kept this copy |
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
- [x] Join residuals traced to the saved registers (2026-12-22): the seven rows marked `other` and `ambiguous_name` are register misprints or a name two services share; six parser faults found on the way are fixed (`research/2026-12-22-join-residual-forensics.md`).
- [ ] Commonwealth: the 10 rows that lose their join on automated rebuilds (proposal, held for Jim's match-rule approval).
- [x] Withhold a single record: `data/withheld-records.csv` (#32).
- [x] Site gate in CI: type check, static build, browser check (#30). Corrections runbook (#31).
- [x] One board; `PROGRESS.md` retired; review checklists and the release definition in `CLAUDE.md`.
- [x] Registers not refreshed are labelled; ACT and NT gap stated (#28).
- [x] Icons and share card (2026-12-22): `/favicon.ico`, a drawn icon, a phone icon and one 1200 by 630 card; each page is shared under its own title and address.
- [x] Accessibility checked against WCAG 2.1 AA (2026-12-22): the rules a machine can check now run in eleven states of the three pages at both sizes, with keyboard, contrast, small-screen and target-size tests (`tests/test_site_smoke.py`). A person using a screen reader has not tried the site.
- [x] Public outputs audited 2026-12-22: wording, capture-date and register-link rules are now tests (`tests/test_public_wording.py`).
- [x] Collectors fail closed (#26). Action labels corrected (#24).

## Track 2: Media launch (next). Gate: Track 1 green, registers fresh or labelled, corrections target set
- [x] Method page, corrections page and the journalist brief (`docs/media-brief.md`), checked claim by claim against the registers (#35, #40).
- [x] Emails drafted for the owner: eleven Gmail drafts without recipients (three access requests and eight outreach emails), the same text in `/mnt/ai/tica-intake/outreach/READY-TO-SEND.md`, links as plain addresses. Brief figures current to the 2026-12-18 build (#54).
- [ ] Jim sends: Four Corners, then The Parenthood, then wider media (hard stop: only Jim contacts anyone).

## Track 3: Graph and gaps (later). Gate: Jim approves the match rule
- [ ] ACT enforcement actions register.
- [ ] South Australian parser, from the release review of 2026-12-22: an entry that prints no provider at all is not withheld, so its street is shown (true on `main` before this change too; no saved page has such an entry whose subject is a person). Decide whether to withhold the street of any entry with no provider.
- [ ] Owner calls from the join forensics of 2026-12-22 (nothing done; `research/2026-12-22-join-residual-forensics.md`): (a) a reviewed list of misprinted approval numbers, which would place six actions on their services; (b) the name rule withholds PR-00000702, a church body with 134 services; (c) Tasmania's four archived entries, which the parser does not read; (d) one South Australian notice issued to two services under one heading is listed on the first only.
- [ ] NT: confirm what is published.
- [ ] NSW Early Learning Commission as a possible NSW source.
- [ ] Ownership graph: provider groups by shared ABN or ACN (entities only, never individuals).
- [ ] "Why the regulator acted" text and section of law, where a register prints them.

## Blocked
- Commonwealth register (copy of 2026-10-29): hand save (`NEEDS_JIMMY.md` item 2). The department's site refused automated readers again on 2026-12-20, and no download, dataset or feed was found.
- NSW and WA refresh: the monthly saved files (`NEEDS_JIMMY.md` item 6).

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
- 2026-12-22: Unattended Karpathy loop and harness updated in `AUTONOMY.md` and `.claude/settings.json` (PR #56); owner decision recorded in `docs/decisions.md` and `CLAUDE.md`.
- 2026-12-20: Address-removal script: one line could stop it silently; fixed and run. All six checks as wanted (351 commits before and after, none carry the address, only the 192 saved request records changed). Nothing pushed. The copy is stale again after later merges; rebuilt on request.
- 2026-12-20: Official routes researched for the registers not collected by the jobs: the ACT publishes an enforcement actions register on act.gov.au (site content CC BY 4.0, robots.txt sets a 20 second delay and does not block the path); no second route found for the Commonwealth. For the NT, search results suggest the regulator links a register document from its own site; the page was not read, so [Verify This].
- 2026-12-22: #55 closed unmerged, discarded: its plan and decisions entry predate #56. Its still-valid owner items are carried into `NEEDS_JIMMY.md` here. The partial ACT collector of 2026-12-20 was lost with a temporary folder before any commit; worktrees now live under `/mnt/ai/worktrees/`.
- 2026-12-22: "Two quick replies" retired from the owner list by default; the reasons and how to reverse it are in `docs/decisions.md`.
- 2026-12-22: Review of this change found that the three local-only items (`data/evidence/private/`, `.env`, `data/raw/abr-lookup/`) are not in the project folder on gpu-box. The owner item now says to find them first (`NEEDS_JIMMY.md` item 3).
- 2026-12-22: keep. Audit of the public outputs: the three pages as a browser shows them at desktop and phone size, the site data files, the committed tables, the journalist brief and the site source. Two defects fixed, each with a test that failed first, and one untested rule now tested. (1) Notes in five committed tables and three scripts said "ACECQA provider" or "ACECQA service", the wording ACECQA asked this project to drop; they now say "on the National Registers". The site itself never carried it. (2) The national state table gave the ACT and the NT a row and a share with no word that their own registers are not collected; it now repeats the sentence the about panel already had. (3) Nothing checked that every register shown has the date its copy was saved; a missing date would have shown no "not refreshed" warning. The data passes; the rule is now a test. Also now tests: no em or en dash in the words this project writes, every register link an https government address, and the register counts written as words. No leaked name, stale date label or broken register link was found.
- 2026-12-22: not checked by machine: the Commonwealth register page, the ACECQA National Registers page and the NT page linked from `llms.txt` answer 403 to this project's reader, so their links were not confirmed. The six state register pages, the ACT register page and StartingBlocks answered 200.
- 2026-12-22: the reworded join notes in `data/processed/enforcement-actions-all.csv` were replaced in place (51 cells, no other byte), because a rebuild on this machine would drop the ten Commonwealth rows (owner list, item 7c). Until the next scheduled rebuild, `site-data.provenance.json` records that file's earlier checksum. The site data does not read the note column.
- 2026-12-22: follow-up from the review, not changed here: "Services there show their ratings and any Australian Government action only" is true of actions listed on an ACT or NT service, but a service record also shows a count of its provider's actions, which for some providers includes actions from other states' registers. The sentence was already on the site; new wording is the owner's.
- 2026-12-22: keep. Launch basics and the accessibility check, in one site change. Icons and a share card added; the method and corrections pages used to be shared under the home page's title and address, now each has its own. Accessibility gaps found and fixed. Each has a test that fails on the old build, except two that are drawn on the map and have none: the contrast of suburb names and of the no-action mark. The gaps: the search list broke three ARIA rules; the About panel did not take the keyboard, hold it or close on Escape; choosing a search result, a state or "Australia" dropped the keyboard; the state table and the map could not be used from the keyboard at all (the map now takes arrows, plus, minus and Enter); two focus rings were switched off; the search hint, the dimmed cards for actions outside the window and suburb names were below 4.5 to 1; the search box edge, the no-action mark and the two darkest rating colours were below 3 to 1; map marks ran under unbacked text on wide screens; at 320 by 256 px (400% zoom) the search box and both buttons could not be reached; several controls were under 24 px. No figure, record, match rule or legal wording changed.
- 2026-12-22: accessibility, not fixed or not checked: (1) nobody has tried the site with a real screen reader, and the machine rules cover only part of WCAG; (2) the hover card over the map follows the pointer, so it cannot itself be hovered; Escape now puts it away, and what it shows is in the record panel (a service) or the state table (a state); (3) search shows the first 8 matches only, so a suburb with more needs a name or approval number to narrow it; (4) in the ratings view the map tells ratings apart by shade alone, with the words in the key, the hover card and the record; (5) the 24 px target size is a WCAG 2.2 rule, kept here as a floor although the target is 2.1; (6) the contrast test takes the map behind a panel as the page colour and requires a backing under text, it does not measure the marks actually under it.
- 2026-12-22: the share card picture is a drawing of `site/src/app/share-card.svg`. The tests read the words in the drawing's source and the size of the picture, not the picture itself: redraw it whenever the source changes (`site/README.md`).
- 2026-12-22: keep. Join forensics. Intake first: the Drive folder and its local copy hold nothing newer than the NSW and WA saves of 2026-12-18, and no Commonwealth, ACT, NT, consent or legal file, so nothing was imported. The seven residual rows (6 `other`, 1 `ambiguous_name`) were traced to the saved registers: six print a wrong or misprinted approval number and one prints a name two Queensland services share. None is a parser fault and none joins under the current rules; no rule was changed. A sweep of every approval number the registers print against what the parsers read found six faults, each fixed with a test that failed first. South Australia: an entry typed inside the entry above it had been read as that entry's outcome (one compliance notice was missing); a provider label without a colon; a service number and a provider number printed after the address. Western Australia: the columns for the printed number held the normalised one; a number printed with a long dash was not read. Against the weekly build of the same day: rows 3,620 to 3,621, joined 3,279 to 3,280, unmatched 341 and the residual counts unchanged. On the site two South Australian services each gain one compliance notice (actions on mapped services 2,429 to 2,431); nothing else a reader sees on the site changes (one label in `meta.json` now says the StartingBlocks links were carried forward from the weekly job's fetch of the same day, not fetched again). The journalist brief is recomputed from that build. The release review failed the first candidate on two privacy points, both fixed with tests: the rule that splits an entry could, on a page not yet seen, have made a row with no provider of its own that printed a person's street, and a test fixture quoted the real street of a row whose address is withheld. Its second pass passed and named two further layouts, on no saved page, which are closed the same way.
- 2026-12-22: join forensics, not done or not checked: the regulator PDF linked from the Queensland row was not read; whether a regulator has since corrected a misprint was not checked; the reason each of the 173 rows with no name match has none was not looked at, only whether a number was missed. The eleven drafted emails still say 2,429 actions and were not touched (`NEEDS_JIMMY.md` item 5).
- 2026-12-22: the daily and weekly runs due 2026-12-21 UTC both ran on the 22nd, green (01:21 and 02:23 UTC). The weekly run added one Queensland row and new Victorian copies and published them; this change was rebuilt on top of it.
