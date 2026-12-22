"""Fetch and parse the South Australian (ESB) compliance action register under the National Law.

Source: Education Standards Board SA, "Current compliance action" and the "Historical compliance
action" year pages, https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement
Licence: "All rights reserved" (ESB copyright and disclaimer page). The project owner states that
consent has been obtained (CLAUDE.md, Current phase); the licence text is recorded in every
snapshot sidecar as `licence_note`. See research/2026-10-29-register-enforcement-sa-wa-tas-nt-act.md.

Only HTML pages are fetched. Older PDF tables, if any, are logged and not parsed in this version.
Pages are discovered from the historical index page (https://www.esb.sa.gov.au/historical-compliance-action).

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
The snapshot parsed for each page is always its newest usable one, so a bad file already on disk
(or one whose sidecar is missing or records no url or capture time) is skipped with a warning and
named in the provenance notes. If the historical index is refused or cannot be fetched, the year
pages its last good snapshot links to are fetched; if the copyright page is, the licence note
comes from its last good snapshot. A page that cannot be fetched is retried once when the failure
may pass, and after three pages in a row fail nothing more is fetched this run. A page not
fetched, or a held year page that neither the index nor sitemap.xml lists this run, keeps its
last good snapshot and is named in the provenance notes.
Exit codes: 0 every page fetched and parsed (with --skip-fetch: every page parsed, a bad file
skipped where an older usable one exists); 1 no usable snapshot, or (fetch mode) a register page
with no usable snapshot after the run (held but none usable and none archived now, or listed but
refused or not fetched with no last good copy), nothing written; 2 (--skip-fetch) a register page
has snapshots but none is usable, nothing written; 3 an interrupted
reparse_offline run; 4 a page was refused, not fetched or not listed and the outputs were written
from the last good snapshots.

Run: python3 scrapers/parse_sa_enforcement.py [--force] [--skip-fetch] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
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
    atomic_write_text,
    ensure_person_names,
    fetch,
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
    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sitemap_xml or ""):
        parts = urlsplit(loc)
        if parts.netloc.lower() == HOST and parts.path.startswith("/historical-compliance-action"):
            add(f"https://{HOST}{parts.path}")
    return urls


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
    """Like common.write_snapshot but keeps the page slug in the file name."""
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
# The provider label printed with no colon, the name and number after it on the same line
# (one entry on the 2022-23 page, 2026-12-15). The line must end with the provider's number.
PROVIDER_NO_COLON = re.compile(
    r"^(?P<label>approved provider)\s+(?P<value>\S.*\bPR[\s_-]*\d+\)?)$", re.IGNORECASE
)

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


def label_of(line: str) -> re.Match | None:
    folded = fold_dashes(line)
    return LABEL_LINE.match(folded) or PROVIDER_NO_COLON.match(folded)


def split_entries(heading: str, lines: list[str]) -> list[tuple[str, list[str]]]:
    """[(heading, lines)] for one section: one entry, or two when the page prints a second
    entry inside it.

    On the 2022-23 page (2026-12-15) the heading of one entry was typed onto the end of the last
    line of the entry above it, so both entries sat under one heading and the second was read as
    the outcome of the first. The second entry starts where the address or provider label is
    printed a second time. Its heading is only the last service number printed before that line:
    the name beside it runs on from other text and is not taken.

    The section is split only when the first part has an action, a service number is printed
    before the second part, and the second part has a provider and an action of its own. A row
    with no provider of its own would never be withheld, so it could print the street of a
    person's home; a first part with no action would be a row for an action nobody took.
    """
    seen: set[str] = set()
    for i, line in enumerate(lines):
        m = label_of(line)
        if not m:
            continue
        name = LABELS[m["label"].lower()]
        if name in seen and name in {"address", "provider"}:
            number = next(
                filter(None, (first_token(ln, SE_TOKEN) for ln in reversed(lines[:i]))), ""
            )
            acted, own = {"action", "type"}, split_fields(lines[i:])
            if number and seen & acted and own.get("provider") and own.keys() & acted:
                return [(heading, lines[:i]), (number, lines[i:])]
            break
        seen.add(name)
    return [(heading, lines)]


def split_fields(lines: list[str]) -> dict[str, list[str]]:
    """Group lines under their label. Only the first occurrence of each field counts as a label."""
    fields: dict[str, list[str]] = {}
    labels_seen: dict[str, str] = {}  # field -> printed label
    current: str | None = None
    for line in lines:
        m = label_of(line)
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


def parse_section(heading: str, lines: list[str], *, page_is_current_format: bool = True) -> dict:
    """One entry to a row dict (without provenance columns). Person-level text is dropped."""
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
    # Two entries on the 2022-23 page print a number at the end of the address line: one the
    # service's, with none in its heading, and one the provider's, with none beside the provider.
    if se_raw is None and address and first_token(address, SE_TOKEN):
        se_raw = first_token(address, SE_TOKEN)
        address = clean(strip_tokens(address, SE_TOKEN)) or None
        notes.append("service approval number printed after the address, not in the heading")
    if pr_raw is None and address and first_token(address, PR_TOKEN):
        pr_raw = first_token(address, PR_TOKEN)
        address = clean(strip_tokens(address, PR_TOKEN)) or None
        notes.append("provider approval number printed after the address, not beside the provider")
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
    # heading, lines, printed text for the id, printed inside the entry above it
    entries: list[tuple[str, list[str], str, bool]] = []
    for heading, section_html in split_sections(body):
        if not is_action_section(heading, section_html):
            continue
        first, *inside = split_entries(heading, lines_of(section_html))
        # The first entry's id stays the hash of the whole printed section, as it always was.
        entries.append((*first, BeautifulSoup(section_html, "lxml").get_text(" "), False))
        entries += [(number, lines, " ".join(lines), True) for number, lines in inside]
    for heading, lines, printed, inside_another in entries:
        info = parse_section(heading, lines)
        notes = info.pop("notes")
        if inside_another:
            notes.append(
                "entry printed inside the entry above it on the page, with no heading of its "
                "own; service name not taken"
            )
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
            "_fingerprint": printed_fingerprint(heading, printed),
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
# A snapshot is used only with a sidecar recording where and when it was captured: captured_at
# is read from it and never invented (a sidecar can be missing when a write was interrupted).
SIDECAR_MISSING = "snapshot sidecar missing"
SIDECAR_UNREADABLE = "snapshot sidecar could not be read"
NO_CAPTURE_TIME = "snapshot sidecar has no capture time"
NO_URL = "snapshot sidecar has no url"

# Fetching: one retry after a pause for a failure that may pass (a timeout, a dropped connection,
# HTTP 429 or 5xx), and no request at all once BREAKER_LIMIT pages in a row have failed.
FETCH_ATTEMPTS = 2
RETRY_PAUSE_SECONDS = 10.0
BREAKER_LIMIT = 3
ROBOTS_REFUSED = "robots.txt disallows it"
BREAKER_OPEN = f"not fetched: fetching stopped after {BREAKER_LIMIT} pages in a row failed"


def _pause(seconds: float) -> None:
    time.sleep(seconds)


# Every genuine page ends with </html> and a newline (checked on all 35 snapshots of 2026-10-29
# and 2026-12-09). A comment after it is allowed (common.ends_with_closing_html).


def is_register_page(slug: str) -> bool:
    """A page whose actions are parsed: the current page or a historical year page."""
    return slug == CURRENT_SLUG or slug.startswith(YEAR_PREFIX)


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
    """The number of rows parse_actions gives for a page body: one per entry of each action
    section. Counted without parsing the entries, so that judging a page notes no name in memory
    (parse_actions notes each withheld subject, and reparse_offline collects those names)."""
    return sum(
        len(split_entries(heading, lines_of(html)))
        for heading, html in split_sections(body)
        if is_action_section(heading, html)
    )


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


# <stamp>-<slug>.html as write_named_snapshot names it (with seconds and a counter on a clash).
SNAPSHOT_NAME = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2}T\d{4}Z)(?:\d{2}(?:-\d+)?)?-(?P<slug>.+)\.html$"
)


def capture_time(meta: dict) -> str | None:
    """The sidecar's fetched_at, as written, when it is an ISO 8601 time with a zone; else None."""
    value = meta.get("fetched_at")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.tzinfo is not None else None


def sidecar_problem(path: Path, meta: dict) -> str | None:
    """Why the sidecar of the snapshot `path` (read as `meta`, {} when unreadable) cannot be
    used, or None. Reads only."""
    if not Path(f"{path}.meta.json").exists():
        return SIDECAR_MISSING
    if not meta:
        return SIDECAR_UNREADABLE
    if capture_time(meta) is None:
        return NO_CAPTURE_TIME
    if not meta.get("url"):
        return NO_URL
    return None


def _name_time(name: str) -> str:
    """The capture time in a snapshot's file name, as an ISO time, or ""."""
    m = SNAPSHOT_NAME.match(name)
    if not m:
        return ""
    return datetime.strptime(m["stamp"], "%Y-%m-%dT%H%MZ").isoformat() + "+00:00"


def snapshots_by_page() -> dict[str, list[tuple[Path, dict]]]:
    """Every snapshot, grouped by page slug, oldest first: by fetched_at, then file name, the
    order in which the newest has always been chosen. The slug is the sidecar's page_slug; a
    snapshot whose sidecar is missing or unreadable ({} here) is grouped by the slug and time in
    its file name, so that select_snapshot skips it by name instead of passing over it unseen."""
    pages: dict[str, list[tuple[Path, dict]]] = {}
    directory = RAW_DIR / SOURCE
    if not directory.exists():
        return pages
    for html_path in sorted(directory.glob("*.html")):
        meta_path = Path(f"{html_path}.meta.json")
        try:
            meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        except (OSError, ValueError):
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        slug = meta.get("page_slug")
        if not slug or not isinstance(slug, str):
            m = SNAPSHOT_NAME.match(html_path.name)
            if not m:
                continue  # saved without a slug (2026-10-29T0817Z.html): never a candidate
            slug = m["slug"]
        if slug.isdigit():
            # Snapshot taken before slugs came from the canonical link: fix the slug on read.
            slug = canonical_slug(html_path.read_text(encoding="utf-8", errors="replace")) or slug
        pages.setdefault(slug, []).append((html_path, meta))
    for snaps in pages.values():
        snaps.sort(
            key=lambda snap: (
                str(snap[1].get("fetched_at") or _name_time(snap[0].name)),
                snap[0].name,
            )
        )
    return pages


def select_snapshot(slug: str, snaps: list[tuple[Path, dict]]) -> UsableSnapshot | None:
    """The newest usable snapshot of one page, from `snaps` (oldest first), or None.

    A snapshot is usable when its sidecar can be read and names its url and capture time
    (sidecar_problem), page_problem finds nothing, and its rows are not below the shrink floor of the next older snapshot of the page
    that page_problem accepts, unless its sidecar records "shrink_accepted": true (archived with
    --accept-shrink). common.newest_usable logs and records each newer file skipped. Nothing is
    written, and each file is read and judged at most once."""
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
        reason = sidecar_problem(path, meta)
        if reason is not None:
            return reason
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


@dataclass
class Collected:
    """What a fetch run found: the snapshot to parse for each page and why any page was not
    fetched or not archived. Page slugs, file names and fixed reasons only, never page text."""

    snaps: dict[str, UsableSnapshot | None]
    pdfs: list[str]
    refused: list[dict[str, str]]  # fetched, judged and refused: unit, reason, fetched_at, kept
    not_fetched: list[dict[str, str]]  # unit, reason, kept (sitemap.xml has no kept copy)
    unlisted: list[dict[str, str]]  # held year pages neither listing named: unit, kept

    @property
    def complete(self) -> bool:
        """Every page of the register was fetched, judged and kept or archived."""
        return not (self.refused or self.not_fetched or self.unlisted)


def _fetch_failed(exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"could not be fetched (HTTP {exc.response.status_code})"
    return f"could not be fetched ({type(exc).__name__})"


def _may_pass(exc: httpx.HTTPError) -> bool:
    """A failure worth one retry: a timeout or dropped connection, HTTP 429 or a 5xx."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status == 429 or status >= 500
    return isinstance(exc, httpx.TransportError)


def collect(*, force: bool, accept_shrink: bool = False) -> Collected:
    """Fetch the copyright page, the current page, the historical index, sitemap.xml and every
    year page they list, snapshotting new content.

    Each fetched page is judged before anything is written: page_problem as the page asked for
    (a year page as the slug of its own address), then for a register page the shrink guard
    against the action entries of its last good snapshot. A page with a problem is never archived
    and keeps its last good snapshot. A page is archived when its bytes differ from that last good
    snapshot (or with --force); a page whose shrink is accepted (--accept-shrink) is archived even
    when unchanged, with "shrink_accepted": true in its sidecar. If the copyright page is not
    usable this run, the licence note comes from its last good snapshot; if the index is not, the
    year pages its last good snapshot links to are fetched.

    A failure that may pass is retried once after RETRY_PAUSE_SECONDS. After BREAKER_LIMIT pages
    in a row could not be fetched, nothing more is asked of the host this run. A page not fetched
    keeps its last good snapshot. A year page held on disk that neither the index nor sitemap.xml
    lists this run (2022 is listed by sitemap.xml only) also keeps its last good snapshot, and is
    named, so that the run does not claim a full read."""
    snaps = latest_snapshots()  # read before this run writes: the last good copy of each page
    result = Collected(snaps=snaps, pdfs=[], refused=[], not_fetched=[], unlisted=[])
    failures_in_a_row = 0

    def kept(slug: str) -> str:
        last = snaps.get(slug)
        return last.path.name if last is not None else ""

    def get(unit: str, url: str) -> Fetched | None:
        """The page at `url`, or None when it could not be fetched (logged and recorded)."""
        nonlocal failures_in_a_row
        if failures_in_a_row >= BREAKER_LIMIT:
            reason = BREAKER_OPEN
        else:
            for attempt in range(1, FETCH_ATTEMPTS + 1):
                try:
                    page = fetch(url, retries=0)
                except RobotsDisallowed:
                    reason = ROBOTS_REFUSED  # asks nothing of the host: not a failure in a row
                    break
                except httpx.HTTPError as exc:
                    reason = _fetch_failed(exc)
                    if attempt < FETCH_ATTEMPTS and _may_pass(exc):
                        log.warning(
                            "%s %s: %s; retry in %.0fs", SOURCE, unit, reason, RETRY_PAUSE_SECONDS
                        )
                        _pause(RETRY_PAUSE_SECONDS)
                        continue
                    failures_in_a_row += 1
                    break
                else:
                    failures_in_a_row = 0
                    return page
        log.error("%s %s: not fetched: %s", SOURCE, unit, reason)
        result.not_fetched.append({"unit": unit, "reason": reason, "kept": kept(unit)})
        return None

    def check(slug: str, page: Fetched) -> tuple[int | None, bool] | None:
        """(rows, shrink accepted) when `page` may be archived as the page `slug`; None when it
        is refused, which is logged as one ERROR line and recorded."""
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
        result.refused.append(
            {"unit": slug, "reason": reason, "fetched_at": page.fetched_at, "kept": kept(slug)}
        )
        return None

    def fetch_page(slug: str, url: str) -> tuple[Fetched, tuple[int | None, bool]] | None:
        """(the page, its verdict) when `url` was fetched and may be archived as `slug`."""
        page = get(slug, url)
        if page is None:
            return None
        verdict = check(slug, page)
        return None if verdict is None else (page, verdict)

    def archive(
        slug: str, page: Fetched, verdict: tuple[int | None, bool], **extra: object
    ) -> None:
        rows, shrink_accepted = verdict
        last = snaps.get(slug)
        # Unchanged means the same bytes as the copy that would be parsed, not as any file on
        # disk: a file skipped as unusable (a sidecar with no capture time, say) does not count.
        unchanged = last is not None and hashlib.sha256(last.path.read_bytes()).hexdigest() == (
            page.sha256
        )
        if force or shrink_accepted or not unchanged:
            meta_extra: dict[str, object] = {"licence_note": licence, **extra}
            if shrink_accepted:
                meta_extra["shrink_accepted"] = True
            path = write_named_snapshot(slug, page, extra_meta=meta_extra)
            meta = json.loads(Path(f"{path}.meta.json").read_text())
            snaps[slug] = UsableSnapshot(path, meta, rows, fetched_now=True)
        else:
            log.info("%s unchanged (sha256 %s), no new snapshot", slug, page.sha256[:12])

    got = fetch_page(COPYRIGHT_SLUG, COPYRIGHT_URL)
    licence = licence_note_from(
        got[0].text if got is not None else _snapshot_text(snaps.get(COPYRIGHT_SLUG))
    )
    if got is not None:
        archive(COPYRIGHT_SLUG, *got)

    got = fetch_page(CURRENT_SLUG, CURRENT_URL)
    if got is not None:
        current, verdict = got
        archive(CURRENT_SLUG, current, verdict, table_last_updated=table_last_updated(current.text))
        result.pdfs.extend(discover_pdf_links(current.text, current.final_url))

    got = fetch_page(HISTORICAL_INDEX_SLUG, HISTORICAL_INDEX_URL)
    if got is not None:
        archive(HISTORICAL_INDEX_SLUG, *got)
        listing = got[0].text
    elif snaps.get(HISTORICAL_INDEX_SLUG) is not None:
        last_index = snaps[HISTORICAL_INDEX_SLUG]
        log.warning(
            "%s historical index not usable this run: fetching the year pages its last good "
            "snapshot %s links to",
            SOURCE,
            last_index.path.name,
        )
        listing = _snapshot_text(last_index) or ""
    else:
        log.warning(
            "%s historical index not usable this run and no usable earlier snapshot: year pages "
            "from sitemap.xml only",
            SOURCE,
        )
        listing = ""
    sitemap = get("sitemap.xml", SITEMAP_URL)
    urls = discover_historical(listing, sitemap.text if sitemap is not None else None)
    log.info("found %d historical page links", len(urls))
    listed: set[str] = set()
    for url in urls:
        # The page asked for is the slug of its own address. A year address that serves another
        # year or the index is refused by check (its canonical link names another page).
        slug = slug_for(url)
        if not slug.startswith(YEAR_PREFIX):
            log.warning("%s is not a historical compliance action page (%s); skipped", url, slug)
            continue
        if slug in listed:
            log.info("%s is the same page as an already listed one (%s)", url, slug)
            continue
        listed.add(slug)
        got = fetch_page(slug, url)
        if got is not None:
            page, verdict = got
            archive(slug, page, verdict, discovered_from=url)
            result.pdfs.extend(
                u for u in discover_pdf_links(page.text, page.final_url) if u not in result.pdfs
            )
    for slug in sorted(s for s, snap in snaps.items() if snap is not None):
        if slug.startswith(YEAR_PREFIX) and slug not in listed:
            log.warning(
                "%s %s: not listed by the index or sitemap.xml this run; last good snapshot %s "
                "used",
                SOURCE,
                slug,
                kept(slug),
            )
            result.unlisted.append({"unit": slug, "kept": kept(slug)})
    return result


def safety_notes(
    snaps: dict[str, UsableSnapshot | None],
    refused: list[dict[str, str]],
    skipped: list[dict[str, str]],
    not_fetched: list[dict[str, str]] | None = None,
    unlisted: list[dict[str, str]] | None = None,
) -> str:
    """Provenance notes on the pages refused or not fetched this run, the held pages no listing
    named, the snapshots skipped as unusable and the pages left out, or "" when there is nothing
    to report. Page slugs, file names and fixed reasons only, never page text."""
    notes: list[str] = []

    def outcome(unit: str, kept: str) -> str:
        if kept:
            return f", last good snapshot {kept} used"
        return "" if unit == "sitemap.xml" else ", no usable earlier snapshot, left out"

    if refused:
        notes.append(
            "Fetched pages refused and not archived: "
            + "; ".join(
                f"{r['unit']} fetched at {r['fetched_at']} ({r['reason']})"
                + outcome(r["unit"], r["kept"])
                for r in refused
            )
            + "."
        )
    if not_fetched:
        notes.append(
            "Not fetched this run: "
            + "; ".join(
                f"{r['unit']} ({r['reason']})" + outcome(r["unit"], r["kept"]) for r in not_fetched
            )
            + "."
        )
    if unlisted:
        notes.append(
            "Pages held but not listed this run, last good snapshot used: "
            + "; ".join(f"{r['unit']} ({r['kept']})" for r in unlisted)
            + "."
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
    reported = {r["unit"] for r in [*refused, *(not_fetched or [])]}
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
    page with no usable snapshot (None) is left out."""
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
    if not args.skip_fetch:
        run = collect(force=args.force, accept_shrink=args.accept_shrink)
    else:
        if args.accept_shrink:
            log.warning("--accept-shrink applies to fetched pages only; ignored with --skip-fetch")
        run = Collected(latest_snapshots(), [], [], [], [])
    snaps = run.snaps
    for url in run.pdfs:
        log.info("PDF NOT fetched or parsed in this version: %s", url)
    reported = {r["unit"] for r in [*run.refused, *run.not_fetched]}
    for slug in sorted(s for s, snap in snaps.items() if snap is None and s not in reported):
        log.error("%s %s: no usable snapshot; page left out", SOURCE, slug)

    action_rows, count_rows, inputs = parse_all(snaps)
    if not action_rows and not count_rows:
        log.error("no usable snapshot to parse; nothing written")
        return 1
    # A register page with no usable snapshot after this run: it has snapshots but none is usable
    # and none was archived now (listed this run or not), or it was listed but refused or not
    # fetched with no last good copy. Writing would drop its actions, so nothing is written and
    # the previous outputs stay.
    unusable = sorted(
        {s for s, snap in snaps.items() if snap is None and is_register_page(s)}
        | {u for u in reported if is_register_page(u) and snaps.get(u) is None}
    )
    if unusable:
        log.error(
            "%s: register page(s) with no usable snapshot (%s); nothing written",
            SOURCE,
            ", ".join(unusable),
        )
        return 2 if args.skip_fetch else 1
    extra = safety_notes(
        snaps,
        run.refused,
        skipped_snapshots()[already_skipped:],
        run.not_fetched,
        run.unlisted,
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
        len(run.pdfs),
    )
    if not run.complete:
        log.warning(
            "%s: page(s) refused, not fetched or not listed this run (%s); outputs written from "
            "the last good snapshots",
            SOURCE,
            ", ".join(r["unit"] for r in [*run.refused, *run.not_fetched, *run.unlisted]),
        )
        return EXIT_KEPT_LAST_GOOD
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
