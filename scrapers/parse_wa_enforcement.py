"""Fetch and parse the Western Australia (ECRU) enforcement actions register.

Source: Department of Communities, Education and Care Regulatory Unit (WA).
URL: https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions

The register is published via an embedded Caspio database application containing all
formal enforcement actions finalised in Western Australia under the Education and Care Services
National Law (WA) since 2013.

Action types:
- Compliance Notice -> compliance_notice
- Disciplinary Proceedings State Administrative Tribunal -> prosecution
- Prosecution -> prosecution
- Emergency Action Notice -> emergency_action_notice
- Cancellation of Provider / Service Approval -> approval_cancelled
- Suspension of Provider / Service Approval -> approval_suspended
- Service / Provider Approval Conditions Imposed -> condition_imposed
- Enforceable Undertaking -> enforceable_undertaking

Privacy:
Natural persons (sole traders / individuals / certified supervisors) have their names
withheld at ingest and INDIVIDUAL_NOTE added.

Run: python3 scrapers/parse_wa_enforcement.py [--skip-fetch] [--force]
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers.common import (
    PROJECT_ROOT,
    RAW_DIR,
    USER_AGENT,
    assign_record_ids,
    ensure_person_names,
    list_snapshots,
    log,
    normalise_pr,
    normalise_se,
    note_withheld_subject,
    printed_fingerprint,
    refuse_if_reparse_incomplete,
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
    if "state administrative tribunal" in low or "sat" in low:
        return "prosecution", "State Administrative Tribunal disciplinary proceeding"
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
_SE_TOKEN = re.compile(r"\bSE[-:\s]*\d+\b\.?", re.IGNORECASE)
# Some provider cells carry the service number instead of, or as well as, the provider number.
_PROVIDER_CELL_KEY = re.compile(r"\b(?:PR|SE)[-:\s]*\d+\b\.?", re.IGNORECASE)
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
    pr_match = re.search(r"\bPR[-:\s]*(\d+)\b", clean_text, re.IGNORECASE)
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
    se_match = re.search(r"\bSE[-:\s]*(\d+)\b", clean_text, re.IGNORECASE)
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


def parse_wa_html_table(html_content: str, source_snapshot: str, captured_at: str) -> list[dict]:
    soup = BeautifulSoup(html_content, "html.parser")
    table = soup.find("table", class_="cbResultSetTable")
    if not table:
        return []

    rows = []
    data_trs = [tr for tr in table.find_all("tr") if tr.find_all("td")]

    for tr in data_trs:
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue

        raw_texts = [td.get_text(separator=" ", strip=True) for td in tds]

        year_raw = _get_field(raw_texts, "Year of action", 0)
        date_raw = _get_field(raw_texts, "Date of action", 1)
        prov_raw = _get_field(raw_texts, "Provider (provider number)", 2)
        srv_raw = _get_field(raw_texts, "Service name", 3)
        action_raw = _get_field(raw_texts, "Compliance action type", 4)
        postcode_raw = _get_field(raw_texts, "Post code", 5) if len(tds) > 5 else ""

        if not action_raw and not prov_raw and not srv_raw:
            continue

        date_iso = parse_wa_date(date_raw)
        action_type, type_note = map_wa_action_type(action_raw)

        prov_name, pr_norm, cs_norm, prov_notes = extract_provider_info(prov_raw)
        srv = extract_service_details(srv_raw)
        srv_name, se_norm = srv["service_name"], srv["service_approval_number"]
        address, suburb = srv["address"], srv["suburb"]

        notes = list(prov_notes) + srv["notes"]
        if type_note:
            notes.append(type_note)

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
            "service_approval_number_raw": se_norm,
            "provider_approval_number": pr_norm,
            "provider_approval_number_raw": pr_norm,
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


def load_hints() -> Hints:
    hints = Hints()
    seen: dict[str, None] = {}
    snaps = usable_snapshots()
    if snaps:
        soup = BeautifulSoup(snaps[-1].read_text(encoding="utf-8"), "html.parser")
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
    registers = [p for p in list_snapshots("acecqa-services") if p.name.endswith(".csv.gz")]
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


async def fetch_all_wa_playwright() -> str:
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

        async def search(values: dict[str, str]) -> tuple[int, list[str]]:
            last: Exception | None = None
            for attempt, pause in enumerate(RETRY_PAUSES_MS):
                await page.wait_for_timeout(1500 + pause)  # at least 1.5 s between requests
                try:
                    if attempt:
                        await open_form()  # a fresh page and session before trying again
                    status, text = await page.evaluate(
                        """async ([url, fields]) => {
                            const fd = new FormData();
                            for (const [k, v] of fields) fd.append(k, v);
                            const r = await fetch(url + '?rnd=' + Date.now(),
                                {method: 'POST', body: fd, credentials: 'include'});
                            return [r.status, await r.text()];
                        }""",
                        [CASPIO_DIRECT_URL, [[k, values.get(k, v)] for k, v in state["form"]]],
                    )
                    if status != 200:
                        raise IncompleteRegister(f"WA ECRU: search answered HTTP {status}")
                    return parse_search_response(text)
                except Exception as exc:  # the register hiccups: retry, then give up loudly
                    last = exc
                    log.warning("WA search failed (attempt %d): %r", attempt + 1, str(exc)[:160])
            raise IncompleteRegister(f"WA ECRU: search failed after retries: {last}") from last

        try:
            rows, total = await collect_register(search, action_types, load_hints(), utc_now().year)
        finally:
            await browser.close()
        log.info("WA ECRU: collected all %d rows the register reports", total)

        full_html = (
            f"<!DOCTYPE html><html><head><title>WA ECRU All Enforcement Actions</title></head>"
            f'<body><table class="cbResultSetTable">{"".join(rows)}</table></body></html>'
        )
        return full_html


# Raw snapshots are immutable, so a snapshot known to be incomplete is excluded here rather than
# deleted. Each entry names the file and why it must not be parsed.
INCOMPLETE_SNAPSHOTS = {
    "2026-12-09T1816Z.html": "pagination failed after the Caspio markup changed: 15 of 946 rows",
    "2026-12-10T0134Z.html": "search responses were misread as empty: 0 of 946 rows",
}


def usable_snapshots() -> list[Path]:
    """Local snapshots, oldest first, without the ones known to be incomplete."""
    return [p for p in list_snapshots(SOURCE) if p.name not in INCOMPLETE_SNAPSHOTS]


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():  # an interrupted reparse_offline run (Codex round 5)
        return 3
    ensure_person_names()  # in-memory names for the prose rule (Codex round 3)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-fetch", action="store_true", help="parse newest local snapshot")
    ap.add_argument("--force", action="store_true", help="write snapshot even if duplicate")
    args = ap.parse_args(argv)

    snapshots = usable_snapshots()
    snapshot_path: Path | None = None

    if args.skip_fetch:
        if not snapshots:
            log.error("no local %s snapshot found; run without --skip-fetch", SOURCE)
            return 2
        snapshot_path = snapshots[-1]
    else:
        log.info("launching Playwright to scrape WA Caspio database...")
        html_content = asyncio.run(fetch_all_wa_playwright())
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
        }
        Path(f"{out_path}.meta.json").write_text(
            json.dumps(meta, indent=2) + "\n", encoding="utf-8"
        )
        log.info("snapshot %s (%d bytes)", out_path.relative_to(PROJECT_ROOT), len(html_content))
        snapshot_path = out_path

    captured_at = utc_now().isoformat()
    meta_path = Path(f"{snapshot_path}.meta.json")
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            captured_at = meta.get("fetched_at", captured_at)
        except Exception:
            pass

    content = snapshot_path.read_text(encoding="utf-8")
    rows = parse_wa_html_table(content, snapshot_path.name, captured_at)
    log.info("parsed %d enforcement action rows from WA ECRU", len(rows))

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
    write_processed(OUTPUT_NAME, out_rows, fieldnames=COLUMNS, raw_inputs=[snapshot_path])
    return 0


if __name__ == "__main__":
    sys.exit(main())
