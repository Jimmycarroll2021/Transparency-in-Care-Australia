"""Fetch and parse the ACT (CECA) Enforcement Actions register.

Source: Children's Education and Care Assurance (CECA), ACT Government.
URL: https://www.act.gov.au/education-and-training/education-service-providers/regulating-early-childhood-education-and-care/enforcement-actions-register

Run by the weekly job and parsed by the offline rebuild since the owner said "publish ACT" on
2026-12-22 (docs/decisions.md).

The register is an index page with one table per ACT region, each row linking to one page per
enforcement action. An entry page prints labelled lines: suburb, service ID (SE-) and name,
provider name and ID (PR-), a summarised reason, the areas of breach, the date and type of the
action, and summarised details. No street address is printed. The index also prints a summary
count table by type and year; it is saved with the page but not parsed here. Of the details only
a suspension's period is read (suspension_period); the rest stays in the saved page.

One capture is the index and every entry page it lists, fetched through common.fetch (robots.txt
and the host's crawl delay, 20 seconds when checked on 2026-12-22, are honoured there). It is
written as one gzipped file, data/raw/act-enforcement/<stamp>.json.gz, holding each page's text
as answered with its address, time and sha256. One file because a capture is whole or it is nothing, and
because an entry page's address is made from the service name, which for a provider who is an
individual can be a person's name: no file is named after it.

Privacy: a provider the shared rule reads as an individual has the name withheld and the free
text blanked (INDIVIDUAL_NOTE). The shared prose and name rules then run over every row. An entry
page's address is never written to the table or its provenance file: it is built from the entry's
title, which those rules may withhold, so every row links to the register page. Nor is it logged:
the request log of the HTTP library is turned down for the run, and any message the reader writes
about an entry page is replaced whole by a fixed phrase. The capture file itself holds the pages
as answered, addresses and names included, as every raw snapshot does. An entry page laid out in
any way but the register's own is refused, not read (entry_problem): its ten labelled lines, each
once and none outside the entry; each one-line field a bold label followed by plain text on one
line; an approval number alone in its field. Text in an unexpected place would otherwise reach a
column that nothing screens for a name. A name typed as plain text into the right field cannot be
told apart this way; the suburb in particular is written as printed.

Snapshot safety (scrapers/common.py): nothing is written to data/raw unless the whole capture
passes check_bundle: the index is the whole register page, every entry it lists was answered with
its own whole entry page, and no page answered for two addresses. A capture that fails, one that
lists no entry (this collector never publishes an empty table), one that cannot be fetched (an
HTTP error, robots.txt refusing, a failed connection) or one whose entry count falls below half of
the last good capture (unless --accept-shrink) keeps the last good capture: the outputs are
rebuilt from it and the run exits 4 (EXIT_KEPT_LAST_GOOD). With no usable capture to fall back on,
nothing is written and the run exits 1. --skip-fetch parses the newest usable capture, skipping
(with a warning and a provenance note) any newer file with a problem.

Run: python3 scrapers/parse_act_enforcement.py [--skip-fetch] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import logging
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers import parse_tas_enforcement as tas
from scrapers.common import (
    EXIT_KEPT_LAST_GOOD,
    PROJECT_ROOT,
    RAW_DIR,
    Fetched,
    assign_record_ids,
    ensure_person_names,
    fetch,
    list_snapshots,
    log,
    newest_usable,
    normalise_pr,
    normalise_se,
    note_withheld_subject,
    printed_fingerprint,
    refuse_if_reparse_incomplete,
    shrink_problem,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
    write_snapshot,
)
from scrapers.parse_cth_ccs_enforcement import parse_cth_date
from scrapers.parse_qld_enforcement import (
    INDIVIDUAL_NOTE,
    classify_subject,
    clean,
    contains_token,
    name_tokens,
)

SOURCE = "act-enforcement"
JURISDICTION = "ACT"
INDEX_URL = (
    "https://www.act.gov.au/education-and-training/education-service-providers/"
    "regulating-early-childhood-education-and-care/enforcement-actions-register"
)
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
OUTPUT_NAME = "act-enforcement-actions"
PROVENANCE_NOTES = (
    "ACT CECA Enforcement Actions register: the index page and each entry page it lists, saved "
    "as one capture. Joined with SE- and PR- keys."
)
UNIT = "capture"

# Markers, verified on the genuine pages read on 2026-12-22 (the index and its 37 entry pages).
REGISTER_HEADING = "Enforcement Actions register"  # the index: <title> and <h1>
REGION_SECTION = "enforcement actions by region"  # the index: the <h2> above the region tables
ENTRY_TABLE_HEADER = ["title", "date released"]  # a region table; the summary table differs
SITE_TITLE = "ACT Government"  # every page's <title> ends with it
ENTRY_PATH = urlsplit(INDEX_URL).path + "/regions/"  # every entry page is under it
# The labelled lines of an entry page, as printed (matched without case).
SUBURB = "suburb"
SERVICE_ID = "service id"
SERVICE_NAME = "service name"
PROVIDER_NAME = "provider name"
PROVIDER_ID = "provider id"
REASON = "reason for enforcement action (summarised)"
BREACHES = "areas of breach"
DATE = "date of enforcement action"
TYPE = "type of enforcement"
DETAILS = "details of enforcement action taken (summarised)"
# Fields the register prints on one line. The reason, the areas of breach and the details run on.
ONE_LINE = (SUBURB, SERVICE_ID, SERVICE_NAME, PROVIDER_NAME, PROVIDER_ID, DATE, TYPE)
ENTRY_LABELS = (
    SUBURB,
    SERVICE_ID,
    SERVICE_NAME,
    PROVIDER_NAME,
    PROVIDER_ID,
    REASON,
    BREACHES,
    DATE,
    TYPE,
    DETAILS,
)
_DAY_MONTH_YEAR = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
# An approval number and nothing else, as each field may print it.
_NUMBER_ALONE = {
    SERVICE_ID: re.compile(r"SE[\s_-]*\d{1,8}", re.I),
    PROVIDER_ID: re.compile(r"PR[\s_-]*\d{1,8}", re.I),
}
# What every message the reader writes about an entry page is replaced by.
ENTRY_PAGE = "(a register entry page)"

# Fixed phrases for a capture that must not be used. Never page text, never an entry's address.
LINK_OUTSIDE_REGISTER = (
    "register page the parser cannot read: an entry link leads outside the register"
)
ROW_WITHOUT_LINK = "register page the parser cannot read: an entry row has no link"
NOT_TEXT = "a page is not UTF-8 text"
DAMAGED = "capture damaged: a saved page does not match its checksum"
UNREADABLE = "register entry page the parser cannot read"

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
    "start_date",
    "suspension_length",
]

# The printed type is mapped only when the whole of it is wording the register uses: the three
# values on the entry pages read on 2026-12-22 ('Compliance notice issued', 'Notice of suspension
# issued', 'Condition imposed') and the type names in the index's own list and summary table.
# Anything else, such as a notice lifted or withdrawn, stays 'other' with the printed text kept.
_APPROVAL = r"(?: (?:of|on|to) (?:the )?(?:provider|service) approval)?"
_ACTION_TYPES = tuple(
    (action_type, re.compile(pattern + r"(?: issued| imposed)?", re.I))
    for action_type, pattern in (
        ("compliance_notice", r"compliance notice"),
        ("emergency_action_notice", r"emergency action notice"),
        ("enforceable_undertaking", r"enforceable undertaking"),
        ("approval_suspended", r"(?:notice of )?suspension" + _APPROVAL),
        ("approval_cancelled", r"(?:notice of )?cancellation" + _APPROVAL),
        ("condition_imposed", r"conditions?" + _APPROVAL),
        ("approval_amended", r"amendment" + _APPROVAL),
        ("prosecution", r"prosecution"),
    )
)


def map_act_action_type(raw: str) -> str:
    return next((kind for kind, pattern in _ACTION_TYPES if pattern.fullmatch(raw)), "other")


# A suspension entry states its period in the details, in one sentence of this shape on each of
# the four read on 2026-12-22: "The service approval was involuntarily suspended for three months
# commencing 3 September 2026." The length and the start are kept as printed. No end date is
# worked out: the register prints none, and does not say whether a period counts its first day.
SUSPENSION_LENGTH = (
    r"(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) "
    r"(?:days?|weeks?|months?|years?)"
)
_SUSPENDED_FOR = re.compile(
    rf"\bapproval was (?:involuntarily )?suspended for ({SUSPENSION_LENGTH}) "
    r"commencing (\d{1,2} [A-Za-z]+ \d{4})\b",
    re.I,
)


def suspension_period(details: list[str]) -> tuple[str | None, str | None]:
    """(length, start) of a suspension as its details print them, such as ('three months',
    '2026-09-03'). (None, None) unless one period is printed and its start reads as a date."""
    found = {
        (m.group(1).lower(), parse_cth_date(m.group(2)))
        for m in _SUSPENDED_FOR.finditer(" ".join(details))
    }
    if len(found) != 1:
        return None, None
    length, start = found.pop()
    return (length, start) if start else (None, None)


# ---- an entry page ------------------------------------------------------------------------------


def _label(el) -> tuple[str, str] | None:
    """(label, value) when `el` is a labelled line, '<p><strong>Label</strong>: value</p>'."""
    if getattr(el, "name", None) != "p":
        return None
    first = next((c for c in el.children if getattr(c, "name", None) or str(c).strip()), None)
    if getattr(first, "name", None) != "strong":
        return None
    head = clean(first.get_text(" "))
    rest = clean(el.get_text(" "))[len(head) :].strip()
    if not (head.endswith(":") or rest.startswith(":")):
        return None
    return head.rstrip(": ").casefold(), rest.lstrip(": ")


def _fields(soup: BeautifulSoup) -> list[tuple[str, list[str], bool]]:
    """Each labelled line of the entry, in order: its label, the lines printed under it (its own
    value, then every paragraph and list item up to the next label) and whether the labelled line
    is plain: its bold label followed by text, with no other tag inside it (no line break, link
    or second bold run). Reading stops at the rule that closes the entry (the notice to
    families below it is not part of any field)."""
    start = next((p for p in soup.find_all("p") if _label(p) is not None), None)
    fields: list[tuple[str, list[str], bool]] = []
    for el in [] if start is None else [start, *start.find_next_siblings()]:
        if el.name == "hr":
            break
        labelled = _label(el)
        if labelled is not None:
            lines = [labelled[1]] if labelled[1] else []
            fields.append((labelled[0], lines, len(el.find_all(True)) == 1))
        else:
            items = el.find_all("li") if el.name in ("ul", "ol") else [el]
            fields[-1][1].extend(t for t in (clean(i.get_text(" ")) for i in items) if t)
    return fields


def parse_entry(html: str, *, page_url: str, captured_at: str, source_snapshot: str) -> dict:
    """One row from one entry page, for a page entry_problem has passed. source_document is
    the entry's own address here, for the record id only (parse_bundle replaces it), and
    _fingerprint is a hash of the printed text; neither is ever written."""
    fields = _fields(BeautifulSoup(html, "lxml"))
    printed: dict[str, list[str]] = {}
    for label, lines, _ in fields:
        printed.setdefault(label, lines)

    def value(label: str) -> str | None:
        return " ".join(printed.get(label, [])) or None

    def number(label: str) -> str | None:
        raw = value(label)  # kept as printed only when it is the number and nothing else
        return raw if raw and _NUMBER_ALONE[label].fullmatch(raw) else None

    notes: list[str] = []
    se_raw, pr_raw = number(SERVICE_ID), number(PROVIDER_ID)
    if se_raw is None:
        notes.append("no service approval number read")
    if pr_raw is None:
        notes.append("no provider approval number read")

    srv_name, prov_raw = value(SERVICE_NAME), value(PROVIDER_NAME)
    prov_name: str | None = None
    withheld_markers: list[str] = []  # constant phrases only, never source text
    if prov_raw is None:
        notes.append("provider name not printed")
    elif classify_subject(prov_raw, has_service_line=True) in {"entity", "service_only"}:
        prov_name = prov_raw
    else:
        withheld_markers.append(INDIVIDUAL_NOTE)
        if srv_name and contains_token(srv_name, name_tokens(prov_raw)):
            srv_name = None
            withheld_markers.append(
                "service text withheld: it repeated a word from the individual's name"
            )

    date_raw = value(DATE)
    if date_raw is None or not _DAY_MONTH_YEAR.fullmatch(date_raw):
        date_raw = None  # not a date as this register prints one: no text is carried
    date_iso = parse_cth_date(date_raw) if date_raw else None
    if date_iso is None:
        notes.append("date of enforcement action not read")

    type_raw = value(TYPE) or ""
    action_type = map_act_action_type(type_raw)
    length, start = (
        suspension_period(printed.get(DETAILS, []))
        if action_type == "approval_suspended"
        else (None, None)
    )
    row = {
        "record_id": None,  # set by parse_bundle from non-name facts (assign_record_ids)
        "jurisdiction": JURISDICTION,
        "source_register": INDEX_URL,
        "source_document": page_url,
        "source_snapshot": source_snapshot,
        "captured_at": captured_at,
        "service_approval_number": normalise_se(se_raw),
        "service_approval_number_raw": se_raw,
        "provider_approval_number": normalise_pr(pr_raw),
        "provider_approval_number_raw": pr_raw,
        "service_name": srv_name,
        "provider_name": prov_name,
        "address": None,  # the register prints no street address
        "suburb": value(SUBURB),
        "state": "ACT",
        "postcode": None,
        "action_type": action_type,
        "action_type_raw": type_raw,
        "reason": value(REASON),
        "legal_references": list(printed.get(BREACHES, [])),
        "date_issued": date_iso,
        "date_issued_raw": date_raw,
        "period_label": None,
        "notes": "; ".join(notes) if notes else None,
        "start_date": start,
        "suspension_length": length,
        "_fingerprint": printed_fingerprint(
            *(f"{label}: {' '.join(lines)}" for label, lines, _ in fields)
        ),
    }
    if withheld_markers:
        withhold_free_text(row, tuple(withheld_markers))
        note_withheld_subject(prov_raw)  # in-memory name set, never written
    return row


def parse_bundle(bundle: dict, *, captured_at: str, source_snapshot: str) -> list[dict]:
    """One row per entry page of a capture, in the index's order."""
    rows = [
        parse_entry(
            page["body"],
            page_url=page["url"],
            captured_at=captured_at,
            source_snapshot=source_snapshot,
        )
        for page in bundle["pages"]
    ]
    # The id comes from the entry's address and its printed text: it never depends on what is
    # published. The address itself is then replaced on every row by the register page. It is
    # built from the entry's title, and the name rules may withhold that title (the shared name
    # rule runs when the table is written, after this), so it is never written.
    assign_record_ids(rows)
    for row in rows:
        row["source_document"] = INDEX_URL
    withhold_prose_naming_people(rows)  # shared prose rule, every row
    return rows


# ---- Snapshot safety: check a capture before it is written or parsed (scrapers/common.py) -------


def _same_page(a: str, b: str) -> bool:
    return urlsplit(a).path.rstrip("/") == urlsplit(b).path.rstrip("/")


def _answer_problem(what: str, url: str, status, final_url) -> str | None:
    if isinstance(status, int) and status != 200:
        return f"not {what}: HTTP status {status}"
    if isinstance(final_url, str) and not _same_page(final_url, url):
        return f"not {what}: answered from another address"
    return None


def _own_address_problem(soup: BeautifulSoup, url: str) -> str | None:
    """Every page of the site prints its own address in a dcterms.identifier tag. A page without
    one, or naming another address, is not the page asked for; this is also what stops one page
    being taken for two entries."""
    meta = soup.find("meta", attrs={"name": "dcterms.identifier"})
    if meta is None or not meta.get("content"):
        return "the page does not name its own address"
    return None if _same_page(meta["content"], url) else "the page names another address"


def _title(soup: BeautifulSoup) -> str:
    return clean(soup.title.get_text(" ")) if soup.title is not None else ""


def _in_register(url: str) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == urlsplit(INDEX_URL).netloc
        and parts.path.startswith(ENTRY_PATH)
        and ".." not in parts.path.split("/")
        and "%" not in parts.path
        and not parts.query
    )


def check_index(
    html: str, *, status: int | None = None, final_url: str | None = None
) -> tuple[str | None, list[str]]:
    """(problem, the entry pages listed, each once, in order) for one copy of the index. Pure.
    A register page that lists no entry passes with no links."""
    what = "the register page"
    problem = _answer_problem(what, INDEX_URL, status, final_url)
    if problem is not None:
        return problem, []
    soup = BeautifulSoup(html, "lxml")
    heading = REGISTER_HEADING.casefold()
    if heading not in _title(soup).casefold():
        return f"not {what}: no register title", []
    cut = tas._cut_short(html)
    if cut is not None:
        return cut, []
    if not any(heading in clean(h.get_text(" ")).casefold() for h in soup.find_all("h1")):
        return f"not {what}: no register heading", []
    own = _own_address_problem(soup, INDEX_URL)
    if own is not None:
        return f"not {what}: {own}", []
    content = soup.find("main")
    if content is None or not any(
        REGION_SECTION in clean(h.get_text(" ")).casefold() for h in content.find_all("h2")
    ):
        return f"not {what}: no entries by region section", []

    links: list[str] = []
    for table in content.find_all("table"):
        header = [clean(th.get_text(" ")).casefold() for th in table.find_all("th")]
        if header != ENTRY_TABLE_HEADER:
            continue
        for tr in table.find_all("tr"):
            if not tr.find("td"):
                continue
            a = tr.find("a", href=True)
            if a is None:
                return ROW_WITHOUT_LINK, []
            url = urljoin(INDEX_URL, a["href"])
            if not _in_register(url):
                return LINK_OUTSIDE_REGISTER, []
            if url not in links:
                links.append(url)
    printed = {urljoin(INDEX_URL, a["href"]) for a in content.find_all("a", href=True)}
    unread = sum(1 for url in printed if ENTRY_PATH in url and url not in links)
    if unread:
        return (
            f"register page the parser cannot read: {unread} entry links printed outside the "
            "entry tables",
            [],
        )
    return None, links


def entry_problem(
    html: str, *, url: str, status: int | None = None, final_url: str | None = None
) -> str | None:
    """Why this copy of one entry page must not be used, or None. Pure."""
    what = "a register entry page"
    problem = _answer_problem(what, url, status, final_url)
    if problem is not None:
        return problem
    soup = BeautifulSoup(html, "lxml")
    if not _title(soup).endswith(SITE_TITLE):
        return f"not {what}: no {SITE_TITLE} title"
    cut = tas._cut_short(html)
    if cut is not None:
        return cut
    own = _own_address_problem(soup, url)
    if own is not None:
        return f"not {what}: {own}"
    fields = _fields(soup)
    labels = [label for label, _, _ in fields]
    if not any(label in ENTRY_LABELS for label in labels):
        return f"not {what}: no entry fields"
    # One page is one action, printed as the register's ten labelled lines, each once. A page
    # laid out any other way is not read: its text would land in a field it does not belong to,
    # and the numbers as printed, the suburb and the service name are not screened for names.
    if sorted(labels) != sorted(ENTRY_LABELS):
        return f"{UNREADABLE}: its labelled lines are not the register's ten fields, each once"
    if sum(1 for p in soup.find_all("p") if _label(p) is not None) != len(fields):
        return f"{UNREADABLE}: a labelled line is printed outside the entry"
    for label, lines, plain in fields:
        # A one-line field is its bold label and one run of plain text: no second line, no tag
        # inside it, and no colon (which is how a second label typed into the value would read).
        if label in ONE_LINE and (len(lines) > 1 or not plain or ":" in "".join(lines)):
            return f"{UNREADABLE}: a one-line field holds more than its one value"
        if label in _NUMBER_ALONE and lines and not _NUMBER_ALONE[label].fullmatch(lines[0]):
            return f"{UNREADABLE}: an approval number field holds more than its number"
    return None


def check_bundle(text: str) -> tuple[str | None, int | None]:
    """(problem, rows) for one capture, given the text of its file. Pure: it never calls
    parse_entry, which notes withheld names in memory. `rows` is the number of rows parse_bundle
    would make; None when the capture fails before they are counted. A file that is not a
    capture at all raises (newest_usable treats that as a problem)."""
    bundle = json.loads(text)
    index, pages = bundle["index"], bundle["pages"]
    for page in (index, *pages):
        if hashlib.sha256(page["body"].encode("utf-8")).hexdigest() != page["sha256"]:
            return DAMAGED, None
    problem, links = check_index(
        index["body"], status=index.get("status"), final_url=index.get("final_url")
    )
    if problem is not None:
        return problem, None
    if [page["url"] for page in pages] != links:
        return (
            f"capture incomplete: {len(pages)} pages saved for the {len(links)} entries the "
            "index lists",
            None,
        )
    for n, page in enumerate(pages, 1):
        problem = entry_problem(
            page["body"],
            url=page["url"],
            status=page.get("status"),
            final_url=page.get("final_url"),
        )
        if problem is not None:
            return f"entry {n} of {len(pages)}: {problem}", None
    return None, len(pages)


class _Snapshots(tas._Snapshots):
    """The captures on disk (oldest first), judged read-only and cached for one run. The sidecar,
    no-entry and shrink rules are the Tasmanian collector's; only the page check differs."""

    def judge(self, path: Path) -> tuple[str | None, int | None]:
        if path not in self._judged:
            _, problem = tas._sidecar(path)
            self._judged[path] = (
                (problem, None) if problem is not None else check_bundle(_read(path))
            )
        return self._judged[path]

    def select(self) -> tuple[Path | None, list[dict[str, str]]]:
        """The newest usable capture (None if none is) and the newer ones skipped on the way."""
        before = len(common.skipped_snapshots())
        path = newest_usable(self.paths, self.problem, source=SOURCE, unit=UNIT)
        skipped = [s for s in common.skipped_snapshots()[before:] if s["source"] == SOURCE]
        return path, skipped


def _read(path: Path) -> str:
    return gzip.decompress(path.read_bytes()).decode("utf-8")


def _saved(fetched: Fetched) -> dict:
    """One answered page as a capture holds it. Raises UnicodeDecodeError for a page that is not
    UTF-8 text: its text could not be stored as answered."""
    return {
        "url": fetched.url,
        "final_url": fetched.final_url,
        "status": fetched.status,
        "fetched_at": fetched.fetched_at,
        "content_type": fetched.content_type,
        "last_modified": fetched.last_modified,
        "etag": fetched.etag,
        "bytes": len(fetched.content),
        "sha256": fetched.sha256,
        "body": fetched.content.decode("utf-8"),
    }


def collect() -> tuple[dict | None, str | None]:
    """(capture, None) for a whole capture, else (None, why not). Fetches the index, then each
    entry page it lists; writes nothing. No entry page is asked for unless the index passes."""
    # An entry page's address can carry a name. The HTTP library logs every address it asks for,
    # so its request log is turned down for the run; anything the reader itself writes about an
    # entry page (a retry, a robots.txt refusal, the address it was redirected to) is replaced
    # whole by a fixed phrase, since no pattern can be trusted to find every form of an address.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    try:
        index = _saved(fetch(INDEX_URL, retries=1))
        problem, links = check_index(
            index["body"], status=index["status"], final_url=index["final_url"]
        )
        if problem is not None:
            return None, problem
        pages = [_saved(fetch(url, retries=1, redact=lambda _: ENTRY_PAGE)) for url in links]
    except UnicodeDecodeError:
        return None, NOT_TEXT
    except (httpx.HTTPError, common.RobotsDisallowed) as exc:
        return None, tas._fetch_problem(exc)
    bundle = {"index": index, "pages": pages}
    problem = tas._usable_problem(*check_bundle(json.dumps(bundle)))
    return (bundle, None) if problem is None else (None, problem)


def write_bundle(bundle: dict, extra_meta: dict | None) -> Path:
    """The capture as one file with the usual sidecar (address and time of the index page)."""
    index = bundle["index"]
    return write_snapshot(
        SOURCE,
        Fetched(
            url=INDEX_URL,
            final_url=index["final_url"],
            status=index["status"],
            # mtime=0: the same capture always makes the same bytes.
            content=gzip.compress(json.dumps(bundle, indent=1).encode("utf-8"), mtime=0),
            content_type="application/gzip",
            last_modified=None,
            etag=None,
            fetched_at=index["fetched_at"],
        ),
        "json.gz",
        base_dir=RAW_DIR,
        extra_meta={"pages": len(bundle["pages"]), **(extra_meta or {})},
    )


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():
        return 3
    ensure_person_names()  # in-memory names for the prose rule
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--skip-fetch", action="store_true", help="parse the newest usable local capture"
    )
    ap.add_argument(
        "--accept-shrink",
        action="store_true",
        help="fetch mode: accept a capture whose entries fell below half of the last good one "
        "(recorded as shrink_accepted in its sidecar)",
    )
    args = ap.parse_args(argv)

    snapshots = _Snapshots(list_snapshots(SOURCE, base_dir=RAW_DIR))
    fallback_notes: list[str] = []
    kept_last_good = False

    if args.skip_fetch:
        if not snapshots.paths:
            log.error("no local %s capture found; run without --skip-fetch", SOURCE)
            return 2
        snapshot_path, skipped = snapshots.select()
        if snapshot_path is None:
            log.error(
                "no usable %s capture among %d on disk; outputs unchanged",
                SOURCE,
                len(snapshots.paths),
            )
            return 1
        fallback_notes = tas._skipped_note(snapshot_path, skipped)
    else:
        bundle, reason = collect()
        last_good, skipped = snapshots.select()
        extra_meta = None
        if reason is None:
            rows, previous = len(bundle["pages"]), None
            if last_good is not None:
                previous = snapshots.rows(last_good)
            reason = shrink_problem(rows, previous)
            if reason is not None and args.accept_shrink:
                log.warning(
                    "%s: %d entries against %d in the last good capture; accepted by "
                    "--accept-shrink",
                    SOURCE,
                    rows,
                    previous,
                )
                reason, extra_meta = None, {"shrink_accepted": True}
        if reason is None:
            snapshot_path = write_bundle(bundle, extra_meta)
        else:
            log.error("%s: capture refused, nothing written to data/raw: %s", SOURCE, reason)
            if last_good is None:
                log.error("no usable %s capture to fall back on; outputs unchanged", SOURCE)
                return 1
            log.warning("%s: keeping the last good capture %s", SOURCE, last_good.name)
            snapshot_path, kept_last_good = last_good, True
            fallback_notes = [
                f"Capture refused, nothing archived ({reason}); last good snapshot "
                f"{last_good.name} used.",
                *tas._skipped_note(last_good, skipped),
            ]

    # From the sidecar only, never the time of this run (fail closed).
    captured_at = tas.capture_time(tas._sidecar(snapshot_path)[0])
    if captured_at is None:
        log.error("no capture time recorded for %s; outputs unchanged", snapshot_path.name)
        return 1
    rows = parse_bundle(
        json.loads(_read(snapshot_path)),
        captured_at=captured_at,
        source_snapshot=str(snapshot_path.relative_to(PROJECT_ROOT)),
    )
    if not rows:
        # An empty table never replaces the last outputs (the checks above already refuse it).
        log.error("no enforcement rows parsed from %s", snapshot_path.name)
        return 1

    out_rows = [
        {**{k: r[k] for k in FIELDNAMES}, "legal_references": json.dumps(r["legal_references"])}
        for r in rows
    ]
    write_processed(
        OUTPUT_NAME,
        out_rows,
        FIELDNAMES,
        raw_inputs=[snapshot_path],
        schema=SCHEMA_PATH,
        notes=" ".join([PROVENANCE_NOTES, *fallback_notes]),
    )
    log.info("%d rows parsed from %s", len(rows), snapshot_path.name)
    return EXIT_KEPT_LAST_GOOD if kept_last_good else 0


if __name__ == "__main__":
    raise SystemExit(main())
