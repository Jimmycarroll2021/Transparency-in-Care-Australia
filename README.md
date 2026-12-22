# Transparency in Care Australia

A volunteer, non-commercial, public-interest project. It joins Australia's published childcare
regulatory records (quality ratings and enforcement actions from every regulator that publishes
them) into one honest, longitudinal record per service and provider.

**New to the project? Start with [`docs/03-handover.md`](docs/03-handover.md).**

## Status

Data collection and joining are working. There is no public website yet: one follows only after
legal review. ACECQA has given written permission (8 December 2026) for the non-commercial uses
set out in our request (`docs/02-acecqa-consent-request.md`), subject to its Terms of Use.

Quality ratings and service and provider approvals are issued by the state and territory
regulatory authorities, not by ACECQA. ACECQA publishes them in the National Registers.

| | |
|---|---|
| Enforcement actions collected | 3,543, from NSW, Victoria, Queensland, South Australia, Western Australia, Tasmania and the Commonwealth |
| Joined to an approved service or provider on the National Registers | 91.5 per cent; every remaining row carries a stated reason |
| Providers resolved to an ABN | 901 of the 1,210 with the largest footprint or any enforcement action |

These collection figures describe the pipeline snapshot, not all regulator publications.
The [ACT regulator's Enforcement Actions Register](https://www.act.gov.au/education-and-training/education-service-providers/regulating-early-childhood-education-and-care/enforcement-actions-register) has been collected since 22 December 2026 and is not in the figures above. [Quality Education and Care NT directs readers to Starting Blocks](https://education.nt.gov.au/committees-regulators-and-advisory-groups/quality-education-and-care-nt/enforcement-action-taken-by-regulatory-authority) for its published actions.

## How data is collected

Every collector follows the same rules (`scrapers/common.py`):

- It identifies itself with a User-Agent naming this project and a contact address. It never
  impersonates a browser or uses any AI crawler identity.
- It honours robots.txt and any crawl delay, and waits at least 1.5 seconds between requests to the
  same site.
- It fetches only what it needs, and skips files it already holds (checked by content hash).
- It aims to keep individuals' names out of processed outputs. Parsers withhold a name when it is
  classed as, or cannot be confirmed not to be, a person's name. This is a keyword heuristic, not a
  guarantee: it can miss a name or withhold an organisation. Raw snapshots in `data/raw/` are kept
  unchanged and can contain names as the source printed them.

| Source | What is fetched | How often |
|---|---|---|
| ACECQA National Registers | The two static CSV exports (services and providers), with the same cache-busting parameter the site's own Export button uses | Once a day |
| NSW Department of Education | Quarterly enforcement register PDFs, new files only | On demand |
| Victoria (VECRA) | Monthly enforcement pages (HTML only; archived PDF and Word files are excluded by robots.txt and are not fetched) | On demand |
| Queensland, Tasmania | One register page each | On demand |
| South Australia (ESB) | Current and historical compliance action pages | On demand |
| Australian Capital Territory (CECA) | The register page and the page it links for each action, 20 seconds apart as its robots.txt asks | Once a week |
| Western Australia (ECRU) | The public enforcement search form, read with a browser engine because it has no static page, under the project's own User-Agent | On demand |
| Commonwealth (Department of Education) | The enforcement register, saved by hand from a browser, because the site does not answer scripts | On demand |
| ABN Lookup | The official ABN Lookup web services, with a registered key | On demand |

Licences differ by source: NSW and Victorian content is CC BY 4.0, and so is the ACT's
(ACT entries: © Australian Capital Territory, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This site sorts each entry into its own categories and withholds some text.); National Registers data is used
with ACECQA's written permission for the agreed non-commercial purpose; South Australian and
Western Australian content is used for non-commercial research under their terms. See
`research/` for each source's audit.

## Documents

- [`docs/01-gap-analysis.md`](docs/01-gap-analysis.md): what the Four Corners investigations found,
  the public data sources, and the gaps this project addresses.
- [`docs/02-execution-plan.md`](docs/02-execution-plan.md): phases and workstreams.
- [`docs/03-handover.md`](docs/03-handover.md): state, licence position, how to run it, open work.
- [`docs/02-acecqa-consent-request.md`](docs/02-acecqa-consent-request.md): the consent request sent
  to ACECQA on 30 October 2026.
- [`research/`](research/): dated audits of every register (format, join keys, licence, window).
- [`data/gap-ledger.json`](data/gap-ledger.json): the transparency gaps and the evidence for each.

## Running it

Python 3.10 or later. `pip install -r requirements.txt`, then see the commands list in
`CLAUDE.md`. Tests: `pytest`.
