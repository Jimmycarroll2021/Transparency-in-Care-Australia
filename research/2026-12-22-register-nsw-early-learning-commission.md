# Source audit: NSW Early Learning Commission (captured 2026-12-22)

## Finding

The NSW Early Learning Commission is the body that now publishes the New South Wales enforcement record this project already reads: it says it began operating on 1 December 2025, it was formerly known as the NSW ECEC Regulatory Authority, and the old register address on education.nsw.gov.au now redirects (HTTP 302) to the Commission's section of www.nsw.gov.au. It is therefore not a second source but the same source under a new home. The quarterly PDFs sit in a folder that robots.txt on www.nsw.gov.au disallows (already known to the project, `docs/decisions.md`, 2026-12-18), and the prosecution and past undertaking PDFs sit under the same disallowed path. Three HTML pages that robots.txt does not disallow hold history the project does not read: past cancellations and suspensions (back to January 2021, with approval numbers), prosecutions and past enforceable undertakings (both without SE- or PR- numbers). The legal instrument that establishes the Commission, and the section numbers of any new publication duty, were not read: legislation.nsw.gov.au answered 403 to both statute pages tried.

How pages were read: by a register-auditor helper, through a fetch tool that passes each page to a small model. Quoted words and counts are as that tool returned them. The hub then checked four of them against the pages themselves with this project's own reader on 2026-12-22 (see "Hub check"). No register PDF, Word file or spreadsheet was fetched.

## Summary table

Short names used below, all on https://www.nsw.gov.au/departments-and-agencies/early-learning-commission :

- **ELC** = that address
- **REG** = https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register

| Item | Finding | Source URL | Read on | Confidence |
|---|---|---|---|---|
| Start of operations | 1 December 2025 | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do | 2026-12-22 | High |
| Former name | NSW ECEC Regulatory Authority | https://education.nsw.gov.au/early-childhood-education/leadership/news/child-safety-reforms-pass-the-nsw-parliament | 2026-12-22 | High |
| Legal instrument establishing it | Not read | https://legislation.nsw.gov.au (403) | 2026-12-22 | [Verify This] |
| Home of the enforcement register | www.nsw.gov.au, Commission section; old address redirects | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register | 2026-12-22 | High |
| Register format | HTML index, 21 PDF links (20 distinct files), January 2025 to June 2026 | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register | 2026-12-22 | Medium |
| Bulk CSV or API | None seen on any page read | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/regulatory-data | 2026-12-22 | Medium |
| Prosecutions | HTML list, 34 entries, no SE- or PR- numbers | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/prosecutions-register | 2026-12-22 | Medium |
| Past enforceable undertakings | HTML table, 28 entries, 18 January 2024 to 28 February 2025, "CA-" identifiers | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-enforceable-undertakings | 2026-12-22 | Medium |
| Past cancellations and suspensions | HTML tables, 28 January 2021 to 3 March 2025, PR- and SE- numbers printed in places | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-cancellations-and-suspensions | 2026-12-22 | Medium |
| Per-service compliance history online | Not found; services must display it at their premises | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/displaying-quality-history | 2026-12-22 | Medium |
| Licence | CC BY 4.0, with exclusions | https://www.nsw.gov.au/nsw-government/about-website/copyright | 2026-12-22 | High |
| robots.txt | `/sites/default/files/noindex/` disallowed for all agents | https://www.nsw.gov.au/robots.txt | 2026-12-22 | High |

## 1. Legal basis and start date

| Point | Evidence | URL (captured 2026-12-22) |
|---|---|---|
| Start | "The Commission commenced operation on 1 December 2025" | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do |
| Former name | "Prior to this the NSW Early Learning Commission was known as the NSW ECEC Regulatory Authority" | https://education.nsw.gov.au/early-childhood-education/leadership/news/child-safety-reforms-pass-the-nsw-parliament |
| Reporting line | "The Commission reports directly to the Minister for Education and Early Learning." | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do |
| Independence | The page refers to "a regulatory authority independent from the NSW Department of Education" as the review's recommendation | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do |
| Regulator role | "As the regulator for early learning, the NSW Early Learning Commission ensures the sector meets strict standards of safety, quality and compliance." | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do |
| Planned before it started (26 June 2025 release) | "A new standalone regulatory agency, independent of the NSW Department of Education, will be created" | https://education.nsw.gov.au/news/latest-news/putting-children-first-reform-for-early-childhood-sector |

Not established:

- The Act, order and section that set up the Commission, and the declaration that makes it (or its head) the Regulatory Authority under the National Law. No page read names them. `[Verify This]`: both legislation.nsw.gov.au statute pages answered 403. A web search result pointed to an administrative instrument on that site; it was not opened and is a lead only.
- The date from which it is formally the Regulatory Authority. In practice it describes itself as the regulator from 1 December 2025. `[Verify This]` for the formal date.

### 1b. New publication powers and duties

| Point | Evidence | In force | URL (captured 2026-12-22) |
|---|---|---|---|
| Amending Act | "Children (Education and Care Services National Law Application) Amendment Act 2025"; news item dated 30 October 2025 says the first group of reforms is in effect | Partly; "Other reforms will commence progressively over time" | https://education.nsw.gov.au/early-childhood-education/leadership/news/child-safety-reforms-pass-the-nsw-parliament |
| More publication | The same item lists "Enabling further publication of compliance information" | Which provision, and whether it has commenced: `[Verify This]` | https://education.nsw.gov.au/early-childhood-education/leadership/news/child-safety-reforms-pass-the-nsw-parliament |
| Power to publish | "Legislation in NSW gives the Commission powers to publish information about enforcement action" (no section cited) | Stated as current | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/compliance-enforcement-actions |
| Announced Ministerial Direction | "A new Ministerial Direction will mandate the Regulatory Authority publish all relevant detailed information" | Announced 26 June 2025; whether it was made, and its text, not found `[Verify This]` | https://education.nsw.gov.au/news/latest-news/putting-children-first-reform-for-early-childhood-sector |
| Display duty on providers (not a regulator publication) | Page cites section 172(3) and (4) of the National Law (NSW): "Displaying your compliance and quality history is required by law." | Stated as current; commencement date not given | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/displaying-quality-history |

Section 270 of the National Law is the expected home of the publication power. `[Verify This]`: its NSW text was not read.

## 2. Publisher and URL, and whether the home has changed

| Point | Finding | URL (captured 2026-12-22) |
|---|---|---|
| Publisher | NSW Early Learning Commission | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission |
| Register | "Published enforcement actions register" | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register |
| Old address | Redirects (302) to the register above | https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/compliance-and-enforcement-actions/register-of-published-enforcement-actions |
| Old Commission page | Redirects (302) to "What we do" | https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/about-the-early-learning-commission |
| Own separate host | None seen. The Commission's section is on www.nsw.gov.au | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission |

So the files this project reads are still the official ones, and the Commission is their publisher.

Changes compared with what the repository holds:

- The repository's collector and processed table still name the old education.nsw.gov.au register address (`scrapers/parse_nsw_enforcement.py:77`). It redirects today. The parser resolves links against the final address, so the redirect alone does not break link discovery (code read, not run).
- The PDF links are under `/sites/default/files/noindex/2026-11/`, including files for 2024-25. The repository's 2026-12-18 import already records that folder.
- New fields (reason, section of law): no change shown. The service file already had a reason column citing regulation numbers on 2026-10-29 (`research/2026-10-29-register-enforcement-nsw-vic-qld-cth.md`), and the parser already has `reason` and `legal_references`. The PDFs were not opened today, so their current columns are `[Verify This]`.
- Retention: the 2026-10-29 audit recorded a five year statement on the old page. No such statement was returned from today's register page or the compliance and enforcement actions page. `[Verify This]`.
- Attribution: the files are now on a site whose copyright page asks for different wording from the Department of Education's (section 8).

## 3. Contents

### 3a. Enforcement actions register

URL: https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register (captured 2026-12-22)

Scope in its words: "a historical record of the publishable enforcement actions issued by the regulatory authority since January 2025". Glossary: enforceable undertaking, compliance notice, emergency action notice, approval cancelled, suspension of service approval, suspension of provider approval.

PDF links by quarter (21 links, 20 distinct files):

| Quarter | Service actions | Service cancellations | Provider cancellations | Involuntary suspensions | Provider actions |
|---|---|---|---|---|---|
| April to June 2026 | yes | yes | yes | link points to the 2024-25 fourth quarter file | no |
| January to March 2026 | yes | yes | yes | yes | no |
| October to December 2025 | yes | yes | yes | yes | no |
| July to September 2025 | yes (marked updated 12 May 2026) | yes | yes | no | no |
| April to June 2025 | yes | yes | yes | yes | no |
| January to March 2025 | yes | no | no | no | yes |

The April to June 2026 suspensions link is `Q4_Involuntary_Suspensions_2024_2025.pdf`, the same address as the April to June 2025 one. This looks like a publisher's linking error: the file this project held for April to June 2026 is no longer linked (`docs/decisions.md`, 2026-12-18).

File columns were not read today. The 2026-10-29 audit of one service file recorded: Service name; Address; Service ID; Nature of enforcement action; Reason for enforcement action; Date issued; Details of action taken. No example row is copied here, to avoid naming a service.

### 3b. Other things published

| Item | Fields | SE- or PR- | Format | Window | Stated cadence | URL (captured 2026-12-22) |
|---|---|---|---|---|---|---|
| Prosecutions register | Provider or individual name; Service name; Date of action; Action taken; Date first posted; PDF per entry | Neither (0 of 34 entries) | HTML plus 34 PDFs | Actions 29 January 2021 to 20 August 2024; first posted 8 April 2021 to 4 February 2025 | "This information is published quarterly." | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/prosecutions-register |
| Past enforceable undertakings | Issued to; Service type; Date compliance action; Reason; Terms (PDF summary) | Neither; "CA-" identifiers | HTML table plus PDFs | 28 entries, 18 January 2024 to 28 February 2025 | None stated | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-enforceable-undertakings |
| Past cancellations and suspensions | Cancellations: name and address of service or provider, approved provider name, nature, date, grounds, reason. Suspensions: approval name, type, nature, start date, end date, reason | PR- and SE- printed in places (share of rows not counted) | HTML tables | 28 January 2021 to 3 March 2025; described as before March 2025 | None stated; entries appear after proceedings and appeals finish | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-cancellations-and-suspensions |
| Regulatory data (four pages: applications and approvals; compliance and enforcement; notifications and complaints; quality) | Aggregates, including breaches by service type and a top 5 of breaches | None stated | HTML | Latest quarter | Quarterly | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/regulatory-data |
| News items about individual suspensions | Free text | Not checked (not opened) | HTML | Not checked | None stated | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission |
| Service quality ratings | No per-service list found; the display guidance points to StartingBlocks | Not applicable | Not applicable | Not applicable | Not applicable | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/displaying-quality-history |

Observations:

- The prosecutions page says it is published quarterly, yet its newest entry was first posted on 4 February 2025. Whether there have been no publishable convictions since, or the page is behind, is `[Verify This]`.
- The prosecutions, past undertakings and past cancellations pages can name individuals. This project must not ingest or republish those names.
- Conditions on approvals: "Conditions on approvals are not published on this register" (https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/compliance-enforcement-actions).
- Penalty infringement notices: the page about them states nothing about publication and links no list of them (https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/penalty-infringement-notices).
- Prohibition notices: no NSW list was found on the pages read. `[Verify This]`.

## 4. Join keys

| Source | SE- | PR- | ABN or ACN | URL (captured 2026-12-22) |
|---|---|---|---|---|
| Quarterly PDFs | Yes (parsed by this project from the 2026-12-18 saves) | Yes, in provider files (same) | Not seen in the parser's fields | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register |
| Past cancellations and suspensions | Yes, in places | Yes, in places | Not checked | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-cancellations-and-suspensions |
| Prosecutions | No | No | Not checked | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/prosecutions-register |
| Past enforceable undertakings | No | No | Not checked | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-enforceable-undertakings |

## 5. Format

HTML index pages with linked PDFs, or HTML tables. No CSV, API or bulk download was seen on any page read. Captured 2026-12-22 from the URLs in section 3.

## 6. Coverage and window

New South Wales only. Quarterly files cover January 2025 to June 2026. At 22 December 2026 no July to September 2026 files were linked. Older history is split across the three HTML pages in section 3b. The register states "Resolved notices remain on the register as a historical record." and the same for resolved undertakings. No removal or retention period was found. (URL: https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register , captured 2026-12-22.)

## 7. Update cadence

The register page states no frequency; it is arranged by financial year quarter. The regulatory data and prosecutions pages say quarterly. No page read shows a last-updated date. Files can be revised after release (one is marked updated 12 May 2026). (URLs as in sections 3a and 3b, captured 2026-12-22.)

## 8. Licence and terms of use

URL: https://www.nsw.gov.au/nsw-government/about-website/copyright (captured 2026-12-22)

- "All material on this website is licensed under the Creative Commons Attribution 4.0 licence, except as noted below."
- Excluded: "The State's Coat of Arms and any other symbols, logos or trademarks of the State of NSW", third-party material unless stated to be under the licence, material stated to be under other conditions, and NESA content.
- Attribution asked: "© State of New South Wales. For current information go to" www.nsw.gov.au, keeping any notices that accompany the material.
- No clause on scraping, automated access or competing use was returned. No general consent route is given (only that the logo needs permission).
- Whether the PDFs carry their own notice: not checked `[Verify This]`.
- The disclaimer and privacy pages were not read.

## 9. robots.txt and bot protection

| Host | Position | URL (captured 2026-12-22) |
|---|---|---|
| www.nsw.gov.au | One group, `User-agent: *`. Includes "Disallow: /sites/default/files/noindex/" and `/*?*` (any query string). No Crawl-delay. The HTML pages in this note are not disallowed. All PDFs seen on the register, prosecutions and past undertakings pages are under the disallowed path | https://www.nsw.gov.au/robots.txt |
| education.nsw.gov.au | No rule matches the early childhood education paths. No Crawl-delay | https://education.nsw.gov.au/robots.txt |
| legislation.nsw.gov.au | Disallows `/admin/`, `/view/html/compare/`, `/view/*pdf/` for all. The two statute pages tried are not disallowed but answered 403 | https://legislation.nsw.gov.au/robots.txt |
| www.parliament.nsw.gov.au | robots.txt itself answered 403; host not used further | https://www.parliament.nsw.gov.au/robots.txt |
| www.acecqa.gov.au | robots.txt disallows everything for the agents "ClaudeBot", "anthropic-ai" and "Claude-Web" (among others). No page was fetched | https://www.acecqa.gov.au/robots.txt |

No bot challenge was seen on www.nsw.gov.au or education.nsw.gov.au.

## 10. What it does not publish that a parent or researcher would need

As far as the pages read show (captured 2026-12-22, URLs in section 3):

- A per-service record bringing together rating, compliance history and actions. Parents are expected to see the history displayed at the service (past 2 years).
- Confirmed breaches that led to no published action, per service.
- Infringement notices and conditions on approvals, per service.
- A machine-readable file (CSV or API), or one table across all quarters.
- SE- and PR- numbers on prosecutions and past undertakings.
- ABN or ACN.
- Outcomes over time, such as whether each notice was complied with.
- A last-updated date on any page, or a stated removal rule.
- Current quarter actions: the newest quarter linked ended on 30 June 2026.

## Fetch log

All on 2026-12-22. Some requests were sent in parallel batches, which did not meet the one at a time limit. www.nsw.gov.au received 11 page requests plus robots.txt, slightly over the guide of about 10.

| URL | Result |
|---|---|
| https://www.nsw.gov.au/robots.txt | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/prosecutions-register | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-enforceable-undertakings | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/past-cancellations-and-suspensions | 200 (long page, read in two parts) |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/displaying-quality-history | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/regulatory-data | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/compliance-enforcement-actions | 200 |
| https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/penalty-infringement-notices | 200 |
| https://www.nsw.gov.au/nsw-government/about-website/copyright | 200 |
| https://education.nsw.gov.au/robots.txt | 200 |
| https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/about-the-early-learning-commission | 302 to www.nsw.gov.au |
| https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/compliance-and-enforcement-actions/register-of-published-enforcement-actions | 302 to www.nsw.gov.au |
| https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/regulation-assessment-and-rating/regulatory-framework/the-children--education-and-care-services-national-law-applicati | 302 to www.nsw.gov.au (target not fetched) |
| https://education.nsw.gov.au/early-childhood-education/leadership/news/child-safety-reforms-pass-the-nsw-parliament | 200 |
| https://education.nsw.gov.au/news/latest-news/putting-children-first-reform-for-early-childhood-sector | 200 |
| https://legislation.nsw.gov.au/robots.txt | 200 |
| https://legislation.nsw.gov.au/view/html/asmade/act-2025-68 | 403 |
| https://legislation.nsw.gov.au/view/whole/html/inforce/current/act-2010-104 | 403 (second refusal; stopped on this host) |
| https://www.parliament.nsw.gov.au/robots.txt | 403 (stopped on this host) |
| https://www.acecqa.gov.au/robots.txt | 200 (no further request) |

Web searches were also used to find addresses. Their summaries are leads only and nothing above rests on them alone.

## Not checked

- Any PDF, Word file or spreadsheet.
- The Act as made, the Application Act, the National Law (NSW), any commencement proclamation, administrative order or Government Gazette.
- NSW Parliament material, including committee reports.
- https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/regulatory-framework/child-safety-national-law-changes (the most likely page to state the new publication changes; left unread because of the per-host limit).
- The four regulatory data pages, the directions and guidelines page, the ministerial charter letter, the expectations page and the news items.
- ACECQA pages.
- The raw HTML behind any quote or count.

## Open questions

1. Legal basis and section numbers: can someone read the two statute pages and the administrative instrument in an ordinary browser, or should a later session try legislation.nsw.gov.au again?
2. Was the announced Ministerial Direction on publication made, and what does it require?
3. Does the project want the three HTML history pages (from 2021)? They are new named findings, so the owner decides. Only entities and approved services could be used; the prosecutions page has no approval numbers, so joining it would need a match rule decision.
4. Should the NSW attribution line follow the www.nsw.gov.au wording? Wording shown to the public is the owner's.
5. The April to June 2026 suspensions link points at the wrong year's file. Reporting it to the Commission would be contact, which only the owner may make.
6. ACECQA's robots.txt names Anthropic agents. Should the project's agent sessions avoid www.acecqa.gov.au pages altogether?

## Hub check (2026-12-22)

Read with this project's own reader, which robots.txt on www.nsw.gov.au allows for these pages.

| Claim in this note | Result | URL |
|---|---|---|
| "The Commission commenced operation on 1 December 2025" | The page says so, in those words | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/what-we-do |
| "The Commission reports directly to the Minister for Education and Early Learning." | The page says so, in those words | Same page |
| Register scope: "the publishable enforcement actions issued by the regulatory authority since January 2025" | The page says so, in those words | https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register |
| 21 PDF links, 20 distinct files, all under the folder robots.txt disallows; the April to June 2026 suspensions link points at the 2024-25 file | Counted in the page's own HTML: 21 links, 20 distinct addresses, each under `/sites/default/files/noindex/2026-11/`; the fourth link and the nineteenth are the same file. No file was opened | Same page |

Not re-checked by the hub: the three history pages, the copyright page and the two news items.
