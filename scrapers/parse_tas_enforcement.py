"""Fetch and parse the Tasmania (ECU) published enforcement action register.

Source: Education and Care Unit, Department for Education, Children and Young People (Tasmania).
URL: https://educationandcare.tas.gov.au/families-and-communities/published-enforcement-actions-under-the-national-law/

The register publishes formal enforcement actions taken under the Education and Care Services
National Law Act 2010. Each entry itemises the service name and SE- number, address, approved
provider name and PR- number, nature of action, reason, and date.

Mapping:
- Emergency Action Notice -> emergency_action_notice
- Compliance Notice -> compliance_notice
- Suspension of service / provider approval -> approval_suspended
- Cancellation -> approval_cancelled
- Enforceable Undertaking -> enforceable_undertaking
- Prohibition Notice -> prohibition_notice

Privacy:
Natural persons (sole traders / individuals) have their names withheld and INDIVIDUAL_NOTE added.

Snapshot safety (scrapers/common.py): a fetched page is checked with page_problem before it is
written to data/raw, and a page with a problem (not the register page, a page cut short, or a
register page the parser cannot read) is never written. Nor is a register page that prints no
entry (NO_ENTRY: this collector never publishes an empty table), or a page whose row count falls
below half of the last good copy, unless --accept-shrink is given. A refused page keeps the last
good snapshot: the outputs are rebuilt from it and the run exits 4 (EXIT_KEPT_LAST_GOOD). So does a
register that cannot be fetched (an HTTP error such as 403, robots.txt refusing, a failed
connection). With no usable snapshot to fall back on, nothing is written and the run exits 1.
--skip-fetch parses the newest usable snapshot, skipping (with a warning and a provenance note)
any newer file with a problem, including one whose sidecar is missing or records no capture time.

Run: python3 scrapers/parse_tas_enforcement.py [--skip-fetch] [--force] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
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
from scrapers.parse_cth_ccs_enforcement import clean, parse_cth_date
from scrapers.parse_qld_enforcement import (
    INDIVIDUAL_NOTE,
    classify_subject,
    contains_token,
    name_tokens,
)

SOURCE = "tas-enforcement"
JURISDICTION = "TAS"
INDEX_URL = "https://educationandcare.tas.gov.au/families-and-communities/published-enforcement-actions-under-the-national-law/"
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
OUTPUT_NAME = "tas-enforcement-actions"
PROVENANCE_NOTES = "Tasmania ECU published enforcement actions. Joined with SE- and PR- keys."
UNIT = "index"  # the register is one page: one unit

# Register markers, verified on the genuine page (data/raw/tas-enforcement/2026-10-29T0819Z.html).
# The heading phrase also appears in the site-wide menus (links on every page of the site), so it
# is looked for only in the <title> and an <h1>, never anywhere in the page.
REGISTER_HEADING = "Published Enforcement Actions under the National Law"
# Each section heading of the register content (h2 or h3 in <main>) names an enforcement action:
# 'National Quality Framework - Current Enforcement Action', '... Requirements Satisfied', the
# archive accordion, 'Enforcement Action:'. No menu or sidebar heading does.
SECTION_PHRASE = "enforcement action"
# What shows that the page prints entries: one label per printed entry, and approval numbers.
_ENTRY_LABEL = re.compile(r"nature of the enforcement action", re.I)
_APPROVAL_NUMBER = re.compile(r"\b(?:SE|PR)[\s_-]*\d{5,8}\b")
_HTTP_URL = re.compile(r"(?i)^https?://")
# Completeness markers, verified on the genuine page (character offsets): one <html> start tag
# (17), the end of <main> (123,366), the site footer after it (126,545) and </html> at the very end
# (134,783). A closing </html> alone proves nothing: on a PHP fatal error after the headers are
# sent, WordPress can answer HTTP 200 with the partial page followed by its own complete error
# document (wp_die), which has its own <html> ... </html>. Cut inside an entry, such a page
# publishes values the page does not print (the parser's defaults); cut before the first entry,
# it prints no entry at all.
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_HTML_START = re.compile(r"<html\b", re.I)
_MAIN_END = re.compile(r"</main\s*>", re.I)
_FOOTER_START = re.compile(r"<footer\b", re.I)
_DOCUMENT_END = re.compile(r"</html\s*>\s*\Z", re.I)
# A register page that prints no entry passes page_problem: rows are not required for validity,
# because a genuine page can print none (the page says actions are archived two years after
# publication, and archived ones can be removed). But this collector never publishes an empty
# table (main fails closed on zero rows, as before), so such a page is not usable here, in
# selection and before writing alike: fetch mode refuses it without writing it (the last good
# snapshot is kept, exit 4), and --skip-fetch passes over one already on disk to the newest
# snapshot with rows. Otherwise it would become the newest usable snapshot, and every later
# --skip-fetch, and with it reparse_offline, would fail on it.
NO_ENTRY = "register page with no entry: an empty table is never published"
# A register that cannot be fetched (TAS answered 403 from 10 Dec 2026, robots.txt refusing, a
# failed connection) is treated like a refused page: the last good snapshot is kept, exit 4.
FETCH_FAILED = "register could not be fetched"
# A snapshot is used only with a sidecar recording when it was captured: captured_at is read from
# it and never invented (a sidecar can be missing when a write was interrupted).
SIDECAR_MISSING = "snapshot sidecar missing"
SIDECAR_UNREADABLE = "snapshot sidecar could not be read"
NO_CAPTURE_TIME = "snapshot sidecar has no capture time"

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


def map_tas_action_type(raw: str) -> tuple[str, str | None]:
    low = raw.lower()
    if "emergency action" in low:
        return "emergency_action_notice", None
    if "compliance notice" in low:
        return "compliance_notice", None
    if "enforceable undertaking" in low:
        return "enforceable_undertaking", None
    if "condition" in low:
        return "condition_imposed", None
    if "suspen" in low:
        return "approval_suspended", None
    if "cancel" in low:
        return "approval_cancelled", None
    if "prohibition" in low:
        return "prohibition_notice", None
    return "other", None


def parse_tas_address(text: str | None) -> dict[str, str | None]:
    out: dict[str, str | None] = {"address": text, "suburb": None, "state": "TAS", "postcode": None}
    if not text:
        return out
    m = re.search(
        r"(?:,\s*)(?P<suburb>[A-Za-z\s]+?),\s*(?P<state>TAS|Tasmania)\s*(?P<pc>\d{4})?$",
        text.strip(),
        re.I,
    )
    if m:
        out["suburb"] = m.group("suburb").strip(" ,")
        st = m.group("state").strip()
        out["state"] = "TAS" if st.lower() in ["tas", "tasmania"] else st.upper()
        out["postcode"] = m.group("pc")
    return out


def _entry_blocks(soup: BeautifulSoup) -> list:
    """The <p> each entry is anchored on. parse_page makes exactly one row per block, so the
    length of this list is the page's row count (page_problem counts rows with it, purely)."""
    return soup.find_all(
        lambda el: el.name == "p" and "service name and number" in el.get_text().lower()
    )


def parse_page(
    html: str,
    *,
    page_url: str = INDEX_URL,
    captured_at: str = "",
    source_snapshot: str = "",
) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    blocks = _entry_blocks(soup)
    rows: list[dict] = []

    for b in blocks:
        txt = clean(b.get_text())
        srv_part = re.sub(r"Service name and number:\s*", "", txt, flags=re.I)
        se_norm = normalise_se(srv_part)
        srv_name = clean(re.sub(r",?\s*SE[\s_-]*\d+.*", "", srv_part))

        sib_texts = []
        curr = b.next_sibling
        while curr:
            if (
                getattr(curr, "name", None) == "p"
                and "service name and number" in curr.get_text().lower()
            ):
                break
            if getattr(curr, "name", None) in ["h2", "h3"]:
                break
            t = clean(curr.get_text(" ", strip=True)) if hasattr(curr, "get_text") else ""
            if t:
                sib_texts.append(t)
            curr = curr.next_sibling

        blob = " ".join(sib_texts)
        addr_m = re.search(
            r"Address of the Service:\s*(.*?)(?:Approved Provider|\bNature of|\bReason|$)",
            blob,
            re.I,
        )
        addr_raw = clean(addr_m.group(1)) if addr_m else None
        loc = parse_tas_address(addr_raw)

        prov_m = re.search(
            r"Approved Provider (?:name and number|name):\s*(.*?)(?:Nature of|\bReason|\bEnforcement|$)",
            blob,
            re.I,
        )
        prov_blob = clean(prov_m.group(1)) if prov_m else ""
        pr_norm = normalise_pr(prov_blob)
        prov_raw = clean(re.sub(r",?\s*PR[\s_-]*\d+.*", "", prov_blob))

        notes: list[str] = []
        prov_name: str | None = None
        withheld_markers: list[str] = []  # constant phrases only, never source text
        outcome_m = re.search(
            r"has satisfied the requirements of the (Compliance|Emergency Action) Notice", blob
        )
        if outcome_m:
            met = f"outcome printed: requirements of the {outcome_m.group(1)} Notice satisfied"
            notes.append(met)
        if prov_raw:
            kind = classify_subject(prov_raw, has_service_line=True)
            if kind in {"entity", "service_only"}:
                prov_name = prov_raw
            else:
                withheld_markers.append(INDIVIDUAL_NOTE)
                tokens = name_tokens(prov_raw) if kind == "individual" else set()
                if tokens and srv_name and contains_token(srv_name, tokens):
                    srv_name = None
                    withheld_markers.append(
                        "service text withheld: it repeated a word from the individual's name"
                    )
        else:
            notes.append("provider name not printed")

        nature_m = re.search(
            r"Nature of the enforcement action:\s*(.*?)(?:Reason for|\bEnforcement action taken|$)",
            blob,
            re.I,
        )
        nature_raw = clean(nature_m.group(1)) if nature_m else "Compliance action"
        action_type, type_note = map_tas_action_type(nature_raw)
        if type_note:
            notes.append(type_note)

        det_m = re.search(
            r"Reason for taking the enforcement action:\s*(.*?)(?:Enforcement action taken|Details of|$)",
            blob,
            re.I,
        )
        reason = clean(det_m.group(1)) if det_m else None

        # The action line first: the reason above it can carry dates of other events.
        _, _, action_line = blob.partition("Enforcement action taken and date issued")
        date_re = r"\b(?:issued|taken|dated?)\s*(?:on\b|[–-])?\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})"
        date_m = re.search(date_re, action_line, re.I) or re.search(date_re, blob, re.I)
        date_raw = date_m.group(1) if date_m else None
        date_iso = parse_cth_date(date_raw) if date_raw else None

        legal_refs = sorted(
            set(
                re.findall(
                    r"\b(?:Section\s+\d+[a-zA-Z0-9()\-]*|Regulation\s+\d+[a-zA-Z0-9()\-]*)\b",
                    blob,
                    re.I,
                )
            )
        )

        row = {
            "record_id": None,  # set below from non-name facts (assign_record_ids)
            "jurisdiction": JURISDICTION,
            "source_register": INDEX_URL,
            "source_document": page_url,
            "source_snapshot": source_snapshot,
            "captured_at": captured_at,
            "service_approval_number": se_norm,
            "service_approval_number_raw": se_norm,
            "provider_approval_number": pr_norm,
            "provider_approval_number_raw": pr_norm,
            "service_name": srv_name,
            "provider_name": prov_name,
            "address": loc["address"],
            "suburb": loc["suburb"],
            "state": loc["state"] or "TAS",
            "postcode": loc["postcode"],
            "action_type": action_type,
            "action_type_raw": nature_raw,
            "reason": reason,
            "legal_references": legal_refs,
            "date_issued": date_iso,
            "date_issued_raw": date_raw,
            "period_label": "Published Enforcement Actions under the National Law",
            "notes": "; ".join(notes) if notes else None,
            # In-memory only, never written: printed content, to spot a repeated row.
            "_fingerprint": printed_fingerprint(txt, blob),
        }
        if withheld_markers:
            if outcome_m:
                withheld_markers.append(met)
            withhold_free_text(row, tuple(withheld_markers))
            note_withheld_subject(prov_raw)  # in-memory name set, never written
        rows.append(row)

    assign_record_ids(rows, source_id=page_url)
    # After the ids: the id never depends on what the prose or URL rule withholds.
    withhold_prose_naming_people(rows)  # shared prose rule, every row
    return rows


# ---- Snapshot safety: check a page before it is written or parsed (scrapers/common.py) ----------


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _url_path(url: str) -> str:
    return urlsplit(url).path.rstrip("/")


def _cut_short(html: str) -> str | None:
    """'page cut short: ...' unless the page is one whole document, else None. Pure. Comments are
    set aside first: a cache plugin can add comments after </html>, and an old-style conditional
    comment can hold an <html> tag; neither is a second document."""
    code = _COMMENT.sub("", html)
    if not _DOCUMENT_END.search(code):
        return "page cut short: the document does not end with </html>"
    starts = len(_HTML_START.findall(code))
    if starts > 1:
        return "page cut short: another html document follows the page"
    if starts == 0:
        return "page cut short: no html start tag"
    main_end = _MAIN_END.search(code)
    if main_end is None:
        return "page cut short: the main content does not end"
    if not _FOOTER_START.search(code, main_end.end()):
        return "page cut short: no page footer after the main content"
    return None


def _usable_problem(reason: str | None, rows: int | None) -> str | None:
    """The validity reason, else NO_ENTRY for a valid page with no entry, else None."""
    return NO_ENTRY if reason is None and rows == 0 else reason


def _check_page(
    html: str, *, status: int | None = None, final_url: str | None = None
) -> tuple[str | None, int | None]:
    """(problem, rows) for one copy of the register page. Pure: reads its arguments only (it
    never calls parse_page, which notes withheld names in memory). `rows` is the number of rows
    parse_page would make; it is None when the page fails before rows are counted. Every reason
    is a fixed phrase (with counts at most), never page text."""
    if isinstance(status, int) and status != 200:
        return f"not the register page: HTTP status {status}", None
    if (
        isinstance(final_url, str)
        and _HTTP_URL.match(final_url)
        and _url_path(final_url) != _url_path(INDEX_URL)
    ):
        return "not the register page: answered from another address", None
    soup = BeautifulSoup(html, "lxml")
    heading = _norm(REGISTER_HEADING)
    title = soup.title.get_text(" ", strip=True) if soup.title is not None else ""
    if heading not in _norm(title):
        return "not the register page: no register title", None
    # After the title (it ends at character 362 of the genuine page): once the register's title is
    # there, a missing part further down is far likelier a page cut short than another page.
    cut = _cut_short(html)
    if cut is not None:
        return cut, None
    if not any(heading in _norm(h.get_text(" ", strip=True)) for h in soup.find_all("h1")):
        return "not the register page: no register heading", None
    canonical = soup.find("link", rel="canonical")
    if canonical is not None and canonical.get("href"):
        if _url_path(canonical["href"]) != _url_path(INDEX_URL):
            return "not the register page: canonical link names another page", None
    # The register content is in <main> (article and archive accordion), away from the menus.
    # A tag with no children is falsy, so test for None: an empty <main> must stay empty.
    content = soup.find("main")
    if content is None:
        content = soup.body if soup.body is not None else soup
    if not any(
        SECTION_PHRASE in _norm(h.get_text(" ", strip=True)) for h in content.find_all(["h2", "h3"])
    ):
        return "not the register page: no enforcement action sections", None
    rows = len(_entry_blocks(soup))
    if rows == 0:
        # Rows are not required: a genuine page can print no entry at all (actions are archived
        # and later removed), and that page passes with zero rows (it is still not used here: see
        # NO_ENTRY). But a page that prints entries (their labels or approval numbers) from which
        # the parser reads none is a register page the parser cannot read: using it would
        # silently drop every printed action.
        text = content.get_text(" ", strip=True)
        labels = len(_ENTRY_LABEL.findall(text))
        numbers = len(_APPROVAL_NUMBER.findall(text))
        if labels or numbers:
            return (
                f"register page the parser cannot read: {labels} entries and {numbers} "
                "approval numbers printed, no row parsed",
                0,
            )
    return None, rows


def page_problem(
    html: str, *, status: int | None = None, final_url: str | None = None
) -> str | None:
    """Why this copy of the register page must not be used, or None. Pure.

    'not the register page: ...' when a register marker is missing: the <title> or <h1> naming
    the register, the canonical link (when there is one), or the enforcement action sections in
    the main content; also when the answer was not HTTP 200 or came from another address (status
    and final_url, when known). 'page cut short: ...' when the page is not one whole document:
    it must hold a single <html> start tag, the end of <main> with the site footer after it, and
    end with </html>. 'register page the parser cannot read: ...' when the markers are there and
    the page prints entries but no row parses. A register page that prints no entry at all is
    accepted (zero rows); this collector still does not use it (NO_ENTRY)."""
    return _check_page(html, status=status, final_url=final_url)[0]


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


def _sidecar(path: Path) -> tuple[dict, str | None]:
    """(a snapshot's sidecar, why it cannot be used or None). Reads only. A snapshot whose
    sidecar is missing, cannot be read or records no capture time is never parsed: its rows
    would be published with no capture date."""
    meta_path = Path(f"{path}.meta.json")
    if not meta_path.exists():
        return {}, SIDECAR_MISSING
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, SIDECAR_UNREADABLE
    if not isinstance(meta, dict):
        return {}, SIDECAR_UNREADABLE
    return meta, None if capture_time(meta) is not None else NO_CAPTURE_TIME


def _fetch_problem(exc: Exception) -> str:
    """A fixed phrase for a fetch that failed (never the answer's text)."""
    if isinstance(exc, common.RobotsDisallowed):
        return f"{FETCH_FAILED}: robots.txt disallows it"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{FETCH_FAILED}: HTTP {exc.response.status_code}"
    return f"{FETCH_FAILED} ({type(exc).__name__})"


def _read_page(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


class _Snapshots:
    """The snapshots on disk (oldest first), judged read-only and cached for one run."""

    def __init__(self, paths: list[Path]) -> None:
        self.paths = paths
        self._judged: dict[Path, tuple[str | None, int | None]] = {}

    def judge(self, path: Path) -> tuple[str | None, int | None]:
        """(problem, rows): the sidecar check, then the validity check with the sidecar's
        status and final_url."""
        if path not in self._judged:
            meta, problem = _sidecar(path)
            self._judged[path] = (
                (problem, None)
                if problem is not None
                else _check_page(
                    _read_page(path), status=meta.get("status"), final_url=meta.get("final_url")
                )
            )
        return self._judged[path]

    def rows(self, path: Path) -> int | None:
        return self.judge(path)[1]

    def previous_valid(self, path: Path) -> Path | None:
        """The next older snapshot that passes the validity check (the shrink check's base)."""
        for older in reversed(self.paths[: self.paths.index(path)]):
            try:
                if self.judge(older)[0] is None:
                    return older
            except Exception:  # an unreadable older file is not valid: look further back
                continue
        return None

    def problem(self, path: Path) -> str | None:
        """The selection check: validity (and NO_ENTRY), then the shrink check against the next
        older valid snapshot, unless this snapshot's sidecar records shrink_accepted. Reads only."""
        reason, rows = self.judge(path)
        reason = _usable_problem(reason, rows)
        if reason is not None:
            return reason
        if _sidecar(path)[0].get("shrink_accepted") is True:
            return None
        previous = self.previous_valid(path)
        return None if previous is None else shrink_problem(rows, self.rows(previous))

    def select(self) -> tuple[Path | None, list[dict[str, str]]]:
        """The newest usable snapshot (None if none is) and the newer ones skipped on the way."""
        before = len(common.skipped_snapshots())
        path = newest_usable(self.paths, self.problem, source=SOURCE, unit=UNIT)
        skipped = [s for s in common.skipped_snapshots()[before:] if s["source"] == SOURCE]
        return path, skipped


def _judge_fetched(
    fetched: Fetched, snapshots: _Snapshots, last_good: Path | None, *, accept_shrink: bool
) -> tuple[str | None, dict | None]:
    """(problem, extra sidecar fields) for a fetched page, before anything is written."""
    reason, rows = _check_page(fetched.text, status=fetched.status, final_url=fetched.final_url)
    reason = _usable_problem(reason, rows)
    if reason is not None:
        return reason, None
    previous = None if last_good is None else snapshots.rows(last_good)
    shrunk = shrink_problem(rows, previous)
    if shrunk is None:
        return None, None
    if not accept_shrink:
        return shrunk, None
    log.warning(
        "%s %s: %d rows against %d in the last good copy; accepted by --accept-shrink",
        SOURCE,
        UNIT,
        rows,
        previous,
    )
    return None, {"shrink_accepted": True}


def _skipped_note(used: Path, skipped: list[dict[str, str]]) -> list[str]:
    """A provenance note naming each newer snapshot skipped as unusable (file and reason)."""
    if not skipped:
        return []
    listed = "; ".join(f"{s['file']} ({s['reason']})" for s in skipped)
    return [f"Snapshot fallback: parsed {used.name}; newer unusable snapshots skipped: {listed}."]


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():  # an interrupted reparse_offline run (Codex round 5)
        return 3
    ensure_person_names()  # in-memory names for the prose rule (Codex round 3)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--skip-fetch", action="store_true", help="parse the newest usable local snapshot"
    )
    ap.add_argument("--force", action="store_true", help="write snapshot even if duplicate")
    ap.add_argument(
        "--accept-shrink",
        action="store_true",
        help="fetch mode: accept a page whose rows fell below half of the last good copy "
        "(recorded as shrink_accepted in its sidecar)",
    )
    args = ap.parse_args(argv)

    snapshots = _Snapshots(list_snapshots(SOURCE, base_dir=RAW_DIR))
    snapshot_path: Path | None = None
    fallback_notes: list[str] = []
    kept_last_good = False

    if args.skip_fetch:
        if not snapshots.paths:
            log.error("no local %s snapshot found; run without --skip-fetch", SOURCE)
            return 2
        snapshot_path, skipped = snapshots.select()
        if snapshot_path is None:
            log.error(
                "no usable %s snapshot among %d on disk; outputs unchanged",
                SOURCE,
                len(snapshots.paths),
            )
            return 1
        fallback_notes = _skipped_note(snapshot_path, skipped)
    else:
        fetched: Fetched | None = None
        try:
            fetched = fetch(INDEX_URL, retries=1)
        except (httpx.HTTPError, common.RobotsDisallowed) as exc:
            log.error("TAS ECU register unreachable: %r", exc)
            reason, extra_meta = _fetch_problem(exc), None
        last_good, skipped = snapshots.select()
        if fetched is not None:
            reason, extra_meta = _judge_fetched(
                fetched, snapshots, last_good, accept_shrink=args.accept_shrink
            )
        if reason is None:
            snapshot_path = write_snapshot(
                SOURCE, fetched, "html", base_dir=RAW_DIR, extra_meta=extra_meta
            )
        else:
            if fetched is None:
                log.error("%s %s: %s; nothing written to data/raw", SOURCE, UNIT, reason)
                what = "Register not fetched, nothing archived"
            else:
                log.error(
                    "%s %s: fetched page refused, not written to data/raw: %s "
                    "(HTTP %s, %d bytes, final_url %s, sha256 %s)",
                    SOURCE,
                    UNIT,
                    reason,
                    fetched.status,
                    len(fetched.content),
                    fetched.final_url,
                    fetched.sha256[:12],
                )
                what = "Fetched page refused, not archived"
            if last_good is None:
                log.error("no usable %s snapshot to fall back on; outputs unchanged", SOURCE)
                return 1
            log.warning("%s: keeping the last good snapshot %s", SOURCE, last_good.name)
            snapshot_path, kept_last_good = last_good, True
            fallback_notes = [
                f"{what} ({reason}); last good snapshot {last_good.name} used.",
                *_skipped_note(last_good, skipped),
            ]

    # From the sidecar only, never the time of this run. Every snapshot parsed here was selected
    # with a capture time or has just been archived with one, so this is a guard (fail closed).
    captured_at = capture_time(_sidecar(snapshot_path)[0])
    if captured_at is None:
        log.error("no capture time recorded for %s; outputs unchanged", snapshot_path.name)
        return 1
    html = _read_page(snapshot_path)

    rows = parse_page(
        html,
        page_url=INDEX_URL,
        captured_at=captured_at,
        source_snapshot=str(snapshot_path.relative_to(PROJECT_ROOT)),
    )

    if not rows:
        # Kept as before: an empty table never replaces the last outputs (fail closed). The
        # selection and the fetch check already pass over a page with no entry (NO_ENTRY).
        log.error("no enforcement rows parsed from TAS ECU page %s", snapshot_path.name)
        return 1

    out_rows = [{**r, "legal_references": json.dumps(r["legal_references"])} for r in rows]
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
