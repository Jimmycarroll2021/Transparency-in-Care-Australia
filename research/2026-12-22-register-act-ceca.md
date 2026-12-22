# Source audit: ACT Enforcement Actions register (captured 2026-12-22)

## Finding

The ACT regulator, Children's Education and Care Assurance (CECA), publishes an Enforcement Actions register on www.act.gov.au. It is an index page with one table per ACT region, and each row links to one page per enforcement action. Every entry page read prints a service approval number (SE-) and a provider approval number (PR-), so the register joins on the same keys as the others. The site's content is licensed CC BY 4.0, robots.txt allows the register and sets a 20 second crawl delay, and this project's own reader was answered 200 on the index and on all 37 entry pages. The source is cleared for collection on licence, robots and format. Publishing what it says is a separate step that waits for the owner ("publish ACT"): nothing from the register is committed or published by this note or by the collector written with it.

This replaces the ACT section of `research/2026-10-29-register-enforcement-sa-wa-tas-nt-act.md`, which found no register page (the old education.act.gov.au host answered 403 and the register was then reported as in development).

How pages were read: by the hub, running the register-auditor role itself, with this project's own reader (`scrapers.common.fetch`), which reads robots.txt first, keeps the host's crawl delay and re-checks robots on every redirect (five gaps between requests were shorter than the delay: section 4). Quoted words are from the saved page text. No helper, search summary or third-party copy was used. Independence limit: the same session wrote the collector; the release review of the pull request is the independent look.

No service, provider or person is named in this note. Counts are of register entries, not of services, unless stated.

## Summary table

Short names used below:

- **REG** = https://www.act.gov.au/education-and-training/education-service-providers/regulating-early-childhood-education-and-care/enforcement-actions-register
- **ENTRY** = an entry page, at REG followed by `/regions/<region>/<page name>`

| Item | Finding | Source URL | Read on | Confidence |
|---|---|---|---|---|
| Publisher | CECA, "the regulatory authority for education and care services in the ACT"; page metadata names the publisher as "Chief Minister Treasury and Economic Development Directorate" | REG | 2026-12-22 | High |
| Format | HTML. Index with one table per region ("Title", "Date released"); one linked page per action. No PDF, spreadsheet, CSV or API seen | REG | 2026-12-22 | High |
| Size | 37 entries, 30 distinct titles, in 8 of 10 regions (two regions print "No results were found") | REG | 2026-12-22 | High |
| Fields per entry | Suburb, Service ID, Service Name, Provider Name, Provider ID, Reason (summarised), Areas of Breach, Date of Enforcement Action, Type of Enforcement, Details (summarised). All ten on all 37 pages, in that order | ENTRY (37 read) | 2026-12-22 | High |
| Join keys | Service ID printed as `SE-` plus 8 digits and Provider ID as `PR-` plus 8 digits on all 37 | ENTRY (37 read) | 2026-12-22 | High |
| Street address | Not printed. Suburb only | ENTRY (37 read) | 2026-12-22 | High |
| Action types printed | "Compliance notice issued" 22, "Condition imposed" 7, "Notice of suspension issued" 4, "Emergency action notice issued" 4 | ENTRY (37 read) | 2026-12-22 | High |
| Action dates | 17 February 2026 to 21 September 2026, printed day/month/year | ENTRY (37 read) | 2026-12-22 | High |
| Release date | "30 November 2026" on all 37 rows of the index | REG | 2026-12-22 | High |
| Update cycle | "The register will be updated quarterly, and information will be available for a period of two years from publication." | REG | 2026-12-22 | High |
| What is left out | The page says infringement notices, compliance directions and prohibition notices are not published individually. The summary table has rows for compliance directions and prohibition notices, and none for infringement notices | REG | 2026-12-22 | High |
| Summary counts | A table by type and financial year, covering publishable and non-publishable actions and caution letters | REG | 2026-12-22 | High |
| Licence | CC BY 4.0 unless stated otherwise; credit "© Australian Capital Territory"; exclusions listed below | https://www.act.gov.au/copyright | 2026-12-22 | High |
| robots.txt | `User-agent: *`, `Crawl-delay: 20`; no rule matches REG or ENTRY | https://www.act.gov.au/robots.txt | 2026-12-22 | High |
| Access by this project's reader | 200 on the index, all 37 entry pages and the copyright page; no redirect | REG, ENTRY, copyright page | 2026-12-22 | High |
| Legal basis for publishing | The page says publication is "allowable under the National Law and Regulations"; it cites no section | REG | 2026-12-22 | Section numbers `[Verify This]` |

## 1. What the register says about itself

All from REG, read 2026-12-22.

| Point | Words on the page |
|---|---|
| Scope | "The Enforcement Actions Register (Register) lists all publishable enforcement actions taken by CECA, allowable under the National Law and Regulations." |
| Types it may publish | "compliance notices", "emergency action notices", "prosecutions", "enforceable undertakings", "suspension or cancellation of approvals or certificates (other than voluntary suspension or surrender)", "amendments to approvals or certificates for enforcement purposes" |
| Who may be identified (a list on the page, joined here with semicolons) | "This published information must not identify or lead to the identification of an individual other than: a provider; a person who is prosecuted for an offence under the National Law; a person with management or control of an education and care service (if the regulatory authority is satisfied that it is in the public interest to do so)." |
| Children | "The published information must not identify or lead to the identification of a child." |
| Timing | "Enforcement action information is only published after all legislative review periods are complete." |
| Early entries | "Where lawful, Register entries may be published earlier to support media releases." |
| Not published one by one | "The National Law does not allow CECA to publish individual information about some actions, including infringement notices, compliance directions and prohibition notices." |
| Counts | "This high-level summary includes both publishable and non-publishable enforcement actions and reflects the total number of enforcement actions taken." |

Consequences for this project:

- A provider can be an individual, and the register may name one. The collector therefore withholds a provider the shared rule reads as an individual, with the entry's free text, and writes no entry page's address on any row (section 5).
- An absent entry is not evidence that nothing happened: some action types are never listed, entries appear only after review periods end, and entries leave after two years.
- The register has no field that says an action has ended, been complied with or been withdrawn. The "Details" text sometimes does: each of the four suspension entries states a period or an end date there (one is 32 days). The collector does not read "Details", so a suspension that has ended would be listed with its start date and no end. This needs settling before any ACT entry is published.

## 2. Format, fields and join keys

Index (REG): a heading "Enforcement actions by region", then ten regions. Eight print a table with the header "Title" and "Date released"; the date cell links to the entry page. Two print "No results were found". Below that, "Enforcement actions summary" prints one count table (header "Type" then one column per financial year). There is no pagination.

Entry page (ENTRY): the page title is the entry's title followed by "- ACT Government". The body is a run of lines in the form **Label**: value, closed by a rule and a standing notice to families. The ten labels are the same, in the same order, on all 37 pages.

| Field as printed | Shape on the 37 pages | Goes to |
|---|---|---|
| Suburb | A suburb or place name | `suburb` (state is set to ACT; no postcode printed) |
| Service ID | `SE-` and 8 digits, all 37 | `service_approval_number`, with the printed value kept |
| Service Name | Text | `service_name` |
| Provider Name | Text | `provider_name`, unless withheld |
| Provider ID | `PR-` and 8 digits, all 37 | `provider_approval_number`, with the printed value kept |
| Reason for Enforcement Action (summarised) | One or more paragraphs | `reason` |
| Areas of Breach | One line per section or regulation, 1 to 11 lines | `legal_references`, as printed |
| Date of Enforcement Action | day/month/year, all 37 | `date_issued`, with the printed value kept |
| Type of Enforcement | One of four values (summary table) | `action_type`, with the printed value kept |
| Details of Enforcement Action Taken (summarised) | Paragraphs and lists; on the four suspension entries it states the period | Not carried into the table; kept in the saved page |

Each entry page also carries its own address in a `dcterms.identifier` tag, which lets a copy be checked as the page asked for.

Join keys against the National Registers copy held here (saved 2026-12-16), counted with the collector's output, nothing published:

- 37 entries name 30 distinct service numbers and 23 distinct provider numbers.
- 25 of the 37 entries (22 of the 30 services) carry a service number that is on that copy. All 25 are ACT services there, and all 25 print the same provider number as that copy.
- 12 entries (8 services) carry a service number that is not on that copy. They include all four suspension notices. The copy lists services with a current approval, so a suspended or closed service can be absent; whether that explains each of the eight was not checked.
- 34 of the 37 entries carry a provider number that is on the providers copy.
- Two entries print a suburb that differs from that copy (one spelling, one place name). The collector keeps the register's own text.

## 3. Licence

From https://www.act.gov.au/copyright (page dated 9 September 2026), read 2026-12-22:

- "Unless stated otherwise, the copyright of content on this website is owned by the Australian Capital Territory (ACT) and licensed under a Creative Commons Attribution 4.0 licence."
- Re-use is allowed (a list on the page, joined here with semicolons) "as long as you: give appropriate credit; provide a link to the license; make it clear if you’ve made any changes; comply with any other terms of the license."
- "The appropriate credit is © Australian Capital Territory".
- Not covered: third party material unless it says so; "any material on the website that states it is subject to specific conditions other than the Creative Commons Attribution 4.0 licence"; the Coat of Arms; symbols, logos and trademarks of the ACT or of any directorate or agency.
- Credit must not be given "in any way that suggests the ACT Government endorses you or your use".

The register page and the 37 entry pages state no other conditions. So the register text is CC BY 4.0.

What that does and does not settle:

- It settles copyright. If ACT entries are published, the site must credit "© Australian Capital Territory", link to the licence and say what was changed (for example that entries are summarised into this project's categories and that some text is withheld). That wording is not written; it is part of the publication step.
- It does not settle privacy. The licence is not a reason to show an individual's name; this project's own rule applies whatever the licence says.

## 4. robots.txt and access

From https://www.act.gov.au/robots.txt, read 2026-12-22:

- `User-agent: *` with `Crawl-delay: 20`, and a list of disallowed paths (among them `/search`, `/form`, `/images`, `/_media`, `/internal` and `/open-access/publications`). None is a prefix of the register's path, and no wildcard rule matches it.
- A second group, for the site's own search crawler, does not apply to this project.
- `scrapers.common.robots_allows` returns True for REG, for every entry page and for the copyright page, and the reader took the 20 second delay from the file.

Requests made by this project on 2026-12-22, all with its own reader and user agent, in four runs one after another (times in UTC):

| Run | Requests | Result |
|---|---|---|
| 1, from 04:52:19 | robots.txt twice (once to read it for this note, once by the reader, 0.05 seconds apart by the terminal log of that run, which was not kept), then REG 20 seconds after the first | 200; REG about 147 kB |
| 2, from 04:53:24 | robots.txt, then the 37 entry pages, the first at once and the rest 20 seconds apart, to 05:05:24 | all 200, none redirected, 37 different pages, each about 118 kB |
| 3, at 05:05:40 | robots.txt, then the copyright page at once | 200 |
| 4, at 05:10:08 | robots.txt, then REG again at once, to see whether a page is the same bytes twice | 200; it is not (a "Page generated" time and a form token change), so two captures of an unchanged register differ |

That is 45 requests in 18 minutes. The 20 second delay did not hold everywhere, and this is declared here as a departure:

- The reader did not count its own robots.txt request against the delay. In run 1 the two robots.txt requests were 0.05 seconds apart (REG then waited its 20 seconds). In runs 2, 3 and 4 the first page followed robots.txt at once. That is four gaps under a second.
- The delay is kept within a run, not between runs: run 3 began 16 seconds after the last entry page of run 2.
- Every gap between two pages inside a run was 20 seconds.

The reader is changed in the same pull request so that robots.txt counts against the delay (a test fails without it). A full capture by the collector is then one robots.txt request and 38 pages, each 20 seconds after the last, about 13 minutes. Saved as one gzipped file it is about 0.44 MB.

## 5. Privacy

- The register can name a provider who is an individual (section 1). No street address is printed.
- An entry page's address is built from the entry's title, so it carries the service's name, and can carry a person's name where the title does. The collector therefore never writes an entry's address to the table or its provenance file (every row links to the register page), names no file after it, and keeps it out of the log: the HTTP library's request log is turned down for the run, and any message the reader writes about an entry page is replaced whole by a fixed phrase. The release review failed the first two candidates here: it found the addresses in the log, found withheld service names spelled out in the addresses kept as links, and then found two forms of address a pattern did not catch.
- The capture file is different. It holds the pages as the regulator answered them, with every entry's address and every name printed, as each raw snapshot of every register does. Publishing would commit that file to the public repository. That is the owner's to weigh with "publish ACT".
- An entry page laid out in any way but the register's own is refused whole and the last good capture kept: the ten labelled lines, each once and none outside the entry; each one-line field a bold label followed by plain text, with no line break, link, second bold run or colon in it; an approval number alone in its field. Text in an unexpected place would otherwise reach a column nothing screens for a name. A name typed as plain text into the right field is not caught by this. Text printed before the first labelled line, and anything after the closing rule that is not a bold labelled line, is not read and leaves no note, so a second action printed there in another form would be missed.
- The suburb is written as printed and is not screened. Many ACT suburbs are surnames, so no rule here can tell a name typed into that field from a place; the same is true of every register this project reads.
- Run over the 37 saved pages with the shared rules as they stand, written to a scratch folder (counts only): 10 entries have the provider withheld as a possible individual, and with it their free text; in 5 of those the service name is withheld by the same rule. A further 5 entries have their reason text withheld by the shared prose rule, and a further 10 have the service name withheld by the shared name rule when the table is written. In all, 15 of 37 print no service name, 15 print no reason, 10 print no provider, and 14 are untouched. Every entry keeps its numbers, date, type and suburb, so each still joins by number. No entry address is in the table or its provenance file.
- At least three of the ten withheld providers are organisations by their printed form, not people. The shared rules withhold when unsure, and this note does not propose changing them: the name rule is the owner's.
- The summary count table names nobody.

## 6. Freshness

| Signal | Value | Where |
|---|---|---|
| Index page last changed | 30 November 2026 | page metadata (`dcterms.date`), REG |
| Entry pages created | 23 October 2026 (all 37) | page metadata, ENTRY |
| Entry pages last changed | 30 November or 1 December 2026 | page metadata, ENTRY |
| "Date released" | 30 November 2026 (all 37) | REG |
| Newest action date | 21 September 2026 | ENTRY |
| Summary table | "Table last updated: 30 Sept" (as printed, no year) | REG |
| Stated cycle | Quarterly; entries stay two years from publication | REG |

The register is new: this looks like its first release. A quarterly cycle means the next release is expected around the end of February 2027; that is an inference from the stated cycle, not something the page says.

## 7. The summary count table

Printed on REG under "Statutory and non-statutory enforcement actions issued by type and year". Totals as printed: 2024-25, 122; 2025-26, 154; 2026-27 to date, 41. The page says the table "includes both publishable and non-publishable enforcement actions". Caution letters, which the page defines as "A non-statutory action", are 99 of the 122, 115 of the 154 and 15 of the 41. Compliance notices are 12, 22 and 14. These are the regulator's counts of actions, not of services, and the page gives no denominator. For scale only: the National Registers copy of 2026-12-16 lists 361 ACT services.

The table is saved with the index page in each capture. The collector does not parse it.

## 8. What the collector does with this (not run on a schedule)

`scrapers/parse_act_enforcement.py`, with `tests/test_act_enforcement.py`:

- One capture is the index and every entry page it lists, saved as one file only if the whole capture passes its checks. A capture that is refused keeps the last good one. An entry page not laid out as the register's own is refused, not read.
- Every row links to the register page. An entry's own address is never written to the table or its provenance file and never logged; the capture file holds the pages as answered.
- A printed type is mapped to a category only when the whole of it is wording the register uses; anything else is kept as printed under "other".
- It is not in the weekly job or the offline rebuild, and no ACT capture or table is committed. A test holds that gate.

## Not checked

- The section of the National Law (ACT) that allows publication, and the prescribed information. The page cites none; the legislation site was not requested. `[Verify This]`.
- Whether the eight service numbers missing from the National Registers copy are suspended, closed or misprinted.
- Whether any of the ten withheld providers is in fact an individual. Only the printed form was looked at, by machine, with names masked.
- CECA media releases and annual report counts.
- StartingBlocks pages for ACT services, which the register page points families to.
- Whether CECA would rather be told before its register is republished. Contact is the owner's.

## Decisions that are the owner's

1. Whether and when to publish ACT entries ("publish ACT"). That step would add the collector to the weekly job and the offline rebuild, commit the first capture (the regulator's pages as answered, names and entry addresses included) and the table, add the CC BY credit and the changed-content statement to the site, and change the wording that now says the ACT's own register is not collected. It needs the site preview audit.
2. Whether the name rule should keep withholding organisations that print no company marker (at least three of the ten here).
3. Whether to carry the "Details" text and the summary count table. The suspension periods are in "Details": without them a suspension that has ended shows no end date.
4. Whether a row should link to its own entry page where no name on it is withheld. As built, every row links to the register page.

## Fetch log

| Address | Result on 2026-12-22 |
|---|---|
| https://www.act.gov.au/robots.txt | 200, requested five times (section 4), read |
| REG | 200, read twice, saved to scratch only |
| 37 entry pages under REG `/regions/` | 200 each, read, saved to scratch only |
| https://www.act.gov.au/copyright | 200, read |

Nothing was saved into `data/raw/` and nothing was committed from these pages. No page on any other host was requested.
