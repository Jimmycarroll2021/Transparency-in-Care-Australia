# StartingBlocks service page links

**Date:** 2026-12-08. **Question:** can the site link each service to its own StartingBlocks.gov.au
page, the authoritative record ACECQA's permission asks us to link to?

## Finding (High confidence)

Yes, for 14,189 of the 17,863 services on the map (79.4%), by service name.

- Service pages live at `https://www.startingblocks.gov.au/find-child-care/<public id>/<slug>`.
  The public id is a 26-character internal identifier, not the service approval number. Without the
  slug the URL answers 308 (redirect).
- `https://www.startingblocks.gov.au/sitemap.xml` lists 18,509 service pages (28,723 URLs in all;
  the `<loc>` host reads `http://localhost:3000`, a quirk of their build; the path is what matters).
- A service page carries its service approval number in the page data (seen: `SE-00001592` on
  `/find-child-care/01HGCPKZ7BJPKDAV7QDTSF6PN7/The-Lakes-Early-Learning-Centre`).
- Match rule: the normalised service name equals exactly one sitemap slug. 14,473 services match one
  page, 460 match several (not linked), 3,364 match none or have a withheld name (not linked).
- Check: 25 random single matches, fetched 2 seconds apart on 2026-12-08: the expected service
  approval number appeared on all 25 pages. With 25 of 25, the error rate is below about 11% at 95%
  confidence; the true rate is likely far lower, but it is not zero. The site says the link is by name
  and asks readers to check the approval number on the page.

## Licence and access

robots.txt (read 2026-12-08) allows all user agents and sets
`Content-Signal: search=yes, ai-train=no, use=reference`. "search" covers building a search index
and returning hyperlinks. The project fetches the sitemap once per build and copies no page content;
it only links. Named AI training crawlers are disallowed; this project uses none.

## Fallback

Services with no single match link to `https://www.startingblocks.gov.au/find-child-care` with the
service name, suburb and postcode shown, so the reader can search. No query-string search URL was
found.
