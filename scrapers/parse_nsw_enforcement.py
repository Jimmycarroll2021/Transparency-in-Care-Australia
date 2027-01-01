"""Fetch and parse the NSW register of published enforcement actions (quarterly PDFs).

Source: NSW Department of Education, CC BY 4.0 (see research/2026-10-29-register-enforcement-nsw-vic-qld-cth.md).
Attribution: (c) State of New South Wales (Department of Education).

Snapshot safety (scrapers/common.py): every fetched page is checked before it is archived. An index
page that is not the register (a bot check, an error page), is cut short, or links no quarterly PDF
(index_page_problem) is not archived and its links are not followed. A linked file that is not a
register PDF, is cut short, cannot be read or gives the parser no rows (pdf_problem) is not
archived, and neither is a copy with fewer than half the rows of the last good copy of the same
document (for the index page: fewer than half the linked quarterly PDFs), unless --accept-shrink is
given after checking on the live register that the actions were really removed. A PDF whose bytes
are already archived is checked as well (as the archived file), so a bad copy archived before these
checks existed is refused when it is served again, not counted as already held. The copy of each
document that is parsed is always its newest usable one, so a bad file already on disk is skipped
with a warning.

Run: python3 scrapers/parse_nsw_enforcement.py [--force] [--skip-fetch] [--accept-shrink]

Exit status: 0 when every document was identified and parsed and the outputs were written; 1 when
no snapshot was parsed; 2 when the run was incomplete (an unidentified snapshot or a document
with no usable copy); 3 when an interrupted reparse_offline run left data/processed in doubt (nothing
is read or written); 4 when the register was not refreshed in full and the outputs were written
from the copies already held: a fetched page was refused and not archived, or the register could
not be fetched (an error stopped fetching, such as an HTTP error or a robots.txt refusal on the
index page, or not one linked PDF could be fetched). On 1 or 2
data/processed/nsw-enforcement-actions.* are left unchanged and the run summary is printed to
stdout only. data/nsw-register-read.txt takes the day the register page and every document it
links were fetched, or saved for an import (its folder is named for that day), when all were read
without a fault. It never moves back, and no other run changes it.
"""

from __future__ import annotations

import argparse
import html
import io
import json
import re
import sys
from collections.abc import Callable
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

if __package__ in (None, ""):  # allow `python3 scrapers/parse_nsw_enforcement.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers.common import (
    EXIT_KEPT_LAST_GOOD,
    PROJECT_ROOT,
    RAW_DIR,
    assign_record_ids,
    ensure_person_names,
    fetch,
    known_hashes,
    list_snapshots,
    log,
    newest_usable,
    normalise_pr,
    normalise_se,
    note_withheld_subject,
    printed_fingerprint,
    redact_urls_in_obj,
    refuse_if_reparse_incomplete,
    shrink_problem,
    skipped_snapshots,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
    write_snapshot,
)
from scrapers.profile_providers import name_is_withheld

SOURCE = "nsw-enforcement"
JURISDICTION = "NSW"
INDEX_URL = (
    "https://education.nsw.gov.au/early-childhood-education/regulation-and-compliance/"
    "compliance-and-enforcement-actions/register-of-published-enforcement-actions"
)
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
OUTPUT_NAME = "nsw-enforcement-actions"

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
    # Structured facts from a printed suspension period, kept before free text is withheld.
    "start_date",
    "end_date",
    # The page of the PDF the entry starts on, so that a link can open there.
    "source_page",
]


# ---------------------------------------------------------------------------
# Discovery and snapshotting
# ---------------------------------------------------------------------------

_HREF = re.compile(r"""href\s*=\s*["']([^"']+?\.pdf)(?:[?#][^"']*)?["']""", re.IGNORECASE)


def discover_pdf_urls(index_html: str, base_url: str = INDEX_URL) -> list[str]:
    """Absolute, de-duplicated PDF URLs linked from the index page, in page order."""
    seen: dict[str, None] = {}
    for match in _HREF.finditer(index_html):
        url = urljoin(base_url, html.unescape(match.group(1)).strip())
        seen.setdefault(url, None)
    return list(seen)


def slug_from_url(url: str) -> str:
    stem = Path(unquote(urlsplit(url).path)).stem
    return re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "document"


def write_pdf_snapshot(fetched: common.Fetched, slug: str, extra_meta: dict | None = None) -> Path:
    """Like common.write_snapshot, but the file name is <stamp>-<slug>.pdf. Never overwrites.
    `extra_meta` is added to the sidecar ("shrink_accepted": true for a copy archived with
    --accept-shrink)."""
    stamp = common.utc_stamp()
    path = common._unique_path(RAW_DIR / SOURCE, f"{stamp}-{slug}", "pdf")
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
        "user_agent": fetched.user_agent,
        "role": "pdf",
        "slug": slug,
    }
    if extra_meta:
        meta.update(extra_meta)
    Path(f"{path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    log.info("snapshot %s (%d bytes)", path.relative_to(PROJECT_ROOT), len(fetched.content))
    return path


LAST_READ = "nsw-register-read.txt"  # in data/: the day the whole register was last read
IMPORT_READER = "none: a file saved from the register's website, imported from a folder"
_CANONICAL = re.compile(r"""<link\b[^>]*\brel\s*=\s*["']canonical["'][^>]*>""", re.IGNORECASE)
_HREF_ATTR = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def folder_reader(folder: Path) -> Callable[[str], common.Fetched]:
    """A stand-in for common.fetch that reads files saved from the register's website.

    `folder` holds exactly one .html file, the saved register page, and the PDF files it links,
    under the file names the website gives them. The page's own address is read from its
    <link rel="canonical">, so the links in it resolve as they do on the website; a page without
    one is not used. A linked PDF is the file in the folder with the same name as the last part
    of the link (exactly, else ignoring case when that picks one file); a link with no such file
    raises, which fetch_all reports as a document it could not fetch. Nothing is fetched and
    nothing in the folder is changed. Every check a fetched page gets is applied to these files.
    """
    pages = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".html", ".htm"))
    if len(pages) != 1:
        raise ValueError(f"the import folder must hold one saved register page; found {len(pages)}")
    files = {p.name: p for p in folder.iterdir() if p.suffix.lower() == ".pdf"}
    now = common.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def fetched(url: str, final_url: str, path: Path, content_type: str) -> common.Fetched:
        return common.Fetched(
            url=url,
            final_url=final_url,
            status=0,  # no request was made
            content=path.read_bytes(),
            content_type=content_type,
            last_modified=None,
            etag=None,
            fetched_at=now,
            user_agent=IMPORT_READER,
        )

    def read(url: str) -> common.Fetched:
        if url == INDEX_URL:
            text = pages[0].read_bytes().decode("utf-8", errors="replace")
            tag = _CANONICAL.search(text)
            href = _HREF_ATTR.search(tag.group(0)) if tag else None
            if href is None or not href.group(1).startswith("https://"):
                raise ValueError("the saved register page does not give its own address")
            return fetched(url, html.unescape(href.group(1)).strip(), pages[0], "text/html")
        name = Path(unquote(urlsplit(url).path)).name
        path = files.get(name)
        if path is None:
            alike = [p for n, p in files.items() if n.casefold() == name.casefold()]
            path = alike[0] if len(alike) == 1 else None
        if path is None:
            raise FileNotFoundError(f"not in the import folder: {name}")
        return fetched(url, url, path, "application/pdf")

    def missing() -> list[str]:
        """The quarterly PDFs the saved page links that are not in the folder."""
        page = read(INDEX_URL)
        gone = []
        for url in quarterly_pdf_urls(page.text, page.final_url):
            try:
                read(url)
            except FileNotFoundError:
                gone.append(url)
        return gone

    read.missing = missing
    return read


def fetch_all(
    force: bool = False,
    *,
    accept_shrink: bool = False,
    summary: dict | None = None,
    read: Callable[[str], common.Fetched] | None = None,
    extra_meta: dict | None = None,
) -> dict:
    """Snapshot the index page and every linked PDF not already held. Returns a summary.

    Every fetched page is checked before anything else is done with it, including the sha256 skip
    for bytes already held: the index page with index_page_problem, each PDF with pdf_problem, and
    both against the shrink floor of the last good copy of the same unit (the index page, or the
    document at the same URL). New PDF bytes are judged as a download (download=True); bytes already
    archived are judged as the archived file, which is what parse_all reads, so a bad copy archived
    before these checks existed is refused when it is served again, not counted as held. A page with
    a problem is never written: it is logged as one ERROR line and listed in summary["refused"], and
    a refused index page also stops its links being followed. With accept_shrink a page refused only
    for the shrink floor is archived with "shrink_accepted": true in its sidecar, even when the same
    bytes are already held. `summary` is filled in place, so the caller keeps what was done and
    refused if a later fetch raises.

    `read` replaces common.fetch (--import-dir reads saved files, folder_reader); `extra_meta` is
    added to every sidecar written. A PDF is "already held" only when the same bytes are held for
    the same document (its exact URL): a file the register now serves at another address is
    archived under that address, because parse_all reads the documents the register page links.
    """
    read = fetch if read is None else read
    extra_meta = extra_meta or {}
    summary = {} if summary is None else summary
    summary.update(
        {
            "pdfs_found": 0,
            "pdfs_fetched": 0,
            "pdfs_skipped": 0,
            "errors": [],
            "refused": [],
            "shrink_accepted": [],
        }
    )
    index = read(INDEX_URL)
    hashes = known_hashes(SOURCE, base_dir=RAW_DIR)
    held_index = [
        p for p in list_snapshots(SOURCE, base_dir=RAW_DIR) if p.suffix.lower() == ".html"
    ]
    reason, accepted = _check_fetched(
        INDEX_UNIT,
        _judge_index(index.text, index.final_url),
        held_index,
        _index_judge(),
        accept_shrink=accept_shrink,
        summary=summary,
    )
    if reason is not None:
        _refuse(summary, INDEX_UNIT, reason, index, held=bool(held_index))
        return summary
    if index.sha256 in hashes and not force and not accepted:
        log.info("index page unchanged (sha256 %s), not re-snapshotted", index.sha256[:12])
    else:
        meta = {"role": "index", **extra_meta, **({"shrink_accepted": True} if accepted else {})}
        write_snapshot(SOURCE, index, "html", base_dir=RAW_DIR, extra_meta=meta)
        hashes.add(index.sha256)
    urls = discover_pdf_urls(index.text, index.final_url)
    summary["pdfs_found"] = len(urls)
    log.info("found %d linked PDFs", len(urls))
    held_docs, _ = pdf_documents(RAW_DIR)
    held = _HeldPdfs()
    archived = _archived_by_sha256()
    for url in urls:
        try:
            doc = read(url)
        except Exception as exc:  # network and HTTP errors must not stop the run
            log.warning("could not fetch %s: %s", url, exc)
            summary["errors"].append(f"{url}: {exc}")
            continue
        copies = list(reversed(held_docs.get(url, [])))  # this document's copies, oldest first
        if not doc.content.startswith(b"%PDF"):
            # Checked first, as before: a page served in place of a PDF can match an archived index
            # page byte for byte.
            _refuse(summary, url, NOT_A_PDF, doc, held=bool(copies))
            continue
        # Bytes already archived are judged as that file (held caches it for the shrink check), so
        # an unchanged document is read once here; new bytes are judged as a download.
        same = None if force else archived.get(doc.sha256)
        reason, accepted = _check_fetched(
            url,
            held.rows(same) if same is not None else _download_rows(doc.content),
            copies,
            held.rows,
            accept_shrink=accept_shrink,
            summary=summary,
        )
        if reason is not None:
            _refuse(summary, url, reason, doc, held=bool(copies))
            continue
        held_here = any(read_meta(c).get("sha256") == doc.sha256 for c in copies)
        if held_here and not force and not accepted:
            summary["pdfs_skipped"] += 1
            log.info("already held (sha256 %s): %s", doc.sha256[:12], url)
            continue
        path = write_pdf_snapshot(
            doc,
            slug_from_url(url),
            extra_meta={**extra_meta, **({"shrink_accepted": True} if accepted else {})} or None,
        )
        hashes.add(doc.sha256)
        archived[doc.sha256] = path
        summary["pdfs_fetched"] += 1
    return summary


# ---------------------------------------------------------------------------
# Field helpers (pure functions, unit tested)
# ---------------------------------------------------------------------------

_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
_DATE_SLASH = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_DATE_DMONY = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})$")


def clean_text(value: str | None) -> str:
    """Flatten a PDF cell to one line. Joins hyphen wraps (Pre-\\nSchool) without a space."""
    if not value:
        return ""
    text = re.sub(r"(?<=[A-Za-z])-\n(?=[A-Za-z])", "-", value)
    return re.sub(r"\s+", " ", text).strip()


_SUSPENSION_PERIOD = re.compile(
    r"(?i)period of suspension is from[ ]+([0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4})"
    r"[ ]+(?:until|to)[ ]+([0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4})"
)


def extract_suspension_period(*texts: str | None) -> tuple[str | None, str | None]:
    """(start, end) ISO dates from 'The period of suspension is from D until D' as printed.
    (None, None) when no such sentence is printed or a date does not parse; never inferred."""
    for text in texts:
        m = _SUSPENSION_PERIOD.search(" ".join((text or "").split()))
        if m:
            start, end = parse_date(m.group(1)), parse_date(m.group(2))
            if start and end:
                return start, end
    return None, None


def parse_date(raw: str | None) -> str | None:
    """DD/MM/YYYY (or D-Mon-YY, seen in the Q3 2024-25 file) to ISO. None if unparsable or invalid."""
    if not raw:
        return None
    text = raw.strip()
    try:
        if m := _DATE_SLASH.match(text):
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        elif m := _DATE_DMONY.match(text):
            mo = _MONTHS.get(m.group(2).lower())
            if mo is None:
                return None
            d, y = int(m.group(1)), int(m.group(3))
            if y < 100:
                y += 2000
        else:
            return None
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


# Order matters: the first phrase found wins. Searched in the "nature" text, then the
# "details of action taken" text. The grounds/reason text is never searched, because
# cancellation grounds mention conditions, suspensions and notices that were not the action.
ACTION_PHRASES: list[tuple[str, str]] = [
    ("prosecution", "prosecution"),
    ("enforceable undertaking", "enforceable_undertaking"),
    ("emergency action notice", "emergency_action_notice"),
    ("prohibition notice", "prohibition_notice"),
    ("show cause", "show_cause_notice"),
    ("compliance direction", "compliance_direction"),
    ("direction to exclude", "direction_to_exclude"),
    ("compliance notice", "compliance_notice"),
    ("cancel", "approval_cancelled"),
    ("suspen", "approval_suspended"),
    ("amend", "approval_amended"),
    ("condition", "condition_imposed"),
]


def map_action_type(*printed: str | None) -> str:
    """Map printed phrases to the schema enum. Anything not in the dictionary is 'other'."""
    for text in printed:
        if not text:
            continue
        low = clean_text(text).lower()
        for phrase, action in ACTION_PHRASES:
            if phrase in low:
                return action
    return "other"


_LEGAL_REF = re.compile(
    r"(?<![A-Za-z0-9])(Regulations?|Reg|Law|Section|S)\.?\s?(\d+[A-Z]{0,4}(?:\s?\([0-9A-Za-z]{1,4}\))*)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_REF_PREFIX = {"regulation": "Regulation", "regulations": "Regulation", "reg": "Regulation"}


def extract_legal_references(*texts: str | None) -> list[str]:
    """Regulation, Law and section citations, in order of first appearance, de-duplicated.

    'Reg 102D' becomes 'Regulation 102D'; 'Section 177', 'S31(a)' and 's 33 (1)' become
    'section 177', 'section 31(a)', 'section 33(1)'. 'Law 167' stays 'Law 167'.
    """
    found: dict[str, None] = {}
    for text in texts:
        if not text:
            continue
        for m in _LEGAL_REF.finditer(clean_text(text)):
            word = m.group(1).lower()
            number = re.sub(r"\s+", "", m.group(2))
            if word in ("section", "s"):
                prefix = "section"
            elif word == "law":
                prefix = "Law"
            else:
                prefix = _REF_PREFIX[word]
            found.setdefault(f"{prefix} {number}", None)
    return list(found)


def date_in_period(iso_date: str, period_label: str) -> bool:
    """True if an ISO date falls in the financial-year quarter named by '2024-25 Q4'."""
    m = re.fullmatch(r"(\d{4})-\d{2} Q([1-4])", period_label)
    if not m:
        return True
    start_year, quarter = int(m.group(1)), int(m.group(2))
    year, month = int(iso_date[:4]), int(iso_date[5:7])
    first_month = {1: 7, 2: 10, 3: 1, 4: 4}[quarter]
    expected_year = start_year if quarter <= 2 else start_year + 1
    return year == expected_year and first_month <= month < first_month + 3


_PERIOD = re.compile(r"(?:^|-)q([1-4])-.*?(\d{4})-(\d{4})")


def period_label_from_slug(slug: str) -> str | None:
    """'q4-service-enforcement-action-information-2024-2025' -> '2024-25 Q4'."""
    m = _PERIOD.search(slug)
    if not m:
        return None
    return f"{m.group(2)}-{m.group(3)[2:]} Q{m.group(1)}"


_ENTITY_WORDS = re.compile(
    r"\b(pty|ltd|limited|inc|incorporated|association|council|trust|co-?operative|foundation|"
    r"church|society|club|university|school|college|company|corporation|holdings|group|"
    r"management|enterprises|services?|centres?|centers?|care|childcare|learning|education|"
    r"educational|kids|children|kindergartens?|preschools?|montessori|academy|nursery|early|"
    r"parish|diocese|network|institute|australia|nsw|department|authority|ministry|p/l|"
    r"partnership|ministries|community)\b",
    re.IGNORECASE,
)
_TRADING_AS = re.compile(r"\b(t/a|trading as|trading)\b", re.IGNORECASE)


def provider_name_if_entity(name: str | None) -> tuple[str | None, str | None]:
    """Return (name, note). The register lists sole-trader providers by personal name, and a
    personal name must never be stored, so a name is kept only when it reads as an organisation.
    The shared fail-closed rule (profile_providers.name_is_withheld) also applies, so an entity
    word such as 'trust' cannot carry an individual trustee, an estate or an executor through."""
    text = clean_text(name)
    if not text:
        return None, None
    if _ENTITY_WORDS.search(text) and not _TRADING_AS.search(text) and not name_is_withheld(text):
        return text, None
    return (
        None,
        "provider name withheld: does not read as an organisation and may identify an individual",
    )


_STATE_POSTCODE = re.compile(r",?\s*\b(NSW)\b\s*(\d{4})?\s*$")
_STREET_TOKENS = {
    "ST", "RD", "AVE", "STREET", "ROAD", "AVENUE", "DRIVE", "DR", "LANE", "LN", "HWY",
    "HIGHWAY", "PDE", "PARADE", "CRES", "CLOSE", "PL", "PLACE", "CT", "COURT", "BLVD",
}  # fmt: skip
_UPPER_TOKEN = re.compile(r"^[A-Z][A-Z'\-]+,?$")


def split_address(address: str | None) -> tuple[str | None, str | None, str | None]:
    """(suburb, state, postcode) taken only from what is printed: a trailing 'NSW 2138' and a
    trailing run of capitalised words. Anything doubtful gives None for that part."""
    text = clean_text(address)
    if not text:
        return None, None, None
    state = postcode = None
    if m := _STATE_POSTCODE.search(text):
        state, postcode = m.group(1), m.group(2)
        text = text[: m.start()].strip()
    elif m := re.search(r"\b([A-Z][A-Z'\-]+),?\s+(\d{4})$", text):
        postcode = m.group(2)  # e.g. 'COLYTON 2760': a printed postcode with no state
        text = text[: m.start(2)].strip()
    tokens = text.replace(",", " ,").split()
    run: list[str] = []
    for tok in reversed(tokens):
        bare = tok.strip(",")
        if bare and _UPPER_TOKEN.match(tok) and bare not in _STREET_TOKENS and len(run) < 4:
            run.insert(0, bare)
        elif tok == ",":
            continue
        else:
            break
    suburb = " ".join(run) if run and len(run) < len(tokens) else None
    return suburb, state, postcode


# ---------------------------------------------------------------------------
# PDF table parsing
# ---------------------------------------------------------------------------

_KEY_SEP = r"\s*[-\u2013\u2014:]?\s*"  # hyphen, the two long dash characters or colon; any spacing
_ID_CELL = re.compile(rf"^\s*(SE|PR){_KEY_SEP}\d+\w*\s*$", re.IGNORECASE)


def is_id_cell(text: str | None) -> bool:
    """True if a cell holds a printed SE-/PR- key (well formed or not), which starts a record."""
    return bool(text) and _ID_CELL.match(text) is not None


_HEADER_WORDS = re.compile(
    r"^(service|provider|date|issued|details|of|action|taken|enforcement|nature|reason|grounds|"
    r"for|decision|to|cancel|involuntary|suspension|address|name|id|\(provision|under|which|"
    r"compliance|is|taken\))(\s+(service|provider|date|issued|details|of|action|taken|enforcement|"
    r"nature|reason|grounds|for|decision|to|cancel|involuntary|suspension|address|name|id|"
    r"\(provision|under|which|compliance|is|taken\)))*$",
    re.IGNORECASE,
)
_ROLE_TESTS = [
    ("id", re.compile(r"\b(service|provider)\s*id\b", re.I)),
    ("address", re.compile(r"address", re.I)),
    ("supervisor", re.compile(r"supervisor", re.I)),
    ("nature", re.compile(r"nature", re.I)),
    ("details", re.compile(r"details", re.I)),
    ("date", re.compile(r"date", re.I)),
    ("reason", re.compile(r"reason|grounds", re.I)),
    ("name", re.compile(r"name", re.I)),
]


def header_role(text: str | None) -> str | None:
    flat = clean_text(text)
    for role, test in _ROLE_TESTS:
        if test.search(flat):
            return role
    return None


def is_header_row(row: list) -> bool:
    return any(c and re.fullmatch(r"(service|provider)\s*id", clean_text(c), re.I) for c in row)


def is_header_fragment(row: list) -> bool:
    cells = [clean_text(c) for c in row if clean_text(c)]
    return all(_HEADER_WORDS.match(c) for c in cells)


class RawRecord:
    """One register row as read from the PDF, before mapping to the schema."""

    def __init__(self, page: int) -> None:
        self.page = page
        self.fields: dict[str, str] = {}
        self.continued = False
        self.warnings: list[str] = []

    def add(self, role: str, text: str, *, append: bool) -> None:
        text = clean_text(text)
        if not text:
            return
        if append and self.fields.get(role):
            self.fields[role] = f"{self.fields[role]} {text}"
        else:
            self.fields[role] = text


# As printed in the 2025-26 files, one misspelling included.
_CONTINUED_BELOW = re.compile(r"\s*(\[Continued below\]|Continued \d of \d( below)?)$")
_CONTINUED = re.compile(r"^(\[Continued\]|Coi?ntinued \d of \d( below)?)\s*")


def join_continued(records: list[RawRecord]) -> list[RawRecord]:
    """One record per notice, where the register prints a long one over several rows.

    Such rows repeat the approval number, date and action, and the text is marked where it stops
    and where it resumes. Only both marks, on neighbouring rows of the same entry, join them: two
    notices of the same type on the same day stay two.
    """
    joined: list[RawRecord] = []
    for record in records:
        last = joined[-1] if joined else None
        if (
            last
            and _CONTINUED_BELOW.search(last.fields.get("reason", ""))
            and _CONTINUED.match(record.fields.get("reason", ""))
            and all(last.fields.get(k) == record.fields.get(k) for k in ("id", "date", "nature"))
        ):
            last.fields["reason"] = (
                _CONTINUED_BELOW.sub("", last.fields["reason"])
                + " "
                + _CONTINUED.sub("", record.fields["reason"])
            )
            last.warnings.append("printed over several rows of the register and rejoined")
        else:
            joined.append(record)
    return joined


def read_pdf_records(path: Path) -> tuple[list[RawRecord], dict]:
    """Read every data row of one register PDF.

    The layouts differ by quarter (2024-25 files have spacer columns and the printed values do not
    sit under their header cell; 2025-26 files have six clean columns), so roles are assigned by
    reading the non-empty header cells in order, then learning which raw column index each role
    lands in from rows that are complete. Rows with no ID are continuations of a cell that wrapped
    across a page and are appended to the previous record, column by column.
    """
    import pdfplumber

    stats = {"pages": 0, "stray_single_column_rows": 0, "continuations": 0, "supervisor_columns": 0}
    tables: list[tuple[int, list[list]]] = []
    with pdfplumber.open(path) as pdf:
        stats["pages"] = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, 1):
            for char in page.chars:
                # The last line of a long cell can hang over the border below it. pdfplumber files
                # text by its middle; text belongs to the row it starts in, so file it by its top.
                char["bottom"] = char["top"]
            for table in page.extract_tables():
                tables.append((page_no, table))

    # Pass 1: learn raw-index -> role maps from complete rows.
    roles_by_width: dict[int, list[str | None]] = {}
    maps: dict[tuple, dict[int, str | None]] = {}
    for _, table in tables:
        for row in table:
            width = len(row)
            if width < 2:
                continue
            if is_header_row(row):
                roles_by_width[width] = [header_role(c) for c in row if clean_text(c)]
                continue
            roles = roles_by_width.get(width)
            idx = [i for i, c in enumerate(row) if clean_text(c)]
            if roles and len(idx) == len(roles) and any(is_id_cell(row[i]) for i in idx):
                maps.setdefault((width, tuple(map(str, roles))), dict(zip(idx, roles, strict=True)))

    # Pass 2: assign.
    records: list[RawRecord] = []
    current: RawRecord | None = None
    last_roles: list[str | None] | None = None
    roles_by_width = {}
    for page_no, table in tables:
        for row in table:
            width = len(row)
            if width < 2:
                if any(clean_text(c) for c in row) and not is_header_fragment(row):
                    stats["stray_single_column_rows"] += 1
                continue
            if is_header_row(row):
                roles_by_width[width] = [header_role(c) for c in row if clean_text(c)]
                last_roles = roles_by_width[width]
                if "supervisor" in roles_by_width[width]:
                    stats["supervisor_columns"] += 1
                continue
            if all(not clean_text(c) for c in row) or is_header_fragment(row):
                continue
            roles = roles_by_width.get(width)
            populated = [i for i, c in enumerate(row) if clean_text(c)]
            if roles is None:
                # Some pages come out with a different column count and no header row in the
                # same table (e.g. 7 columns without spacers). Use the last header seen if the
                # populated cells line up with it one to one.
                if last_roles is not None and len(populated) == len(last_roles):
                    roles = last_roles
                else:
                    if current is not None:
                        current.warnings.append(f"row of width {width} could not be mapped")
                    continue
            raw_map = maps.get((width, tuple(map(str, roles))))
            has_id = any(is_id_cell(row[i]) for i in populated)
            if raw_map is None:  # no complete row to learn from: fall back to reading order
                raw_map = dict(zip(populated, roles, strict=False))
            if has_id:
                current = RawRecord(page_no)
                records.append(current)
                append = False
            else:
                if current is None:
                    continue
                current.continued = True
                stats["continuations"] += 1
                append = True
            for i in populated:
                role = raw_map.get(i)
                if role is None:
                    current.warnings.append(f"unmapped cell at column {i} on page {page_no}")
                elif role == "supervisor":
                    current.warnings.append("supervisor/person column dropped")
                else:
                    current.add(role, row[i], append=append)
    return join_continued(records), stats


# ---------------------------------------------------------------------------
# Mapping to the enforcement action schema
# ---------------------------------------------------------------------------


_KEY_PARTS = re.compile(rf"^(SE|PR){_KEY_SEP}(\d+)(.*)$", re.IGNORECASE)


def printed_key(id_raw: str | None) -> tuple[str | None, str | None]:
    """(key, note) for a printed approval number. key is 'SE-' or 'PR-' plus 8 digits, or None.

    Only differences that carry no meaning are corrected: letter case, spacing and the dash
    character between prefix and digits. A number with too few or too many digits, or with
    characters after the digits, is never padded, trimmed or guessed; the key is null and the
    note says why, so the join's fallbacks decide what happens to the row.
    """
    text = clean_text(id_raw)
    if not text:
        return None, None
    m = _KEY_PARTS.match(text)
    if m and len(m.group(2)) == 8 and not m.group(3).strip():
        return f"{m.group(1).upper()}-{m.group(2)}", None
    if m is None:
        reason = "it does not start with SE- or PR- and digits"
    elif m.group(3).strip():
        reason = (
            f"it has {len(m.group(2))} digits then trailing '{m.group(3).strip()}', "
            "whose meaning is not printed"
        )
    else:
        reason = f"it has {len(m.group(2))} digits and the digit at fault cannot be located"
    return None, (
        f"approval number '{text}' is not SE-/PR- plus 8 digits ({reason}); "
        "normalised value left null"
    )


def build_row(
    raw: RawRecord,
    *,
    meta: dict,
    snapshot_rel: str,
    period_label: str | None,
) -> dict:
    """Turn one raw register row into a schema row. Never invents values."""
    f = raw.fields
    notes: list[str] = list(dict.fromkeys(raw.warnings))
    id_raw = f.get("id")
    is_provider_row = bool(id_raw) and id_raw.upper().startswith("PR")
    key, key_note = printed_key(id_raw)
    se = normalise_se(key) if key and key.startswith("SE") else None
    pr = normalise_pr(key) if key and key.startswith("PR") else None
    if key_note:
        notes.append(key_note)
    if not id_raw:
        notes.append("approval number missing in source")

    provider_name = service_name = address = suburb = state = postcode = None
    withheld_note = None
    if is_provider_row:
        provider_name, withheld_note = provider_name_if_entity(f.get("name"))
    else:
        service_name = f.get("name") or None
        address = f.get("address") or None
        suburb, state, postcode = split_address(address)

    nature = f.get("nature") or None
    details = f.get("details") or None
    reason = f.get("reason") or None
    action_type_raw = nature or details or ""
    action_type = map_action_type(nature, details)
    if not action_type_raw:
        notes.append("no action type printed")

    date_raw = f.get("date") or None
    date_iso = parse_date(date_raw)
    if date_raw and date_iso is None:
        notes.append(f"date '{date_raw}' could not be parsed")
    if not date_raw:
        notes.append("date missing in source")
    if date_iso and period_label and not date_in_period(date_iso, period_label):
        notes.append(f"date {date_iso} is outside the register period {period_label} as printed")
    if raw.continued:
        notes.append("row wrapped across a page break and was rejoined")

    suspension = extract_suspension_period(nature, details)
    row = {
        "record_id": None,  # set by parse_file from non-name facts (assign_record_ids)
        "jurisdiction": JURISDICTION,
        "source_register": INDEX_URL,
        "source_document": meta.get("final_url") or meta.get("url") or INDEX_URL,
        "source_snapshot": snapshot_rel,
        "captured_at": meta.get("fetched_at"),
        "service_approval_number": se,
        "service_approval_number_raw": id_raw if not is_provider_row else None,
        "provider_approval_number": pr,
        "provider_approval_number_raw": id_raw if is_provider_row else None,
        "service_name": service_name,
        "provider_name": provider_name,
        "address": address,
        "suburb": suburb,
        "state": state,
        "postcode": postcode,
        "action_type": action_type,
        "action_type_raw": action_type_raw,
        "reason": reason,
        "legal_references": "; ".join(extract_legal_references(reason, details)),
        "date_issued": date_iso,
        "date_issued_raw": date_raw,
        "period_label": period_label,
        "notes": "; ".join(notes) if notes else None,
        "_details": details,
        "start_date": suspension[0],
        "end_date": suspension[1],
        "source_page": raw.page,
        # In-memory only, never written: the printed row, names included, so a repeated row is
        # spotted without the record_id ever depending on a name.
        "_fingerprint": printed_fingerprint(*(f"{k}: {v}" for k, v in sorted(f.items()))),
    }
    if withheld_note:
        # Rule 2: the reason and details can repeat the name in forms no redaction catches, so
        # every free-text field is withheld whole. Keys, dates and the action type stay.
        # The key note quotes only the printed approval number, which is kept anyway.
        withhold_free_text(row, tuple(n for n in (key_note, withheld_note) if n))
        note_withheld_subject(f.get("name"))  # in-memory name set, never written
        row["_details"] = None
    return row


DUPLICATE_NOTE = "duplicate row in source"


def mark_duplicates(rows: list[dict]) -> int:
    """Keep every row; add a note to the second and later copies of an identical row.

    Two rows are identical when every printed field matches within the same source snapshot
    (the register says some services receive several actions on one day for separate incidents).
    """
    seen: set[tuple] = set()
    count = 0
    for row in rows:
        key = (row["source_snapshot"], row["_fingerprint"])
        if key in seen:
            row["notes"] = (
                f"{row['notes']}; {DUPLICATE_NOTE}" if row.get("notes") else DUPLICATE_NOTE
            )
            count += 1
        else:
            seen.add(key)
    return count


def document_key(path: Path) -> str | None:
    """The exact source URL of a snapshot, from its meta sidecar ('url', then 'final_url').

    The URL string is compared exactly (surrounding whitespace stripped, nothing else): two
    documents whose URLs share a file name stay two documents, and a same-minute copy whose file
    name carries a collision suffix is still the same document. None when there is no readable
    sidecar or it holds no URL; such a snapshot cannot be identified and is not parsed.
    """
    meta = read_meta(path)
    for field in ("url", "final_url"):
        value = meta.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def pdf_documents(base_dir: Path = RAW_DIR) -> tuple[dict[str, list[Path]], list[Path]]:
    """(documents, unidentified). Documents maps document_key to its snapshots, newest first.

    Unidentified snapshots (no usable sidecar URL) are returned separately, oldest first.
    """
    pdfs = [p for p in list_snapshots(SOURCE, base_dir=base_dir) if p.suffix.lower() == ".pdf"]
    docs: dict[str, list[Path]] = {}
    unidentified: list[Path] = []
    for path in pdfs:  # listed oldest first
        key = document_key(path)
        if key is None:
            unidentified.append(path)
        else:
            docs.setdefault(key, []).insert(0, path)
    return docs, unidentified


def current_register(
    docs: dict[str, list[Path]], base_dir: Path = RAW_DIR
) -> tuple[Path | None, set[str]]:
    """(the newest archived register page whose every quarterly PDF is held, the URLs it links).

    The register is the list of files its page links: a file the page no longer links has been
    taken out of the register, and its actions are no longer published. So once a complete capture
    is held (a usable register page and a copy of every quarterly PDF it links, each under the
    exact URL the page gives), parse_all reads those documents only. A newer page with a link
    that is not held is passed over, so a partial capture changes nothing. (None, set()) when no
    capture is complete: every held document is then parsed, as before the first complete capture.
    """
    judge = _index_judge()
    pages = [p for p in list_snapshots(SOURCE, base_dir=base_dir) if p.suffix.lower() == ".html"]
    for page in reversed(pages):  # newest first
        try:
            if _copy_problem(page, pages, judge) is not None:
                continue
            base = read_meta(page).get("final_url")
            urls = quarterly_pdf_urls(
                page.read_bytes().decode("utf-8", errors="replace"),
                base if isinstance(base, str) and base.strip() else INDEX_URL,
            )
        except Exception:  # a page that cannot be judged is not a capture
            continue
        if urls and all(u in docs for u in urls):
            return page, set(urls)
    return None, set()


def pdf_snapshots(base_dir: Path = RAW_DIR) -> tuple[list[Path], list[Path]]:
    """(kept, superseded) PDF snapshots. Only the newest snapshot of each document is kept.

    A re-issued quarterly PDF is fetched again from the same URL and archived next to the old
    copy; parsing both would count every action in that quarter twice. Documents are identified
    by document_key. parse_all falls back to an older copy if the newest cannot be parsed.
    Unidentified snapshots are in neither list.
    """
    pdfs = [p for p in list_snapshots(SOURCE, base_dir=base_dir) if p.suffix.lower() == ".pdf"]
    docs, unidentified = pdf_documents(base_dir)
    keep = {versions[0] for versions in docs.values()}
    superseded = {p for versions in docs.values() for p in versions[1:]}
    return [p for p in pdfs if p in keep], [p for p in pdfs if p in superseded]


def snapshot_rel_path(path: Path, root: Path = PROJECT_ROOT) -> str:
    """Project-relative path with forward slashes, so outputs are the same on every platform."""
    return path.relative_to(root).as_posix()


def read_meta(path: Path) -> dict:
    """The snapshot's meta sidecar, or {} when it is missing, unreadable or not a JSON object."""
    meta_path = Path(f"{path}.meta.json")
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text())
        except json.JSONDecodeError:
            return {}
        if isinstance(meta, dict):
            return meta
        log.warning("meta sidecar of %s is not a JSON object; ignored", path.name)
    return {}


def slug_of_snapshot(path: Path) -> str:
    """'2026-10-29T0718Z-q4-cancellations-services-2025-2026.pdf' -> 'q4-cancellations-services-2025-2026'."""
    return re.sub(r"^\d{4}-\d{2}-\d{2}T\d{4,6}Z(?:-\d+)?-?", "", path.stem)


# ---------------------------------------------------------------------------
# Snapshot safety: which fetched pages may be archived, which archived copies may be parsed
# (scrapers/common.py)
# ---------------------------------------------------------------------------

# Two kinds of unit. The index page is checked before it is archived, and its links are followed
# only when it passes; it is never parsed for rows. Each linked PDF is a unit of its own, a document
# identified by its exact URL (document_key): it is checked before it is archived, and the copy of
# it that is parsed is its newest usable one.
#
# Markers verified on every genuine snapshot in data/raw/nsw-enforcement/ (the index pages of
# 2026-10-29 and 2026-12-09, and the 21 PDFs of 2026-10-29):
# - Index page: its <title> or an <h1> names the published enforcement actions register (the
#   wording changed when the page moved to www.nsw.gov.au between the two captures, from "Register
#   of published enforcement actions" to "Published enforcement actions register"); the page ends with
#   </html>; and it links quarterly PDFs whose file names give a period label (22 and 20 links,
#   every one of them with a label). A genuine index page cannot link none: the register is the
#   list of its quarterly files, so a page that links none gives the parser nothing to read.
# - PDF: it starts with %PDF; a table in it has the "Service ID" or "Provider ID" column heading
#   that read_pdf_records looks for (is_header_row); and the parser reads at least one row from it.
#   Three genuine files hold a single row, so the floor is one row, never a byte size (genuine files
#   run from 50 KB to 1.3 MB). No genuine file has held no rows, and a file with none has always
#   been a failed parse here, so a file with nothing to report would be refused and reported, which
#   loses no row. A download must also end with the end-of-file marker: %%EOF in its last 1,024
#   bytes, where PDF readers look for it (every genuine file ends with it).

INDEX_UNIT = "index page"
# Why a page or file is not used: fixed phrases, never page text (a page can name individuals).
# A page or file that is not the register at all (a bot check, an error page, another file) ...
NOT_REGISTER_PAGE = "not the register page: no register title or heading"
NOT_A_PDF = "not a register PDF: not a PDF file"
NOT_REGISTER_PDF = "not a register PDF: no Service ID or Provider ID column heading"
# ... is told apart from a register page or PDF that is cut short or that the parser cannot read.
INDEX_CUT_SHORT = "register page cut short: no closing html tag"
NO_QUARTERLY_PDF = "register page the parser cannot read: no linked quarterly PDF"
PDF_CUT_SHORT = "register PDF cut short: no end-of-file marker"
PDF_NO_ROWS = "register PDF the parser cannot read: no rows"
PDF_UNREADABLE = "PDF could not be read"  # then the exception's type name, never its message

_TITLE_OR_H1 = re.compile(r"<(title|h1)\b[^>]*>(.*?)</\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_EOF_WINDOW = 1024


def quarterly_pdf_urls(index_html: str, base_url: str = INDEX_URL) -> list[str]:
    """The linked PDFs whose file names give a period label (period_label_from_slug): the
    register's quarterly files. Every PDF linked from both archived index pages is one."""
    return [
        url
        for url in discover_pdf_urls(index_html, base_url)
        if period_label_from_slug(slug_from_url(url))
    ]


def _names_the_register(index_html: str) -> bool:
    """True when the page's <title> or an <h1> names the published enforcement actions register."""
    for m in _TITLE_OR_H1.finditer(index_html):
        words = " ".join(html.unescape(_TAG.sub(" ", m.group(2))).casefold().split())
        if "published enforcement actions" in words and "register" in words:
            return True
    return False


def _judge_index(index_html: str, base_url: str = INDEX_URL) -> tuple[str | None, int]:
    """(index_page_problem's reason, the number of quarterly PDFs the page links)."""
    if not _names_the_register(index_html):
        return NOT_REGISTER_PAGE, 0
    if not common.ends_with_closing_html(index_html):
        return INDEX_CUT_SHORT, 0
    links = len(quarterly_pdf_urls(index_html, base_url))
    if not links:
        return NO_QUARTERLY_PDF, 0
    return None, links


def index_page_problem(index_html: str, base_url: str = INDEX_URL) -> str | None:
    """Why `index_html` cannot be used as the register's index page, as a short fixed phrase, or
    None.

    "not the register page" means no <title> or <h1> names the register. "register page cut short"
    and "register page the parser cannot read" mean the page names the register but has no closing
    html tag, or links no PDF whose file name gives a period label (the register's documents are
    found only through those links). Pure: it reads and judges, and never writes or logs."""
    return _judge_index(index_html, base_url)[0]


def _file_head(path: Path) -> bytes:
    with path.open("rb") as fh:
        return fh.read(5)


def _register_heading_found(source: Path | bytes) -> bool:
    """True when a table in the PDF has the register's "Service ID" or "Provider ID" column
    heading, found as read_pdf_records finds it (is_header_row). Read only for a file that gave no
    rows, to tell a register PDF the parser cannot read from a file that is not the register."""
    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(source) if isinstance(source, bytes) else source) as pdf:
            return any(
                len(row) >= 2 and is_header_row(row)
                for page in pdf.pages
                for table in page.extract_tables()
                for row in table
            )
    except Exception:  # read_pdf_records opened it; a failure here proves nothing either way
        return False


def _judge_pdf(source: Path | bytes) -> tuple[str | None, tuple[list[RawRecord], dict] | None]:
    """(pdf_problem's reason, what read_pdf_records read from the file if it read it). `source` is
    an archived file or fetched bytes. Never raises, never writes, never logs."""
    try:
        head = source[:5] if isinstance(source, bytes) else _file_head(source)
    except OSError as exc:
        return f"{PDF_UNREADABLE} ({type(exc).__name__})", None
    if not head.startswith(b"%PDF"):
        return NOT_A_PDF, None
    try:
        read = read_pdf_records(io.BytesIO(source) if isinstance(source, bytes) else source)
    except Exception as exc:  # a corrupt or truncated file is a problem, not a crash
        return f"{PDF_UNREADABLE} ({type(exc).__name__})", None
    if read[0]:
        return None, read
    return (PDF_NO_ROWS if _register_heading_found(source) else NOT_REGISTER_PDF), read


def _judge_download(content: bytes) -> tuple[str | None, tuple[list[RawRecord], dict] | None]:
    """_judge_pdf for fetched bytes, which must also end with the end-of-file marker."""
    if content.startswith(b"%PDF") and b"%%EOF" not in content[-_EOF_WINDOW:]:
        return PDF_CUT_SHORT, None
    return _judge_pdf(content)


def _download_rows(content: bytes) -> tuple[str | None, int]:
    reason, read = _judge_download(content)
    return reason, (len(read[0]) if read else 0)


def pdf_problem(source: Path | bytes, *, download: bool = False) -> str | None:
    """Why a file cannot be used as a copy of a register document, as a short fixed phrase, or None.

    "not a register PDF" means the file is not a PDF, or no table in it has the register's
    "Service ID" or "Provider ID" column heading. "register PDF the parser cannot read" means the
    heading is there but the parser reads no row. "PDF could not be read" means the parser raised
    (a corrupt or truncated file). `source` is an archived file or fetched bytes. download=True is
    for fetched bytes before they are archived: the file must also end with the end-of-file marker,
    or it is "register PDF cut short" (an archived copy is judged by what the parser reads from it).
    Pure: it reads and judges, and never writes or logs."""
    if download:
        return _judge_download(source if isinstance(source, bytes) else source.read_bytes())[0]
    return _judge_pdf(source)[0]


def _index_judge() -> Callable[[Path], tuple[str | None, int]]:
    """_judge_index for archived index pages (base URL from the sidecar), each read at most once."""
    judged: dict[Path, tuple[str | None, int]] = {}

    def judge(path: Path) -> tuple[str | None, int]:
        if path not in judged:
            base = read_meta(path).get("final_url")
            judged[path] = _judge_index(
                path.read_bytes().decode("utf-8", errors="replace"),
                base if isinstance(base, str) and base.strip() else INDEX_URL,
            )
        return judged[path]

    return judge


class _HeldPdfs:
    """Judgements of archived PDF copies (_judge_pdf), each file read at most once by one instance:
    reading every held file takes about 30 seconds. fetch_all and parse_all each keep one, so a
    fetch-mode run reads a held file that is served again twice; --skip-fetch reads each once."""

    def __init__(self) -> None:
        self._judged: dict[Path, tuple[str | None, tuple[list[RawRecord], dict] | None]] = {}

    def judge(self, path: Path) -> tuple[str | None, tuple[list[RawRecord], dict] | None]:
        if path not in self._judged:
            self._judged[path] = _judge_pdf(path)
        return self._judged[path]

    def rows(self, path: Path) -> tuple[str | None, int]:
        reason, read = self.judge(path)
        return reason, (len(read[0]) if read else 0)


def _archived_by_sha256() -> dict[str, Path]:
    """sha256 (as its sidecar records it) to an archived file of the source with those bytes."""
    found: dict[str, Path] = {}
    for path in list_snapshots(SOURCE, base_dir=RAW_DIR):  # oldest first: the newest copy wins
        sha = read_meta(path).get("sha256")
        if isinstance(sha, str):
            found[sha] = path
    return found


def _copy_problem(
    path: Path, copies: list[Path], judge: Callable[[Path], tuple[str | None, int]]
) -> str | None:
    """Why one archived copy of a unit is not usable, or None.

    `copies` are the unit's archived files, oldest first; judge(path) gives (problem or None, row
    count). A copy is usable when judge finds no problem and its rows are not below the shrink floor
    of the next older copy that judge accepts (common.shrink_problem), unless its sidecar records
    "shrink_accepted": true (archived with --accept-shrink). Reads and judges only."""
    reason, rows = judge(path)
    if reason is not None:
        return reason
    if read_meta(path).get("shrink_accepted") is True:
        return None
    for older in reversed(copies[: copies.index(path)]):
        older_reason, older_rows = judge(older)
        if older_reason is None:
            return shrink_problem(rows, older_rows)
    return None


def _select(
    copies: list[Path], judge: Callable[[Path], tuple[str | None, int]], unit: str
) -> Path | None:
    """The newest usable copy of one unit (_copy_problem), by common.newest_usable, or None. Each
    newer copy skipped is logged and recorded by common.newest_usable. Nothing is written."""
    return newest_usable(
        copies, lambda path: _copy_problem(path, copies, judge), source=SOURCE, unit=unit
    )


def _last_good(copies: list[Path], judge: Callable[[Path], tuple[str | None, int]]) -> Path | None:
    """The copy _select would choose, found without logging or recording a skip: the baseline a
    fetched page is compared with. parse_all reports the copies it skips when it chooses, so a
    fetch-mode run does not report the same skip twice."""
    for path in reversed(copies):
        try:
            if _copy_problem(path, copies, judge) is None:
                return path
        except Exception:  # as in common.newest_usable: a copy that cannot be judged is not usable
            continue
    return None


def _check_fetched(
    unit: str,
    judged: tuple[str | None, int],
    held: list[Path],
    judge: Callable[[Path], tuple[str | None, int]],
    *,
    accept_shrink: bool,
    summary: dict,
) -> tuple[str | None, bool]:
    """(why a fetched page is refused, or None; whether a shrink was accepted).

    `judged` is the page's own (problem, rows), where an index page's rows are the quarterly PDFs
    it links; `held` are the unit's archived copies, oldest first, judged with `judge`. A page with
    no problem is compared with the unit's last good copy (_last_good) by common.shrink_problem."""
    reason, rows = judged
    if reason is not None:
        return reason, False
    last_good = _last_good(held, judge)
    previous = judge(last_good)[1] if last_good is not None else None
    shrink = shrink_problem(rows, previous)
    if shrink is None:
        return None, False
    if not accept_shrink:
        return shrink, False
    log.warning(
        "%s %s: %d rows against %d in the last good copy; archived (--accept-shrink)",
        SOURCE,
        unit,
        rows,
        previous,
    )
    summary["shrink_accepted"].append(unit)
    return None, True


def _refuse(summary: dict, unit: str, reason: str, fetched: common.Fetched, *, held: bool) -> None:
    """Report a fetched page that is not archived: one ERROR line (never page text) and an entry in
    summary["refused"]. `held` says whether a copy of the unit is already archived."""
    log.error(
        "%s %s: fetched page refused, not archived: %s "
        "(HTTP %s, %d bytes, final_url %s, sha256 %s)",
        SOURCE,
        unit,
        reason,
        fetched.status,
        len(fetched.content),
        fetched.final_url,
        fetched.sha256[:12],
    )
    summary["refused"].append({"unit": unit, "reason": reason, "held": held})


def _parse_snapshot(
    path: Path, root: Path, summary: dict, read: tuple[list[RawRecord], dict] | None = None
) -> list[dict] | None:
    """Rows of one snapshot, or None if it cannot be used (pdf_problem). Records it in by_file.
    `read` is what read_pdf_records already read from it (parse_all judges every copy first), so
    that no file is read twice."""
    meta = read_meta(path)
    slug = slug_of_snapshot(path)
    label = period_label_from_slug(slug)
    if label is None:
        log.warning("no period label derivable from %s", path.name)
    if read is None:
        reason, read = _judge_pdf(path)
        if reason is not None:
            log.error("could not parse %s: %s", path.name, reason)
            summary["by_file"][path.name] = {"error": reason, **(read[1] if read else {})}
            return None
    raws, stats = read
    rel = snapshot_rel_path(path, root=root)
    file_rows = [build_row(r, meta=meta, snapshot_rel=rel, period_label=label) for r in raws]
    summary["duplicates"] += mark_duplicates(file_rows)
    assign_record_ids(file_rows)
    # After the ids: the id never depends on what the prose or URL rule withholds.
    withhold_prose_naming_people(file_rows)  # shared prose rule, every row
    summary["by_file"][path.name] = {"rows": len(file_rows), **stats}
    log.info("parsed %s: %d rows %s", path.name, len(file_rows), stats)
    return file_rows


def parse_all(
    base_dir: Path = RAW_DIR, root: Path = PROJECT_ROOT
) -> tuple[list[dict], list[Path], dict]:
    """Parse the newest usable snapshot of every document.

    Each document's copies are judged newest first by common.newest_usable (_select): a copy is
    unusable when pdf_problem finds a problem (not a register PDF, unreadable, no rows), or when its
    rows fall below the shrink floor of the next older readable copy (common.shrink_problem) and
    its sidecar does not record "shrink_accepted": true. The newest usable copy is parsed; each
    newer copy skipped is listed with its reason in summary["unusable_snapshots"], and the fallback
    in summary["fallbacks"]. A document with no usable copy is listed in
    summary["failed_documents"] and summary["complete"] is False; the other documents are still
    parsed, as before. A snapshot with no usable sidecar URL is not parsed and not guessed: it is
    listed in summary["unidentified_snapshots"] and summary["complete"] is False. Each file is read
    once.
    """
    rows: list[dict] = []
    parsed: list[Path] = []
    summary = {
        "pdfs_parsed": 0,
        "rows": 0,
        "null_service_approval_number": 0,
        "null_provider_approval_number_on_provider_rows": 0,
        "duplicates": 0,
        "withheld_provider_names": 0,
        "superseded_snapshots": [],
        "fallbacks": [],
        "unusable_snapshots": [],
        "failed_documents": [],
        "unidentified_snapshots": [],
        "register_page": None,
        "not_in_register": [],
        "complete": True,
        "by_file": {},
    }
    used: dict[Path, list[dict]] = {}
    superseded: list[Path] = []
    docs, unidentified = pdf_documents(base_dir)
    for path in unidentified:
        log.error("no source URL in the meta sidecar of %s; not parsed", path.name)
        summary["unidentified_snapshots"].append(path.name)
        summary["complete"] = False
    page, linked = current_register(docs, base_dir)
    if page is not None:
        summary["register_page"] = page.name
        for doc in sorted(set(docs) - linked):
            log.info("no longer linked from the register page %s, not parsed: %s", page.name, doc)
            summary["not_in_register"].append(doc)
        docs = {doc: versions for doc, versions in docs.items() if doc in linked}
    held = _HeldPdfs()
    for doc, versions in docs.items():  # versions newest first
        before = len(skipped_snapshots())
        chosen = _select(versions[::-1], held.rows, doc)
        by_name = {p.name: p for p in versions}
        failed: list[str] = []
        for skip in skipped_snapshots()[before:]:  # newest first, as newest_usable judged them
            failed.append(skip["file"])
            _, read = held.judge(by_name[skip["file"]])
            summary["by_file"][skip["file"]] = {
                "error": skip["reason"],
                **(read[1] if read else {}),
            }
            summary["unusable_snapshots"].append(
                {
                    "document": doc,
                    "file": skip["file"],
                    "reason": skip["reason"],
                    "used": chosen.name if chosen is not None else None,
                }
            )
        if chosen is None:
            log.error("%s: no snapshot could be parsed (%s)", doc, ", ".join(failed))
            summary["failed_documents"].append({"document": doc, "snapshots": failed})
            summary["complete"] = False
            continue
        used[chosen] = _parse_snapshot(chosen, root, summary, held.judge(chosen)[1])
        superseded.extend(versions[versions.index(chosen) + 1 :])
        if failed:
            log.warning("%s: newer snapshot(s) %s unusable, used %s", doc, failed, chosen.name)
            summary["fallbacks"].append({"document": doc, "used": chosen.name, "failed": failed})
    for path in sorted(superseded):
        log.info("superseded by a newer snapshot of the same document, not parsed: %s", path.name)
        summary["superseded_snapshots"].append(path.name)
    for path in sorted(used):  # oldest first, the order outputs were always written in
        rows.extend(used[path])
        parsed.append(path)
        summary["pdfs_parsed"] += 1
    for r in rows:
        if r["service_approval_number"] is None and r["provider_approval_number_raw"] is None:
            summary["null_service_approval_number"] += 1
        if r["provider_approval_number_raw"] is not None and r["provider_approval_number"] is None:
            summary["null_provider_approval_number_on_provider_rows"] += 1
        if r["notes"] and "provider name withheld" in r["notes"]:
            summary["withheld_provider_names"] += 1
    summary["rows"] = len(rows)
    # Codex round 5: document URLs and snapshot names in the summary (and so in the provenance
    # notes and the printed output) go through the URL rule.
    return rows, parsed, redact_urls_in_obj(summary)


def provenance_notes(summary: dict) -> str:
    """Provenance notes for the processed output, including any document not fully parsed and
    each newer copy skipped as unusable, with its reason (a fixed phrase, never page text)."""
    notes = (
        "NSW Department of Education register of published enforcement actions, CC BY 4.0, "
        "(c) State of New South Wales (Department of Education). legal_references joined with '; '. "
        "Personal provider names withheld; nominated supervisor data not stored."
    )
    # Grouped from the ordered list, not looked up by name: names the URL rule withholds all read
    # the same, and each file must keep its own reason.
    fallbacks = [s for s in summary.get("unusable_snapshots", []) if s.get("used") is not None]
    for (document, used), group in groupby(fallbacks, key=lambda s: (s["document"], s["used"])):
        skipped = ", ".join(f"{s['file']} ({s['reason']})" for s in group)
        notes += f" Fallback: {document} parsed from {used}; skipped as unusable: {skipped}."
    for fd in summary["failed_documents"]:
        notes += f" Not parsed: {fd['document']}; no snapshot could be read ({', '.join(fd['snapshots'])})."
    for name in summary["unidentified_snapshots"]:
        notes += f" Not parsed: {name}; no source URL in its meta sidecar, document not identified."
    gone = len(summary.get("not_in_register") or [])
    if gone:
        notes += (
            f" Documents read: those linked from the register page saved as"
            f" {summary['register_page']}; {gone} held document(s) it does not link were not parsed."
        )
    return notes


def refused_notes(fetch_summary: dict) -> str:
    """Provenance notes for the pages refused at fetch in this run (fetch mode only)."""
    notes = ""
    for r in fetch_summary.get("refused") or []:
        if r["unit"] == INDEX_UNIT:
            kept = "no linked PDF was fetched; the copies already held were parsed"
        elif r["held"]:
            kept = "its last good copy was parsed"
        else:
            kept = "no copy of it is held, so its actions are not in this output"
        notes += f" Refused at fetch, not archived: {r['unit']} ({r['reason']}); {kept}."
    return notes


def unfetched_reasons(fetch_summary: dict) -> list[str]:
    """Why the register could not be fetched in this run, as fixed phrases (fetch mode only): an
    error stopped fetching (the index page could not be fetched, most often: an HTTP error or a
    robots.txt refusal), or not one of the linked PDFs could be fetched. One linked PDF that cannot
    be fetched while others can is reported in the fetch summary and the log only."""
    reasons = []
    if "index_error" in fetch_summary:
        reasons.append("fetching stopped on an error")
    found = fetch_summary.get("pdfs_found") or 0
    if found and len(fetch_summary.get("errors") or []) >= found:
        reasons.append(f"none of the {found} linked PDFs could be fetched")
    return reasons


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():  # an interrupted reparse_offline run (Codex round 5)
        return 3
    ensure_person_names()  # in-memory names for the prose rule (Codex round 3)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-snapshot PDFs already held")
    ap.add_argument("--skip-fetch", action="store_true", help="parse existing snapshots only")
    ap.add_argument(
        "--accept-shrink",
        action="store_true",
        help="archive a fetched PDF with fewer than half the rows of the last good copy of the "
        "same document (or an index page linking fewer than half the quarterly PDFs), after "
        "checking on the live register that the actions were really removed",
    )
    ap.add_argument(
        "--import-dir",
        type=Path,
        help="read the register page and its PDFs from a folder of files saved from the "
        "register's website, in place of fetching them; every check still applies. The folder is "
        "named for the day the files were saved, such as 2026-12-18",
    )
    args = ap.parse_args(argv)
    if args.import_dir and args.skip_fetch:
        ap.error("--import-dir and --skip-fetch cannot be used together")

    fetch_summary: dict = {}
    imported: dict = {}
    if args.import_dir:
        # A folder that lacks a linked file is not a capture of the register: nothing is archived.
        try:
            saved_on = date.fromisoformat(args.import_dir.name)
            if saved_on > common.utc_now().date() + timedelta(days=1):  # Australia is ahead of UTC
                raise ValueError(f"{saved_on} is still to come")
            reader = folder_reader(args.import_dir)
            absent = reader.missing()
        except (OSError, ValueError) as exc:
            log.error("import folder not usable (%s); nothing archived", exc)
            return 1
        if absent:
            log.error(
                "import folder is missing %d file(s) the saved register page links; nothing "
                "archived: %s",
                len(absent),
                ", ".join(Path(urlsplit(u).path).name for u in absent),
            )
            return 1
        imported = {
            "read": reader,
            "extra_meta": {"imported": True, "import_folder": args.import_dir.name},
        }
    if not args.skip_fetch:
        try:
            fetch_all(
                force=args.force,
                accept_shrink=args.accept_shrink,
                summary=fetch_summary,
                **imported,
            )
        except Exception as exc:
            # fetch_summary keeps what was fetched and refused before the error.
            log.error("fetch failed (%s); parsing snapshots already held", exc)
            fetch_summary["index_error"] = str(exc)
    elif args.accept_shrink:
        log.warning("--accept-shrink applies to fetched pages only; ignored with --skip-fetch")
    rows, parsed, summary = parse_all()
    if not parsed:
        log.error("no PDF snapshots to parse")
        print(json.dumps(redact_urls_in_obj({"fetch": fetch_summary, "parse": summary}), indent=2))
        return 1
    if not summary["complete"]:
        # A partial run must not replace the last good outputs: the join would silently lose the
        # missing documents' actions. The summary is printed to stdout instead; no file is written.
        log.error(
            "run incomplete; %s left unchanged. Unidentified snapshots: %s. Failed documents: %s",
            f"data/processed/{OUTPUT_NAME}.*",
            ", ".join(summary["unidentified_snapshots"]) or "none",
            "; ".join(
                f"{fd['document']} ({', '.join(fd['snapshots'])})"
                for fd in summary["failed_documents"]
            )
            or "none",
        )
        print(json.dumps(redact_urls_in_obj({"fetch": fetch_summary, "parse": summary}), indent=2))
        return 2
    for row in rows:
        row.pop("_details", None)
    unfetched = unfetched_reasons(fetch_summary)
    notes = provenance_notes(summary) + refused_notes(fetch_summary)
    for reason in unfetched:
        notes += f" Not fetched in this run: {reason}; the copies already held were parsed."
    write_processed(
        OUTPUT_NAME,
        rows,
        FIELDNAMES,
        raw_inputs=parsed,
        schema=SCHEMA_PATH,
        notes=notes,
    )
    print(json.dumps(redact_urls_in_obj({"fetch": fetch_summary, "parse": summary}), indent=2))
    refused = fetch_summary.get("refused") or []
    problems = [f"{len(refused)} fetched page(s) refused and not archived"] if refused else []
    problems += unfetched
    if problems:
        # Not refreshed in full: the weekly job's Register health step names the register.
        log.warning("%s: %s; outputs written from the copies held", SOURCE, "; ".join(problems))
        return EXIT_KEPT_LAST_GOOD
    if not args.skip_fetch and not fetch_summary["errors"]:
        # The register page and every document it links were read and passed. Copies that had not
        # changed are not saved again, so the day is recorded here and shown beside their date.
        # Importing an older save again is not a newer read.
        day = (saved_on if args.import_dir else common.utc_now().date()).isoformat()
        recorded = PROJECT_ROOT / "data" / LAST_READ
        if not recorded.exists() or recorded.read_text(encoding="utf-8").strip() < day:
            recorded.write_text(f"{day}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
