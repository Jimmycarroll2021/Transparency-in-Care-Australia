# Public claims source audit

**Date:** 2026-12-15 (live pages read 2026-12-15, 21:34 to 21:37 AEDT). **Question:** is everything
transparencyincare.org says publicly true, according to the source that owns it?

**Scope:** the live site (`site/src/app/atlas.tsx`, `site/src/app/layout.tsx`, `site/src/lib/`,
`site/public/llms.txt`, `site/public/data/*.json`, at `main` b4b21b4, site data built
2026-12-14T21:29Z) and `docs/media-brief.md`. The live `actions.json`, `meta.json` and `llms.txt`
were fetched and are byte-identical to the repository copies.

**Method:** every action on the site was checked against the saved register copy with extraction
written for this audit (poppler `pdftotext` for the NSW PDFs, plain text and table reads for the HTML
pages), not the project's parsers. Ratings were checked against the newest saved National Registers
file. Statements were checked against the owning body's page, or the repository file for claims about
the project. Service and provider names are left out; approval numbers are used.

## What was done about it (added by the main session, 2026-12-15)

- Item 1 (wrong services): withheld, with a test against any cross-state match. A further sweep by
  the main session, comparing the name, provider and postcode printed beside each number, found two
  more inside one state: SE-00010889 (SA, counted as matched below) and one action on SE-00012513
  (WA, "not settled" below). Both are withheld. So 6 of the 2,579 were wrong, not 4.
- Items 2 to 8 and 10, except the one Victorian type and the moved South Australian link: fixed in
  the same pull request as the method and corrections pages.
- Item 9 (StartingBlocks as "the authoritative record"): kept. The project told ACECQA it would link
  to StartingBlocks "as the authoritative record" (`docs/02-acecqa-consent-request.md`).
- Counts below are those of the day's audit, before these changes.

## Finding (High confidence)

The data is almost entirely faithful to the saved copies: 2,573 of 2,579 actions and all 17,865
checkable ratings match. But four actions are wrong, three of them attached to the wrong service in
another state, and the media brief's headline count is wrong, not just out of date. Of 86 statements
checked, 56 hold, 10 are wrong, 8 are overstated or unsupported, 10 are out of date (all in the media
brief) and 2 could not be checked.

## What is wrong or unsupported, most misleading first

### 1. Three Western Australian actions are shown on Queensland services (wrong)

Shown on the site as "Western Australian regulatory authority · matched by approval number":

| Site service | Shown | What the saved WA register prints (`data/raw/wa-enforcement/2026-12-10T0322Z.html`) |
|---|---|---|
| SE-00001417 (QLD, on map) | Prosecution, 4 Nov 2016 | Row dated 04/11/2016, "Prosecution", prints the short number "SE-0001417" for a WA family day care service. The row's subject is an individual. |
| SE-00001202 (QLD, on map) | Approval cancelled, 21 Feb 2025 | Row dated 21/02/2025, "Cancellation of Service Approval", prints "SE-0001202", a service in Belmont WA 6104 under PR-00007050. The same provider has a row that day for SE-00012402. |
| SE-00017630 (QLD, on map) | Compliance notice, 28 Jul 2026 | Row dated 28/07/2026, "Compliance Notice", prints "SE-00017630" for a service in Eglinton WA 6034 under PR-40005790. |

The National Registers (`data/raw/acecqa-services/2026-12-14T0835Z.csv.gz`) list all three numbers as
Queensland services under other providers (PR-00000232, PR-00000697, PR-00000840). In the first two
the project padded a seven-digit number with a leading zero; in the third the regulator's own row
carries a number that belongs to another service. None is a Queensland matter. These are false joins
onto named organisations, one of them a prosecution. Found by `state_check.py`: no other action on
the site sits on a service in a different state from its register.

One South Australian and four other WA short numbers were also repaired by padding. Four agree
with the National Registers on name or provider (SE-00010775, SE-00014346, SE-00012714,
SE-00012969); the fifth (SE-00012903) is not on the map. One WA row prints nine digits ("SE-000130238") and is held in
`actions.json` as SE-00130238, a number in no saved National Registers copy; it is not on the map.

### 2. The media brief's action count double counts (wrong, and repeated in three lines)

`docs/media-brief.md` lines 18 to 20: "2,580 published enforcement actions listed against 1,592 of
the 17,894 mapped services ... A further 156 published actions belong to the services that could not
be placed and are not in that figure."

`site/public/data/actions.json` holds 2,579 actions on 1,591 service numbers today. 92 of those
numbers are not in `services.json` (not on the map) and carry 155 of the actions, the same 155 that
`meta.json` reports as `actions_on_services_not_placed`. So the unplaced actions are inside the
figure, not on top of it. On mapped services there are **2,424 actions on 1,499 of 17,891 services**.
The by-register line (21 to 22) and the matching line (37 to 38) inherit the same error. The site
itself does not make this mistake: its panel counts services, and those counts are right.

### 3. Tasmania: the date is published, the copy is stale, and the 403 no longer applies (wrong, out of date)

- Site, SE-00009943: "Emergency action notice ... date not published · not counted". The saved copy
  (`data/raw/tas-enforcement/2026-10-29T0819Z.html`) prints "Emergency Action Notice issued on
  29 January 2025 and amended on 4 February 2025." The date is published and falls inside the window,
  so the action should count.
- Media brief line 55: "Tasmania (29 October 2026): the page refused the project's reader (HTTP 403)."
  On 2026-12-15 the page answered 200 to the project's own reader and robots check
  (https://educationandcare.tas.gov.au/families-and-communities/published-enforcement-actions-under-the-national-law/).
  The live page now lists three actions with service numbers that the site does not have: emergency
  action notices for SE-00014070 and SE-00009893, and a compliance notice for SE-00009943.
- The saved Tasmanian copy's sidecar records a desktop browser User-Agent, not the project's named
  reader. The 29 October copy was therefore not taken by "the project's reader".

### 4. Old actions are shown beside the current provider with no note (misleading by position)

212 actions on 136 mapped services are dated before the service's "Last Service Approval Transfer
Date" in the National Registers (NSW 123, WA 79, SA 9, VIC 1; 143 are inside the counting window; 28
are State Administrative Tribunal proceedings). The detail panel lists them directly above "Approved
provider: [current provider] ... Holds N services on this map". The provider shown did not hold the
service when those actions were issued. In 14 WA cases and 2 SA cases the register's printed service
name and provider number differ from today's (for example SE-00012493, SE-00012984, SE-00012420,
SE-40005007, SE-00017362, SE-40008988). Nothing on the site says a service may have changed hands.
One of them, SE-00012513, is printed in the WA register with a different suburb as well as a
different name and provider; the sources do not settle whether that is a relocation or a register
error. Script: `transfer_check.py`, `wa_consistency.py`.

### 5. "name the provider without naming a service" is false for most provider-level actions (wrong)

`atlas.tsx` line 1060: "N published action(s) name the provider without naming a service." The site
holds 252 such actions (WA 113, SA 102, CTH 17, VIC 11, QLD 9). Re-read from the saved copies, 106 of
the 113 WA rows and all 11 VIC entries print a service approval number, and one more WA row prints a
service name. The service is simply not in the current National Registers, so the action could only
be attached to the provider. By the project's own table the same holds for most SA rows. The sentence
should say the service named is not in the current National Registers. Script:
`provider_level_check.py`.

### 6. "Rated by the [state] regulatory authority" is wrong for Excellent and for unrated services (wrong)

`atlas.tsx` line 994 prints "Rated by the {state} regulatory authority" for every service.

- 24 services on the map are rated Excellent. ACECQA says: "The Excellent rating is the highest
  recognition under the National Quality Framework (NQF), awarded by ACECQA"
  (https://www.acecqa.gov.au/assessment/excellent-rating, read 2026-12-15).
- 1,070 services are shown as "Not yet rated" with the same "Rated by" sentence under it, including
  the 26 that are not in the current National Registers export.

The same point touches `llms.txt` ("Quality ratings and approvals are issued by state and territory
regulatory authorities") and the brief's line 27. ACECQA's letter of 2026-12-08 says "We do not issue
the quality ratings for services" (`data/evidence/2026-12-08T0240Z-acecqa-consent.json`), and its
Excellent rating page says it awards that one. The two ACECQA sources are not reconciled here; the
safe wording excepts the Excellent rating.

### 7. "An enforcement action is not a prosecution or a conviction" sits under listed prosecutions (wrong as worded)

`atlas.tsx` line 1049 and brief line 60. The site lists 11 actions of type "Prosecution" on mapped
services (QLD 10, WA 1, the WA one being the false join in item 1) and 104 "Disciplinary proceedings
(State Administrative Tribunal)". For those entries the sentence contradicts the entry above it. The
About text has the accurate version: "A compliance notice, a prosecution and a conviction are
different things."

### 8. "Every approved service", "each state and territory", and the register total (overstated)

- `layout.tsx` description and `llms.txt`: "Every approved children's education and care service in
  Australia" and "Every approved service on the National Registers". 353 of the 18,218 services in
  the newest saved National Registers file are not on the map.
- `atlas.tsx` About and `meta.json`: "17,891 of 18,327 are on the map" of services "as listed on the
  National Registers". The newest saved file has 18,218 rows. The other 109 are service numbers seen
  only in enforcement registers (`data/processed/spine-unlisted.csv`, 109 rows of kind `service`).
  The brief's "18,330 in the National Registers on 12 December 2026" has the same problem.
- `meta.json` attribution, shown in About: "Enforcement actions: published by each state and
  territory regulatory authority". No territory register is collected, as About says two paragraphs
  earlier. `llms.txt` line 3 says "state, territory and Commonwealth regulators" likewise.
- About: 436 "have a suburb that does not match an ABS suburb name". 45 of the 436 have no state
  recorded at all (`services_unplaced["(none)"]`), which is not a suburb mismatch.

### 9. StartingBlocks as "the authoritative record" (unsupported)

`atlas.tsx` lines 1079, 1086 and 1157. The phrase is the project's own, from its request
(`docs/02-acecqa-consent-request.md` line 49). ACECQA's reply does not use it. ACECQA's Terms of Use
describe the national registers as what it "is required to establish, maintain and/or publish under
the Education and Care Services National Law" (https://www.acecqa.gov.au/terms-of-use, read
2026-12-15). No source read here calls StartingBlocks the authoritative record. The
StartingBlocks about page tried (https://www.startingblocks.gov.au/about-us) answered 404.

### 10. Smaller points

- SA coverage note (`meta.json`, shown in the state panel and service detail): "SA register: current
  compliance action". 252 of the 261 SA actions on the site come from the historical pages, back to
  November 2014.
- SA, SE-40021372, conditions from 7 September 2026: the site links
  https://www.esb.sa.gov.au/historical-compliance-action-2022-23. On 2026-12-15 that entry is on the
  current page instead. The action itself is unchanged.
- VIC, SE-40004566, 11 September 2026: shown as "Approval suspended". The register prints "Notice of
  suspension issued - service", where other entries print "Suspension of service approval". The
  source does not settle whether the approval was suspended on that date.
- About: "Counts and flags use the issue date". The Commonwealth register prints "Date of effect"
  (234 entries) or "Date of sentence" (10), not an issue date.
- `llms.txt`: "several regulators publish only some action types, or none". "Only some" is supported
  by the ACT, Tasmanian and Queensland pages. "Or none" has no source read here.
- VECRA published an October 2026 page (index dated 11 December 2026). The site's Victorian copy is
  dated 9 December and says so; this is lateness, not an error.

## Media brief: lines now out of date

| Line | Text | Current value |
|---|---|---|
| 3 | "site data built on 12 December 2026" | Built 2026-12-14T21:29Z (15 December AEDT) |
| 15 | "17,894 ... of 18,330 in the National Registers on 12 December 2026" | 17,891 of 18,327; the National Registers file of 14 December has 18,218 (item 8) |
| 16 | "16,824 of the 17,894 have a published quality rating" | 16,821 of 17,891. "436" is unchanged |
| 18 to 20 | "2,580 ... against 1,592 of the 17,894 mapped services ... A further 156" | 2,424 on 1,499 of 17,891 mapped services; a further 155 on 92 services not placed; 2,579 in all (item 2) |
| 21 to 22 | "Commonwealth 32, New South Wales 1,375, Queensland 13, South Australia 261, Tasmania 1, Victoria 112, Western Australia 786" | All 2,579: NSW 1,374, others unchanged. Mapped services only: Commonwealth 32, NSW 1,279, Queensland 13, SA 259, Tasmania 1, Victoria 109, WA 731 |
| 37 to 38 | "2,510 of the 2,580 ... The other 70 ... 24 South Australian" | All: 2,509 of 2,579, and 70 (32, 24, 13, 1). Mapped only: 2,355 of 2,424, and 69 (32, 23, 13, 1) |
| 51 | "The Northern Territory and the Australian Capital Territory are not collected yet." | Still true |
| 55 to 56 | "Tasmania (29 October 2026): the page refused the project's reader (HTTP 403)" | Answered 200 on 15 December; three newer actions are on the live page (item 3) |
| 57 to 59 | "One possible case is still to be checked: ... 166 ... 165" | Resolved: one action withheld on 2026-12-15 (`data/withheld-records.csv`; SE-00014723, 31 January 2025). The old address still serves the 166-row file |
| 60 | "An enforcement action is not a prosecution or a conviction." | See item 7 |
| 64 to 65 | "2,176 of the 17,894 services" | 2,175 of 17,891 |
| 75 | "none on 12 December 2026" | 1 withheld on 15 December 2026 |

## Data results by register

Checked means every action in `actions.json` for that register (mapped and unplaced services).

| Register | Checked | Matched | Wrong | Not settled | Notes |
|---|---|---|---|---|---|
| NSW | 1,374 | 1,374 | 0 | 0 | Number, date, type and linked file all found in my read of the 21 PDFs (1,736 rows). Printed names agree with the National Registers for 776 services; 64 services are in no saved National Registers copy. The one printed service row not on the site is the withheld record. |
| VIC | 112 | 111 | 0 | 1 | Number, date and linked page found for all 112. One type not settled (SE-40004566). |
| QLD | 13 | 13 | 0 | 0 | All name-only. Printed service name equals the National Registers name, date and linked document match. |
| SA | 261 | 261 | 0 | 0 | 237 by number, 24 by name. Six looked at by hand (spacing or a seven-digit number in the heading); all are the same service. |
| WA | 786 | 782 | 3 | 1 | 785 by number, 1 by name. Three false joins (item 1). SE-00012513 not settled (item 4). 53 actions are on services in no saved National Registers copy. |
| TAS | 1 | 0 | 1 | 0 | Number and type match; the date is printed but shown as not published (item 3). |
| CTH | 32 | 32 | 0 | 0 | All name-only. Service name, provider name, date of effect and sanction type found for all 32. |
| **All** | **2,579** | **2,573** | **4** | **2** | |

Common type names against printed types, all fair unless noted above: NSW "Issue of compliance
notice under Section 177", emergency action notice, enforceable undertaking, cancellation and
involuntary suspension files; VIC "Compliance notice issued" (87), "Emergency action notice issued"
(9), "Compliance direction issued" (9), "Amendment of service/provider approval" (5), suspension (2);
QLD "Approved provider fined ... Prosecution" (10), "Compliance notice" (3); SA notices and "conditions
were imposed"; WA "Compliance Notice", "Service Approval Conditions Imposed", "Disciplinary Proceedings
State Administrative Tribunal", cancellations, suspensions, "Prosecution"; CTH "Conditions on approval
under section 195F" (30) and two suspensions shown as "Child Care Subsidy sanction".

**Ratings.** 17,891 services on the site. 17,865 are in the newest saved National Registers file
(2026-12-14T0835Z): rating, rating date, state, provider number, service type and (where shown) name
match for all 17,865. The other 26 are not in that file and the site says so on each.

**Recomputed counts, all equal to what the site shows:** 17,891 placed of 18,327; 436 unplaced;
1,311 services with an action in the window (14 December 2024 to 13 December 2026), 1,281 by number
and 30 by name only; 1,499 with an action from any date; 16,821 rated (Excellent 24, Exceeding 2,947,
Meeting 12,676, Working Towards 1,165, Significant Improvement Required 9, not rated 1,070); the
eight state rows; 155 actions on 92 unplaced services; 1 withheld; 14,287 StartingBlocks links; every
service's own counters agree with its listed actions.

**Live sample, 2026-12-15, through the project's fetch (robots.txt checked on every hop):**

| Register | Live result |
|---|---|
| National Registers | Export read as the daily job reads it: 17,846 of 17,891 services have the same rating and date, 16 changed since capture, 29 are not in the live export. |
| NSW | Two files at the old education.nsw.gov.au address, which its robots.txt allows: both byte-identical to the held copies (166 and 189 rows; 353 site actions). The www.nsw.gov.au folder was not read. |
| VIC | June and September 2026 pages byte-identical to the held copies (18 site actions). Index now lists October 2026. |
| QLD | Page text identical to the held copy (13 of 13). |
| SA | Current and 2022-23 pages: one entry has moved between them (item 10); nothing else on the site's actions changed. |
| TAS | Reachable. The site's action is still listed; three more are not on the site. |
| WA | Not checked live (Caspio host disallows). |
| CTH | Not checked live (403 to the project's reader). |

## Claims and sources

Verdicts: holds, wrong, overstated (includes unsupported), out of date, not checked.

| # | Claim | Where | Verdict | Source |
|---|---|---|---|---|
| 1 | Non-commercial, independent, not run by a government agency or regulator | atlas About, header, llms | holds | Repository; no commercial code or tracking in `site/src` |
| 2 | Services approved under the NQF "as listed on the National Registers" | atlas About | overstated | Item 8; 109 are not listed |
| 3 | 17,891 of 18,327 on the map | atlas About | holds | Recount; `meta.json` |
| 4 | 436 unplaced, carrying 155 actions not in the map's counts | atlas About | holds | Recount |
| 5 | Unplaced because the suburb does not match an ABS suburb name | atlas About | overstated | Item 8; 45 have no state recorded |
| 6 | Placed at the centre of its suburb; street addresses never shown | atlas About, llms | holds | `scrapers/build_site_data.py` line 12; `services.json` has no address field |
| 7 | Regulators publish selected actions on their own sites, each in its own format | atlas About | holds | The eight saved register copies |
| 8 | Solid orange means matched by approval number | atlas key | wrong for 3 | Item 1 |
| 9 | Ring means matched by name only, not confirmed | atlas key, llms | holds | `atlas.tsx` lines 302 to 308; 70 actions flagged 0 |
| 10 | Grey is not evidence that a service is safe | atlas, brief | holds | Wording present at every flag |
| 11 | Counts are not comparable between states | atlas, brief | holds | Registers start in different years (rows 27 to 33) |
| 12 | Each action has a link to the regulator's record | atlas, brief | holds | All 2,579 actions carry a URL on the regulator's host |
| 13 | Counts and flags use the issue date | atlas About | overstated | Item 10; CTH prints date of effect |
| 14 | Window is 14 Dec 2024 to 13 Dec 2026 | atlas | holds | `meta.json`; counters recomputed |
| 15 | Matched by number where the register prints one, otherwise by name | atlas About | holds | Recount by flag, with the exceptions in item 1 |
| 16 | StartingBlocks is "the authoritative record" | atlas | overstated | Item 9 |
| 17 | StartingBlocks link made where exactly one page carries the name | atlas About | holds | `scrapers/build_site_data.py` lines 382 to 385 |
| 18 | Ratings captured 14 Dec 2026 | atlas | holds | `data/raw/acecqa-services/2026-12-14T0835Z.csv.gz` |
| 19 | Register capture dates (CTH, NSW, TAS 29 Oct; VIC 9 Dec; QLD, SA, WA 10 Dec) | atlas About | holds | Snapshot file names in `data/raw/` |
| 20 | CTH, NSW, TAS marked "not refreshed since" | atlas | holds | `site/src/lib/data.ts` `registerStale`; dates above |
| 21 | ACT and NT registers not collected yet | atlas About, brief | holds | No `data/raw/` folder for either |
| 22 | 1 action withheld | atlas About | holds | `data/withheld-records.csv` |
| 23 | "Rated by the {state} regulatory authority" | atlas detail | wrong | Item 6 |
| 24 | Source: ACECQA, National Registers | atlas detail | holds | Attribution agreed in `docs/02-acecqa-consent-request.md` line 42 |
| 25 | "An enforcement action is not a prosecution or a conviction" | atlas detail | wrong | Item 7 |
| 26 | "This approval is not in the current National Registers export" | atlas detail | holds | 26 services, none in the newest file |
| 27 | QLD register: 2017 onward, discretionary removal, no keys | meta coverage | holds | Saved copy has year tables 2017 to 2026 and no approval numbers; live page: "Removal of published information from the website is discretionary" (https://earlychildhood.qld.gov.au/regulation/compliance-and-enforcement/register-published-enforcement-actions) |
| 28 | VIC register: Jan 2026 onward, archive not collected | meta coverage | holds | Earliest action 16 Jan 2026; VECRA index points to earlier actions under the former division (https://www.vecra.vic.gov.au/enforcement-action) |
| 29 | NSW register: Jan 2025 onward, quarterly PDFs | meta coverage | holds | 21 PDFs, Q3 2024-25 to Q4 2025-26; earliest action 7 Jan 2025 |
| 30 | WA register: 2013 onward, finalised actions | meta coverage | holds | Saved table has a 2013 row; "publishes details after all court, tribunal or administrative action is finalised" (https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions) |
| 31 | SA register: current compliance action | meta coverage | overstated | Item 10 |
| 32 | TAS register: published enforcement actions under National Law | meta coverage | holds | Saved and live page, citing section 270(5) and regulation 227 |
| 33 | CTH register: rolling 12 months plus past registers | meta coverage | holds | Saved copy: "This register includes enforcement actions in the last 12 months"; past page "from 2018 onwards" |
| 34 | CTH register applies to CCS approved providers in every state | meta coverage | not checked | education.gov.au answers 403; the saved copy lists entries from several states but states no scope |
| 35 | "N published actions name the provider without naming a service" | atlas detail | wrong | Item 5 |
| 36 | Part of the named group (ABN) in the Modern Slavery Statements Register, with period | atlas detail | holds | All 8 statements read (https://modernslaveryregister.gov.au/statements/18433/ and seven more): ABN, name and reporting period match |
| 37 | Corporate groups matched by ABN only | meta attribution | holds | `scrapers/build_msr_group_edges.py`; ABNs on the eight pages |
| 38 | Enforcement actions published by "each state and territory regulatory authority" | meta attribution | wrong | Item 8 |
| 39 | Boundaries: ABS ASGS Edition 3, CC BY 4.0 | meta attribution, llms | holds | "All material presented on this website is provided under a Creative Commons Attribution 4.0 International licence" (https://www.abs.gov.au/website-privacy-copyright-and-disclaimer) |
| 40 | National Registers used with ACECQA's permission | meta attribution, llms, brief | holds | `data/evidence/2026-12-08T0240Z-acecqa-consent.json`: "ACECQA grants permission for the proposed non-commercial use" |
| 41 | Corrections address is hello@transparencyincare.org | atlas, llms, brief | holds | `site/src/lib/config.ts` |
| 42 | "Every fact here comes from a published record" | atlas About | holds | With the four exceptions in items 1 and 3 |
| 43 | "Every approved children's education and care service in Australia" | layout description | overstated | Item 8 |
| 44 | Map of every approved service joined to actions published by "state, territory and Commonwealth regulators" | llms line 3 | overstated | Item 8 |
| 45 | The ACT regulator publishes an Enforcement Actions Register | llms | holds | "The Enforcement Actions Register (Register) lists all publishable enforcement actions taken by CECA"; "updated quarterly ... available for a period of two years" (ACT page linked from llms.txt) |
| 46 | Quality Education and Care NT directs readers to Starting Blocks | llms | not checked | education.nt.gov.au answers 403 to the project's reader |
| 47 | The current NQS rating and rating date for each service | llms | holds | Ratings check, 17,865 of 17,865 |
| 48 | Ratings and approvals are issued by state and territory regulatory authorities | llms, brief | wrong for Excellent | Item 6 |
| 49 | ACECQA publishes them in the National Registers | llms, brief | holds | "These registers are updated daily from data held in the National Quality Agenda IT System" (https://www.acecqa.gov.au/resources/national-registers) |
| 50 | ACECQA is not a regulator | llms | holds | ACECQA letter: "ACECQA is not a regulator"; "the independent national authority that assists governments" (https://www.acecqa.gov.au/about-us) |
| 51 | Several regulators publish only some action types | llms | holds | ACT: "does not allow CECA to publish individual information about some actions"; TAS and QLD pages |
| 52 | "... or none" | llms | overstated | Item 10 |
| 53 | NSW and VECRA registers are CC BY 4.0 | llms, brief | holds | https://education.nsw.gov.au/rights-and-accountability/copyright; https://www.nsw.gov.au/nsw-government/about-website/copyright; https://www.vecra.vic.gov.au/copyright |
| 54 | QLD, SA, WA, TAS and CTH registers under their own terms | llms | holds | SA and WA terms read (rows 77, 78); the others make no licence claim |
| 55 | Source code and data pipeline at the GitHub address | llms, brief | holds | https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia answered 200 without sign-in |
| 56 | AI systems are welcome to read and cite | llms | holds | `layout.tsx` robots index and follow |
| 57 | Figures from the build of 12 December | brief 3 | out of date | Table above |
| 58 | No scores, rankings or commentary | brief | holds | `site/src` |
| 59 | The data stays under the regulators' terms | brief | holds | Rows 53, 77, 78 |
| 60 | 17,894 of 18,330 in the National Registers | brief 15 | out of date | Table above; also item 8 |
| 61 | 16,824 rated | brief 16 | out of date | 16,821 |
| 62 | 436 could not be placed | brief 16 | holds | Recount |
| 63 | 2,580 actions on 1,592 of the mapped services | brief 18 | wrong | Item 2 |
| 64 | A further 156 not in that figure | brief 19 | wrong | Item 2 |
| 65 | By register: 32, 1,375, 13, 261, 1, 112, 786 | brief 21 | out of date | Table above |
| 66 | Common type name, date and link on each action | brief 24 | holds | Data results |
| 67 | ACECQA's permission is not an endorsement | brief 29 | holds | The letter grants permission only |
| 68 | Registers used: NSW, VIC, QLD, SA, WA, TAS and the CTH CCS register | brief 31 | holds | `data/raw/` |
| 69 | 2,510 of 2,580 by number | brief 37 | out of date | Table above |
| 70 | 70 by name only: 32, 24, 13, 1 | brief 37 | out of date | Holds for all 2,579; 69 on mapped services |
| 71 | Copies start Jan 2025 (NSW), Jan 2026 (VIC), 2017 (QLD), 2013 (WA) | brief 45 | holds | Rows 27 to 30 |
| 72 | SA actions listed run from November 2014 | brief 47 | holds | Earliest SA action on site 7 Nov 2014 |
| 73 | NSW: robots rules exclude the folder; copy of 29 October | brief 52 | holds | `CLAUDE.md` known gaps; not re-read by design |
| 74 | WA: outside host excludes automated readers; copy of 10 December | brief 54 | holds | `CLAUDE.md` known gaps; not re-read by design |
| 75 | Tasmania refused the project's reader (403) | brief 55 | out of date | Item 3 |
| 76 | Commonwealth saved by hand from a browser | brief 56 | holds | Sidecar: status 0, role `current` |
| 77 | NSW 166 against 165 still to be checked | brief 57 | out of date | Resolved 2026-12-15 |
| 78 | An enforcement action is not a prosecution or a conviction | brief 60 | wrong | Item 7 |
| 79 | No individuals are named; names that may be a person's are withheld | brief 62 | holds | `services.json`: 2,175 null names; not re-derived here |
| 80 | 2,176 of 17,894 shown as "Name withheld" | brief 64 | out of date | 2,175 of 17,891 |
| 81 | National Registers content is not openly licensed | brief 68 | holds | ACECQA Terms of Use bind any copy of the registers (https://www.acecqa.gov.au/terms-of-use) |
| 82 | SA register is all rights reserved | brief 69 | holds | "© Government of South Australia. Published 2022. All rights reserved." (https://www.esb.sa.gov.au/copyright-disclaimer) |
| 83 | WA register is non-commercial use only | brief 70 | holds | "for your own personal use, for non-commercial educational purposes or for non-commercial use within your organisation" (https://www.wa.gov.au/terms-of-use#intellectual-property-rights) |
| 84 | None withheld on 12 December | brief 75 | out of date | 1 on 15 December |
| 85 | Method, saved copies and decisions are in the public repository | brief 79 | holds | All eight `data/raw/` register folders are committed in full |
| 86 | Tasmania's copy was taken by the project's reader | brief 55 | wrong | Item 3; sidecar User-Agent |

All live pages in this table were read on 2026-12-15.

## Could not be checked

- **WA, live.** The register rows are served by a Caspio host whose robots.txt disallows all
  addresses. Checked against the saved copy only.
- **Commonwealth, live.** education.gov.au answered 403 to the project's reader, for the page and
  for robots.txt. Checked against the saved copy only. Claim 34 is open for the same reason.
- **NT.** education.nt.gov.au answered 403. Claim 46 is open. No saved copy exists.
- **NSW at its new address.** The www.nsw.gov.au folder is disallowed and was not read. The 166
  against 165 difference therefore rests on the project's earlier note, not on this audit.
- **The National Law itself.** Statements about who rates and what may be published were checked
  against ACECQA's and the regulators' own pages and ACECQA's letter, not the Act's text.
- **Identity of services in no saved National Registers copy.** 82 NSW, 53 WA and 1 SA actions sit on
  service numbers that appear in no snapshot since 29 October 2026, so the printed name could not be
  compared with a register name. Number, date and type do match.
- **Provider-level actions.** The 252 were not checked one by one. The WA and VIC ones (124) were
  re-read; 121 were found by provider number and date.
- **The name-withholding rule.** Not re-derived. No withheld name was read into this note.
- **Omissions.** Whether every printed action reached the site was checked for NSW (complete bar the
  withheld record) and VIC (17 printed entries are held at provider level, item 5), not for the rest.

## Check scripts

In `research/2026-12-15-source-audit-scripts/`, as run on the day.

- `lib.py`: shared readers.
- `nsw_extract.py`, `nsw_compare.py`: NSW PDFs with `pdftotext -layout`, then every NSW site action.
- `vic_check.py`, `qld_check.py`, `sa_check.py`, `wa_check.py`, `cth_check.py`: each register.
- `wa_repaired_keys.py`, `wa_consistency.py`, `sa_vic_nsw_consistency.py`: printed name and provider
  against the National Registers (`--show` prints names; do not paste that output).
- `state_check.py`: register state against service state. Found item 1.
- `transfer_check.py`: actions dated before the last transfer date.
- `provider_level_check.py`: item 5.
- `ratings_check.py`: ratings and rating dates.
- `live_robots.py`, `live_fetch.py`, `live_compare.py`: live reads into `live/`, with `live/log.json`
  holding each address, time and hash.
