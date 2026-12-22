"""Fetch and parse the Western Australia (ECRU) enforcement actions register.

Source: Department of Communities, Education and Care Regulatory Unit (WA).
URL: https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions

The register is published via an embedded Caspio database application containing all
formal enforcement actions finalised in Western Australia under the Education and Care Services
National Law (WA) since 2013.

Action types:
- Compliance Notice -> compliance_notice
- Disciplinary Proceedings State Administrative Tribunal -> tribunal_proceedings (not a prosecution)
- Compliance Direction -> compliance_direction
- Prosecution -> prosecution
- Emergency Action Notice -> emergency_action_notice
- Cancellation of Provider / Service Approval -> approval_cancelled
- Suspension of Provider / Service Approval -> approval_suspended
- Service / Provider Approval Conditions Imposed -> condition_imposed
- Enforceable Undertaking -> enforceable_undertaking

Privacy:
Natural persons (sole traders / individuals / certified supervisors) have their names
withheld at ingest and INDIVIDUAL_NOTE added.

Snapshot safety (scrapers/common.py): a read of the register is checked in memory before it is
written to data/raw. A read that stops part way (the register answers a bot check or an error
page to every retry of a search, reports no rows at all as when it serves the empty search form,
or gives slices that do not add up, or a page never loads), one that is not the assembled
register table, one whose rows the parser cannot read in full
(page_problem), one whose rows differ from the total the register reported, or one with fewer
than half the rows of the last good snapshot is never written; --accept-shrink archives the last
kind after checking on the live register that the actions were really removed. A refused read
keeps the last good snapshot: the outputs are rebuilt from it and the run exits 4. The same
happens, before any browser is started, when the robots.txt of the host that serves the
register's rows disallows automated reading (ROBOTS_DISALLOWS). The snapshot
parsed, and the one whose rows order the next read's searches (load_hints), is always the newest
usable one, so a bad file already on disk, or one whose sidecar does not record when it was
captured, is skipped with a warning and a provenance note.
Exit codes: 0 done; 1 the read was refused or stopped and no usable snapshot exists (nothing
written), or a row failed the schema; 2 no usable local snapshot for --skip-fetch; 3 an
interrupted reparse_offline run; 4 the read was refused or stopped and the outputs were rebuilt
from the last good snapshot. Any other error (a coding error, Playwright not installed) still
stops the run with a traceback.

Run: python3 scrapers/parse_wa_enforcement.py [--skip-fetch] [--force] [--accept-shrink]
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers.common import (
    EXIT_KEPT_LAST_GOOD,
    PROJECT_ROOT,
    RAW_DIR,
    USER_AGENT,
    assign_record_ids,
    ensure_person_names,
    list_snapshots,
    log,
    newest_usable,
    normalise_pr,
    normalise_se,
    note_withheld_subject,
    printed_fingerprint,
    refuse_if_reparse_incomplete,
    shrink_problem,
    skipped_snapshots,
    utc_now,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
)
from scrapers.profile_providers import classify_entity_form, name_is_withheld

INDIVIDUAL_NOTE = "subject is an individual; name withheld"
_PERSON_ROLE = re.compile(
    r"\b(?:director|secretary|nominee|owner|proprietor|manager|supervisor|educator)\s+(?:of|for)\b",
    re.IGNORECASE,
)
SOURCE = "wa-enforcement"
JURISDICTION = "WA"
INDEX_URL = "https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions"
CASPIO_DIRECT_URL = "https://c0hcb777.caspio.com/dp/fca3a000e3e8111533de4a83871a"
OUTPUT_NAME = "wa-enforcement-actions"
SCHEMA_PATH = PROJECT_ROOT / "data" / "schemas" / "enforcement-action.schema.json"

COLUMNS = [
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


def map_wa_action_type(raw: str) -> tuple[str, str | None]:
    low = raw.lower().strip()
    if "compliance notice" in low:
        return "compliance_notice", None
    if re.search(r"\bstate administrative tribunal\b", low):
        return "tribunal_proceedings", None
    if "compliance direction" in low:
        return "compliance_direction", None
    if "prosecution" in low:
        return "prosecution", None
    if "emergency action" in low:
        return "emergency_action_notice", None
    if "cancellation" in low:
        return "approval_cancelled", None
    if "suspension" in low:
        return "approval_suspended", None
    if "condition" in low:
        return "condition_imposed", None
    if "enforceable undertaking" in low:
        return "enforceable_undertaking", None
    if "prohibition" in low:
        return "prohibition_notice", None
    return "other", None


def parse_wa_date(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    # e.g. 16/09/2013 or 2013-09-16
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text.strip())
    if m:
        day, month, year = m.groups()
        try:
            return f"{year}-{int(month):02d}-{int(day):02d}"
        except ValueError:
            return None
    m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", text.strip())
    if m_iso:
        return m_iso.group(0)
    return None


# Zero-width space, non-joiner, joiner and byte order mark, printed inside some register cells.
_ZERO_WIDTH = re.compile("[" + "".join(map(chr, (0x200B, 0x200C, 0x200D, 0xFEFF))) + "]")
# Between the letters and the digits of a printed number: a hyphen, a longer dash, a colon, spaces.
_KEY_GAP = "[-:\\s" + "".join(chr(c) for c in range(0x2010, 0x2016)) + "]*"
_SE_TOKEN = re.compile(rf"\bSE{_KEY_GAP}\d+\b\.?", re.IGNORECASE)
# Some provider cells carry the service number instead of, or as well as, the provider number.
_PROVIDER_CELL_KEY = re.compile(rf"\b(?:PR|SE){_KEY_GAP}\d+\b\.?", re.IGNORECASE)
_BARE_NUMBER = re.compile(r"\((\d{4,8})\)")
_EDUCATOR = re.compile(r"\beducator\b", re.IGNORECASE)
_STREET_TYPES = (
    "Road|Rd|Street|St|Avenue|Ave|Av|Drive|Dr|Way|Place|Pl|Crescent|Cres|Court|Ct|Parade|Pde|"
    "Highway|Hwy|Terrace|Tce|Boulevard|Blvd|Lane|Ln|Close|Circle|Loop|Grove|Mews|Rise|Square|"
    "Esplanade|Promenade|Circuit|Cct|Bend|Retreat|Entrance|Link|Vista|Gardens|Approach|Glade"
)
# A street number (optionally after Unit, Shop, Lot or Suite) followed by up to three words and
# a street type, e.g. '116 West Parade' or 'Unit 3, 12-14 Smith St'.
_STREET_ADDRESS = re.compile(
    r"(?:\b(?:Unit|Shop|Lot|Suite)\s+\d+[A-Za-z]?\s*[,/]?\s*)?"
    r"\b\d+[A-Za-z]?(?:\s*[-/]\s*\d+[A-Za-z]?)?\s+(?:[A-Za-z'.]+\s+){0,3}"
    rf"(?:{_STREET_TYPES})\b\.?",
    re.IGNORECASE,
)


def _clean_cell(raw_text: str) -> str:
    return re.sub(r"\s+", " ", _ZERO_WIDTH.sub("", raw_text)).strip()


def _printed_key(cell: str, prefix: str, norm: str | None, label: str) -> tuple[str | None, str]:
    """(the approval number as the register printed it, a note when it is not printed with
    eight digits). The normalised number pads a short one with zeros, drops extra leading zeros
    and is null when more than eight digits remain, so the printed text is kept beside it."""
    m = re.search(rf"\b{prefix}{_KEY_GAP}\d+", _clean_cell(cell), re.IGNORECASE)
    if not m:
        return None, ""
    raw, digits = m.group(0), len(re.sub(r"\D", "", m.group(0)))
    if norm is None:
        return raw, f"{label} approval number unparsable ({raw!r}); set to null"
    if digits != 8:
        return raw, f"{label} approval number printed with {digits} digits, not eight"
    return raw, ""


def _split_at_key(text: str, token: re.Pattern) -> tuple[str, str]:
    """(name, after) around the first unbracketed key. A key printed first leaves the name after it."""
    m = token.search(text)
    if not m:
        return text, ""
    before = text[: m.start()].strip(" ,-")
    after = text[m.end() :].strip(" ,-.")
    return (before, after) if before else (after, "")


def extract_provider_info(
    raw_text: str | None,
) -> tuple[str | None, str | None, str | None, list[str]]:
    """Extract (provider_name, pr_norm, cs_norm, notes) from 'Provider (provider number)' cell.

    A provider key printed without brackets is removed from the name. Text printed after it (a
    postal address, or the name printed twice) is removed too, and a note says so without copying
    the text. A name is withheld if either the printed or the cleaned text reads as a person.
    """
    if not raw_text or not raw_text.strip():
        return None, None, None, []

    clean_text = _clean_cell(raw_text)
    # Strip label prefix if present: "Provider (provider number): ..."
    if ":" in clean_text and clean_text.lower().startswith("provider"):
        clean_text = clean_text.split(":", 1)[1].strip()

    notes: list[str] = []
    pr_norm: str | None = None
    cs_norm: str | None = None

    # Check for PR number: e.g. (PR-00007392), (PR 00007412), (PR: 00007040)
    pr_match = re.search(rf"\bPR{_KEY_GAP}(\d+)\b", clean_text, re.IGNORECASE)
    if pr_match:
        pr_norm = normalise_pr(f"PR-{pr_match.group(1)}")

    # Check for CS number: e.g. (CS-00051586) Certified Supervisor
    cs_match = re.search(r"\bCS[-:\s]*(\d+)\b", clean_text, re.IGNORECASE)
    if cs_match:
        cs_norm = f"CS-{cs_match.group(1).zfill(8)}"
        notes.append(f"certified_supervisor: {cs_norm}")

    # Remove parenthesized numbers from name
    printed = re.sub(r"\((?:PR|CS)[^)]*\)", "", clean_text, flags=re.IGNORECASE).strip()
    printed = re.sub(r"\s+", " ", printed).strip(" ,-")
    name_part, after_key = _split_at_key(printed, _PROVIDER_CELL_KEY)
    if after_key:
        notes.append("text printed after the provider number removed from the provider name")
    if _SE_TOKEN.search(printed) and not _SE_TOKEN.search(name_part):
        notes.append(
            "service number printed in the provider cell removed from the provider name; "
            "not used as a key"
        )

    prov_name: str | None = name_part if name_part else None

    # Privacy check: withhold individuals, including a person named with a role
    # ("<person>, director of <company>", "<person> (Family Day Care Educator)"). Both the
    # printed and the cleaned text are tested, so cleaning can only ever withhold more.
    if prov_name:
        candidates = [t for t in (printed, prov_name) if t]
        if (
            cs_norm is not None
            or any(classify_entity_form(t) == "likely_individual" for t in candidates)
            # Shared fail-closed rule: a name is kept only when it is positively an organisation.
            or any(name_is_withheld(t) for t in candidates)
            or any(_PERSON_ROLE.search(t) or _EDUCATOR.search(t) for t in candidates)
        ):
            prov_name = None
            notes.append(INDIVIDUAL_NOTE)

    return prov_name, pr_norm, cs_norm, notes


def extract_service_details(raw_text: str | None) -> dict:
    """Split a 'Service name' cell into name, key, address, suburb and notes.

    The register often prints '<name> SE-<number> <address>' or '<name> <street address>' in one
    cell. A key printed without brackets ends the name and what follows it is address text; a
    street address (number, words, street type) is moved from the name to the address; an
    unlabelled number in brackets is removed and never used as a key. legacy_name is the name as
    read before this cleaning (text before the first comma) and still feeds record_id. suburb is
    derived only from the comma-separated address, exactly as before.
    """
    empty = {
        "service_name": None,
        "service_approval_number": None,
        "address": None,
        "suburb": None,
        "legacy_name": None,
        "notes": [],
    }
    if not raw_text or not raw_text.strip():
        return empty

    def without_label_and_bracketed_key(text: str) -> str:
        if ":" in text and text.lower().startswith("service"):
            text = text.split(":", 1)[1].strip()
        # e.g. "Melville Day Care Centre, 39 Rome Road, Melville WA 6158"
        # or "Tiny Beez Education and Care Centre Claremont (SE-00012493), 2 Alfred Road Claremont WA"
        text = re.sub(r"\(SE[^)]*\)", "", text, flags=re.IGNORECASE).strip()
        return re.sub(r"\s+", " ", text)

    clean_text = _clean_cell(raw_text)
    se_norm: str | None = None
    se_match = re.search(rf"\bSE{_KEY_GAP}(\d+)\b", clean_text, re.IGNORECASE)
    if se_match:
        se_norm = normalise_se(f"SE-{se_match.group(1)}")
    text_no_se = without_label_and_bracketed_key(clean_text)

    # The legacy reading (raw text, zero-width characters kept) feeds record_id and suburb only.
    legacy_text = without_label_and_bracketed_key(raw_text.strip())
    legacy_parts = [p.strip() for p in legacy_text.split(",") if p.strip()]
    if not legacy_parts or not text_no_se:
        return {**empty, "service_approval_number": se_norm}
    legacy_name = legacy_parts[0]
    suburb: str | None = None
    if len(legacy_parts) > 1:
        legacy_address = ", ".join(legacy_parts[1:])
        # Try to extract suburb from end of address (before WA and postcode)
        m_sub = re.search(r",?\s*([A-Za-z\s]+)\s+(?:WA\s*)?(?:\d{4})?$", legacy_address)
        if m_sub and len(m_sub.group(1).strip().split()) <= 3:
            suburb = m_sub.group(1).strip().upper()

    notes: list[str] = []
    head, after_key = _split_at_key(text_no_se, _SE_TOKEN)
    for number in _BARE_NUMBER.findall(head):
        notes.append(
            f"unlabelled number '{number}' removed from the service name; not used as a key"
        )
    head = re.sub(r"\s+", " ", _BARE_NUMBER.sub("", head)).strip()

    parts = [p.strip() for p in head.split(",") if p.strip()]
    srv_name = parts[0] if parts else ""
    address_parts = parts[1:]
    street = _STREET_ADDRESS.search(srv_name)
    if street and street.start() > 0:
        address_parts.insert(0, srv_name[street.start() :].strip())
        srv_name = re.sub(r"\s+at$", "", srv_name[: street.start()].strip(" ,-"), flags=re.I)
    if after_key:
        address_parts.append(after_key)
    if srv_name != legacy_name and (after_key or street):
        notes.append("address or key text separated from the service name")

    return {
        "service_name": srv_name or None,
        "service_approval_number": se_norm,
        "address": ", ".join(address_parts) or None,
        "suburb": suburb,
        "legacy_name": legacy_name,
        "notes": notes,
    }


def extract_service_info(
    raw_text: str | None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Extract (service_name, se_norm, address, suburb) from 'Service name' cell."""
    d = extract_service_details(raw_text)
    return d["service_name"], d["service_approval_number"], d["address"], d["suburb"]


def _get_field(raw_texts: list[str], label: str, default_idx: int) -> str:
    for txt in raw_texts:
        if txt.lower().startswith(label.lower() + ":"):
            return txt.split(":", 1)[1].strip()
    if default_idx < len(raw_texts):
        t = raw_texts[default_idx]
        if ":" in t:
            return t.split(":", 1)[1].strip()
        return t
    return ""


# The labelled cells of a result row, in the order the register prints them. Every row of every
# snapshot in data/raw/wa-enforcement/ has these six cells, each starting with its label.
# parse_wa_html_table reads a cell by its label, and by its position only when the label is missing.
ROW_LABELS = (
    "Year of action",
    "Date of action",
    "Provider (provider number)",
    "Service name",
    "Compliance action type",
    "Post code",
)


def _printed_rows(table) -> tuple[int, list[list[str]]]:
    """(rows the results table prints, the printed cells of each row parse_wa_html_table makes a
    record of). A printed row is a <tr> with a <td>. The parser skips a row with fewer than five
    cells, or with no action type, provider or service. Reads only: it notes no name in memory,
    so page_problem counts rows with it and always agrees with the parser."""
    printed = 0
    readable: list[list[str]] = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        printed += 1
        if len(tds) < 5:
            continue
        raw_texts = [td.get_text(separator=" ", strip=True) for td in tds]
        if (
            _get_field(raw_texts, "Compliance action type", 4)
            or _get_field(raw_texts, "Provider (provider number)", 2)
            or _get_field(raw_texts, "Service name", 3)
        ):
            readable.append(raw_texts)
    return printed, readable


def parse_wa_html_table(html_content: str, source_snapshot: str, captured_at: str) -> list[dict]:
    soup = BeautifulSoup(html_content, "html.parser")
    table = soup.find("table", class_="cbResultSetTable")
    if not table:
        return []

    rows = []
    for raw_texts in _printed_rows(table)[1]:
        year_raw = _get_field(raw_texts, "Year of action", 0)
        date_raw = _get_field(raw_texts, "Date of action", 1)
        prov_raw = _get_field(raw_texts, "Provider (provider number)", 2)
        srv_raw = _get_field(raw_texts, "Service name", 3)
        action_raw = _get_field(raw_texts, "Compliance action type", 4)
        postcode_raw = _get_field(raw_texts, "Post code", 5) if len(raw_texts) > 5 else ""

        date_iso = parse_wa_date(date_raw)
        action_type, type_note = map_wa_action_type(action_raw)

        prov_name, pr_norm, cs_norm, prov_notes = extract_provider_info(prov_raw)
        srv = extract_service_details(srv_raw)
        srv_name, se_norm = srv["service_name"], srv["service_approval_number"]
        address, suburb = srv["address"], srv["suburb"]

        notes = list(prov_notes) + srv["notes"]
        if type_note:
            notes.append(type_note)
        se_raw, se_note = _printed_key(srv_raw, "SE", se_norm, "service")
        pr_raw, pr_note = _printed_key(prov_raw, "PR", pr_norm, "provider")
        notes += [n for n in (se_note, pr_note) if n]

        postcode: str | None = None
        if postcode_raw:
            m_pc = re.search(r"\b(\d{4})\b", postcode_raw)
            if m_pc:
                postcode = m_pc.group(1)

        row = {
            "record_id": None,  # set below from non-name facts (assign_record_ids)
            # In-memory only, never written: the printed row, to spot a repeated row.
            "_fingerprint": printed_fingerprint(*raw_texts),
            "jurisdiction": JURISDICTION,
            "source_register": INDEX_URL,
            "source_document": INDEX_URL,
            "source_snapshot": source_snapshot,
            "captured_at": captured_at,
            "service_approval_number": se_norm,
            "service_approval_number_raw": se_raw,
            "provider_approval_number": pr_norm,
            "provider_approval_number_raw": pr_raw,
            "service_name": srv_name,
            "provider_name": prov_name,
            "address": address,
            "suburb": suburb,
            "state": "WA",
            "postcode": postcode,
            "action_type": action_type,
            "action_type_raw": action_raw if action_raw else "unspecified",
            "reason": None,
            "legal_references": [],
            "date_issued": date_iso,
            "date_issued_raw": date_raw if date_raw else None,
            "period_label": f"WA ECRU {year_raw}" if year_raw else "WA ECRU",
            "notes": "; ".join(notes) if notes else None,
        }
        if INDIVIDUAL_NOTE in prov_notes:
            # Rule 2: the subject may be an individual, so every free-text field (including the
            # street address, which can be a family day care educator's home) is withheld whole.
            withhold_free_text(row, (INDIVIDUAL_NOTE,))
            note_withheld_subject(prov_raw)  # in-memory name set, never written
        rows.append(row)

    assign_record_ids(rows)
    # After the ids: the id never depends on what the prose or URL rule withholds.
    withhold_prose_naming_people(rows)  # shared prose rule, every row
    return rows


PAGE_SIZE = 15  # rows the register returns per search
RETRY_PAUSES_MS = (0, 10_000, 30_000, 60_000)  # extra wait before each attempt at one search
FIRST_YEAR = 2010  # earlier than the register's first action (2013)
_RECORDS = re.compile(r"Records\s+[\d,]+\s*-\s*[\d,]+\s+of\s+([\d,]+)")
_RECORD_RANGE = re.compile(r"Records\s+([\d,]+)\s*-\s*([\d,]+)\s+of\s+([\d,]+)")
_POSTCODE = re.compile(r"Post code:\s*(\d{4})")
_FORM_FIELD = re.compile(r'name="([^"]+)"\r\n\r\n(.*?)\r\n------', re.S)
# Search fields a visitor can fill in on the form.
YEAR_FIELD, TYPE_FIELD, POSTCODE_FIELD = "Value1_1", "Value4_1", "Value5_1"


class IncompleteRegister(RuntimeError):
    """The slices read do not add up to the total the register reports."""


def _html_parts(obj) -> list[str]:
    """Every string in a search response that holds HTML. The results sit in a nested
    `reportSettings.responseText`; the top-level one is the search form."""
    if isinstance(obj, str):
        return [obj] if "<" in obj else []
    if isinstance(obj, dict):
        return [part for v in obj.values() for part in _html_parts(v)]
    if isinstance(obj, list):
        return [part for v in obj for part in _html_parts(v)]
    return []


def parse_search_response(text: str) -> tuple[int, list[str]]:
    """(total the register reports for this search, the result rows as HTML) from one search
    response. A search with no results gives (0, []). Raises IncompleteRegister when the
    response is not one this parser understands, so a changed format is never read as empty."""
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise IncompleteRegister("WA ECRU: search response is not JSON") from exc
    if not isinstance(payload, dict) or "responseText" not in payload:
        raise IncompleteRegister("WA ECRU: search response has no responseText")
    soup = BeautifulSoup("\n".join(_html_parts(payload)), "html.parser")
    table = soup.find("table", class_="cbResultSetTable")
    rows = [str(tr) for tr in table.find_all("tr") if tr.find_all("td")] if table else []
    m = _RECORDS.search(soup.get_text(" "))
    if m:
        return int(m.group(1).replace(",", "")), rows
    if rows:
        raise IncompleteRegister("WA ECRU: result rows without a reported total")
    return 0, []


PROVIDER_FIELD, SERVICE_FIELD = "Value2_1", "Value3_1"
_DIGITS = re.compile(r"\d{5,}")


def _row_fields(row_html: str) -> dict[str, str]:
    """Year, postcode, provider and service text of one result row."""
    tds = BeautifulSoup(row_html, "html.parser").find_all("td")
    texts = [td.get_text(separator=" ", strip=True) for td in tds]
    return {
        "year": _get_field(texts, "Year of action", 0),
        "provider": _get_field(texts, "Provider (provider number)", 2),
        "service": _get_field(texts, "Service name", 3),
        "type": _get_field(texts, "Compliance action type", 4),
        "postcode": _get_field(texts, "Post code", 5) if len(texts) > 5 else "",
    }


def _row_key(row_html: str) -> str:
    return " ".join(BeautifulSoup(row_html, "html.parser").get_text(" ").split())


class Hints:
    """Where the last complete snapshot found each year's rows. Hints only order the searches;
    every result is still checked against the totals the register reports."""

    def __init__(self) -> None:
        self.postcodes_by_year: dict[str, list[str]] = {}
        self.no_postcode: dict[str, list[tuple[str, str]]] = {}  # year -> (field, number)
        self.all_postcodes: list[str] = []
        self.other_types: list[str] = []  # action types as printed last time

    def postcode_order(self, year: str) -> tuple[list[str], list[str]]:
        """(postcodes that held this year's rows last time, every other candidate)."""
        first = self.postcodes_by_year.get(year, [])
        return first, [pc for pc in self.all_postcodes if pc not in set(first)]


def load_hints(snapshot: Path | None) -> Hints:
    """Search hints from `snapshot`, the newest usable snapshot (select_snapshot: the same choice
    --skip-fetch parses), and candidate postcodes from the latest ACECQA register. With no usable
    snapshot the hints hold the ACECQA postcodes only. A short or bad newest file must never feed
    the hints: rows that print no postcode would become unreachable and every later read refused."""
    hints = Hints()
    seen: dict[str, None] = {}
    if snapshot is not None:
        soup = BeautifulSoup(snapshot.read_text(encoding="utf-8"), "html.parser")
        for tr in soup.find_all("tr"):
            if not tr.find_all("td"):
                continue
            f = _row_fields(str(tr))
            if f["type"] and f["type"] not in hints.other_types:
                hints.other_types.append(f["type"])
            if re.fullmatch(r"\d{4}", f["postcode"]):
                by_year = hints.postcodes_by_year.setdefault(f["year"], [])
                if f["postcode"] not in by_year:
                    by_year.append(f["postcode"])
                seen.setdefault(f["postcode"])
            else:
                # A row with no postcode is found again by a number printed in it, or failing
                # that by its service or provider text (held in memory only).
                found = None
                for field, text in ((PROVIDER_FIELD, f["provider"]), (SERVICE_FIELD, f["service"])):
                    m = _DIGITS.search(text)
                    if m:
                        found = (field, m.group(0))
                        break
                if not found:
                    for field, text in (
                        (SERVICE_FIELD, f["service"]),
                        (PROVIDER_FIELD, f["provider"]),
                    ):
                        if text.strip():
                            found = (field, text.strip()[:60])
                            break
                if found:
                    hints.no_postcode.setdefault(f["year"], []).append(found)
    registers = [
        p for p in list_snapshots("acecqa-services", base_dir=RAW_DIR) if p.name.endswith(".csv.gz")
    ]
    if registers:
        import csv
        import gzip
        import io

        with gzip.open(registers[-1]) as fh:
            for row in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):
                if row.get("State") == "WA" and (row.get("Postcode") or "").strip():
                    seen.setdefault(row["Postcode"].strip().zfill(4))
    hints.all_postcodes = list(seen)
    return hints


async def collect_register(search, action_types: list[str], hints: Hints, last_year: int):
    """Read the whole register through its search form, in slices small enough to come back in
    one response, and check every level against the totals the register reports.

    The register's own "next page" link stopped working in December 2026 (it returns the empty
    search form), so pages cannot be walked. Instead there is one search per year, and a year
    with more rows than one response holds is read in this order until its total is reached:
      A. by postcode, for the postcodes that held that year's rows in the last snapshot;
      B. rows that print no postcode, found by a number printed in them last time;
      C. by action type, which also finds new rows where a type is small enough;
      D. by every other candidate postcode.
    Only the fields a visitor can fill in are used. `search(fields)` returns (reported total,
    rows). Raises IncompleteRegister when a year or the whole register does not add up, so
    nothing partial is ever returned.
    """
    grand_total, _ = await search({})
    if grand_total == 0:
        # The register has held hundreds of actions since 2013: an empty answer is a fault.
        raise IncompleteRegister("WA ECRU: the register reports no rows at all")
    rows: list[str] = []
    for year in range(FIRST_YEAR, last_year + 1):
        y = str(year)
        total, got = await search({YEAR_FIELD: y})
        if total <= PAGE_SIZE:
            if len(got) != total:
                raise IncompleteRegister(f"{y}: {len(got)} rows returned, {total} reported")
            rows += got
            continue
        rows += await _read_year(search, action_types, hints, y, total)
        log.info("WA %s: all %d rows read", y, total)
    if len(rows) != grand_total:
        raise IncompleteRegister(
            f"years give {len(rows)} of {grand_total} rows; a row may carry no year"
        )
    return rows, grand_total


async def _read_year(search, action_types: list[str], hints: Hints, y: str, total: int):
    """Every row of one year that is too large for a single response (steps A to D)."""
    year_rows: list[str] = []
    have: dict[str, int] = {}

    def add_unseen(part: list[str]) -> None:
        """Add rows of a complete result set that are not already held (rows can repeat)."""
        counts: dict[str, int] = {}
        for r in part:
            k = _row_key(r)
            counts[k] = counts.get(k, 0) + 1
            if counts[k] > have.get(k, 0):
                have[k] = counts[k]
                year_rows.append(r)

    async def by_postcode(pc: str) -> None:
        n, part = await search({YEAR_FIELD: y, POSTCODE_FIELD: pc})
        if n > PAGE_SIZE:
            # Too many for one response. Every answer below is a subset of this slice's rows,
            # so their union can only be short, never wrong; it is accepted when it reaches n.
            # Types the register has printed that are not in its drop-down are tried as well.
            found: dict[str, list[str]] = {}

            def merge(rows_in: list[str]) -> None:
                counts: dict[str, list[str]] = {}
                for r in rows_in:
                    counts.setdefault(_row_key(r), []).append(r)
                for k, same in counts.items():
                    if len(same) > len(found.get(k, [])):
                        found[k] = same

            merge(part)
            for kind in dict.fromkeys([*action_types, *hints.other_types]):
                if sum(len(v) for v in found.values()) >= n:
                    break
                _, sub = await search({YEAR_FIELD: y, POSTCODE_FIELD: pc, TYPE_FIELD: kind})
                merge(sub)
            part = [r for same in found.values() for r in same]
            if len(part) != n:
                raise IncompleteRegister(f"{y} {pc}: {len(part)} of {n} rows found")
        elif len(part) != n:
            raise IncompleteRegister(f"{y} {pc}: {len(part)} rows returned, {n} reported")
        add_unseen(part)

    first, rest = hints.postcode_order(y)
    for pc in first:  # A
        if len(year_rows) >= total:
            break
        await by_postcode(pc)
    for field, text in hints.no_postcode.get(y, []):  # B
        if len(year_rows) >= total:
            break
        n, part = await search({YEAR_FIELD: y, field: text})
        if n <= PAGE_SIZE and len(part) == n:
            add_unseen(part)
    if len(year_rows) < total:  # C
        for kind in action_types:
            n, part = await search({YEAR_FIELD: y, TYPE_FIELD: kind})
            if n <= PAGE_SIZE and len(part) == n:
                add_unseen(part)
    for pc in rest:  # D
        if len(year_rows) >= total:
            break
        await by_postcode(pc)
    if len(year_rows) != total:
        raise IncompleteRegister(
            f"{y}: {len(year_rows)} of {total} rows found; a new row may print no postcode"
        )
    return year_rows


ASSEMBLED_TITLE = "WA ECRU All Enforcement Actions"


def assemble_register_html(rows: list[str]) -> str:
    """The snapshot of one complete read: every result row the register reported, in one results
    table. page_problem checks a snapshot against this layout."""
    return (
        f"<!DOCTYPE html><html><head><title>{ASSEMBLED_TITLE}</title></head>"
        f'<body><table class="cbResultSetTable">{"".join(rows)}</table></body></html>'
    )


@dataclass(frozen=True)
class RegisterRead:
    """One complete read of the register through its search form, held in memory until checked."""

    html: str  # assemble_register_html of every row read
    total: int  # the total the register reported for the unfiltered search
    status: int = 200  # every search answered HTTP 200: any other answer is refused while reading
    final_url: str = CASPIO_DIRECT_URL  # where the rows were read from


class SearchAnswers:
    """What the register last answered to a search: its HTTP status, final URL (without query or
    fragment), and the size and sha256 of its text as UTF-8. Never the text, which can name
    individuals. When a read fails part way, main logs these in the refusal line so that it says
    what the register was serving; they stay None while no search has been answered."""

    def __init__(self) -> None:
        self.answered = 0
        self.status: int | None = None
        self.final_url: str | None = None
        self.bytes: int | None = None
        self.sha256: str | None = None

    def record(self, status: int, final_url: str, text: str) -> None:
        data = text.encode("utf-8")
        self.answered += 1
        self.status = status
        self.final_url = urlsplit(final_url)._replace(query="", fragment="").geturl()
        self.bytes = len(data)
        self.sha256 = hashlib.sha256(data).hexdigest()


async def search_with_retries(
    values: dict[str, str], *, post, reopen, wait, answers: SearchAnswers
) -> tuple[int, list[str]]:
    """One search of the register: (the total it reports, the result rows as HTML).

    `post(values)` sends the search form with `values` over its own fields and returns (HTTP
    status, final URL, answer text); `reopen()` loads a fresh page and session; `wait(ms)` pauses.
    Every answer is recorded in `answers`. Up to len(RETRY_PAUSES_MS) attempts; raises
    IncompleteRegister when every attempt fails, so an answer that is not the register's (a bot
    check, an error page, a non-200 status) is never read as an empty result."""
    last: Exception | None = None
    for attempt, pause in enumerate(RETRY_PAUSES_MS):
        await wait(1500 + pause)  # at least 1.5 s between requests
        try:
            if attempt:
                await reopen()  # a fresh page and session before trying again
            status, final_url, text = await post(values)
            answers.record(status, final_url, text)
            if status != 200:
                raise IncompleteRegister(f"WA ECRU: search answered HTTP {status}")
            return parse_search_response(text)
        except Exception as exc:  # the register hiccups: retry, then give up loudly
            last = exc
            log.warning("WA search failed (attempt %d): %r", attempt + 1, str(exc)[:160])
    raise IncompleteRegister(f"WA ECRU: search failed after retries: {last}") from last


async def read_register(search, action_types: list[str], hints_from: Path | None) -> RegisterRead:
    """The whole register read through `search` (search_with_retries on the live form) and checked
    against every total it reports (collect_register), held in memory: nothing is written here.
    `hints_from` is the newest usable snapshot (select_snapshot), whose rows order the searches.
    Raises IncompleteRegister when the register cannot be read in full."""
    rows, total = await collect_register(
        search, action_types, load_hints(hints_from), utc_now().year
    )
    log.info("WA ECRU: collected all %d rows the register reports", total)
    return RegisterRead(html=assemble_register_html(rows), total=total)


async def fetch_all_wa_playwright(hints_from: Path | None, answers: SearchAnswers) -> RegisterRead:
    """Read the whole register (about 500 searches) into memory through a headless browser;
    nothing is written here. Each answer is recorded in `answers` (search_with_retries). Raises
    IncompleteRegister, or a Playwright error (a page that never loads), when it cannot."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        # CHROMIUM_EXECUTABLE points at a preinstalled browser when Playwright's own download is
        # absent or a different version (cloud sessions, CI).
        exe = os.environ.get("CHROMIUM_EXECUTABLE") or None
        browser = await p.chromium.launch(headless=True, executable_path=exe)
        # Identify the project honestly even through a real browser engine.
        page = await browser.new_page(user_agent=USER_AGENT)
        posts: list[str] = []
        page.on(
            "request",
            lambda r: (
                posts.append(r.post_data or "")
                if r.method == "POST" and "checkcookieaccepted" not in r.url
                else None
            ),
        )

        state: dict = {"form": [], "types": []}

        async def open_form() -> None:
            """Load the search page and capture the form's own submission, so that it can be
            replayed with different search values."""
            posts.clear()
            log.info("navigating to WA ECRU Caspio application: %s", CASPIO_DIRECT_URL)
            await page.goto(CASPIO_DIRECT_URL, wait_until="networkidle")
            state["types"] = await page.evaluate(
                "(name) => [...document.querySelectorAll(`select[name=${name}] option`)]"
                ".map(o => o.value).filter(v => v)",
                TYPE_FIELD,
            )
            search_btn = page.locator("input.cbSearchButton").first
            await search_btn.wait_for(timeout=15000)
            await search_btn.click()
            await page.wait_for_selector("table.cbResultSetTable", timeout=20000)
            state["form"] = [list(f) for f in _FORM_FIELD.findall(posts[-1] if posts else "")]
            if not any(k == YEAR_FIELD for k, _ in state["form"]):
                raise IncompleteRegister("WA ECRU: the search form's fields were not captured")

        await open_form()
        action_types = list(state["types"])

        async def post(values: dict[str, str]) -> tuple[int, str, str]:
            """Replay the form's own submission with `values`: (HTTP status, final URL, text)."""
            status, final_url, text = await page.evaluate(
                """async ([url, fields]) => {
                    const fd = new FormData();
                    for (const [k, v] of fields) fd.append(k, v);
                    const r = await fetch(url + '?rnd=' + Date.now(),
                        {method: 'POST', body: fd, credentials: 'include'});
                    return [r.status, r.url, await r.text()];
                }""",
                [CASPIO_DIRECT_URL, [[k, values.get(k, v)] for k, v in state["form"]]],
            )
            return status, final_url, text

        async def search(values: dict[str, str]) -> tuple[int, list[str]]:
            return await search_with_retries(
                values, post=post, reopen=open_form, wait=page.wait_for_timeout, answers=answers
            )

        try:
            return await read_register(search, action_types, hints_from)
        finally:
            await browser.close()


# ---------------------------------------------------------------------------
# Snapshot safety: which reads may become the usable snapshot (scrapers/common.py)
# ---------------------------------------------------------------------------

# Raw snapshots are immutable, so a snapshot known to be incomplete is excluded here rather than
# deleted. Each entry names the file and why it must not be parsed. Both were written before reads
# were checked, and the checks below now refuse each of them on their own (no rows; 15 rows
# against 931), so the list is kept as a record and should not need to grow.
INCOMPLETE_SNAPSHOTS = {
    "2026-12-09T1816Z.html": "pagination failed after the Caspio markup changed: 15 of 946 rows",
    "2026-12-10T0134Z.html": "search responses were misread as empty: 0 of 946 rows",
}

# Markers, verified on every snapshot in data/raw/wa-enforcement/ (2026-10-29T0842Z,
# 2026-12-09T1816Z, 2026-12-10T0134Z and 2026-12-10T0322Z). A snapshot is the table this collector
# assembles from the register's search answers (assemble_register_html): the <title>
# ASSEMBLED_TITLE, one results table (class cbResultSetTable) holding result rows only, and the
# closing </html> at the end. Every row of the two complete snapshots (931 and 946 rows) has the
# six labelled cells of ROW_LABELS, and parse_wa_html_table makes a record of every row. Rows are
# required: the whole register is never empty (hundreds of actions since 2013, and collect_register
# refuses an empty register). A single search slice can be empty (no action in 2014), but a slice
# is never a snapshot.
UNIT = "register"  # the register is read as one assembled table: one unit

# Why a snapshot or a read is not used: fixed phrases (with counts at most), never page text, which
# can name individuals. A file that is not the assembled register table at all ...
NOT_REGISTER_PAGE = "not the register page: no assembled register title"
NO_RESULTS_TABLE = "not the register page: no results table"
# ... is told apart from the register's table when it ends early or the parser cannot read it.
CUT_SHORT = "register page cut short: no closing html tag"
NO_ROWS = "register page the parser cannot read: no rows"
LABELS_MISSING = (
    "register page the parser cannot read: a row without the six labelled cells it reads"
)
# A snapshot is used only with a sidecar recording when it was captured: captured_at is read from
# it and never invented (a sidecar can be missing when a write was interrupted).
SIDECAR_MISSING = "snapshot sidecar missing"
SIDECAR_UNREADABLE = "snapshot sidecar could not be read"
NO_CAPTURE_TIME = "snapshot sidecar has no capture time"
NOT_AVAILABLE = "n/a"  # in the refusal line, for a read that failed before any answer
# The register's rows are served by the Caspio host, not by wa.gov.au. On 2026-12-10 that host's
# robots.txt was `User-agent: *` / `Disallow: /`. The project honours robots.txt
# (.claude/rules/data-pipeline.md), and the browser does not pass through common.fetch, so the
# collector asks before it starts one.
ROBOTS_DISALLOWS = "robots.txt on the register's data host disallows automated reading"
_CLOSING_HTML = re.compile(r"</html\s*>\s*\Z", re.IGNORECASE)


def _rows_skipped(skipped: int, printed: int) -> str:
    return f"register page the parser cannot read: {skipped} of {printed} rows skipped"


def _total_differs(rows: int, total: int) -> str:
    return f"rows differ from the register's total: {rows} read, {total} reported"


def _read_failed(exc: BaseException) -> str:
    return f"register read failed ({type(exc).__name__})"


def _judge_html(html: str) -> tuple[str | None, int]:
    """(page_problem's reason, the number of rows parse_wa_html_table reads). Reads only."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title is not None else ""
    if " ".join(title.split()) != ASSEMBLED_TITLE:
        return NOT_REGISTER_PAGE, 0
    if not _CLOSING_HTML.search(html):
        return CUT_SHORT, 0
    table = soup.find("table", class_="cbResultSetTable")
    if table is None:
        return NO_RESULTS_TABLE, 0
    printed, readable = _printed_rows(table)
    if printed == 0:
        return NO_ROWS, 0
    if len(readable) < printed:
        return _rows_skipped(printed - len(readable), printed), len(readable)
    labels = [label.lower() + ":" for label in ROW_LABELS]
    for cells in readable:
        lowered = [c.lower() for c in cells]
        if not all(any(c.startswith(label) for c in lowered) for label in labels):
            return LABELS_MISSING, len(readable)
    return None, len(readable)


def page_problem(html: str) -> str | None:
    """Why `html` cannot be used as a snapshot of the register, as a short fixed phrase, or None.

    'not the register page: ...' when the assembled register's title or its results table is
    missing. 'register page cut short: ...' when the document does not end with </html>. 'register
    page the parser cannot read: ...' when those markers are there but the table has no rows, has
    rows parse_wa_html_table skips, or has a row without the six labelled cells (the parser would
    read such a cell by its position, and could misread it without failing). Pure: it reads and
    judges, and never writes, logs or notes a name in memory."""
    return _judge_html(html)[0]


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
    sidecar is missing, cannot be read or records no capture time is never parsed: the rows'
    captured_at would otherwise be the time of the parse, a capture date that never happened."""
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


def candidate_snapshots() -> list[Path]:
    """Every WA snapshot on disk, oldest first. select_snapshot decides which may be parsed."""
    return [p for p in list_snapshots(SOURCE, base_dir=RAW_DIR) if p.suffix == ".html"]


class _Snapshots:
    """The snapshots on disk (oldest first), each judged read-only at most once per run."""

    def __init__(self, paths: list[Path]) -> None:
        self.paths = paths
        self._judged: dict[Path, tuple[str | None, int]] = {}

    def judge(self, path: Path) -> tuple[str | None, int]:
        """(why the snapshot is not valid, or None; its rows). Valid: not in INCOMPLETE_SNAPSHOTS,
        a readable sidecar with its capture time, no page_problem, and as many rows as the
        register total its sidecar records (recorded since reads are checked). The shrink check
        is apart (problem)."""
        if path not in self._judged:
            self._judged[path] = self._judge(path)
        return self._judged[path]

    @staticmethod
    def _judge(path: Path) -> tuple[str | None, int]:
        known = INCOMPLETE_SNAPSHOTS.get(path.name)
        if known is not None:
            return f"known incomplete snapshot: {known}", 0
        meta, sidecar_problem = _sidecar(path)
        if sidecar_problem is not None:
            return sidecar_problem, 0
        try:
            reason, rows = _judge_html(path.read_text(encoding="utf-8"))
        except Exception as exc:  # a file the parser cannot read is a problem, not a crash
            return f"could not be parsed ({type(exc).__name__})", 0
        total = meta.get("register_total")
        if reason is None and type(total) is int and rows != total:
            reason = _total_differs(rows, total)
        return reason, rows

    def previous_valid(self, path: Path) -> Path | None:
        """The next older valid snapshot: the base of the shrink check for `path`."""
        for older in reversed(self.paths[: self.paths.index(path)]):
            if self.judge(older)[0] is None:
                return older
        return None

    def problem(self, path: Path) -> str | None:
        """The selection check (pure): valid, and not below the shrink floor of the next older
        valid snapshot, unless its sidecar records "shrink_accepted": true."""
        reason, rows = self.judge(path)
        if reason is not None:
            return reason
        if _sidecar(path)[0].get("shrink_accepted") is True:
            return None
        previous = self.previous_valid(path)
        return None if previous is None else shrink_problem(rows, self.judge(previous)[1])

    def select(self) -> tuple[Path | None, list[dict[str, str]]]:
        """The newest usable snapshot (None when none is) and the newer ones skipped as unusable."""
        before = len(skipped_snapshots())
        chosen = newest_usable(self.paths, self.problem, source=SOURCE, unit=UNIT)
        skipped = [s for s in skipped_snapshots()[before:] if s["source"] == SOURCE]
        return chosen, skipped


def select_snapshot(
    candidates: list[Path] | None = None,
) -> tuple[Path | None, list[dict[str, str]]]:
    """The newest usable snapshot among `candidates` (default candidate_snapshots()) and the newer
    snapshots skipped as unusable, each logged as a warning by common.newest_usable."""
    return _Snapshots(candidate_snapshots() if candidates is None else candidates).select()


def _judge_read(
    read: RegisterRead, snapshots: _Snapshots, last_good: Path | None, *, accept_shrink: bool
) -> tuple[str | None, int, bool]:
    """(why the read is refused, or None; its rows; whether a shrink was accepted). Runs before
    anything is written: the rows are counted in memory and must equal the register's total."""
    try:
        reason, rows = _judge_html(read.html)
    except Exception as exc:  # a read the parser cannot handle is refused, not a crash
        return f"could not be parsed ({type(exc).__name__})", 0, False
    if reason is None and rows != read.total:
        reason = _total_differs(rows, read.total)
    if reason is not None:
        return reason, rows, False
    previous = None if last_good is None else snapshots.judge(last_good)[1]
    shrunk = shrink_problem(rows, previous)
    if shrunk is None:
        return None, rows, False
    if not accept_shrink:
        return shrunk, rows, False
    log.warning(
        "%s %s: %d rows against %d in the last good snapshot; archived (--accept-shrink)",
        SOURCE,
        UNIT,
        rows,
        previous,
    )
    return None, rows, True


IMPORT_READER = "none: pages saved from the register's website, imported from a folder"


def read_saved_pages(folder: Path) -> RegisterRead:
    """One read of the register from a folder of saved result pages (--import-dir).

    Each .html file in the folder is one page of the register's unfiltered results, saved from
    the website. Every page must hold the results table and report which records it shows and
    the register's total ("Records 16 - 30 of 948"); it must hold as many rows as it reports;
    all pages must report the same total; and together they must run from record 1 to the total
    with no gap and no overlap. Otherwise IncompleteRegister is raised with a fixed phrase
    (never page text). The rows of every page, in record order, are assembled as a fetched
    read is, so the same checks apply: the rows must equal the reported total (_judge_read).
    Nothing is fetched and nothing in the folder is changed."""
    pages = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".html", ".htm"))
    if not pages:
        raise IncompleteRegister("no saved pages in the import folder")
    read: list[tuple[int, int, list[str]]] = []  # first record, last record, the page's rows
    totals: set[int] = set()
    for page in pages:
        soup = BeautifulSoup(page.read_text(encoding="utf-8", errors="replace"), "html.parser")
        table = soup.find("table", class_="cbResultSetTable")
        reported = _RECORD_RANGE.search(soup.get_text(" "))
        if table is None or reported is None:
            raise IncompleteRegister("a saved page is not a page of the register's results")
        first, last, total = (int(g.replace(",", "")) for g in reported.groups())
        page_rows = [str(tr) for tr in table.find_all("tr") if tr.find_all("td")]
        if len(page_rows) != last - first + 1:
            raise IncompleteRegister("a saved page's rows differ from the records it reports")
        totals.add(total)
        read.append((first, last, page_rows))
    if len(totals) != 1:
        raise IncompleteRegister("the saved pages report different totals")
    total = totals.pop()
    # A page left out, or one saved twice in place of another, still adds up when rows repeat:
    # the pages must run from the first record to the last with no gap and no overlap.
    read.sort(key=lambda page: page[0])
    expected = 1
    for first, last, _ in read:
        if first != expected:
            raise IncompleteRegister("the saved pages have a gap or an overlap in their records")
        expected = last + 1
    if expected != total + 1:
        raise IncompleteRegister("the saved pages stop before the register's last record")
    rows = [row for _, _, page_rows in read for row in page_rows]
    return RegisterRead(
        html=assemble_register_html(rows), total=total, status=0, final_url=INDEX_URL
    )


def _row_counts(html: str) -> collections.Counter:
    table = BeautifulSoup(html, "html.parser").find("table", class_="cbResultSetTable")
    trs = table.find_all("tr") if table is not None else []
    return collections.Counter(_row_key(str(tr)) for tr in trs if tr.find_all("td"))


def rows_lost(
    read: RegisterRead, last_good: Path | None, *, accept_shrink: bool = False
) -> str | None:
    """Why saved pages are refused although their rows add up, or None. The register's paging has
    repeated some rows and left out others, and repeated rows still add up to the total. So the
    rows of the last good snapshot are looked for in the pages: when any row is printed more
    often than that snapshot printed it, or more than one in fifty of its rows is absent, the
    pages are refused (--accept-shrink archives them, after checking on the live
    register that the actions were really removed)."""
    if last_good is None:
        return None
    held = _row_counts(last_good.read_text(encoding="utf-8"))
    saved = _row_counts(read.html)
    # A page that prints another page's rows under its own record numbers adds up and keeps its
    # place: the repeats show as rows printed more often than the last good copy printed them
    # (a new row is expected once). The register does print some rows twice, and those are held
    # twice, so they pass.
    repeated = sum(n - max(held[key], 1) for key, n in saved.items() if n > max(held[key], 1))
    if repeated:
        return f"saved pages print {repeated} row(s) more often than the last good snapshot does"
    lost = sum((held - saved).values())
    if not accept_shrink and lost * 50 > sum(held.values()):
        return f"saved pages lack {lost} of the {sum(held.values())} rows of the last good snapshot"
    return None


def _archive(
    read: RegisterRead, rows: int, shrink_accepted: bool, import_folder: str | None = None
) -> Path:
    """Write a checked read to data/raw/wa-enforcement/<stamp>.html with its sidecar."""
    html_content = read.html
    stamp = common.utc_stamp()
    out_path = common._unique_path(RAW_DIR / SOURCE, stamp, "html")
    out_path.write_text(html_content, encoding="utf-8")

    # Write metadata sidecar
    meta = {
        "source": SOURCE,
        "url": INDEX_URL,
        "final_url": INDEX_URL,
        "status": 200,
        "fetched_at": utc_now().isoformat(),
        "content_type": "text/html;charset=utf-8",
        "last_modified": None,
        "etag": None,
        "bytes": len(html_content.encode("utf-8")),
        "sha256": hashlib.sha256(html_content.encode("utf-8")).hexdigest(),
        "user_agent": USER_AGENT,
        # Checked before writing: every row was read, as many as the register reported.
        "register_total": read.total,
        "rows_parsed": rows,
    }
    if shrink_accepted:
        meta["shrink_accepted"] = True
    if import_folder is not None:
        meta.update(
            {
                "status": 0,
                "user_agent": IMPORT_READER,
                "imported": True,
                "import_folder": import_folder,
            }
        )
    Path(f"{out_path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    log.info("snapshot %s (%d bytes)", out_path.relative_to(PROJECT_ROOT), len(html_content))
    return out_path


def _skipped_note(skipped: list[dict[str, str]]) -> list[str]:
    """A provenance note naming each newer snapshot skipped as unusable, with its reason."""
    if not skipped:
        return []
    listed = "; ".join(f"{s['file']} ({s['reason']})" for s in skipped)
    return [f"Newer snapshots skipped as unusable: {listed}."]


def _read_failures() -> tuple[type[Exception], ...]:
    """The exceptions that mean the register could not be read in full, so the read is refused
    like a bad one: IncompleteRegister (a bot check or an error page answered to every retry of a
    search, a register that reports no rows at all, or slices that do not add up) and Playwright's
    own errors (a page that never loads, a timeout). Anything else, such as a coding error or a
    missing Playwright install, still fails loudly with a traceback."""
    try:
        from playwright.async_api import Error as PlaywrightError
    except ImportError:  # the read cannot start without Playwright: that ImportError propagates
        return (IncompleteRegister,)
    return (IncompleteRegister, PlaywrightError)


def _refused_answer(read: RegisterRead | None, answers: SearchAnswers) -> tuple[str, ...]:
    """(HTTP status, bytes, final_url, sha256[:12]) for the refusal line, never page text: of the
    assembled read when the read finished, else of the register's last answer, else n/a. The last
    answer's URL was chosen by the server, so it goes through the shared URL rule."""
    if read is not None:
        data = read.html.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()[:12]
        return str(read.status), str(len(data)), read.final_url, digest
    if not answers.answered:
        return (NOT_AVAILABLE,) * 4
    final_url = common.redact_urls(answers.final_url) or NOT_AVAILABLE
    return str(answers.status), str(answers.bytes), final_url, str(answers.sha256)[:12]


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
        help="archive a read with fewer than half the rows of the last good snapshot, after "
        "checking on the live register that the actions were really removed",
    )
    ap.add_argument(
        "--import-dir",
        type=Path,
        help="read the register from a folder of result pages saved from its website, in place "
        "of reading it through the search form; every check still applies",
    )
    args = ap.parse_args(argv)
    if args.import_dir and args.skip_fetch:
        ap.error("--import-dir and --skip-fetch cannot be used together")

    snapshots = _Snapshots(candidate_snapshots())
    notes: list[str] = []
    outcome = 0

    if args.skip_fetch:
        if args.accept_shrink:
            log.warning("--accept-shrink applies to a fetched read only; ignored with --skip-fetch")
        if not snapshots.paths:
            log.error("no local %s snapshot found; run without --skip-fetch", SOURCE)
            return 2
        snapshot_path, skipped = snapshots.select()
        if snapshot_path is None:
            log.error(
                "no usable %s snapshot among %d on disk; nothing written",
                SOURCE,
                len(snapshots.paths),
            )
            return 2
        notes += _skipped_note(skipped)
    else:
        # The newest usable snapshot orders the read's searches and is the shrink guard's base.
        last_good, skipped = snapshots.select()
        answers = SearchAnswers()
        failures = _read_failures()
        read: RegisterRead | None = None
        if args.import_dir:
            # Nothing is requested from any host: the pages were saved outside this collector.
            try:
                read = read_saved_pages(args.import_dir)
            except (IncompleteRegister, OSError) as exc:
                detail = str(exc) if isinstance(exc, IncompleteRegister) else type(exc).__name__
                reason, rows_read, shrink_accepted = f"saved pages not usable: {detail}", 0, False
            else:
                reason, rows_read, shrink_accepted = _judge_read(
                    read, snapshots, last_good, accept_shrink=args.accept_shrink
                )
                if reason is None:  # repeated rows are refused even with --accept-shrink
                    reason = rows_lost(read, last_good, accept_shrink=args.accept_shrink)
        elif not common.robots_allows(CASPIO_DIRECT_URL):
            # No browser is started and nothing is requested from the data host. The register is
            # treated like one that could not be read: the last good snapshot is kept.
            reason, rows_read, shrink_accepted = ROBOTS_DISALLOWS, 0, False
        else:
            log.info("launching Playwright to scrape WA Caspio database...")
            try:
                read = asyncio.run(fetch_all_wa_playwright(last_good, answers))
            except failures as exc:
                # The read stopped: the register answered a bot check or an error page to every
                # retry of a search, reported no rows at all (the empty search form), gave slices
                # that did not add up, or a page never loaded. Nothing was written, and the read
                # is refused like a bad one. The detail logged is our own message (years,
                # postcodes, counts) or Playwright's, never an answer's text; a URL in it goes
                # through the shared URL rule.
                reason, rows_read, shrink_accepted = _read_failed(exc), 0, False
                log.warning(
                    "%s %s: the read stopped after %d search answers: %r",
                    SOURCE,
                    UNIT,
                    answers.answered,
                    (common.redact_urls(str(exc)) or "")[:160],
                )
            else:
                reason, rows_read, shrink_accepted = _judge_read(
                    read, snapshots, last_good, accept_shrink=args.accept_shrink
                )
        if reason is None:
            snapshot_path = _archive(
                read,
                rows_read,
                shrink_accepted,
                import_folder=args.import_dir.name if args.import_dir else None,
            )
        else:
            status, size, final_url, digest = _refused_answer(read, answers)
            log.error(
                "%s %s: read refused, not written to data/raw: %s "
                "(HTTP %s, %s bytes, final_url %s, sha256 %s)",
                SOURCE,
                UNIT,
                reason,
                status,
                size,
                final_url,
                digest,
            )
            if last_good is None:
                log.error("no usable %s snapshot to fall back on; nothing written", SOURCE)
                return 1
            log.warning("%s: keeping the last good snapshot %s", SOURCE, last_good.name)
            notes.append(
                f"Register read refused, not archived ({reason}); "
                f"last good snapshot {last_good.name} used."
            )
            notes += _skipped_note(skipped)
            snapshot_path, outcome = last_good, EXIT_KEPT_LAST_GOOD

    # From the sidecar only, never the time of this run. Every snapshot parsed here was selected
    # with a capture time (_sidecar) or has just been archived with one, so this refusal is a
    # guard: a snapshot whose capture time cannot be read again is not published (fail closed).
    captured_at = capture_time(_sidecar(snapshot_path)[0])
    if captured_at is None:
        log.error("no capture time recorded for %s; nothing written", snapshot_path.name)
        return 1

    content = snapshot_path.read_text(encoding="utf-8")
    rows = parse_wa_html_table(content, snapshot_path.name, captured_at)
    log.info("parsed %d enforcement action rows from WA ECRU", len(rows))
    if not rows:
        # Not reached for a usable snapshot (page_problem requires rows), but an empty table must
        # never replace the last outputs: fail closed.
        log.error("no enforcement rows parsed from %s; nothing written", snapshot_path.name)
        return 1

    if SCHEMA_PATH.exists():
        import jsonschema

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for i, row in enumerate(rows):
            errors = list(validator.iter_errors(row))
            if errors:
                for err in errors[:5]:
                    log.error(
                        "schema validation error row %d: %s (at %s)", i, err.message, list(err.path)
                    )
                return 1

    out_rows = [{**r, "legal_references": json.dumps(r["legal_references"])} for r in rows]
    write_processed(
        OUTPUT_NAME,
        out_rows,
        fieldnames=COLUMNS,
        raw_inputs=[snapshot_path],
        notes=" ".join(notes) or None,
    )
    return outcome


if __name__ == "__main__":
    sys.exit(main())
