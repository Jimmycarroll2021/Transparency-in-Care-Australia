"""Fetch and parse VECRA (Victoria) monthly enforcement action pages under the National Law.

Source: Victorian Early Childhood Regulation Authority, https://www.vecra.vic.gov.au/enforcement-action
Licence: CC BY 4.0, attribution "(c) Copyright State Government of Victoria"
(see research/2026-10-29-register-enforcement-nsw-vic-qld-cth.md, section 2).

Only HTML pages are fetched. robots.txt disallows the archived PDF and Word files, so the
historical years (2020 to 2025) are not collected here; their URLs are logged for the hub.

Outputs:
- data/raw/vecra-enforcement/<stamp>-index.html and <stamp>-<month>-<year>.html (+ .meta.json)
- data/processed/vecra-enforcement-actions.csv (one row per published action per service)
- data/processed/vecra-enforcement-monthly-counts.csv (summary table counts, the denominator)

Snapshot safety (scrapers/common.py), page by page (the index, the summary table and each monthly
page): a fetched page is checked before it is archived. A page that is not the page asked for (a
bot check, an error page, a redirect to another page), a page cut short, or one whose table this
parser cannot read (page_problem) is never written to data/raw. Nor is a page whose detail table
or summary count table has fewer than half the rows of its last good copy, unless --accept-shrink
is given after checking on the live register that the actions were really removed. A page that
passes is archived unless it is byte for byte the newest usable snapshot of that page. A page that
cannot be fetched (an HTTP error, robots.txt) keeps its last good snapshot too; after a request
with no answer at all (a timeout, a refused connection) the remaining pages are not tried. The
snapshot parsed for each page is always its newest usable one, so a bad file already on disk is
skipped with a warning and named in the provenance notes. If the index is refused or not fetched,
the pages its last good snapshot lists are fetched; with no usable index at all, no other page is
tried. A page held on disk that the index used in the run does not list is not fetched, and its
last good snapshot is still parsed. In fetch mode the provenance notes name every page refused or
not fetched, with the last good snapshot used for it or the fact that it was left out.
Nothing is written, and the previous outputs stay, when monthly pages exist on disk or are listed
in this run but none has a usable snapshot, or when the summary table or a monthly page has
snapshots on disk but no usable one: its rows would vanish from the outputs. A new page refused or
not fetched on its first fetch has no snapshot at all: it is left out, and named in the notes of
that fetch run. The index gives no row: with no usable snapshot it is left out, and named in the
provenance notes. With no monthly page at all, on disk or listed, the actions file is written with
no row.
Exit codes: 0 the outputs were written and, in fetch mode, every page held on disk or listed by the
index was fetched and archived or found unchanged; 1 nothing written, with --skip-fetch as in fetch
mode (so reparse_offline stops before it writes anything): no usable snapshot gave a row, monthly
pages exist but none has a usable snapshot, or the summary table or a monthly page has snapshots on
disk but no usable one (the ERROR line names it); 3 an interrupted reparse_offline run; 4 a page
was refused or not fetched (or, held on disk, not listed by the index) and the outputs were written
from the last good snapshots.

Run: python3 scrapers/parse_vecra_enforcement.py [--force] [--skip-fetch] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

if __package__ in (None, ""):  # allow `python3 scrapers/parse_vecra_enforcement.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers.common import (
    EXIT_KEPT_LAST_GOOD,
    PROCESSED_DIR,
    PROJECT_ROOT,
    RAW_DIR,
    USER_AGENT,
    Fetched,
    RobotsDisallowed,
    assign_record_ids,
    atomic_open,
    atomic_write_text,
    ensure_person_names,
    fetch,
    file_sha256,
    log,
    newest_usable,
    normalise_pr,
    normalise_se,
    note_withheld_subject,
    printed_fingerprint,
    refuse_if_reparse_incomplete,
    shrink_problem,
    skipped_snapshots,
    utc_stamp,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
)
from scrapers.profile_providers import name_is_withheld

SOURCE = "vecra-enforcement"
JURISDICTION = "VIC"
INDEX_URL = "https://www.vecra.vic.gov.au/enforcement-action"
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
ACTIONS_NAME = "vecra-enforcement-actions"
COUNTS_NAME = "vecra-enforcement-monthly-counts"

FIELDNAMES = [
    "record_id",
    "jurisdiction",
    "source_register",
    "source_document",
    "source_snapshot",
    "captured_at",
    "service_approval_number",
    "service_approval_number_raw",
    "provider_approval_number",
    "provider_approval_number_raw",
    "service_name",
    "provider_name",
    "address",
    "suburb",
    "state",
    "postcode",
    "action_type",
    "action_type_raw",
    "reason",
    "legal_references",
    "date_issued",
    "date_issued_raw",
    "period_label",
    "notes",
]

COUNT_FIELDNAMES = [
    "period_label",
    "action_type_raw",
    "count",
    "source_document",
    "captured_at",
    "count_raw",
    "section",
    "page_period_label",
    "source_snapshot",
]

MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
# Monthly pages, including multi-month pages such as april-may-2026 or january-march-2026.
PAGE_PATH = re.compile(
    rf"^/enforcement-actions-(?P<slug>(?:{MONTHS})(?:-(?:{MONTHS}))?-\d{{4}})/?$", re.IGNORECASE
)
SUMMARY_SLUG = "summary-table"
SUMMARY_PATH = "/enforcement-action-summary-table"
SUMMARY_URL = f"https://www.vecra.vic.gov.au{SUMMARY_PATH}"
ARCHIVE_FILE = re.compile(r"\.(pdf|docx?|xlsx?|csv)$", re.IGNORECASE)

_DASHES = "".join(chr(c) for c in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212))

# ---------------------------------------------------------------------------
# Small text helpers
# ---------------------------------------------------------------------------


def clean(text: str | None) -> str:
    """Collapse whitespace (including non-breaking spaces) and trim."""
    if text is None:
        return ""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def fold_apostrophes(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'")


def fold_dashes(text: str) -> str:
    """Replace Unicode dash variants with a plain hyphen so matching is simple."""
    return re.sub(f"[{_DASHES}]", "-", text)


def slug_to_label(slug: str) -> str:
    """'april-may-2026' -> 'April to May 2026'; 'august-2026' -> 'August 2026'."""
    parts = slug.split("-")
    year = parts[-1]
    months = [p.capitalize() for p in parts[:-1]]
    return f"{' to '.join(months)} {year}"


def parse_date(raw: str | None) -> str | None:
    """'3 August 2026' -> '2026-08-03'. None if it cannot be parsed."""
    text = clean(raw)
    if not text:
        return None
    for fmt in ("%d %B %Y", "%d %b %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Index discovery
# ---------------------------------------------------------------------------


def discover_pages(index_html: str, base_url: str = INDEX_URL) -> dict[str, str]:
    """Return {slug: absolute URL} for each monthly HTML page, plus the summary table page."""
    soup = BeautifulSoup(index_html, "lxml")
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, str(a["href"]).split("#")[0])
        parts = urlsplit(url)
        if parts.netloc.lower() not in {"www.vecra.vic.gov.au", "vecra.vic.gov.au"}:
            continue
        m = PAGE_PATH.match(parts.path)
        if m:
            slug = m.group("slug").lower()
            found.setdefault(slug, f"https://www.vecra.vic.gov.au/enforcement-actions-{slug}")
        elif parts.path.rstrip("/") == SUMMARY_PATH:
            found.setdefault(SUMMARY_SLUG, SUMMARY_URL)
    return found


def discover_archive_links(index_html: str, base_url: str = INDEX_URL) -> list[str]:
    """Archived PDF/Word/other files linked from the index. Logged, never fetched."""
    soup = BeautifulSoup(index_html, "lxml")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, str(a["href"]).split("#")[0])
        if ARCHIVE_FILE.search(urlsplit(url).path) and url not in links:
            links.append(url)
    return links


# ---------------------------------------------------------------------------
# Snapshots (named <stamp>-<label>.html, never overwritten)
# ---------------------------------------------------------------------------


def _snapshot_path(directory: Path, stamp: str, label: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stamp}-{label}.html"
    if not candidate.exists():
        return candidate
    seconds = common.utc_now().strftime("%S")
    candidate = directory / f"{stamp}{seconds}-{label}.html"
    n = 1
    while candidate.exists():
        candidate = directory / f"{stamp}{seconds}-{n}-{label}.html"
        n += 1
    return candidate


def write_named_snapshot(label: str, fetched: Fetched, *, extra_meta: dict | None = None) -> Path:
    """Like common.write_snapshot but keeps the page label in the file name."""
    path = _snapshot_path(RAW_DIR / SOURCE, utc_stamp(), label)
    path.write_bytes(fetched.content)
    meta = {
        "source": SOURCE,
        "url": fetched.url,
        "final_url": fetched.final_url,
        "status": fetched.status,
        "fetched_at": fetched.fetched_at,
        "content_type": fetched.content_type,
        "last_modified": fetched.last_modified,
        "etag": fetched.etag,
        "bytes": len(fetched.content),
        "sha256": fetched.sha256,
        "user_agent": USER_AGENT,
        "page_slug": label,
    }
    if extra_meta:
        meta.update(extra_meta)
    Path(f"{path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    log.info(
        "snapshot %s (%d bytes, sha256 %s)",
        path.relative_to(PROJECT_ROOT),
        len(fetched.content),
        fetched.sha256[:12],
    )
    return path


# The newest usable snapshot of each page (latest_snapshots) and the fetch run (collect) are in
# "Snapshot safety" below, after the parsing they rely on.


# ---------------------------------------------------------------------------
# Detail table parsing
# ---------------------------------------------------------------------------

LABELS = {
    "service": "service",
    "service approval number": "se",
    "approved provider name": "provider",
    "approved provider number": "pr",
}
LABEL_LINE = re.compile(r"^(?P<label>[A-Za-z][A-Za-z ,/()'-]{1,60}?)\s*:\s*(?P<value>.*)$")
ADDRESS_TAIL = re.compile(
    r"^(?P<rest>.*),\s*(?P<state>VIC|NSW|QLD|SA|WA|TAS|NT|ACT)\s*,?\s*(?P<postcode>\d{4})\s*$",
    re.IGNORECASE,
)
ENTITY_MARKER = re.compile(
    r"\b(pty|ltd|limited|inc|incorporated|council|association|co-?operative|trust|foundation|"
    r"school|college|church|university|institute|department|corporation|company|society|"
    r"kindergarten|centre|center|care|learning|education|services|group|australia|"
    r"limited partnership|ymca|ywca|shire|city of|trustee)\b",
    re.IGNORECASE,
)
PERSON_LABELS = re.compile(
    r"nominated supervisor|educator name|person|individual|staff member|volunteer|"
    r"responsible person|certified supervisor|name of",
    re.IGNORECASE,
)
LEGAL_REF = re.compile(
    r"\b(?:Sections?|Regulations?)(?:\s+on)?\s+\d+[A-Z]*(?:\([A-Za-z0-9]+\))*",
    re.IGNORECASE,
)


def cell_lines(cell: Tag) -> list[str]:
    """Text of a cell as lines, splitting on <br> and block elements."""
    clone = BeautifulSoup(str(cell), "lxml")
    for br in clone.find_all("br"):
        br.replace_with("\n")
    for block in clone.find_all(["p", "li", "div", "ul", "ol"]):
        block.insert_before("\n")
        block.insert_after("\n")
    text = clone.get_text()
    return [clean(line) for line in text.split("\n") if clean(line)]


def split_address(address: str | None) -> tuple[str | None, str | None, str | None]:
    """(suburb, state, postcode) from '28 Laurel Cres, Campbellfield, Vic, 3061'; else nulls."""
    if not address:
        return None, None, None
    m = ADDRESS_TAIL.match(address)
    if not m:
        return None, None, None
    rest_parts = [p.strip() for p in m.group("rest").split(",") if p.strip()]
    suburb = rest_parts[-1] if len(rest_parts) >= 2 else None
    return suburb, m.group("state").upper(), m.group("postcode")


def parse_details_cell(cell: Tag) -> dict:
    """Split the packed first cell into service, address and approval numbers."""
    lines = cell_lines(cell)
    fields: dict[str, str] = {}
    address_lines: list[str] = []
    dropped_person_fields = 0
    current: str | None = None
    for line in lines:
        m = LABEL_LINE.match(fold_dashes(line))
        label = clean(m.group("label")).lower() if m else None
        if m and label in LABELS:
            current = LABELS[label]
            fields[current] = clean(line.split(":", 1)[1])
            continue
        if m and PERSON_LABELS.search(label or ""):
            # Person-level field: dropped at ingest, counted only. The value is kept in memory
            # for the prose rule's name set and never written.
            dropped_person_fields += 1
            note_withheld_subject(clean(line.split(":", 1)[1]))
            current = "_person"
            continue
        if current == "service":
            address_lines.append(line)
        elif current == "_person":
            continue
        elif current in {"se", "pr", "provider"} and not fields.get(current):
            fields[current] = line
        elif current is None:
            address_lines.append(line)
    address = clean(", ".join(address_lines)) or None
    suburb, state, postcode = split_address(address)
    se_raw = fields.get("se") or None
    pr_raw = fields.get("pr") or None
    return {
        "service_name": fields.get("service") or None,
        "address": address,
        "suburb": suburb,
        "state": state,
        "postcode": postcode,
        "service_approval_number_raw": se_raw,
        "service_approval_number": normalise_se(se_raw),
        "provider_approval_number_raw": pr_raw,
        "provider_approval_number": normalise_pr(pr_raw),
        "provider_name": fields.get("provider") or None,
        "dropped_person_fields": dropped_person_fields,
    }


def extract_legal_references(text: str | None) -> list[str]:
    """Section and regulation citations as printed, de-duplicated in order of appearance."""
    refs: list[str] = []
    for m in LEGAL_REF.finditer(text or ""):
        ref = clean(re.sub(r"\s+on\s+", " ", m.group(0), flags=re.IGNORECASE))
        if ref not in refs:
            refs.append(ref)
    return refs


def reason_text(cell: Tag) -> str | None:
    """Reason cell as one line: intro sentence, then list items separated by '; '."""
    lines = cell_lines(cell)
    if not lines:
        return None
    items = [ln.lstrip("• ").strip() for ln in lines]
    head = items[0]
    rest = [i for i in items[1:] if i]
    if not rest:
        return head
    return f"{head} " + "; ".join(rest)


def map_action_type(raw: str) -> str:
    """Conservative mapping to the schema enum. Ambiguous or unknown text maps to 'other'."""
    text = fold_dashes(raw).lower()
    hits: set[str] = set()
    if "direction to suspend" in text:
        hits.add("direction_to_exclude")
    elif "suspension" in text or "suspend" in text:
        hits.add("approval_suspended")
    if "compliance notice" in text:
        hits.add("compliance_notice")
    if "compliance direction" in text:
        hits.add("compliance_direction")
    if "emergency action" in text:
        hits.add("emergency_action_notice")
    if "enforceable undertaking" in text:
        hits.add("enforceable_undertaking")
    if "prohibition" in text:
        hits.add("prohibition_notice")
    if "show cause" in text:
        hits.add("show_cause_notice")
    if "prosecution" in text:
        hits.add("prosecution")
    if "infringement" in text:
        hits.add("infringement_notice")
    if "cancel" in text:
        hits.add("approval_cancelled")
    if "amend" in text:
        hits.add("approval_amended")
    if "condition" in text:
        hits.add("condition_imposed")
    return hits.pop() if len(hits) == 1 else "other"


def header_texts(table: Tag) -> list[str]:
    first = table.find("tr")
    if first is None:
        return []
    return [clean(c.get_text(" ")) for c in first.find_all(["th", "td"])]


def find_tables(soup: BeautifulSoup) -> tuple[Tag | None, Tag | None]:
    """(summary table, detail table) identified by header text."""
    summary = detail = None
    for table in soup.find_all("table"):
        heads = " ".join(header_texts(table)).lower()
        if "compliance action type" in heads and summary is None:
            summary = table
        elif "reason for enforcement action" in heads and detail is None:
            detail = table
    return summary, detail


def parse_actions(
    html: str,
    *,
    source_document: str,
    captured_at: str,
    period_label: str,
    source_snapshot: str | None = None,
) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    _, detail = find_tables(soup)
    if detail is None:
        log.warning("no detail table in %s", source_document)
        return []
    rows: list[dict] = []
    for tr in detail.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 4:
            continue
        info = parse_details_cell(cells[0])
        action_raw = clean(cells[1].get_text(" "))
        reason = reason_text(cells[2])
        date_raw = clean(cells[3].get_text(" ")) or None
        date_iso = parse_date(date_raw)
        refs = extract_legal_references(reason)

        notes: list[str] = []
        stripped = info.pop("dropped_person_fields")
        if stripped:
            notes.append(f"{stripped} personal name or person field(s) removed at ingest")
        if info["service_approval_number"] is None:
            notes.append("service approval number missing or unparsable; set to null")
        if info["provider_approval_number"] is None:
            notes.append("provider approval number missing or unparsable; set to null")
        if date_raw and date_iso is None:
            notes.append(f"date not parsable: {date_raw!r}")
        if not date_raw:
            notes.append("date missing")
        withheld_marker = None
        if info["provider_name"] and (
            not ENTITY_MARKER.search(info["provider_name"])
            or name_is_withheld(info["provider_name"])
        ):
            # Likely a sole trader approved in their own name, or a name the shared fail-closed
            # rule does not accept as an organisation. Rule 2: never name individuals.
            subject_raw = info["provider_name"]
            info["provider_name"] = None
            withheld_marker = (
                "provider name withheld: no company or organisation marker, may be an individual"
            )
        if "children's services act" in fold_apostrophes(reason or "").lower():
            notes.append("action cites the Children's Services Act; references are to that Act")
        if info["address"] and info["state"] is None:
            notes.append("address not separable into suburb, state and postcode")
        if not refs:
            notes.append("no legal reference found in reason")

        row = {
            "record_id": None,  # set below from non-name facts (assign_record_ids)
            # In-memory only, never written: the printed row, to find a row printed twice.
            "_fingerprint": printed_fingerprint(*(clean(c.get_text(" ")) for c in cells)),
            "jurisdiction": JURISDICTION,
            "source_register": INDEX_URL,
            "source_document": source_document,
            "source_snapshot": source_snapshot,
            "captured_at": captured_at,
            **info,
            "action_type": map_action_type(action_raw),
            "action_type_raw": action_raw,
            "reason": reason,
            "legal_references": json.dumps(refs, ensure_ascii=False),
            "date_issued": date_iso,
            "date_issued_raw": date_raw,
            "period_label": period_label,
            "notes": " | ".join(notes) if notes else None,
        }
        if withheld_marker:
            withhold_free_text(row, (withheld_marker,))
            note_withheld_subject(subject_raw)  # in-memory name set, never written
        rows.append(row)
    assign_record_ids(rows)
    # After the ids: the id never depends on what the prose or URL rule withholds.
    withhold_prose_naming_people(rows)  # shared prose rule, every row
    return rows


# ---------------------------------------------------------------------------
# Summary count table
# ---------------------------------------------------------------------------


def parse_count(raw: str) -> int | None:
    """'318' -> 318; '-' (a dash printed for nil) -> 0; blank or other text -> None."""
    text = fold_dashes(clean(raw))
    if re.fullmatch(r"\d[\d,]*", text):
        return int(text.replace(",", ""))
    if text == "-":
        return 0
    return None


def parse_counts(
    html: str,
    *,
    source_document: str,
    captured_at: str,
    page_period_label: str,
    source_snapshot: str | None = None,
) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    summary, _ = find_tables(soup)
    if summary is None:
        log.warning("no summary table in %s", source_document)
        return []
    return count_rows_of(
        summary,
        source_document=source_document,
        captured_at=captured_at,
        page_period_label=page_period_label,
        source_snapshot=source_snapshot,
    )


def count_rows_of(
    summary: Tag,
    *,
    source_document: str,
    captured_at: str,
    page_period_label: str,
    source_snapshot: str | None = None,
) -> list[dict]:
    """The count rows of a summary count table (parse_counts, once the table is found)."""
    heads = header_texts(summary)
    period_labels = [h or page_period_label for h in heads[1:]] or [page_period_label]
    out: list[dict] = []
    section: str | None = None
    for tr in summary.find_all("tr")[1:]:
        cells = tr.find_all(["td", "th"])
        if not cells:
            continue
        label = clean(cells[0].get_text(" "))
        values = [clean(c.get_text(" ")) for c in cells[1:]]
        if not label:
            continue
        is_bold = cells[0].find(["strong", "b"]) is not None
        if is_bold and all(v == "" for v in values):
            section = label
            continue
        for i, period in enumerate(period_labels):
            raw = values[i] if i < len(values) else ""
            out.append(
                {
                    "period_label": period,
                    "action_type_raw": label,
                    "count": parse_count(raw),
                    "source_document": source_document,
                    "captured_at": captured_at,
                    "count_raw": raw,
                    "section": None if label.lower() == "grand total" else section,
                    "page_period_label": page_period_label,
                    "source_snapshot": source_snapshot,
                }
            )
    return out


# ---------------------------------------------------------------------------
# Snapshot safety: which pages may become a usable snapshot (scrapers/common.py)
# ---------------------------------------------------------------------------

# Each page is its own unit: the index ("index"), the summary table (SUMMARY_SLUG) and each
# monthly or multi-month page (its URL slug). Snapshots of one page share the sidecar page_slug.
INDEX_SLUG = "index"
INDEX_PATH = urlsplit(INDEX_URL).path
VECRA_HOSTS = frozenset({"www.vecra.vic.gov.au", "vecra.vic.gov.au"})

# Why a page is not used: short fixed phrases, never page text (a page can name individuals).
# A page that is not the page asked for at all (a bot check, an error page, a redirect) ...
NOT_REGISTER_PAGE = "not the register page: no heading, title or canonical link naming this page"
REDIRECTED = "not the register page: served from another address"
# ... is told apart from the right page that this parser cannot read in full.
CUT_SHORT = "register page cut short: no closing html tag"
NO_PAGES_LISTED = "register page the parser cannot read: the index lists no enforcement page"
NO_COUNT_TABLE = "register page the parser cannot read: no summary count table"
NO_COUNT_ROWS = "register page the parser cannot read: no rows in the summary count table"
NO_DETAIL_TABLE = "register page the parser cannot read: no detail table"
SIDECAR_INCOMPLETE = "snapshot sidecar has no url or fetched_at"

# The tables whose rows the shrink guard compares, as its reasons name them.
DETAIL_TABLE = "detail table"
COUNT_TABLE = "summary count table"

# Every genuine page ends with </html> (checked on all 15 snapshots of 2026-10-29 and
# 2026-12-09). A comment after it is allowed (common.ends_with_closing_html).


def page_path(slug: str) -> str:
    """The address path of a page: the index, the summary table or a monthly page."""
    if slug == INDEX_SLUG:
        return INDEX_PATH
    if slug == SUMMARY_SLUG:
        return SUMMARY_PATH
    return f"/enforcement-actions-{slug}"


def _words(text: str | None) -> list[str]:
    """The lower-case words of a heading: dashes, spacing and punctuation ignored."""
    return re.findall(r"[a-z0-9]+", fold_dashes(clean(text)).casefold())


def page_heading(slug: str) -> list[str]:
    """The words of a page's own heading, as its h1 and its title (before ' | ') print them on
    every genuine snapshot: 'Enforcement action', 'Enforcement action summary table' and
    'Enforcement actions - August 2026' (a dash, en dash or none)."""
    if slug == INDEX_SLUG:
        return _words("Enforcement action")
    if slug == SUMMARY_SLUG:
        return _words("Enforcement action summary table")
    return _words(f"Enforcement actions - {slug_to_label(slug)}")


def _is_address_of(url: str | None, slug: str) -> bool:
    """True when `url` is this page's address on a VECRA host (a trailing slash is ignored)."""
    if not url:
        return False
    parts = urlsplit(urljoin(f"https://www.vecra.vic.gov.au{page_path(slug)}", url))
    return (parts.hostname or "") in VECRA_HOSTS and (
        parts.path.rstrip("/").lower() == page_path(slug).lower()
    )


def _names_this_page(soup: BeautifulSoup, slug: str) -> bool:
    """True when the page's canonical link, its h1 or its title names this very page. Any one is
    enough, so that a reworded heading alone does not refuse a genuine page; a bot check or an
    error page has none of them, and another VECRA page names itself, not this one."""
    for link in soup.find_all("link", href=True):
        rel = link.get("rel") or []
        rels = rel.split() if isinstance(rel, str) else rel
        if "canonical" in {r.lower() for r in rels} and _is_address_of(str(link["href"]), slug):
            return True
    heading = page_heading(slug)
    if any(_words(h.get_text(" ")) == heading for h in soup.find_all("h1")):
        return True
    title = soup.title.get_text(" ") if soup.title is not None else ""
    return bool(title) and _words(title.split("|")[0]) == heading


def judge_page(
    slug: str, html: str, final_url: str | None = None
) -> tuple[str | None, dict[str, int]]:
    """(page_problem's reason or None, {table: rows} for the shrink guard).

    The rows are those this parser reads from the page: for a monthly page its detail table (the
    rows parse_actions reads) and its own summary count table (parse_counts; 0 when the page has
    none), for the summary page its count table, and nothing for the index, which has no rows of
    its own. Pure: it reads and judges, and never writes, logs or notes a name."""
    if final_url and not _is_address_of(final_url, slug):
        return REDIRECTED, {}
    soup = BeautifulSoup(html, "lxml")
    if not _names_this_page(soup, slug):
        return NOT_REGISTER_PAGE, {}
    if not common.ends_with_closing_html(html[-8192:]):
        return CUT_SHORT, {}
    if slug == INDEX_SLUG:
        # The index is judged by the pages it lists. One is enough (the summary table counts): a
        # genuine index may list no monthly page for a while, for example once VECRA moves a
        # finished year into its PDF archive [Verify This].
        return (None, {}) if discover_pages(html) else (NO_PAGES_LISTED, {})
    summary, detail = find_tables(soup)
    counts = 0
    if summary is not None:
        counts = len(
            count_rows_of(summary, source_document="", captured_at="", page_period_label="")
        )
    if slug == SUMMARY_SLUG:
        # The summary table lists every action type, with a dash where the count is nil, so a
        # genuine one always has rows.
        if summary is None:
            return NO_COUNT_TABLE, {}
        return (None, {COUNT_TABLE: counts}) if counts else (NO_COUNT_ROWS, {})
    # A monthly page. Its own summary count table is optional: the January to March, April to May
    # and June 2026 pages have none. Its detail table must be there (a soft error page in the
    # site's layout has none), but it may have no rows: a genuine page can, for example when VECRA
    # withdraws every action of a month or publishes a month's counts first [Verify This]. A drop
    # against the last good copy is for the shrink guard, so --accept-shrink can admit a real
    # withdrawal. The detail rows mirror parse_actions: each row with four or more cells.
    if detail is None:
        return NO_DETAIL_TABLE, {}
    rows = sum(1 for tr in detail.find_all("tr") if len(tr.find_all("td")) >= 4)
    return None, {DETAIL_TABLE: rows, COUNT_TABLE: counts}


def page_problem(slug: str, html: str, final_url: str | None = None) -> str | None:
    """Why `html` cannot be used as the page `slug` ("index", "summary-table" or a monthly slug
    such as "august-2026"), as a short fixed phrase, or None.

    "not the register page" means the page is not the page asked for: it was served from another
    address (`final_url`, when known), or no canonical link, h1 or title names it.
    "register page cut short" and "register page the parser cannot read" mean it is the page but
    it has no closing html tag, or (by kind) the index lists no enforcement page, the summary page
    has no count table or no count rows, or the monthly page has no detail table. A monthly page
    whose detail table has no rows is a register page (judge_page says why).
    Pure: it reads and judges, and never writes, logs or notes a name."""
    return judge_page(slug, html, final_url)[0]


def shrunk_table(
    rows: dict[str, int], previous: dict[str, int] | None
) -> tuple[str, int, int] | None:
    """(table, its rows, its rows in the last good copy) for the first table of a page whose rows
    fell below common.shrink_problem's floor against the last good copy (`previous`), or None. A
    table the last good copy did not have, or had with too few rows to judge, is never refused."""
    for table, count in rows.items():
        before = (previous or {}).get(table)
        if before is not None and shrink_problem(count, before):
            return table, count, before
    return None


def shrink_reason(rows: dict[str, int], previous: dict[str, int] | None) -> str | None:
    """Why a page's rows are refused against those of its last good copy (`previous`): the table
    shrunk_table finds, named, with common.shrink_problem's reason, or None."""
    shrunk = shrunk_table(rows, previous)
    if shrunk is None:
        return None
    table, count, before = shrunk
    return f"{table}: {shrink_problem(count, before)}"


@dataclass
class UsableSnapshot:
    """The snapshot of one page chosen to parse."""

    path: Path
    meta: dict
    rows: dict[str, int]  # what the shrink guard compares (judge_page); empty for the index
    fetched_now: bool = False  # archived by this run's fetch


def snapshots_by_page() -> dict[str, list[tuple[Path, dict]]]:
    """Every snapshot with a readable sidecar, grouped by its page_slug, oldest first: by
    fetched_at, then file name, the order in which the newest has always been chosen."""
    pages: dict[str, list[tuple[Path, dict]]] = {}
    directory = RAW_DIR / SOURCE
    if not directory.exists():
        return pages
    for meta_path in sorted(directory.glob("*.html.meta.json")):
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        slug = meta.get("page_slug")
        html_path = meta_path.with_name(meta_path.name.removesuffix(".meta.json"))
        if slug and isinstance(slug, str) and html_path.exists():
            pages.setdefault(slug, []).append((html_path, meta))
    for snaps in pages.values():
        snaps.sort(key=lambda snap: (str(snap[1].get("fetched_at") or ""), snap[0].name))
    return pages


def select_snapshot(slug: str, snaps: list[tuple[Path, dict]]) -> UsableSnapshot | None:
    """The newest usable snapshot of one page, from `snaps` (oldest first), or None.

    A snapshot is usable when its sidecar names its url and fetched_at, page_problem finds
    nothing, and the rows of each of its tables are not below the shrink floor of the next older
    snapshot of the page that page_problem accepts (shrink_reason), unless its sidecar records
    "shrink_accepted": true (archived with --accept-shrink). common.newest_usable logs and
    records each newer file skipped. Nothing is written, and each file is read and judged at most
    once."""
    metas = dict(snaps)
    paths = [path for path, _ in snaps]
    judged: dict[Path, tuple[str | None, dict[str, int]]] = {}

    def judge(path: Path) -> tuple[str | None, dict[str, int]]:
        if path not in judged:
            try:
                html = path.read_text(encoding="utf-8", errors="replace")  # as parse_all reads it
                judged[path] = judge_page(slug, html, metas[path].get("final_url"))
            except Exception as exc:  # a file that cannot be read or judged is a problem
                judged[path] = (f"could not be parsed ({type(exc).__name__})", {})
        return judged[path]

    def problem(path: Path) -> str | None:
        meta = metas[path]
        if not meta.get("url") or not meta.get("fetched_at"):
            return SIDECAR_INCOMPLETE
        reason, rows = judge(path)
        if reason is not None:
            return reason
        if not rows or meta.get("shrink_accepted") is True:
            return None
        for older in reversed(paths[: paths.index(path)]):
            older_reason, older_rows = judge(older)
            if older_reason is None:
                return shrink_reason(rows, older_rows)
        return None

    chosen = newest_usable(paths, problem, source=SOURCE, unit=slug)
    return None if chosen is None else UsableSnapshot(chosen, metas[chosen], judge(chosen)[1])


def latest_snapshots() -> dict[str, UsableSnapshot | None]:
    """{page_slug: its newest usable snapshot, or None when it has none} for every page with a
    snapshot on disk. A page VECRA no longer lists keeps being parsed from its last snapshot (in
    fetch mode collect names it as not fetched)."""
    return {slug: select_snapshot(slug, snaps) for slug, snaps in snapshots_by_page().items()}


@dataclass
class Refusal:
    """A page this run did not archive: refused once fetched, or not fetched at all."""

    unit: str
    reason: str  # a short fixed phrase, never page text
    at: str  # when the page was fetched, or when fetching it was tried or passed over
    kept: str  # file name of the last good snapshot used instead, or "" when there is none
    # False: the page was not fetched (an HTTP error, robots.txt, no answer, or not tried at all).
    fetched: bool = True


# Why a page was not fetched: fixed phrases (an exception's own text can carry the address).
ROBOTS_DISALLOWED = "robots.txt disallows it"
NOT_TRIED = "not tried: an earlier request in this run had no answer"
# A page held on disk that this run does not fetch, because no index it can use lists it.
NOT_LISTED = "not tried: the index used in this run does not list it"
NO_INDEX = "not tried: no usable index lists the pages"


def fetch_failure(exc: Exception) -> str:
    """A fixed phrase for a failed fetch: the HTTP status, robots.txt, or the error's type."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, RobotsDisallowed):
        return ROBOTS_DISALLOWED
    if isinstance(exc, httpx.TransportError):
        return f"no answer ({type(exc).__name__})"
    return f"request failed ({type(exc).__name__})"


def collect(
    *, force: bool, accept_shrink: bool = False
) -> tuple[list[str], dict[str, UsableSnapshot | None], list[Refusal]]:
    """Fetch the index and every page it lists, snapshotting new content. Returns (archive URLs,
    the snapshot to parse for each page, the pages refused or not fetched).

    Each fetched page is judged before anything is written: page_problem, then for a page with
    rows the shrink guard (shrink_reason) against the rows of its last good snapshot. A page with
    a problem is never archived and keeps its last good snapshot. A page that passes is archived
    unless it is byte for byte that page's newest usable snapshot (the one parsed otherwise), so
    a page served again as an older copy is archived and parsed. A page whose shrink is accepted
    (--accept-shrink) is archived even when unchanged, with "shrink_accepted": true in its sidecar.
    A page that cannot be fetched (an HTTP error, robots.txt) keeps its last good snapshot too.
    After a request with no answer at all (a timeout, a refused connection), which fetch has
    already retried, the remaining pages are not tried: each would wait as long again. If the
    index is refused or not fetched, the pages listed by its last good snapshot are fetched; with
    no usable index at all, no other page is tried. A page held on disk that the index used does
    not list is not fetched (its last good snapshot is still parsed). Every page not fetched is
    recorded, so that it is named in the provenance notes and the run exits 4."""
    snaps = latest_snapshots()  # read before this run's pages: the last good copy of each page
    held = sorted(slug for slug in snaps if slug != INDEX_SLUG)  # pages with snapshots on disk
    refused: list[Refusal] = []
    stopped = False  # a request had no answer: the remaining pages are not tried

    def kept(slug: str) -> str:
        last = snaps.get(slug)
        return last.path.name if last is not None else ""

    def not_fetched(slug: str, reason: str, level: int, at: str) -> None:
        """Log and record a page this run did not fetch; its last good snapshot, if any, is kept."""
        log.log(
            level,
            "%s %s: page not fetched: %s; %s",
            SOURCE,
            slug,
            reason,
            f"last good snapshot {kept(slug)} kept" if kept(slug) else "no usable earlier snapshot",
        )
        refused.append(Refusal(slug, reason, at, kept(slug), fetched=False))

    def get(slug: str, url: str) -> Fetched | None:
        """The page fetched, or None when it was not (recorded; its last good snapshot is kept)."""
        nonlocal stopped
        tried_at = common.utc_now().isoformat()
        if stopped:
            not_fetched(slug, NOT_TRIED, logging.WARNING, tried_at)
            return None
        try:
            return fetch(url)
        except (httpx.HTTPError, RobotsDisallowed) as exc:
            stopped = isinstance(exc, httpx.TransportError)
            not_fetched(slug, fetch_failure(exc), logging.ERROR, tried_at)
            return None

    def passed_over(slugs: list[str], reason: str) -> None:
        """Record the held pages `slugs`, which this run does not try, as not fetched."""
        at = common.utc_now().isoformat()
        for slug in slugs:
            not_fetched(slug, reason, logging.WARNING, at)

    def admit(slug: str, fetched: Fetched) -> bool:
        try:
            reason, rows = judge_page(slug, fetched.text, fetched.final_url)
        except Exception as exc:  # a page that cannot be judged is refused, not a crash
            reason, rows = f"could not be parsed ({type(exc).__name__})", {}
        last = snaps.get(slug)
        shrink_accepted = False
        if reason is None and rows:
            previous = last.rows if last is not None else None
            shrunk = shrunk_table(rows, previous)
            if shrunk and accept_shrink:
                log.warning(
                    "%s %s: %s: %d rows against %d in the last good copy; archived "
                    "(--accept-shrink)",
                    SOURCE,
                    slug,
                    *shrunk,
                )
                shrink_accepted = True
            elif shrunk:
                reason = shrink_reason(rows, previous)
        if reason is not None:
            log.error(
                "%s %s: fetched page refused, not archived: %s "
                "(HTTP %s, %d bytes, final_url %s, sha256 %s)",
                SOURCE,
                slug,
                reason,
                fetched.status,
                len(fetched.content),
                fetched.final_url,
                fetched.sha256[:12],
            )
            refused.append(Refusal(slug, reason, fetched.fetched_at, kept(slug)))
            return False
        # Unchanged only when it is byte for byte the snapshot of this page that is parsed, not
        # merely the same bytes as any file held: an older copy served again, or a copy held
        # under an unusable sidecar, is archived, so that the outputs follow the register.
        unchanged = last is not None and fetched.sha256 == file_sha256(last.path)
        if force or shrink_accepted or not unchanged:
            path = write_named_snapshot(
                slug, fetched, extra_meta={"shrink_accepted": True} if shrink_accepted else None
            )
            meta = json.loads(Path(f"{path}.meta.json").read_text())
            snaps[slug] = UsableSnapshot(path, meta, rows, fetched_now=True)
        else:
            log.info("%s unchanged (sha256 %s), no new snapshot", slug, fetched.sha256[:12])
        return True

    last_index = snaps.get(INDEX_SLUG)
    index = get(INDEX_SLUG, INDEX_URL)
    if index is not None and admit(INDEX_SLUG, index):
        listing, base_url = index.text, index.final_url
    elif last_index is not None:
        log.warning(
            "index not usable this run: fetching the pages listed by its last good snapshot %s",
            last_index.path.name,
        )
        listing = last_index.path.read_text(encoding="utf-8", errors="replace")
        base_url = last_index.meta.get("final_url") or INDEX_URL
    else:
        log.error("index not usable this run and no usable earlier index snapshot: no page fetched")
        passed_over(held, NO_INDEX)
        return [], snaps, refused
    pages = discover_pages(listing, base_url)
    archives = discover_archive_links(listing, base_url)
    log.info("found %d monthly pages and %d archive files", len(pages), len(archives))
    for slug, url in pages.items():
        fetched = get(slug, url)
        if fetched is not None:
            admit(slug, fetched)
    # A page VECRA no longer lists (or one the index lost by a fault) is still parsed from its
    # last good snapshot, so this run did not refresh it.
    passed_over([slug for slug in held if slug not in pages], NOT_LISTED)
    return archives, snaps, refused


def is_monthly(slug: str) -> bool:
    return slug not in {INDEX_SLUG, SUMMARY_SLUG}


def safety_notes(
    snaps: dict[str, UsableSnapshot | None],
    refused: list[Refusal],
    skipped: list[dict[str, str]],
) -> str:
    """Provenance notes on the pages refused or not fetched this run, the snapshots skipped as
    unusable and the pages left out, or "" when there is nothing to report. Page labels, file
    names and fixed reasons only, never page text."""
    notes: list[str] = []

    def outcome(r: Refusal) -> str:
        return (
            f"last good snapshot {r.kept} used"
            if r.kept
            else "no usable earlier snapshot, left out"
        )

    rejected = [r for r in refused if r.fetched]
    if rejected:
        notes.append(
            "Fetched pages refused and not archived: "
            + "; ".join(f"{r.unit} fetched at {r.at} ({r.reason}), {outcome(r)}" for r in rejected)
            + "."
        )
    unfetched = [r for r in refused if not r.fetched]
    if unfetched:
        notes.append(
            "Pages not fetched: "
            + "; ".join(f"{r.unit} at {r.at} ({r.reason}), {outcome(r)}" for r in unfetched)
            + "."
        )
    # A file skipped while choosing a baseline for a page archived by this run was not passed
    # over: that page is parsed from its new, newest snapshot.
    fresh = {slug for slug, snap in snaps.items() if snap is not None and snap.fetched_now}
    files: dict[tuple[str, str], str] = {}
    for s in skipped:
        if s["source"] == SOURCE and s["unit"] not in fresh:
            files.setdefault((s["unit"], s["file"]), f"{s['file']} ({s['reason']})")
    if files:
        notes.append("Snapshots skipped as unusable: " + "; ".join(files.values()) + ".")
    refused_units = {r.unit for r in refused}
    missing = sorted(s for s, snap in snaps.items() if snap is None and s not in refused_units)
    if missing:
        notes.append("Pages with no usable snapshot, left out: " + ", ".join(missing) + ".")
    return " ".join(notes)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def mark_duplicates(rows: list[dict]) -> int:
    seen: dict[str, int] = {}
    dupes = 0
    for row in rows:
        rid = row["_fingerprint"]  # printed content, not the record_id (unique per row)
        seen[rid] = seen.get(rid, 0) + 1
        if seen[rid] > 1:
            dupes += 1
            extra = "duplicate row within the register; row kept"
            row["notes"] = f"{row['notes']} | {extra}" if row["notes"] else extra
    return dupes


ACTIONS_NOTES = (
    "VECRA published enforcement actions under the National Law, parsed from monthly "
    "HTML pages. Latest snapshot of each page. CC BY 4.0, (c) State Government of "
    "Victoria. Historical years 2020 to 2025 are PDF/Word files disallowed by "
    "robots.txt and are not included. legal_references is a JSON array."
)
COUNTS_NOTES = (
    "Summary table counts of all compliance actions by type per period, as printed. "
    "count_raw keeps the printed cell; a printed dash is read as 0 [Verify This]. "
    "Administrative actions (caution and compliance report letters) are counted here "
    "but their details are not published, so counts exceed published rows."
)


def write_counts(
    rows: list[dict], raw_inputs: list[Path], *, extra_notes: str | None = None
) -> Path:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out = PROCESSED_DIR / f"{COUNTS_NAME}.csv"
    with atomic_open(out, newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COUNT_FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: ("" if row.get(k) is None else row.get(k)) for k in COUNT_FIELDNAMES}
            )
    provenance = {
        "output": out.relative_to(PROJECT_ROOT).as_posix(),
        "written_at": common.utc_now().isoformat(),
        "rows": len(rows),
        "schema": None,
        "raw_inputs": [p.relative_to(PROJECT_ROOT).as_posix() for p in raw_inputs],
        "notes": f"{COUNTS_NOTES} {extra_notes}" if extra_notes else COUNTS_NOTES,
    }
    provenance = common.redact_urls_in_obj(provenance)  # the URL rule (Codex round 5)
    atomic_write_text(
        PROCESSED_DIR / f"{COUNTS_NAME}.provenance.json", json.dumps(provenance, indent=2) + "\n"
    )
    log.info("processed %s (%d rows)", out.relative_to(PROJECT_ROOT), len(rows))
    return out


def parse_all(
    snaps: dict[str, UsableSnapshot | None] | None = None,
) -> tuple[list[dict], list[dict], list[Path]]:
    """Parse the newest usable snapshot of each page (`snaps`, default latest_snapshots()). A page
    with no usable snapshot (None) is left out; main() then writes nothing unless it is the
    index."""
    usable = {
        slug: snap
        for slug, snap in (latest_snapshots() if snaps is None else snaps).items()
        if snap is not None
    }
    action_rows: list[dict] = []
    count_rows: list[dict] = []
    inputs: list[Path] = []
    month_snaps = {slug: v for slug, v in usable.items() if is_monthly(slug)}
    # Chronological order: by year then by first month named in the slug.
    order = {m: i for i, m in enumerate(MONTHS.split("|"))}

    def sort_key(slug: str) -> tuple[int, int]:
        parts = slug.split("-")
        return int(parts[-1]), order.get(parts[0], 99)

    for slug in sorted(month_snaps, key=sort_key):
        path, meta = month_snaps[slug].path, month_snaps[slug].meta
        html = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(PROJECT_ROOT).as_posix()
        label = slug_to_label(slug)
        kwargs = {
            "source_document": meta["url"],
            "captured_at": meta["fetched_at"],
            "source_snapshot": rel,
        }
        rows = parse_actions(html, period_label=label, **kwargs)
        counts = parse_counts(html, page_period_label=label, **kwargs)
        log.info("%s: %d detailed rows, %d count rows", slug, len(rows), len(counts))
        action_rows.extend(rows)
        count_rows.extend(counts)
        inputs.append(path)
    if SUMMARY_SLUG in usable:
        path, meta = usable[SUMMARY_SLUG].path, usable[SUMMARY_SLUG].meta
        counts = parse_counts(
            path.read_text(encoding="utf-8", errors="replace"),
            source_document=meta["url"],
            captured_at=meta["fetched_at"],
            page_period_label="Summary table comparison",
            source_snapshot=path.relative_to(PROJECT_ROOT).as_posix(),
        )
        log.info("%s: %d count rows", SUMMARY_SLUG, len(counts))
        count_rows.extend(counts)
        inputs.append(path)
    if INDEX_SLUG in usable:
        inputs.append(usable[INDEX_SLUG].path)
    common.withhold_source_locations(count_rows)  # URL and snapshot rule (Codex round 6)
    return action_rows, count_rows, inputs


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():  # an interrupted reparse_offline run (Codex round 5)
        return 3
    ensure_person_names()  # in-memory names for the prose rule (Codex round 3)
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="write new snapshots even if unchanged")
    ap.add_argument("--skip-fetch", action="store_true", help="parse existing snapshots only")
    ap.add_argument(
        "--accept-shrink",
        action="store_true",
        help="archive a fetched page with fewer than half the rows of its last good copy, after "
        "checking on the live register that the actions were really removed",
    )
    args = ap.parse_args(argv)

    already_skipped = len(skipped_snapshots())
    archives: list[str] = []
    refused: list[Refusal] = []
    if not args.skip_fetch:
        archives, snaps, refused = collect(force=args.force, accept_shrink=args.accept_shrink)
    else:
        if args.accept_shrink:
            log.warning("--accept-shrink applies to fetched pages only; ignored with --skip-fetch")
        snaps = latest_snapshots()
        index = snaps.get(INDEX_SLUG)
        if index is not None:
            archives = discover_archive_links(
                index.path.read_text(encoding="utf-8", errors="replace")
            )
    for url in archives:
        log.info("archive file NOT fetched (robots.txt disallows): %s", url)

    action_rows, count_rows, inputs = parse_all(snaps)
    if not action_rows and not count_rows:
        log.error("no usable snapshot to parse; nothing written")
        return 1
    monthly = {s for s in snaps if is_monthly(s)} | {r.unit for r in refused if is_monthly(r.unit)}
    if monthly and all(snaps.get(s) is None for s in monthly):
        # Monthly pages exist but none has a usable snapshot. Writing would publish no Victorian
        # action at all, so nothing is written and the previous outputs stay. The run fails in
        # both modes. In fetch mode the weekly job reports the register as not refreshed. With
        # --skip-fetch reparse_offline stops before it writes anything: it must not go on without
        # the names this parser withholds, nor join the other registers to this one's old outputs.
        log.error("no usable snapshot of any monthly page; nothing written, previous outputs kept")
        return 1
    lost = sorted(s for s, snap in snaps.items() if snap is None and s != INDEX_SLUG)
    if lost:
        # A monthly page or the summary table has snapshots on disk but no usable one (snaps
        # holds None for it), and this run fetched no good copy of it. Writing would drop its
        # rows from the outputs (a month's actions and counts, or the summary table's counts), so
        # nothing is written, in both modes. The index gives no row, so with no usable copy it is
        # left out and named in the notes. So is a new page refused or not fetched on its first
        # fetch: it has no snapshot at all and is not in snaps.
        log.error(
            "%s %s: snapshots on disk but none usable; nothing written, previous outputs kept",
            SOURCE,
            ", ".join(lost),
        )
        return 1
    extra = safety_notes(snaps, refused, skipped_snapshots()[already_skipped:])
    dupes = mark_duplicates(action_rows)
    null_se = sum(1 for r in action_rows if r["service_approval_number"] is None)
    for r in action_rows:
        if r["service_approval_number"] is None:
            log.warning("null SE key: %s %s %s", r["period_label"], r["service_name"], r["notes"])
    write_processed(
        ACTIONS_NAME,
        action_rows,
        FIELDNAMES,
        raw_inputs=inputs,
        schema=SCHEMA_PATH,
        notes=f"{ACTIONS_NOTES} {extra}" if extra else ACTIONS_NOTES,
    )
    write_counts(count_rows, inputs, extra_notes=extra or None)
    log.info(
        "pages parsed: %d; rows: %d; null SE-: %d; duplicate ids: %d; archive files unfetched: %d",
        len(
            {r["source_document"] for r in action_rows} | {r["source_document"] for r in count_rows}
        ),
        len(action_rows),
        null_se,
        dupes,
        len(archives),
    )
    if refused:
        log.warning(
            "%s: %d page(s) refused or not fetched (%s); outputs written from the last good "
            "snapshots",
            SOURCE,
            len(refused),
            ", ".join(r.unit for r in refused),
        )
        return EXIT_KEPT_LAST_GOOD
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
