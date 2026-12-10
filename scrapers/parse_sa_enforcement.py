"""Fetch and parse the South Australian (ESB) compliance action register under the National Law.

Source: Education Standards Board SA, "Current compliance action" and the "Historical compliance
action" year pages, https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement
Licence: "All rights reserved" (ESB copyright and disclaimer page). The project owner states that
consent has been obtained (CLAUDE.md, Current phase); the licence text is recorded in every
snapshot sidecar as `licence_note`. See research/2026-10-29-register-enforcement-sa-wa-tas-nt-act.md.

Only HTML pages are fetched. Older PDF tables, if any, are logged and not parsed in this version.
Year pages are found from the link text of the historical index page
(https://www.esb.sa.gov.au/historical-compliance-action) and from sitemap.xml, the only list of
some of them (2022 on 2026-12-09). A year page's address ends in historical-compliance-action- and
a year label (2021, 2022-23); a listed address like one but with no year label is not asked for
(its slug could hold anything) and is logged as an address, through the URL rule.

Outputs:
- data/raw/sa-enforcement/<stamp>-<slug>.html (+ .meta.json) for the current page, the historical
  index, each year page and the copyright page
- data/processed/sa-enforcement-actions.csv (one row per published action per service or provider)
- data/processed/sa-enforcement-yearly-counts.csv (summary table by financial year, the denominator)

Snapshot safety (scrapers/common.py), page by page (the copyright page, the current page, the
historical index and each year page): a fetched page is checked before it is archived. A page that
is not the page asked for (a bot check, an error page, a year address serving another page), a
page cut short, or one this parser cannot read (page_problem) is never written to data/raw, and
neither is a register page with fewer than half the action entries of its last good copy, unless
--accept-shrink is given after checking on the live register that the actions were really removed.
A good page is archived when its bytes differ from its last good copy, even if an older snapshot
holds the same bytes. The snapshot parsed for each page is always its newest usable one, so a bad
file already on disk, or one whose sidecar is missing or unreadable, is skipped with a warning
and named in the provenance notes.
A page that cannot be fetched (an HTTP error, a timeout, no connection, robots.txt) is handled
like a refused one: its last good snapshot is parsed, and an ERROR line and a provenance note name
the page and the class of the error, never the error's text. The copyright page, the current page
and the index are retried twice, sitemap.xml and each year page once. Once three pages have had
no answer at all (a timeout or a lost connection), the pages left are not asked for, and each is
named the same way. If the historical index is refused or not fetched, the year pages its last
good snapshot links to are fetched; if the copyright page is, the licence note comes from its last
good snapshot; if sitemap.xml is, or lists no year page, the year pages only it lists are not
asked for, the copies held of them are parsed, and the notes say so. A year page that cannot be
fetched and of which no snapshot is held is left out, and the notes say that its actions are not
in the output.
Nothing is written to data/processed (exit 1) when no usable snapshot gives a row to parse; when
no usable copy of the current page is held (it carries the actions in force and the summary count
table) or, in a fetch run, of the historical index (it lists the year pages), whether that page
was refused, could not be fetched (fetching then stops there) or was never held; or when a year
page has snapshots on disk but no usable one, because leaving it out would drop its actions from
the output. The copyright page holds no actions, and with --skip-fetch the index is not needed: a
run goes on without a usable snapshot of either, and the notes name it when it was asked for in
this run or has a snapshot on disk.
Exit codes: 0 the outputs were written and every page asked for in this run, sitemap.xml included,
was fetched and used (archived, or unchanged). With --skip-fetch no page is asked for, so a bad
file skipped for an older usable one, or a copyright page or index with no usable snapshot, still
gives 0. 1 nothing written to data/processed (the cases above); 3 an interrupted reparse_offline
run; 4 the outputs were written from the snapshots held, and in this run a page or sitemap.xml was
refused, could not be fetched or was not asked for, or a listed address like a year page had no
year label.

Run: python3 scrapers/parse_sa_enforcement.py [--force] [--skip-fetch] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

if __package__ in (None, ""):  # allow `python3 scrapers/parse_sa_enforcement.py`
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
    atomic_write_bytes,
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
    record_hash,
    refuse_if_reparse_incomplete,
    shrink_problem,
    skipped_snapshots,
    utc_stamp,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
)
from scrapers.profile_providers import name_is_withheld

SOURCE = "sa-enforcement"
JURISDICTION = "SA"
HOST = "www.esb.sa.gov.au"
INDEX_URL = "https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement"
CURRENT_URL = (
    "https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement/current-compliance-action"
)
HISTORICAL_INDEX_URL = "https://www.esb.sa.gov.au/historical-compliance-action"
COPYRIGHT_URL = "https://www.esb.sa.gov.au/copyright-disclaimer"
SITEMAP_URL = "https://www.esb.sa.gov.au/sitemap.xml"
CURRENT_SLUG = "current-compliance-action"
HISTORICAL_INDEX_SLUG = "historical-index"
COPYRIGHT_SLUG = "copyright-disclaimer"
NON_DATA_SLUGS = {HISTORICAL_INDEX_SLUG, COPYRIGHT_SLUG}
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
ACTIONS_NAME = "sa-enforcement-actions"
COUNTS_NAME = "sa-enforcement-yearly-counts"
DEFAULT_LICENCE_NOTE = (
    "ESB copyright and disclaimer page (https://www.esb.sa.gov.au/copyright-disclaimer): "
    "(c) Government of South Australia. All rights reserved. Not openly licensed. Used under the "
    "project owner's statement of 2026-10-29 that consent was obtained from the data owner "
    "(CLAUDE.md, Current phase)."
)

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
    # Structured fact: the end of a printed date range, kept before free text is withheld.
    "end_date",
]

COUNT_FIELDNAMES = [
    "period_label",
    "action_type_raw",
    "count",
    "count_raw",
    "source_document",
    "captured_at",
    "source_snapshot",
]

_DASHES = "".join(chr(c) for c in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212))

# ---------------------------------------------------------------------------
# Small text helpers
# ---------------------------------------------------------------------------


def clean(text: str | None) -> str:
    """Collapse whitespace (including non-breaking and zero-width spaces) and trim."""
    if text is None:
        return ""
    text = text.replace("\xa0", " ").replace("​", "")
    return re.sub(r"\s+", " ", text).strip()


def fold_dashes(text: str) -> str:
    return re.sub(f"[{_DASHES}]", "-", text)


MONTH_NAMES = {
    name: i + 1
    for i, name in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ]
    )
}
MONTH_NAMES.update(
    {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9}
)
MONTH_NAMES.update({"oct": 10, "nov": 11, "dec": 12})
MONTH_PATTERN = "|".join(sorted(MONTH_NAMES, key=len, reverse=True))
WORD_DATE = re.compile(
    rf"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?"
    rf"(?<!\d)(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m>{MONTH_PATTERN})\.?,?\s+(?P<y>\d{{4}})",
    re.IGNORECASE,
)
PARTIAL_DATE = re.compile(
    rf"(?<!\d)(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m>{MONTH_PATTERN})\b(?!\.?,?\s*\d)",
    re.IGNORECASE,
)
NUM_DATE = re.compile(r"(?<![\d/])(?P<d>\d{1,2})/(?P<m>\d{1,2})/(?P<y>\d{4}|\d{2})(?![\d/])")


def find_date(text: str | None) -> tuple[str | None, str | None]:
    """First printed date in `text` as (ISO date, raw fragment). (None, None) if none parses."""
    text = clean(text)
    if not text:
        return None, None
    candidates: list[tuple[int, str | None, str]] = []
    m = WORD_DATE.search(text)
    if m:
        try:
            iso = datetime(int(m["y"]), MONTH_NAMES[m["m"].lower()], int(m["d"])).date().isoformat()
        except ValueError:
            iso = None
        candidates.append((m.start(), iso, clean(m.group(0))))
    n = NUM_DATE.search(text)
    if n:
        year = int(n["y"])
        if len(n["y"]) == 2:
            year += 2000  # the register starts in 2012; two-digit years are 20xx
        try:
            iso = datetime(year, int(n["m"]), int(n["d"])).date().isoformat()
        except ValueError:
            iso = None
        candidates.append((n.start(), iso, clean(n.group(0))))
    if not candidates:
        return None, None
    _, iso, raw = min(candidates, key=lambda c: c[0])
    return iso, raw


def find_partial_date(text: str | None) -> str | None:
    """A day and month printed without a year (for example '24 October'), kept as raw only."""
    m = PARTIAL_DATE.search(clean(text))
    return clean(m.group(0)) if m else None


def parse_date(raw: str | None) -> str | None:
    return find_date(raw)[0]


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def discover_historical(index_html: str, sitemap_xml: str | None = None) -> list[str]:
    """Absolute URLs of the historical year pages.

    The index page links to its year pages by /node/NNN, and most of those node ids now point to
    unrelated PDF file pages. So the year is read from the link text and turned into the named
    URL, and the public sitemap.xml is used as a second source. Duplicates are dropped.
    """
    urls: list[str] = []

    def add(url: str) -> None:
        if url.rstrip("/") != HISTORICAL_INDEX_URL and url not in urls:
            urls.append(url)

    soup = BeautifulSoup(index_html, "lxml")
    body = largest_body(soup) or soup
    for a in body.find_all("a", href=True):
        m = re.search(
            r"historical compliance action:?\s*(\d{4}(?:-\d{2})?)\s*$", a.get_text(" "), re.I
        )
        if m:
            add(f"https://{HOST}/historical-compliance-action-{m.group(1)}")
    for url in sitemap_addresses(sitemap_xml):
        add(url)
    return urls


def sitemap_addresses(sitemap_xml: str | None) -> list[str]:
    """The addresses on ESB's host under /historical-compliance-action that sitemap.xml lists."""
    out: list[str] = []
    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sitemap_xml or ""):
        parts = urlsplit(loc)
        if parts.netloc.lower() == HOST and parts.path.startswith("/historical-compliance-action"):
            out.append(f"https://{HOST}{parts.path}")
    return out


def discover_pdf_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    out: list[str] = []
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, str(a["href"]).split("#")[0])
        if urlsplit(url).path.lower().endswith(".pdf") and url not in out:
            out.append(url)
    return out


def slug_for(final_url: str) -> str:
    path = urlsplit(final_url).path.strip("/")
    return path.rsplit("/", 1)[-1] or "page"


def canonical_slug(html: str) -> str | None:
    """Slug from the page's canonical link (node/NNN URLs do not redirect to the named page)."""
    soup = BeautifulSoup(html, "lxml")
    link = soup.find("link", rel="canonical")
    if link is None or not link.get("href"):
        return None
    slug = slug_for(str(link["href"]))
    return slug if slug.startswith("historical-compliance-action") else None


def period_label_for(slug: str) -> str:
    if slug == CURRENT_SLUG:
        return "Current compliance action"
    m = re.fullmatch(r"historical-compliance-action-(.+)", slug)
    if m:
        return f"Historical compliance action {m.group(1)}"
    return slug


# ---------------------------------------------------------------------------
# Snapshots (named <stamp>-<slug>.html, never overwritten)
# ---------------------------------------------------------------------------


def _snapshot_path(directory: Path, stamp: str, label: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)

    def taken(candidate: Path) -> bool:  # a page or a sidecar left without its page
        return candidate.exists() or Path(f"{candidate}.meta.json").exists()

    candidate = directory / f"{stamp}-{label}.html"
    if not taken(candidate):
        return candidate
    seconds = common.utc_now().strftime("%S")
    candidate = directory / f"{stamp}{seconds}-{label}.html"
    n = 1
    while taken(candidate):
        candidate = directory / f"{stamp}{seconds}-{n}-{label}.html"
        n += 1
    return candidate


def write_named_snapshot(label: str, fetched: Fetched, *, extra_meta: dict | None = None) -> Path:
    """Like common.write_snapshot but keeps the page slug in the file name. The sidecar is written
    first and each file whole (a temporary file renamed into place), so a run cut short leaves a
    complete snapshot or a sidecar without its page, which is never read (snapshots_by_page)."""
    path = _snapshot_path(RAW_DIR / SOURCE, utc_stamp(), label)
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
    atomic_write_text(Path(f"{path}.meta.json"), json.dumps(meta, indent=2) + "\n")
    atomic_write_bytes(path, fetched.content)
    log.info(
        "snapshot %s (%d bytes, sha256 %s)",
        path.relative_to(PROJECT_ROOT),
        len(fetched.content),
        fetched.sha256[:12],
    )
    return path


# The newest usable snapshot of each page (latest_snapshots) and the fetch run (collect) are in
# "Snapshot safety" below, after the parsing they rely on.


def licence_note_from(copyright_html: str | None) -> str:
    """Confirm the 'All rights reserved' wording on the live copyright page; else the default."""
    if copyright_html:
        text = clean(BeautifulSoup(copyright_html, "lxml").get_text(" "))
        m = re.search(r"[^.]*All rights reserved\.?", text)
        if m:
            return (
                f"ESB copyright and disclaimer page ({COPYRIGHT_URL}) states: "
                f"{clean(m.group(0))!r}. Not openly licensed. Used under the project owner's "
                "statement of 2026-10-29 that consent was obtained from the data owner "
                "(CLAUDE.md, Current phase)."
            )
    return DEFAULT_LICENCE_NOTE


def table_last_updated(html: str) -> str | None:
    m = re.search(r"Table last updated:\s*([^<]{3,40})", html)
    return clean(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Section parsing
# ---------------------------------------------------------------------------

# Label text (lower case, no colon) -> field name. Longest labels are tried first.
LABELS = {
    "approved provider address": "provider_address",
    "approved provider name": "provider",
    "approved provider": "provider",
    "service address": "address",
    "address": "address",
    "details of enforceable undertaking": "details_eu",
    "reason for enforceable undertaking": "reason_eu",
    "details of action": "details",
    "details": "details",
    "action taken": "action",
    "steps taken": "steps",
    "type of action": "type",
    "type of a action": "type",  # typo printed on the 2015 page
    "compliance type": "type",
    "date of agreed undertaking": "date",
    "date of action": "date",
    "outcome": "outcome",
}
_LABEL_ALT = "|".join(sorted((re.escape(k) for k in LABELS), key=len, reverse=True))
LABEL_LINE = re.compile(rf"^(?P<label>{_LABEL_ALT})\s*(?::\s*(?P<value>.*)|\s*)$", re.IGNORECASE)

SE_TOKEN = re.compile(r"\(?\bSE[\s_-]*\d+\b\)?", re.IGNORECASE)
PR_TOKEN = re.compile(r"\(?\bPR[\s_-]*\d+\b\)?", re.IGNORECASE)

ENTITY_MARKER = re.compile(
    r"\b(pty|ltd|limited|inc|incorporated|council|association|co-?operative|trust|foundation|"
    r"school|college|church|university|institute|department|corporation|company|society|"
    r"kindergarten|centre|center|care|learning|education|services|group|australia|"
    r"limited partnership|ymca|ywca|shire|city of|trustee|committee|governing|board|"
    r"partnership|nominees|holdings|enterprises|atf|oshc)\b",
    re.IGNORECASE,
)
LEGAL_REF = re.compile(
    r"\b(?:Sections?|Regulations?|Reg|ss?\.?)\s*\d+[A-Z]*(?:\s*\([A-Za-z0-9]+\))*",
    re.IGNORECASE,
)
ADDRESS_TAIL_STATE = re.compile(
    r"^(?P<rest>.*?)[,\s]+(?P<state>NSW|VIC|QLD|SA|WA|TAS|NT|ACT)\b[,\s]*(?P<postcode>\d{4})?\s*$"
)
ADDRESS_TAIL_POSTCODE = re.compile(r"^(?P<rest>.*?),\s*(?P<postcode>\d{4})\s*$")


def lines_of(fragment_html: str) -> list[str]:
    """Text of an HTML fragment as lines, splitting on <br> and block elements."""
    soup = BeautifulSoup(f"<div>{fragment_html}</div>", "lxml")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "li", "div", "ul", "ol", "tr"]):
        block.insert_before("\n")
        block.insert_after("\n")
    return [clean(line) for line in soup.get_text().split("\n") if clean(line)]


def largest_body(soup: BeautifulSoup) -> Tag | None:
    bodies = soup.select("div.field--name-body")
    return max(bodies, key=lambda d: len(d.get_text()), default=None)


def split_sections(body: Tag) -> list[tuple[str, str]]:
    """[(heading text, html of everything up to the next h2)] in page order."""
    sections: list[tuple[str, list[str]]] = []
    for child in body.children:
        if isinstance(child, Tag) and child.name == "h2":
            sections.append((clean(child.get_text(" ")), []))
        elif sections:
            sections[-1][1].append(str(child))
    return [(h, "".join(parts)) for h, parts in sections]


def split_fields(lines: list[str]) -> dict[str, list[str]]:
    """Group lines under their label. Only the first occurrence of each field counts as a label."""
    fields: dict[str, list[str]] = {}
    labels_seen: dict[str, str] = {}  # field -> printed label
    current: str | None = None
    for line in lines:
        m = LABEL_LINE.match(fold_dashes(line))
        if m:
            name = LABELS[m["label"].lower()]
            if name not in fields:
                current = name
                fields[name] = []
                labels_seen[name] = clean(m["label"])
                value = clean(m["value"]) if m["value"] else ""
                if value:
                    fields[name].append(value)
                continue
        if current is not None:
            fields[current].append(line)
    fields["_labels"] = list(labels_seen.values())
    return fields


def split_address(address: str | None) -> tuple[str | None, str | None, str | None]:
    """(suburb, state, postcode) as printed; nulls where the address does not separate."""
    if not address:
        return None, None, None
    m = ADDRESS_TAIL_STATE.match(address)
    if m:
        rest, state, postcode = m["rest"], m["state"], m["postcode"]
    else:
        p = ADDRESS_TAIL_POSTCODE.match(address)
        if p:
            rest, state, postcode = p["rest"], None, p["postcode"]
        else:
            rest, state, postcode = address, None, None
    parts = [x.strip() for x in rest.split(",") if x.strip()]
    suburb = None
    if len(parts) >= 2 and not re.search(r"\d", parts[-1]):
        suburb = parts[-1]
    elif len(parts) == 1 and (state or postcode):
        # No comma before the suburb: accept a trailing run of capitalised words only.
        caps = re.search(r"(?:\s|^)((?:[A-Z][A-Z'-]{2,}\s?){1,3})$", parts[0])
        if caps and caps.start() > 0:
            suburb = caps.group(1).strip()
    return suburb, state, postcode


def extract_legal_references(*texts: str | None) -> list[str]:
    """Section and regulation citations as printed, de-duplicated in order of appearance."""
    refs: list[str] = []
    for text in texts:
        for m in LEGAL_REF.finditer(text or ""):
            ref = clean(m.group(0))
            ref = re.sub(r"\s+\(", "(", ref)
            ref = re.sub(r"^(?:s|ss)\.?\s*(?=\d)", "s ", ref, flags=re.IGNORECASE)
            ref = re.sub(
                r"^(sections?|regulations?|reg)\b",
                lambda mm: mm.group(1).capitalize(),
                ref,
                flags=re.IGNORECASE,
            )
            if ref.casefold() not in {r.casefold() for r in refs}:
                refs.append(ref)
    return refs


def map_action_type(raw: str) -> str:
    """Conservative mapping to the schema enum. Ambiguous or unknown text maps to 'other'."""
    text = fold_dashes(raw).lower().replace("without show cause", "")
    hits: set[str] = set()
    if "direction to suspend" in text or "direction to exclude" in text:
        hits.add("direction_to_exclude")
    elif "inappropriate person" in text and "exclu" in text:
        hits.add("direction_to_exclude")
    elif "suspend" in text or "suspension" in text:
        hits.add("approval_suspended")
    if "compliance notice" in text:
        hits.add("compliance_notice")
    if "compliance direction" in text:
        hits.add("compliance_direction")
    if "emergency action" in text:
        hits.add("emergency_action_notice")
    if "enforceable undertaking" in text or "undertaking" in text:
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
    if re.search(r"\bconditions?\b", text):
        hits.add("condition_imposed")
    if hits == {"approval_amended", "condition_imposed"}:
        # An amendment of the approval under s 55 that imposes conditions.
        hits = {"condition_imposed"}
    return hits.pop() if len(hits) == 1 else "other"


def action_head(lines: list[str]) -> str:
    """The lead clause of the action text, as printed, cut before the list of requirements."""
    if not lines:
        return ""
    lead = lines[0]
    cut = re.search(r"\s*,?\s*requiring\b|:\s*$|:\s", lead)
    if cut and cut.start() > 0:
        lead = lead[: cut.start()]
    lead = lead.rstrip(" ,;:")
    if len(lead) > 300:
        lead = lead[:300].rsplit(" ", 1)[0] + " ..."
    return lead


def is_organisation(name: str) -> bool:
    return bool(ENTITY_MARKER.search(name))


def first_token(text: str, regex: re.Pattern) -> str | None:
    """First approval-number token as printed (dash variants matched, original text returned)."""
    m = regex.search(fold_dashes(text))
    return clean(text[m.start() : m.end()].strip("()")) if m else None


def strip_tokens(text: str, regex: re.Pattern) -> str:
    """`text` without approval-number tokens, keeping every other character as printed."""
    out: list[str] = []
    last = 0
    for m in regex.finditer(fold_dashes(text)):
        out.append(text[last : m.start()])
        out.append(" ")
        last = m.end()
    out.append(text[last:])
    return "".join(out)


def clean_provider(joined: str) -> tuple[str | None, str | None, bool]:
    """(provider name, raw PR token, trust text dropped) from the provider field text."""
    text = clean(joined)
    pr_raw = first_token(text, PR_TOKEN)
    name = strip_tokens(text, PR_TOKEN)
    name = re.sub(r"\bis the approved provider\b", " ", name, flags=re.IGNORECASE)
    name = clean(re.sub(r"\(\s*\)", " ", name)).strip(" ,;-")
    trust_dropped = False
    t = re.search(r"\s+trustee for\b.*$", name, flags=re.IGNORECASE)
    if t and t.start() > 0:
        name = name[: t.start()].strip(" ,;-")
        trust_dropped = True
    return (name or None), pr_raw, trust_dropped


def parse_section(heading: str, html: str, *, page_is_current_format: bool = True) -> dict:
    """One section to a row dict (without provenance columns). Person-level text is dropped."""
    lines = lines_of(html)
    f = split_fields(lines)
    notes: list[str] = []

    heading_clean = clean(heading)
    se_raw = first_token(heading_clean, SE_TOKEN)
    service_name = clean(strip_tokens(strip_tokens(heading_clean, PR_TOKEN), SE_TOKEN))
    service_name = clean(re.sub(r"\(\s*\)", " ", service_name)).strip(" ,;-" + _DASHES) or None

    provider_text = " ".join(f.get("provider", []))
    provider_name, pr_raw, trust_dropped = clean_provider(provider_text)
    if pr_raw is None:
        pr_raw = first_token(heading_clean, PR_TOKEN)
    provider_raw_for_hash = provider_name
    if trust_dropped:
        notes.append("trust text after 'trustee for' removed from provider name")

    # Address: service address, else the provider's address (enforceable undertakings).
    address = clean(", ".join(f.get("address", []))) or None
    if address is None and f.get("provider_address"):
        address = clean(", ".join(f["provider_address"])) or None
        notes.append("address is the approved provider's address (no service address printed)")
    suburb, state, postcode = split_address(address)
    if address and state and state != "SA":
        notes.append(f"address printed with state {state}, outside South Australia")
    if address and postcode is None:
        notes.append("postcode not printed or not four digits")

    # Action type, text and date.
    action_lines = f.get("action", [])
    type_text = clean(" ".join(f.get("type", [])))
    labels = f.get("_labels", [])
    inferred = False
    if type_text:
        action_raw = type_text
    elif action_lines:
        action_raw = action_head(action_lines)
    elif any("undertaking" in lab.lower() for lab in labels):
        action_raw = next(
            (lab for lab in labels if "enforceable undertaking" in lab.lower()),
            next(lab for lab in labels if "undertaking" in lab.lower()),
        )
        inferred = True
    elif f.get("details") and map_action_type(f["details"][0]) != "other":
        # Older pages sometimes print the action in the first line of the details.
        action_raw = f["details"][0]
        f["details"] = f["details"][1:]
        notes.append("action type taken from the first line of the details (no type label printed)")
    else:
        action_raw = ""
    if inferred:
        notes.append("action type inferred from the printed section label, no action text printed")
    date_iso, date_raw = find_date(" ".join(f.get("date", [])))
    end_date = None
    date_range = re.split(r"(?<=[0-9])[ ]+to[ ]+(?=[0-9])", " ".join(f.get("date", [])), maxsplit=1)
    if len(date_range) == 2:
        notes.append("date range printed; the start date is used as date_issued")
        end_date = find_date(date_range[1])[0]
    if not date_raw:
        date_iso, date_raw = find_date(action_lines[0] if action_lines else "")
        if (
            date_raw
            and not f.get("date")
            and map_action_type(action_raw) not in {"compliance_notice", "emergency_action_notice"}
        ):
            notes.append(
                "date taken from the first date in the action text (may be an effective date)"
            )
    if not date_raw:
        partial = find_partial_date(
            " ".join(f.get("date", [])) or (action_lines[0] if action_lines else "")
        )
        if partial:
            date_raw = partial
            notes.append(f"date printed without a year ({partial!r}); date_issued set to null")
        else:
            notes.append("date missing or unparsable in the section")
    if len(re.findall(r"\bIssue of\b", " ".join(action_lines), flags=re.IGNORECASE)) > 1:
        notes.append("action text names more than one issue; first action only used for type/date")

    # Reason text: contraventions (details) or the stated reason for an undertaking.
    reason_lines = f.get("details", []) or f.get("reason_eu", [])
    outcome_lines = list(f.get("outcome", []))
    kept: list[str] = []
    for ln in reason_lines:
        if re.search(r"\b(?:has|have)\s+(?:not\s+)?provided evidence\b", ln, re.IGNORECASE):
            outcome_lines.append(ln)
        else:
            kept.append(ln)
    reason = None
    if kept:
        head, rest = kept[0], [x.lstrip("• ").strip() for x in kept[1:] if x.strip()]
        reason = f"{head} " + "; ".join(rest) if rest else head
    # Names in the reason or outcome are handled by the shared prose rule in parse_actions.
    outcome = " ".join(outcome_lines) or None
    if outcome:
        short = outcome if len(outcome) <= 240 else outcome[:240].rsplit(" ", 1)[0] + " ..."
        notes.append(f"outcome printed: {short}")
    if reason is None:
        notes.append("no reason or contravention text printed")

    refs = extract_legal_references(reason, action_raw, action_lines[0] if action_lines else "")
    if re.search(
        r"\b(revoked|revoke|lifted|withdrawn|rescinded)\b", f"{action_raw} {outcome or ''}", re.I
    ):
        notes.append("text mentions the action being revoked, lifted or withdrawn: check source")

    # Provider-level sections have a heading that is only the provider's name.
    if (
        (pr_raw or "undertaking" in action_raw.lower())
        and not se_raw
        and service_name
        and provider_name
        and provider_name.casefold().startswith(service_name.casefold())
    ):
        notes.append("provider-level action: heading is the provider name, no service named")
        service_name_hash = service_name
        service_name = None
    else:
        service_name_hash = service_name

    # Withhold provider names that may be individuals (rule 2).
    withheld_markers: list[str] = []  # constant phrases only, never source text
    if provider_name:
        family_trust = re.search(r"\bfamily trust\b|^\s*trustee for\b", provider_name, re.I)
        if (
            family_trust
            or not is_organisation(provider_name)
            or name_is_withheld(provider_name)  # shared fail-closed rule
        ):
            withheld_markers.append(
                "provider name withheld: no company or organisation marker or a family trust, "
                "may identify an individual"
            )
            if (
                service_name
                and provider_name.casefold().startswith(service_name.casefold())
                or service_name
                and service_name.casefold() == provider_name.casefold()
            ):
                service_name = None
                withheld_markers.append(
                    "service name withheld: identical to the withheld provider name"
                )
            if address:
                withheld_markers.append("street address withheld: provider may be an individual")
                address = None
            provider_name = None

    se = normalise_se(fold_dashes(se_raw)) if se_raw else None
    pr = normalise_pr(fold_dashes(pr_raw)) if pr_raw else None
    for label, raw, norm in (("service", se_raw, se), ("provider", pr_raw, pr)):
        if raw is None:
            notes.append(f"{label} approval number not printed; set to null")
        elif norm is None:
            notes.append(f"{label} approval number unparsable ({raw!r}); set to null")
        elif len(re.sub(r"\D", "", raw)) != 8:
            notes.append(
                f"{label} approval number printed with {len(re.sub(r'[^0-9]', '', raw))} digits; zero-padded"
            )
    if se_raw and not re.search(r"SE-", fold_dashes(se_raw)):
        notes.append("service approval number printed without the hyphen")
    elif se_raw and fold_dashes(se_raw) != se_raw:
        notes.append("service approval number printed with a dash other than a hyphen")
    if not action_raw:
        notes.append("no action type printed")

    return {
        "service_approval_number": se,
        "service_approval_number_raw": se_raw,
        "provider_approval_number": pr,
        "provider_approval_number_raw": pr_raw,
        "service_name": service_name,
        "provider_name": provider_name,
        "address": address,
        "suburb": suburb,
        "state": state,
        "postcode": postcode,
        "action_type": map_action_type(action_raw),
        "action_type_raw": action_raw,
        "reason": reason,
        "legal_references": json.dumps(refs, ensure_ascii=False),
        "date_issued": date_iso,
        "date_issued_raw": date_raw,
        "end_date": end_date,
        "notes": notes,
        "_hash_fallback": provider_raw_for_hash or service_name_hash,
        "_hash_service": service_name_hash,
        "_withheld_markers": withheld_markers,
        "_subject_raw": provider_text,  # popped in parse_actions, never written
    }


def is_action_section(heading: str, html: str) -> bool:
    """A section is an action entry when it carries an approved provider label."""
    if re.search(r"statutory compliance actions|breadcrumb|sections in this page", heading, re.I):
        return False
    return bool(re.search(r"approved provider|approved provider name", html, re.IGNORECASE))


def parse_actions(
    html: str,
    *,
    source_document: str,
    captured_at: str,
    period_label: str,
    source_snapshot: str | None = None,
) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    body = largest_body(soup)
    if body is None:
        log.warning("no body container in %s", source_document)
        return []
    rows: list[dict] = []
    for heading, section_html in split_sections(body):
        if not is_action_section(heading, section_html):
            continue
        info = parse_section(heading, section_html)
        notes = info.pop("notes")
        # The record_id hashes the whole printed section (assign_record_ids). Duplicates are found
        # on the printed action facts instead, because the same action reprinted on another page
        # can carry an extra outcome sentence.
        fallback = info.pop("_hash_fallback")
        fallback_service = info.pop("_hash_service")
        withheld_markers = info.pop("_withheld_markers")
        page_year = re.search(r"\b(20\d{2})$", period_label)
        if (
            page_year
            and info["date_issued"]
            and not info["date_issued"].startswith(page_year.group(1))
        ):
            notes.append(
                f"date year differs from the {page_year.group(1)} page it is printed on: check source"
            )
        row = {
            "record_id": None,  # set below from non-name facts (assign_record_ids)
            # In-memory only, never written: the printed action, names included, to find
            # the same action printed twice (on one page or on two pages).
            "_fingerprint": printed_fingerprint(
                heading, BeautifulSoup(section_html, "lxml").get_text(" ")
            ),
            # In-memory only, never written: the printed action facts (key, action text, date
            # as printed, reason), names included, so the same action on two pages is found.
            "_action_key": record_hash(
                "SA",
                info["service_approval_number"] or info["provider_approval_number"] or fallback,
                info["action_type_raw"],
                info["date_issued_raw"],
                info["reason"],
                None if info["service_approval_number"] else fallback_service,
            ),
            "jurisdiction": JURISDICTION,
            "source_register": INDEX_URL,
            "source_document": source_document,
            "source_snapshot": source_snapshot,
            "captured_at": captured_at,
            **info,
            "period_label": period_label,
            "notes": " | ".join(notes) if notes else None,
        }
        subject_raw = row.pop("_subject_raw")
        if withheld_markers:
            withhold_free_text(row, tuple(withheld_markers))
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
    text = fold_dashes(clean(raw))
    if re.fullmatch(r"\d[\d,]*", text):
        return int(text.replace(",", ""))
    if text == "-":
        return 0
    return None


def count_table_heads(table: Tag) -> list[str] | None:
    """The header cells of the summary count table ('Type', then one per period), or None when
    `table` is not that table."""
    first = table.find("tr")
    if first is None:
        return None
    heads = [clean(c.get_text(" ")) for c in first.find_all(["th", "td"])]
    if not heads or heads[0].lower() != "type" or len(heads) < 2:
        return None
    return heads


def parse_counts(
    html: str,
    *,
    source_document: str,
    captured_at: str,
    source_snapshot: str | None = None,
) -> list[dict]:
    """Rows of the 'Statutory compliance actions issued by type and year' table."""
    soup = BeautifulSoup(html, "lxml")
    out: list[dict] = []
    for table in soup.find_all("table"):
        heads = count_table_heads(table)
        if heads is None:
            continue
        for tr in table.find_all("tr")[1:]:
            cells = tr.find_all(["td", "th"])
            if not cells:
                continue
            label = clean(cells[0].get_text(" "))
            if not label:
                continue
            values = [clean(c.get_text(" ")) for c in cells[1:]]
            for i, period in enumerate(heads[1:]):
                raw = values[i] if i < len(values) else ""
                out.append(
                    {
                        "period_label": period,
                        "action_type_raw": label,
                        "count": parse_count(raw),
                        "count_raw": raw,
                        "source_document": source_document,
                        "captured_at": captured_at,
                        "source_snapshot": source_snapshot,
                    }
                )
    return out


# ---------------------------------------------------------------------------
# Snapshot safety: which pages may become a usable snapshot (scrapers/common.py)
# ---------------------------------------------------------------------------

# Each page is its own unit, named by its page_slug: the copyright page, the current page, the
# historical index and each historical year page. Snapshots of one page share the slug.
YEAR_PREFIX = "historical-compliance-action-"
# A year page's slug ends in its year label: 2013 to 2022, then 2022-23 (every page so far). Only
# such a slug is fetched, named in a log line or note, or printed as a period label: other text
# after the prefix could be anything, a person's name included.
YEAR_SLUG = re.compile(r"historical-compliance-action-\d{4}(?:-\d{2,4})?")

# Why a page is not used: short fixed phrases, never page text (a page can name individuals).
# A page that is not the page asked for (a bot check, an error page, a year address that serves
# another year or the index) ...
NOT_REGISTER_PAGE = "not the register page: no canonical link or heading naming this page"
OTHER_PAGE = "not the register page: its canonical link names another page"
# ... is told apart from the page asked for that this parser cannot read in full.
CUT_SHORT = "register page cut short: no closing html tag"
NO_BODY = "register page the parser cannot read: no page body"
NO_COUNT_TABLE = "register page the parser cannot read: no summary count table"
NO_COUNT_ROWS = "register page the parser cannot read: no rows in the summary count table"
NO_ACTIONS = "register page the parser cannot read: no action entries"
NO_YEAR_LINKS = "register page the parser cannot read: the index links to no year page"
NO_RIGHTS_WORDING = "register page the parser cannot read: no 'All rights reserved' wording"
NOT_READ = "not a page this collector reads"
SIDECAR_INCOMPLETE = "snapshot sidecar has no url or fetched_at"
SIDECAR_UNREADABLE = "snapshot sidecar missing or unreadable"

# Every genuine page ends with </html> and a newline (checked on all 35 snapshots of 2026-10-29
# and 2026-12-09). A comment after it is allowed (common.ends_with_closing_html).


def is_year_slug(slug: str) -> bool:
    """A historical year page: historical-compliance-action- and a year label (YEAR_SLUG)."""
    return YEAR_SLUG.fullmatch(slug) is not None


def is_register_page(slug: str) -> bool:
    """A page whose actions are parsed: the current page or a historical year page."""
    return slug == CURRENT_SLUG or is_year_slug(slug)


def is_read_page(slug: str) -> bool:
    """A page this collector reads: a register page, the historical index or the copyright page.
    (Pages saved under a /node/NNN slug before slugs came from the canonical link are not.)"""
    return is_register_page(slug) or slug in NON_DATA_SLUGS


def _canonical_segment(slug: str) -> str:
    """The last path segment of the canonical link on every genuine copy of the page `slug`."""
    return slug_for(HISTORICAL_INDEX_URL) if slug == HISTORICAL_INDEX_SLUG else slug


def _words(text: str | None) -> list[str]:
    """The lower-case words of a heading: dashes, spacing and punctuation ignored."""
    return re.findall(r"[a-z0-9]+", fold_dashes(clean(text)).casefold())


def _heading_words(slug: str) -> list[str]:
    """The words of the page's own h1 and title, as every genuine copy prints them: 'Current
    compliance action', 'Historical compliance action' (the index), 'Copyright & disclaimer' and
    'Historical compliance action: 2021'. The 2022-23 page prints no year in its heading, so
    without a canonical link it is not recognised."""
    if slug == CURRENT_SLUG:
        return _words("Current compliance action")
    if slug == HISTORICAL_INDEX_SLUG:
        return _words("Historical compliance action")
    if slug == COPYRIGHT_SLUG:
        return _words("Copyright & disclaimer")
    return _words(period_label_for(slug))


def _names_this_page(soup: BeautifulSoup, slug: str) -> str | None:
    """None when `soup` is the page `slug`, else why it is not. The canonical link decides when
    there is one (a year page's slug has always come from it): it must name this page, so a year
    address that serves another year or the index is refused. A page without one (no genuine
    copy lacks it) must carry this page's own heading as its h1 or title."""
    link = soup.find("link", rel="canonical")
    if link is not None and link.get("href"):
        segment = slug_for(str(link["href"]))  # a trailing slash or another parent path is fine
        return None if segment.casefold() == _canonical_segment(slug).casefold() else OTHER_PAGE
    heading = _heading_words(slug)
    if any(_words(h.get_text(" ")) == heading for h in soup.find_all("h1")):
        return None
    if soup.title is not None and _words(soup.title.get_text(" ")) == heading:
        return None
    return NOT_REGISTER_PAGE


def count_action_entries(body: Tag) -> int:
    """The number of rows parse_actions gives for a page body: one per action section. Counted
    without parsing the sections, so that judging a page notes no name in memory (parse_actions
    notes each withheld subject, and reparse_offline collects those names)."""
    return sum(1 for heading, html in split_sections(body) if is_action_section(heading, html))


def judge_page(slug: str, html: str) -> tuple[str | None, int | None]:
    """(page_problem's reason or None, the rows the shrink guard compares).

    The rows are the action entries of a register page (the rows parse_actions gives), and None
    for the historical index and the copyright page, which have no rows. Pure: it reads and
    judges, and never writes, logs or notes a name."""
    if not is_read_page(slug):
        return NOT_READ, None
    soup = BeautifulSoup(html, "lxml")
    reason = _names_this_page(soup, slug)
    if reason is not None:
        return reason, None
    if not common.ends_with_closing_html(html[-8192:]):
        return CUT_SHORT, None
    body = largest_body(soup)
    if body is None:
        return NO_BODY, None
    if slug == COPYRIGHT_SLUG:
        # The page states the licence recorded in every sidecar (licence_note_from).
        found = licence_note_from(html) != DEFAULT_LICENCE_NOTE
        return (None, None) if found else (NO_RIGHTS_WORDING, None)
    if slug == HISTORICAL_INDEX_SLUG:
        # The index names the year pages to fetch (with sitemap.xml). Both genuine copies link to
        # ten by their link text; 2022 is listed by sitemap.xml only.
        return (None, None) if discover_historical(html) else (NO_YEAR_LINKS, None)
    rows = count_action_entries(body)
    if slug == CURRENT_SLUG:
        # The current page lists only the actions in force now (45 on 2026-10-29, 23 on
        # 2026-12-09), so it may list none: no action entry is required. Its summary count table
        # (36 rows on both copies) must be there, with rows.
        if not any(count_table_heads(table) for table in soup.find_all("table")):
            return NO_COUNT_TABLE, None
        if not parse_counts(html, source_document="", captured_at=""):
            return NO_COUNT_ROWS, None
        return None, rows
    # A year page is an archive: every genuine copy has at least one entry (2013 has one). A copy
    # with none is a layout change or a move to PDF, not an empty year.
    return (None, rows) if rows else (NO_ACTIONS, 0)


def page_problem(slug: str, html: str) -> str | None:
    """Why `html` cannot be used as the page `slug` (CURRENT_SLUG, HISTORICAL_INDEX_SLUG,
    COPYRIGHT_SLUG or a year slug such as 'historical-compliance-action-2021'), as a short fixed
    phrase, or None.

    "not the register page" means the page is not the page asked for: its canonical link names
    another page, or it has no canonical link and no h1 or title naming this page.
    "register page cut short" and "register page the parser cannot read" mean it is the page,
    but it has no closing html tag, no page body or (by kind) no summary count table or count
    rows (current page), no action entry (year page), no link to a year page (index) or no
    'All rights reserved' wording (copyright page). Pure: it reads and judges, and never writes,
    logs or notes a name."""
    return judge_page(slug, html)[0]


@dataclass
class UsableSnapshot:
    """The snapshot of one page chosen to parse."""

    path: Path
    meta: dict
    rows: int | None  # what the shrink guard compares (judge_page); None for non-data pages
    fetched_now: bool = False  # archived by this run's fetch


def _snapshot_text(snap: UsableSnapshot | None) -> str | None:
    return None if snap is None else snap.path.read_text(encoding="utf-8", errors="replace")


# A snapshot's file name: its stamp (common.utc_stamp, then seconds and a counter if the minute was
# taken: _snapshot_path), a hyphen and the page slug.
SNAPSHOT_NAME = re.compile(
    r"(?P<day>\d{4}-\d{2}-\d{2})T(?P<hour>\d{2})(?P<minute>\d{2})Z"
    r"(?:\d{2}(?:-\d+)?)?-(?P<slug>.+)\.html"
)


def _snapshot_order(path: Path, meta: dict | None) -> tuple[str, str]:
    """When a snapshot was taken, as the sort key: its fetched_at, or the minute its file name
    gives when its sidecar records none (a missing or unreadable one included)."""
    fetched_at = meta.get("fetched_at") if meta is not None else None
    if fetched_at:
        return str(fetched_at), path.name
    m = SNAPSHOT_NAME.fullmatch(path.name)
    return (f"{m['day']}T{m['hour']}:{m['minute']}" if m else ""), path.name


def snapshots_by_page() -> dict[str, list[tuple[Path, dict | None]]]:
    """Every snapshot of a page, grouped by page slug, oldest first: by fetched_at, then file
    name, the order in which the newest has always been chosen.

    The slug is the one the sidecar records. A page file whose sidecar is missing, unreadable or
    names no page (a write cut short, or damage) is still a snapshot of the page its file name
    names, if this collector reads that page, with None for its sidecar: it is never usable, so
    it is skipped and named, or, when it is the page's only snapshot, the page has none usable.
    A sidecar without its page file is not a snapshot."""
    pages: dict[str, list[tuple[Path, dict | None]]] = {}
    directory = RAW_DIR / SOURCE
    if not directory.exists():
        return pages
    with_sidecar: set[Path] = set()
    for meta_path in sorted(directory.glob("*.html.meta.json")):
        html_path = meta_path.with_name(meta_path.name.removesuffix(".meta.json"))
        if not html_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        slug = meta.get("page_slug")
        if not slug or not isinstance(slug, str):
            continue
        if slug.isdigit():
            # Snapshot taken before slugs came from the canonical link: fix the slug on read.
            slug = canonical_slug(html_path.read_text(encoding="utf-8", errors="replace")) or slug
        pages.setdefault(slug, []).append((html_path, meta))
        with_sidecar.add(html_path)
    for html_path in sorted(directory.glob("*.html")):
        m = SNAPSHOT_NAME.fullmatch(html_path.name)
        if html_path not in with_sidecar and m and is_read_page(m["slug"]):
            pages.setdefault(m["slug"], []).append((html_path, None))
    for snaps in pages.values():
        snaps.sort(key=lambda snap: _snapshot_order(*snap))
    return pages


def select_snapshot(slug: str, snaps: list[tuple[Path, dict | None]]) -> UsableSnapshot | None:
    """The newest usable snapshot of one page, from `snaps` (oldest first), or None.

    A snapshot is usable when it has a readable sidecar naming its url and fetched_at,
    page_problem finds nothing, and its rows are not below the shrink floor of the next older
    snapshot of the page that page_problem accepts, unless its sidecar records
    "shrink_accepted": true (archived with --accept-shrink). common.newest_usable logs and
    records each newer file skipped. Nothing is written, and each file is read and judged at
    most once."""
    metas = dict(snaps)
    paths = [path for path, _ in snaps]
    judged: dict[Path, tuple[str | None, int | None]] = {}

    def judge(path: Path) -> tuple[str | None, int | None]:
        if path not in judged:
            try:
                html = path.read_text(encoding="utf-8", errors="replace")  # as parse_all reads it
                judged[path] = judge_page(slug, html)
            except Exception as exc:  # a file that cannot be read or judged is a problem
                judged[path] = (f"could not be parsed ({type(exc).__name__})", None)
        return judged[path]

    def problem(path: Path) -> str | None:
        meta = metas[path]
        if meta is None:
            return SIDECAR_UNREADABLE
        if not meta.get("url") or not meta.get("fetched_at"):
            return SIDECAR_INCOMPLETE
        reason, rows = judge(path)
        if reason is not None:
            return reason
        if rows is None or meta.get("shrink_accepted") is True:
            return None
        for older in reversed(paths[: paths.index(path)]):
            older_reason, older_rows = judge(older)
            if older_reason is None:
                return shrink_problem(rows, older_rows)
        return None

    chosen = newest_usable(paths, problem, source=SOURCE, unit=slug)
    return None if chosen is None else UsableSnapshot(chosen, metas[chosen], judge(chosen)[1])


def latest_snapshots() -> dict[str, UsableSnapshot | None]:
    """{page_slug: its newest usable snapshot, or None when it has none} for every page this
    collector reads that has a snapshot on disk. A year page no longer linked keeps being parsed
    from its last snapshot, as before."""
    pages = snapshots_by_page()
    return {
        slug: select_snapshot(slug, pages[slug]) for slug in sorted(pages) if is_read_page(slug)
    }


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

SITEMAP_UNIT = "sitemap.xml"  # how sitemap.xml is named in log lines and provenance notes
# Each attempt is one fetch(retries=0), and the retries are made here, so that a failed attempt is
# logged with the class of its error only: common.fetch's own retry line holds the error's text,
# which can hold an address. The copyright page, the current page and the index are retried
# twice (fetch's default); sitemap.xml and a year page once.
MAIN_RETRIES = 2
YEAR_RETRIES = 1
RETRY_WAIT_SECONDS = 2.0  # before the first retry, doubled before each later one, as in fetch
# Once this many pages have had no answer at all (a timeout or a lost connection, after their
# retries), the pages left are not asked for. Each attempt can wait common.TIMEOUT_SECONDS (60),
# so asking every page of a host that does not answer would take about half an hour, past the
# weekly job's time limit for this register; three pages take at most about ten minutes.
NO_ANSWER_LIMIT = 3
NOT_ASKED = "not asked, the host did not answer"  # recorded in place of an error class
NO_YEAR_PAGE_LISTED = "lists no year page"  # why a sitemap.xml that answered is not used
# What a run without sitemap.xml lacks: some year pages are listed there only (2022 on
# 2026-12-09), so a page ESB adds there alone would be missed.
SITEMAP_LEFT = (
    "the year pages only it lists were not asked for: those held were parsed from their last "
    "good copies, and any other is not in this output"
)


def _sleep(seconds: float) -> None:
    """The wait before a page is asked for again (a function of its own, so tests can skip it)."""
    time.sleep(seconds)


def sitemap_lists_year_pages(sitemap_xml: str) -> bool:
    """True when sitemap.xml lists at least one year page, as every copy read so far has. A bot
    check or an error page served in its place lists none."""
    return any(is_year_slug(slug_for(url)) for url in sitemap_addresses(sitemap_xml))


def collect(
    *, force: bool, accept_shrink: bool = False
) -> tuple[
    list[str],
    list[str],
    dict[str, UsableSnapshot | None],
    list[dict[str, str]],
    list[dict[str, str]],
]:
    """Fetch the copyright page, the current page, the historical index, sitemap.xml and every
    year page, snapshotting new content. Returns (PDF URLs found, linked addresses not asked for
    because they are not a year page, the snapshot to parse for each page, the pages refused, the
    pages not fetched or not asked for).

    Each fetched page is judged before anything is written: page_problem as the page asked for
    (a year page as the slug of its own address), then for a register page the shrink guard
    against the action entries of its last good snapshot. A page with a problem is never archived
    and keeps its last good snapshot. A good page is archived when its bytes differ from that
    snapshot (or none is held, or with --force), and a page whose shrink is accepted
    (--accept-shrink) even when they do not, with "shrink_accepted": true in its sidecar. A page
    that cannot be fetched (an HTTP error, a timeout, no connection, robots.txt) keeps its last
    good snapshot too and is recorded with the class of the error, and so is a page not asked for
    once NO_ANSWER_LIMIT pages have had no answer; the other pages are still asked for. If the
    copyright page is refused or not fetched, the licence note comes from its last good snapshot;
    if the index is, the year pages its last good snapshot links to are fetched; if sitemap.xml
    is, or lists no year page, only the index's year pages are. If the current page or the index
    cannot be fetched and no usable copy of it is held, fetching stops there: nothing can be
    written (blocking_pages)."""
    snaps = latest_snapshots()  # read before this run writes: the last good copy of each page
    refused: list[dict[str, str]] = []
    unfetched: list[dict[str, str]] = []
    pdfs: list[str] = []
    failed: list[str] = []
    no_answer: list[str] = []  # the pages that had no answer at all, after their retries

    def not_fetched(slug: str, error: str) -> None:
        """Log one ERROR line for a page that could not be fetched or was not asked for, and
        record it. Only the page's slug and the class of the error (or NOT_ASKED) are kept: an
        error's own text can hold an address. The last good snapshot of the page stays the one
        parsed."""
        last = snaps.get(slug)
        if slug == SITEMAP_UNIT:
            outcome = "the year pages only it lists are not asked for"
        elif last is not None:
            outcome = "its last good snapshot is kept"
        else:
            outcome = "no usable copy of it is held"
        log.error("%s %s: page not fetched (%s); %s", SOURCE, slug, error, outcome)
        unfetched.append(
            {"unit": slug, "error": error, "kept": last.path.name if last is not None else ""}
        )

    def get(slug: str, url: str, retries: int) -> Fetched | None:
        """The page fetched, or None when it could not be (not_fetched has recorded it). A fetch
        error is retried `retries` times, a robots.txt refusal never. Once NO_ANSWER_LIMIT pages
        have had no answer at all, a page is not asked for."""
        if len(no_answer) >= NO_ANSWER_LIMIT:
            not_fetched(slug, NOT_ASKED)
            return None
        error: Exception | None = None
        for attempt in range(retries + 1):
            if error is not None:
                wait = RETRY_WAIT_SECONDS * 2 ** (attempt - 1)
                log.warning(
                    "%s %s: fetch failed (%s), retry %d of %d in %.0fs",
                    SOURCE,
                    slug,
                    type(error).__name__,
                    attempt,
                    retries,
                    wait,
                )
                _sleep(wait)
            try:
                return fetch(url, retries=0)
            except RobotsDisallowed as exc:
                error = exc
                break  # robots.txt is not asked again
            except httpx.HTTPError as exc:
                error = exc
        if isinstance(error, httpx.TransportError):  # no answer at all, not even an error page
            no_answer.append(slug)
            if len(no_answer) == NO_ANSWER_LIMIT:
                log.warning(
                    "%s: %d pages had no answer (%s); the pages left are not asked for",
                    SOURCE,
                    len(no_answer),
                    ", ".join(no_answer),
                )
        not_fetched(slug, type(error).__name__)
        return None

    def refuse(slug: str, page: Fetched, reason: str) -> None:
        """Log one ERROR line for a fetched page that is not used, and record it."""
        last = snaps.get(slug)
        log.error(
            "%s %s: fetched page refused, not archived: %s "
            "(HTTP %s, %d bytes, final_url %s, sha256 %s)",
            SOURCE,
            slug,
            reason,
            page.status,
            len(page.content),
            page.final_url,
            page.sha256[:12],
        )
        refused.append(
            {
                "unit": slug,
                "reason": reason,
                "fetched_at": page.fetched_at,
                "kept": last.path.name if last is not None else "",
            }
        )

    def check(slug: str, page: Fetched | None) -> tuple[int | None, bool] | None:
        """(rows, shrink accepted) when `page` may be archived as the page `slug`; None when it
        was not fetched (get has recorded that) or is refused (refuse records that)."""
        if page is None:
            return None
        try:
            reason, rows = judge_page(slug, page.text)
        except Exception as exc:  # a page that cannot be judged is refused, not a crash
            reason, rows = f"could not be parsed ({type(exc).__name__})", None
        last = snaps.get(slug)
        shrink_accepted = False
        if reason is None and rows is not None and last is not None:
            shrink = shrink_problem(rows, last.rows)
            if shrink and accept_shrink:
                log.warning(
                    "%s %s: %d action entries against %d in the last good copy; "
                    "archived (--accept-shrink)",
                    SOURCE,
                    slug,
                    rows,
                    last.rows,
                )
                shrink_accepted = True
            elif shrink:
                reason = shrink
        if reason is None:
            return rows, shrink_accepted
        refuse(slug, page, reason)
        return None

    def archive(
        slug: str, page: Fetched, verdict: tuple[int | None, bool], **extra: object
    ) -> None:
        rows, shrink_accepted = verdict
        last = snaps.get(slug)
        # Unchanged means the bytes of the snapshot that would be parsed for this page, not those
        # of any snapshot held: a page that goes back to an earlier version is archived again.
        unchanged = last is not None and file_sha256(last.path) == page.sha256
        if force or shrink_accepted or not unchanged:
            meta_extra: dict[str, object] = {"licence_note": licence, **extra}
            if shrink_accepted:
                meta_extra["shrink_accepted"] = True
            path = write_named_snapshot(slug, page, extra_meta=meta_extra)
            meta = json.loads(Path(f"{path}.meta.json").read_text())
            snaps[slug] = UsableSnapshot(path, meta, rows, fetched_now=True)
        else:
            log.info("%s unchanged (sha256 %s), no new snapshot", slug, page.sha256[:12])

    copyright_page = get(COPYRIGHT_SLUG, COPYRIGHT_URL, MAIN_RETRIES)
    verdict = check(COPYRIGHT_SLUG, copyright_page)
    licence = licence_note_from(
        copyright_page.text if verdict is not None else _snapshot_text(snaps.get(COPYRIGHT_SLUG))
    )
    if verdict is not None:
        archive(COPYRIGHT_SLUG, copyright_page, verdict)

    current = get(CURRENT_SLUG, CURRENT_URL, MAIN_RETRIES)
    if current is None and snaps.get(CURRENT_SLUG) is None:
        return pdfs, failed, snaps, refused, unfetched  # nothing can be written: stop here
    verdict = check(CURRENT_SLUG, current)
    if verdict is not None:
        archive(CURRENT_SLUG, current, verdict, table_last_updated=table_last_updated(current.text))
        pdfs.extend(discover_pdf_links(current.text, current.final_url))

    last_index = snaps.get(HISTORICAL_INDEX_SLUG)
    index = get(HISTORICAL_INDEX_SLUG, HISTORICAL_INDEX_URL, MAIN_RETRIES)
    if index is None and last_index is None:
        return pdfs, failed, snaps, refused, unfetched  # nothing can be written: stop here
    verdict = check(HISTORICAL_INDEX_SLUG, index)
    if verdict is not None:
        archive(HISTORICAL_INDEX_SLUG, index, verdict)
        listing = index.text
    elif last_index is not None:
        log.warning(
            "%s historical index %s: fetching the year pages its last good snapshot %s links to",
            SOURCE,
            "refused" if index is not None else "not fetched",
            last_index.path.name,
        )
        listing = _snapshot_text(last_index) or ""
    else:
        log.warning(
            "%s historical index refused and no usable earlier snapshot: year pages from "
            "sitemap.xml only",
            SOURCE,
        )
        listing = ""
    # sitemap.xml is the only list of some year pages, so it is asked for like a page: if it
    # cannot be fetched, or lists no year page, the run says so and exits 4 (main).
    sitemap = get(SITEMAP_UNIT, SITEMAP_URL, YEAR_RETRIES)
    sitemap_xml = None
    if sitemap is not None:
        if sitemap_lists_year_pages(sitemap.text):
            sitemap_xml = sitemap.text
        else:
            refuse(SITEMAP_UNIT, sitemap, NO_YEAR_PAGE_LISTED)
    urls = discover_historical(listing, sitemap_xml)
    log.info("found %d historical page links", len(urls))
    seen_slugs: set[str] = set()
    for url in urls:
        # The page asked for is the slug of its own address. A year address that serves another
        # year or the index is refused by check (its canonical link names another page).
        slug = slug_for(url)
        if not is_year_slug(slug):
            failed.append(url)  # main logs it as an address, through the URL rule
            continue
        if slug in seen_slugs:
            log.info("%s is the same page as one already asked for (%s)", url, slug)
            continue
        seen_slugs.add(slug)  # each page is asked for once, whether or not it answers
        page = get(slug, url, YEAR_RETRIES)
        verdict = check(slug, page)
        if verdict is not None:
            archive(slug, page, verdict, discovered_from=url)
            pdfs.extend(u for u in discover_pdf_links(page.text, page.final_url) if u not in pdfs)
    return pdfs, failed, snaps, refused, unfetched


# Why nothing may be written (blocking_pages): fixed phrases.
NOT_FETCHED_NO_COPY = "not fetched and no usable copy of it is held"
NONE_USABLE = "snapshots on disk but no usable one"
NO_USABLE_COPY = "no usable copy of it is held"
# Without a usable copy of the current page nothing is written: it carries the actions in force
# and the summary count table. In a fetch run, nor without one of the historical index, which
# lists the year pages to fetch. With --skip-fetch no page is fetched, so the index is not needed.
REQUIRED_SLUGS = (CURRENT_SLUG, HISTORICAL_INDEX_SLUG)


def blocking_pages(
    snaps: dict[str, UsableSnapshot | None],
    unfetched: list[dict[str, str]],
    *,
    fetch_run: bool = True,
) -> dict[str, str]:
    """{page slug: why nothing may be written}, empty when the outputs may be written.

    Nothing is written without a usable copy of the current page or, in a fetch run, of the
    historical index, whether that page was refused, could not be fetched or has no snapshot at
    all; nor when a year page has snapshots on disk but no usable one: leaving it out would drop
    its actions from the output. A year page with no snapshot at all does not block: one whose
    first fetch failed or was refused is left out and named in the provenance notes."""
    not_fetched = {u["unit"] for u in unfetched}
    blocked: dict[str, str] = {}
    for slug in REQUIRED_SLUGS:
        if snaps.get(slug) is not None or (slug == HISTORICAL_INDEX_SLUG and not fetch_run):
            continue
        if slug in not_fetched:
            blocked[slug] = NOT_FETCHED_NO_COPY
        elif slug in snaps:
            blocked[slug] = NONE_USABLE
        else:
            blocked[slug] = NO_USABLE_COPY
    for slug, snap in snaps.items():
        if snap is None and is_register_page(slug):
            blocked.setdefault(slug, NONE_USABLE)
    return blocked


def safety_notes(
    snaps: dict[str, UsableSnapshot | None],
    refused: list[dict[str, str]],
    skipped: list[dict[str, str]],
    unfetched: list[dict[str, str]] | None = None,
    unlabelled: int = 0,
) -> str:
    """Provenance notes on the pages refused, not fetched or not asked for in this run, the
    linked addresses like a year page but with no year label (`unlabelled`, a count), the
    snapshots skipped as unusable and the pages left out, or "" when there is nothing to report.
    Page slugs, file names, fixed reasons and the class of a fetch error only, never page text,
    an error's own text or an address."""
    notes: list[str] = []
    unfetched = unfetched or []
    if refused:
        notes.append(
            "Fetched pages refused and not archived: "
            + "; ".join(
                f"{r['unit']} fetched at {r['fetched_at']} ({r['reason']}), "
                + (
                    SITEMAP_LEFT
                    if r["unit"] == SITEMAP_UNIT
                    else f"last good snapshot {r['kept']} used"
                    if r["kept"]
                    else "no usable earlier snapshot, left out"
                )
                for r in refused
            )
            + "."
        )
    for u in unfetched:
        if u["unit"] == SITEMAP_UNIT:
            outcome = SITEMAP_LEFT
        elif u["kept"]:
            outcome = "its last good copy was parsed"
        elif is_register_page(u["unit"]):
            outcome = "no copy of it is held, so its actions are not in this output"
        else:  # the copyright page: without the current page or the index nothing is written
            outcome = (
                "no usable copy of it is held, so any snapshot archived in this run carries the "
                "default licence note"
            )
        notes.append(f"Not fetched in this run: {u['unit']} ({u['error']}); {outcome}.")
    if unlabelled:
        notes.append(
            f"Not asked for in this run: {unlabelled} linked address(es) like a year page but "
            "with no year label (named in the run log, through the URL rule); any actions there "
            "are not in this output."
        )
    # A file skipped while choosing the last good copy of a page archived by this run was not
    # passed over: that page is parsed from its new, newest snapshot.
    fresh = {slug for slug, snap in snaps.items() if snap is not None and snap.fetched_now}
    files: dict[tuple[str, str], str] = {}
    for s in skipped:
        if s["source"] == SOURCE and s["unit"] not in fresh:
            files.setdefault((s["unit"], s["file"]), f"{s['file']} ({s['reason']})")
    if files:
        notes.append("Snapshots skipped as unusable: " + "; ".join(files.values()) + ".")
    reported = {r["unit"] for r in refused} | {u["unit"] for u in unfetched}
    missing = sorted(s for s, snap in snaps.items() if snap is None and s not in reported)
    if missing:
        notes.append("Pages with no usable snapshot, left out: " + ", ".join(missing) + ".")
    return " ".join(notes)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def mark_duplicates(rows: list[dict]) -> int:
    """Flag rows that print the same action again (twice on a page, or on two pages). Rows are
    compared by their printed action facts (_action_key), never by record_id, which is unique per
    printed row."""
    seen: dict[str, str] = {}
    dupes = 0
    for row in rows:
        rid = row["_action_key"]
        if rid in seen:
            dupes += 1
            extra = (
                f"duplicate row: same action also printed on '{seen[rid]}'; row kept, "
                "count once when aggregating"
            )
            row["notes"] = f"{row['notes']} | {extra}" if row["notes"] else extra
        else:
            seen[rid] = row["period_label"]
    return dupes


ACTIONS_NOTES = (
    "South Australia ESB compliance actions under the National Law, parsed from the HTML "
    "current and historical pages (latest snapshot of each). ESB content is All rights "
    "reserved; used under the project owner's statement of consent. Pages before 2022 "
    "print no SE-/PR- numbers, so those rows cannot be joined on a key. "
    "legal_references is a JSON array. Provider names that may be individuals are "
    "withheld. Absence of an entry is not evidence of safety."
)
COUNTS_NOTES = (
    "Summary table of statutory compliance actions issued by type and financial year, as "
    "printed on the ESB current compliance action page. count_raw keeps the printed cell. "
    "Counts are far larger than the number of per-service entries published on the pages, "
    "so most actions counted here have no published detail. Use as a denominator only "
    "with that caveat. Absence of an entry is not evidence of safety."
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
    """Parse the newest usable snapshot of each page (`snaps`, default latest_snapshots()). A
    page with no usable snapshot (None) is left out (main stops before this when that page is a
    register page: blocking_pages)."""
    usable = {
        slug: snap
        for slug, snap in (latest_snapshots() if snaps is None else snaps).items()
        if snap is not None
    }
    action_rows: list[dict] = []
    count_rows: list[dict] = []
    inputs: list[Path] = []

    def order(slug: str) -> tuple[int, str]:
        return (0 if slug == CURRENT_SLUG else 1, slug)

    for slug in sorted((s for s in usable if is_register_page(s)), key=order):
        path, meta = usable[slug].path, usable[slug].meta
        html = path.read_text(encoding="utf-8", errors="replace")
        kwargs = {
            "source_document": meta.get("final_url") or meta["url"],
            "captured_at": meta["fetched_at"],
            "source_snapshot": path.relative_to(PROJECT_ROOT).as_posix(),
        }
        rows = parse_actions(html, period_label=period_label_for(slug), **kwargs)
        counts = parse_counts(html, **kwargs)
        log.info("%s: %d action rows, %d count rows", slug, len(rows), len(counts))
        action_rows.extend(rows)
        count_rows.extend(counts)
        inputs.append(path)
    for slug in sorted(NON_DATA_SLUGS & set(usable)):
        inputs.append(usable[slug].path)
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
        help="archive a fetched register page with fewer than half the action entries of its last "
        "good copy, after checking on the live register that the actions were really removed",
    )
    args = ap.parse_args(argv)

    already_skipped = len(skipped_snapshots())
    pdfs: list[str] = []
    failed: list[str] = []
    refused: list[dict[str, str]] = []
    unfetched: list[dict[str, str]] = []
    if not args.skip_fetch:
        pdfs, failed, snaps, refused, unfetched = collect(
            force=args.force, accept_shrink=args.accept_shrink
        )
    else:
        if args.accept_shrink:
            log.warning("--accept-shrink applies to fetched pages only; ignored with --skip-fetch")
        snaps = latest_snapshots()
    for url in failed:
        log.warning("linked address NOT fetched (not a year page): %s", url)
    # An address like a year page but with no year label may be a year page ESB named some other
    # way: it is not asked for (its slug could hold anything), but the run reports it (exit 4).
    unlabelled = sum(1 for url in failed if slug_for(url).startswith(YEAR_PREFIX))
    for url in pdfs:
        log.info("PDF NOT fetched or parsed in this version: %s", url)
    # Fail closed before anything is parsed or written.
    blocked = blocking_pages(snaps, unfetched, fetch_run=not args.skip_fetch)
    for slug in sorted(blocked):
        log.error("%s %s: %s; no output written", SOURCE, slug, blocked[slug])
    if blocked:
        return 1
    reported = {r["unit"] for r in refused} | {u["unit"] for u in unfetched}
    for slug in sorted(s for s, snap in snaps.items() if snap is None and s not in reported):
        log.error("%s %s: no usable snapshot; page left out", SOURCE, slug)

    action_rows, count_rows, inputs = parse_all(snaps)
    if not action_rows and not count_rows:
        log.error("no usable snapshot to parse; nothing written")
        return 1
    extra = safety_notes(
        snaps, refused, skipped_snapshots()[already_skipped:], unfetched, unlabelled
    )
    dupes = mark_duplicates(action_rows)
    null_se = sum(1 for r in action_rows if r["service_approval_number"] is None)
    withheld = sum(1 for r in action_rows if r["notes"] and "provider name withheld" in r["notes"])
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
        "rows: %d; null SE-: %d; provider names withheld: %d; duplicate ids: %d; PDFs unfetched: %d",
        len(action_rows),
        null_se,
        withheld,
        dupes,
        len(pdfs),
    )
    if refused or unfetched or unlabelled:
        log.warning(
            "%s: %d fetched page(s) refused, %d page(s) not fetched (%s), %d linked address(es) "
            "with no year label not asked for; outputs written from the snapshots held",
            SOURCE,
            len(refused),
            len(unfetched),
            ", ".join([r["unit"] for r in refused] + [u["unit"] for u in unfetched]),
            unlabelled,
        )
        return EXIT_KEPT_LAST_GOOD
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
