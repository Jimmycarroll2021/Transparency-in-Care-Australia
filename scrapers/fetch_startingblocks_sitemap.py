"""Snapshot the StartingBlocks.gov.au sitemap, so the site can link each service to its own page.

StartingBlocks service pages live at /find-child-care/<public id>/<slug>, where the public id is
an internal identifier, not the service approval number. The sitemap lists every page, one
request in all. robots.txt (read 2026-12-08) allows all user agents and sets
"Content-Signal: search=yes, ai-train=no, use=reference": building a search index and returning
hyperlinks is permitted. This project only links to the pages; it copies no page content.

build_site_data.py matches a service to a page when the normalised service name equals exactly
one sitemap slug. A check of 25 random matches on 2026-12-08 found the right service approval
number on all 25 pages (research/2026-12-08-startingblocks-links.md).

The snapshot goes to data/raw/startingblocks-sitemap/ (gitignored: large and reproducible).

Usage: python3 scrapers/fetch_startingblocks_sitemap.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers.common import fetch, write_snapshot

URL = "https://www.startingblocks.gov.au/sitemap.xml"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    fetched = fetch(URL)
    path = write_snapshot("startingblocks-sitemap", fetched, "xml")
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
