"""Every approval number a pinned register page prints is on the row of its own entry. No network.

The join forensics of 2026-12-22 (research/2026-12-22-join-residual-forensics.md) found numbers
the South Australian and Western Australian parsers did not read. These tests read the pages
those faults were on, entry by entry. They are pinned to those files, so a later capture cannot
fail them.
"""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup
from scrapers import parse_sa_enforcement as sa
from scrapers import parse_wa_enforcement as wa

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
DASHES = "\u2010-\u2015\u2212"
TOKEN = re.compile(rf"(?<![A-Za-z])(SE|PR)\s*[-:{DASHES}]?\s*(\d{{3,11}})(?!\d)", re.IGNORECASE)
KEY_COLUMNS = (
    "service_approval_number",
    "service_approval_number_raw",
    "provider_approval_number",
    "provider_approval_number_raw",
)


def tokens(text: str) -> set[tuple[str, int]]:
    return {(m.group(1).upper(), int(m.group(2))) for m in TOKEN.finditer(text)}


def not_on_row(printed: str, row: dict) -> set[tuple[str, int]]:
    return tokens(printed) - set().union(*(tokens(row[c] or "") for c in KEY_COLUMNS))


def test_every_number_on_the_pinned_sa_pages_is_on_the_row_of_its_entry():
    # The pages the build of 2026-12-18 read: the earlier years as saved on the 10th, and the
    # current page and 2022-23 as saved on the 15th (the later copy of a page replaces the earlier).
    newest = {
        page.name.split("Z-", 1)[1]: page
        for stamp in ("2026-12-10T2244Z", "2026-12-15T1509Z")
        for page in sorted((RAW / "sa-enforcement").glob(f"{stamp}-*.html"))
    }
    left: set[tuple[str, int]] = set()
    count = 0
    for page in newest.values():
        html = page.read_text(encoding="utf-8")
        body = sa.largest_body(BeautifulSoup(html, "lxml"))
        if body is None:
            continue
        entries = [
            entry
            for heading, section in sa.split_sections(body)
            if sa.is_action_section(heading, section)
            for entry in sa.split_entries(heading, sa.lines_of(section))
        ]
        rows = sa.parse_actions(
            html,
            source_document=page.name,
            captured_at="2026-12-15T15:09:00+00:00",
            period_label="",
        )
        for (heading, lines), row in zip(entries, rows, strict=True):
            left |= not_on_row(" ".join([heading, *lines]), row)
        count += len(rows)
    assert count == 456
    assert left == {
        ("SE", 10902),  # one heading names two services; the row is the first one's
        ("SE", 21094),  # printed a digit short in the action text; the heading prints it in full
        ("SE", 10164),  # a heading typed onto the last line of the entry above; it has its own row
    }


def test_every_number_on_the_pinned_wa_page_is_kept_as_printed_on_its_row():
    html = (RAW / "wa-enforcement" / "2026-12-18T0355Z.html").read_text(encoding="utf-8")
    table = BeautifulSoup(html, "html.parser").find("table", class_="cbResultSetTable")
    printed = wa._printed_rows(table)[1]
    rows = wa.parse_wa_html_table(html, "pinned", "2026-12-18T03:55:00+00:00")
    assert len(rows) == len(printed) == 948
    left = set().union(
        *(not_on_row(" ".join(cells), row) for cells, row in zip(printed, rows, strict=True))
    )
    # One provider cell prints the service's number in place of the provider's. The parser
    # removes it from the name and does not use it as a key (it says so in the notes).
    assert left == {("SE", 40013266)}
