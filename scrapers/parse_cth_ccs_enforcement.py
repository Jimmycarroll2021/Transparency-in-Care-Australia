"""Fetch and parse the Commonwealth Child Care Subsidy (CCS) enforcement action register.

Source: Department of Education (Cth), enforcement action register under section 199B of the
A New Tax System (Family Assistance) (Administration) Act 1999: the current register (rolling
12 months) and the "past registers" page. Links from the past-registers page to older registers
are not followed in this version. Licence for this host is unconfirmed (research note
2026-10-29-register-enforcement-nsw-vic-qld-cth.md, section 4); do not republish.

Fetching: education.gov.au closes connections from non-browser clients. Save each page from a
browser and pass it with --current-file / --past-file; the script copies it into
data/raw/cth-ccs-enforcement/ as a timestamped snapshot with a sidecar. --skip-fetch re-parses
the newest local snapshots.

Page layout (checked against the 2026-10-29T0749Z snapshots): no tables. Inside <main>, an
<h1>, an "On this page:" <h2> with anchor links, then one <h2> per entry holding the service
name. Each entry carries <dt>label:</dt><dd>value</dd> pairs (Provider, Location, Service type,
Type of sanction, Conditions of approval or grounds for sanction, Date of effect, End date, and
for criminal outcomes Charge, Plea, Date charged, Date of sentence). The parser walks <main> in
document order, so it also copes with <strong>/<b> labels and plain "Label: value" text.

Mapping (action_type values follow the hub decision; action_type_raw keeps the printed text):
- "Conditions on approval under section 195F" -> condition_imposed (a condition is not a sanction)
- cancellation, suspension, variation ("Sanction under section ..."), and civil penalty orders ->
  ccs_sanction
- "Conviction (Criminal Code)" -> conviction; "Without Conviction" (guilty plea, no conviction
  recorded) -> prosecution, with a note; other criminal wording -> prosecution
- infringement_notice only when the printed text says infringement notice
- anything else, and the end of an earlier action (lifted, withdrawn) -> other
- ABN goes to notes as "ccs_identifier: ABN <11 digits>"; service type to notes as
  "service_type: ...", because the schema has no column for either. SE-/PR- numbers are only
  filled when printed in full; this register does not print them.
- legal_references: every "section 19xX" token in the sanction and grounds text (a bare "197L"
  also counts), written as "section 197L".

Privacy (CLAUDE.md rule 2): if the Provider value has no organisation marker, or reads like a
person with a title, a joined pair of people, or "Name, trading name", provider_name is null, the
ABN is not kept (sole-trader ABNs identify the person), and notes say "provider name withheld;
subject is an individual". Over-withholding is the chosen failure direction. The service name is
also withheld if it repeats a word from the individual's name, and such words are redacted in the
grounds text. Names are never logged; only counts are.

Snapshot safety (scrapers/common.py): a page is checked before it is archived (page_problem). Its
canonical link and heading must name the register of its role, it must end with </html>, the
register view must show entries 1 to N of N with no filter set, and every one of the N entries
must give a row. A page that fails, or one with fewer than half the rows of the last good copy
of its role, is never written to data/raw; --accept-shrink archives the second kind after the
owner has checked on the live register that the actions were really removed. The snapshot parsed
for each role is always the newest usable one, so a bad file already on disk is skipped with a
warning and named in the provenance notes. A snapshot whose sidecar is missing or records no
capture time is skipped too. A role not given in a --current-file / --past-file run is parsed
from its newest usable snapshot.

Run: python3 scrapers/parse_cth_ccs_enforcement.py [--skip-fetch] [--current-file F]
     [--past-file F] [--accept-shrink]
Exit codes: 0 done; 1 a page captured before (or refused or not fetched now) has no usable
snapshot, or no register entries were recognised, and the processed output was not written;
2 --skip-fetch found no snapshot at all or a given file does not exist, and nothing was written;
3 an interrupted reparse_offline run; 4 a page was refused or could not be fetched, and the output was written
from the last good snapshot of that page.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup, Tag

if __package__ in (None, ""):  # allow `python3 scrapers/parse_cth_ccs_enforcement.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers import common
from scrapers.common import (
    EXIT_KEPT_LAST_GOOD,
    PROJECT_ROOT,
    RAW_DIR,
    assign_record_ids,
    ensure_person_names,
    fetch,
    list_snapshots,
    log,
    newest_usable,
    note_withheld_subject,
    printed_fingerprint,
    refuse_if_reparse_incomplete,
    shrink_problem,
    skipped_snapshots,
    withhold_free_text,
    withhold_prose_naming_people,
    write_processed,
)
from scrapers.parse_qld_enforcement import clean
from scrapers.profile_providers import name_is_withheld

SOURCE = "cth-ccs-enforcement"
JURISDICTION = "CTH"
CURRENT_URL = (
    "https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/"
    "enforcement-action-register"
)
PAST_URL = (
    "https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/"
    "enforcement-action-register/past-registers"
)
PAGES = {"current": CURRENT_URL, "past": PAST_URL}
SCHEMA_PATH = "data/schemas/enforcement-action.schema.json"
OUTPUT_NAME = "cth-ccs-enforcement-actions"

WITHHELD_NOTE = "provider name withheld; subject is an individual"
DUPLICATE_NOTE = "duplicate row in source"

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
    # Structured facts from labelled fields, kept apart from the prose so that withholding
    # free text never deletes them. Source-faithful: null when not printed or not parsable.
    "service_type",
    "end_date",
    "date_charged",
    "date_of_sentence",
    "plea",
]

STATE_CODES = {"NSW", "VIC", "QLD", "SA", "WA", "TAS", "NT", "ACT"}
STATE_NAMES = {
    "new south wales": "NSW",
    "victoria": "VIC",
    "queensland": "QLD",
    "south australia": "SA",
    "western australia": "WA",
    "tasmania": "TAS",
    "northern territory": "NT",
    "australian capital territory": "ACT",
}

# Printed label (lower case, no colon) -> field key. Unknown labels are kept in notes.
LABELS = {
    "provider": "provider",
    "location": "location",
    "service type": "service_type",
    "type of sanction": "sanction",
    "conditions of approval or grounds for sanction": "grounds",
    "grounds for sanction": "grounds",
    "conditions of approval": "grounds",
    "date of effect": "date",
    "end date": "end_date",
    "charge": "charge",
    "plea": "plea",
    "date charged": "date_charged",
    "date of sentence": "date_sentence",
}
# Extra fields written to notes, in this order, as "<label>: <value>".
NOTE_FIELDS = [
    ("service_type", "service_type"),
    ("end_date", "end_date"),
    ("charge", "charge"),
    ("plea", "plea"),
    ("date_charged", "date_charged"),
    ("date_sentence", "date_of_sentence"),
]

# Labelled date fields kept as structured ISO columns: field key -> (column, printed label).
STRUCTURED_DATES = [
    ("end_date", "end_date", "end date"),
    ("date_charged", "date_charged", "date charged"),
    ("date_sentence", "date_of_sentence", "date of sentence"),
]
# Controlled vocabularies: a printed value outside them is not copied into a column.
SERVICE_TYPES = {
    "family day care": "Family Day Care",
    "centre based day care": "Centre Based Day Care",
    "outside school hours care": "Outside School Hours Care",
    "in home care": "In Home Care",
}
PLEAS = {"guilty": "Guilty", "not guilty": "Not guilty"}

_ABN = re.compile(r"\bABN\b\s*:?\s*(?:ABN\s*:?\s*)?((?:\d\s?){11})(?!\d)", re.I)
_ABN_TAIL = re.compile(r"\s*[–—-]?\s*(?:ABN\s*:?\s*)+[\d\s]*$", re.I)
_SE = re.compile(r"\bSE-\d{8}\b")
_PR = re.compile(r"\bPR-\d{8}\b")
_SECTION_PREFIXED = re.compile(r"\b(?:sections?|ss?)\.?\s*(19\d[A-Z]{0,2})\b", re.I)
_SECTION_BARE = re.compile(r"\b(19\d[A-Z]{1,2})\b", re.I)
_DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d")

# Subject classification. Strong markers identify a legal entity. Weak markers suggest a
# business but also occur in "Name, trading name" strings, so they only count when nothing
# joins several names together.
_TITLE = re.compile(r"\b(mr|mrs|ms|miss|dr)\b\.?", re.I)
_PARTNERSHIP_OF = re.compile(r"^\s*partnership\s+of\b", re.I)
_STRONG_WORDS = (
    "pty|ltd|limited|proprietary|inc|incorporated|association|trust|trustee|trustees|atf|"
    "co-operative|cooperative|council|church|foundation|corporation|corp|company|society|"
    "college|university|department|holdings|p&c"
)
_WEAK_WORDS = (
    "centre|centres|center|care|childcare|school|kindergarten|kindy|preschool|pre-school|"
    "services|service|group|australia|australian|education|educational|learning|"
    "day care|daycare"
)
_STRONG = re.compile(rf"(?<![\w-])({_STRONG_WORDS})(?![\w-])", re.I)
_WEAK = re.compile(rf"(?<![\w-])({_WEAK_WORDS})(?![\w-])", re.I)
_PERSON_JOIN = re.compile(r"[,;&]|\band\b|\baka\b|\bt/a\b", re.I)
_NOT_NAME_WORDS = (
    set(_STRONG_WORDS.split("|"))
    | set(_WEAK_WORDS.split("|"))
    | {"and", "the", "of", "for", "aka", "family", "day", "fdc", "mr", "mrs", "ms", "miss", "dr"}
)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def parse_cth_date(raw: str) -> str | None:
    """Parse a printed day-precision date. Month-only or free text returns None."""
    text = clean(raw)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalise_state(text: str) -> str | None:
    """'queensland', 'Tas', 'VIC' -> 'QLD', 'TAS', 'VIC'. Anything else -> None."""
    t = clean(text).strip(" .").lower()
    if t.upper() in STATE_CODES:
        return t.upper()
    return STATE_NAMES.get(t)


def parse_location(text: str) -> dict[str, str | None]:
    """'Gayndah, queensland' -> suburb Gayndah, state QLD. Never infers a missing state."""
    out: dict[str, str | None] = {"address": None, "suburb": None, "state": None, "postcode": None}
    text = clean(text)
    if not text:
        return out
    if "," in text:
        left, _, right = text.rpartition(",")
        state = normalise_state(right)
        if state is None:
            out["address"] = text
            return out
        left = clean(left)
        out["state"] = state
        if left and left.lower() != "not specified" and normalise_state(left) is None:
            out["suburb"] = left
        return out
    state = normalise_state(text)
    if state:
        out["state"] = state
    else:
        out["suburb"] = text
    return out


def map_action_type(raw: str) -> tuple[str, str | None]:
    """Conservative mapping of the printed sanction text. Returns (action_type, note)."""
    low = raw.lower()
    if re.search(r"\b(lifted|withdrawn|ended|expired|revoked)\b", low):
        return "other", "printed text records the end of an earlier action; kept as other"
    if re.search(r"\bwithout conviction\b", low):
        # A guilty plea with no conviction recorded: a prosecution outcome, not a conviction.
        return "prosecution", "printed outcome is 'Without Conviction'"
    if re.search(r"\bconviction\b", low):
        return "conviction", None
    if re.search(r"\bcriminal\b", low):
        return "prosecution", None
    if re.search(r"\bconditions? on approval\b", low):
        return "condition_imposed", None
    if "infringement notice" in low:
        return "infringement_notice", None
    if re.search(
        r"civil penalt|cancel|suspen|condition|variation|varied|sanction under section", low
    ):
        return "ccs_sanction", None
    return "other", None


def extract_legal_references(*texts: str | None) -> list[str]:
    """Every 'section 19xX' / 's 19xX' token (and bare '197L'), as 'section 197L', in order."""
    found: list[tuple[int, str]] = []
    for text in texts:
        if not text:
            continue
        base = len(found) * 100000
        hits = [(m.start(), m.group(1)) for m in _SECTION_PREFIXED.finditer(text)]
        hits += [(m.start(), m.group(1)) for m in _SECTION_BARE.finditer(text)]
        found.extend((base + pos, num.upper()) for pos, num in sorted(hits))
    refs: list[str] = []
    for _, num in sorted(found):
        ref = f"section {num}"
        if ref not in refs:
            refs.append(ref)
    return refs


def split_abn(provider_raw: str) -> tuple[str, str | None, str | None]:
    """Return (provider text without the ABN part, 11-digit ABN or None, problem or None)."""
    m = _ABN.search(provider_raw)
    abn = re.sub(r"\s", "", m.group(1)) if m else None
    stripped = clean(_ABN_TAIL.sub("", provider_raw))
    problem = None
    if re.search(r"\bABN\b", provider_raw, re.I) and not abn:
        problem = (
            f"ABN printed but not 11 digits: {provider_raw[provider_raw.upper().find('ABN') :]!r}"
        )
        stripped = clean(re.sub(r"\s*[–—-]?\s*ABN\b.*$", "", provider_raw, flags=re.I))
    return stripped, abn, problem


def is_individual(provider: str) -> bool:
    """True when the Provider value looks like a natural person (over-withholds on purpose).

    The shared fail-closed rule (profile_providers.name_is_withheld) applies first, so a
    company or trust word cannot carry an individual trustee or a person-named trust through.
    """
    if name_is_withheld(provider):
        return True
    if _TITLE.search(provider) or _PARTNERSHIP_OF.match(provider):
        return True
    if _STRONG.search(provider):
        return False
    if not _WEAK.search(provider):
        return True
    return bool(_PERSON_JOIN.search(provider))


def person_tokens(provider: str) -> set[str]:
    """Words of the person part of a provider string (before any comma or semicolon)."""
    person_part = re.split(r"[,;]", provider, maxsplit=1)[0]
    person_part = _PARTNERSHIP_OF.sub("", person_part)
    words = re.findall(r"[A-Za-z][A-Za-z\-]*", person_part.lower())
    return {w for w in words if len(w) >= 3 and w not in _NOT_NAME_WORDS}


def _words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]*", text)}


# ---------------------------------------------------------------------------
# Walking the page
# ---------------------------------------------------------------------------


def _text(node) -> str:
    return clean(node.get_text(" "))


def _label_key(label: str) -> str:
    return clean(label).rstrip(":").strip().lower()


def _is_label_tag(el: Tag) -> bool:
    return el.name in {"strong", "b"} and _text(el).endswith(":")


def _inside(el: Tag, names: list[str]) -> bool:
    return el.find_parent(names) is not None


def _dt_value(dt: Tag) -> str:
    for sib in dt.next_siblings:
        if isinstance(sib, Tag):
            if sib.name == "dd":
                return _text(sib)
            if sib.name == "dt":
                break
    return ""


def _strong_value(label: Tag) -> str:
    parts: list[str] = []
    for sib in label.next_siblings:
        if isinstance(sib, Tag):
            if sib.name == "br" or _is_label_tag(sib):
                break
            parts.append(_text(sib))
        else:
            parts.append(str(sib))
    value = clean(" ".join(parts))
    if not value and label.parent is not None:
        # <p><strong>Label:</strong></p><p>value</p>
        parent_text = _text(label.parent)
        nxt = label.parent.find_next_sibling()
        if parent_text == _text(label) and nxt is not None and nxt.name in {"p", "div", "dd", "ul"}:
            if not nxt.find(_is_label_tag):
                value = _text(nxt)
    return value


def _entries(main: Tag) -> list[dict]:
    """Split <main> into entries: {'service': h2 text, 'pairs': [(label, value), ...]}."""
    has_toc = any(_text(h).lower().startswith("on this page") for h in main.find_all("h2"))
    started = not has_toc
    entries: list[dict] = []
    for el in main.descendants:
        if not isinstance(el, Tag):
            continue
        if el.name == "h2":
            text = _text(el)
            if text.lower().startswith("on this page"):
                started = True
                continue
            if started:
                entries.append({"service": text, "pairs": []})
            continue
        if not entries or _inside(el, ["h2"]):
            continue
        pair: tuple[str, str] | None = None
        if el.name == "dt":
            pair = (_label_key(_text(el)), _dt_value(el))
        elif _is_label_tag(el) and not _inside(el, ["dt", "dd"]):
            pair = (_label_key(_text(el)), _strong_value(el))
        elif (
            el.name in {"p", "li"} and not _inside(el, ["dt", "dd"]) and not el.find(_is_label_tag)
        ):
            m = re.match(r"([^:]{3,80}):\s*(.*)", _text(el))
            if m and _label_key(m.group(1)) in LABELS:
                pair = (_label_key(m.group(1)), clean(m.group(2)))
        if pair and pair[0]:
            entries[-1]["pairs"].append(pair)
    return entries


# ---------------------------------------------------------------------------
# Row building
# ---------------------------------------------------------------------------


def _entry_fields(entry: dict) -> tuple[dict[str, str], list[str]]:
    """(the first value printed for each known label, the other pairs as note text)."""
    fields: dict[str, str] = {}
    notes_extra: list[str] = []
    for label, value in entry["pairs"]:
        key = LABELS.get(label)
        if key is None:
            notes_extra.append(f"{label}: {value}")
        elif key in fields:
            notes_extra.append(f"{label} (repeated): {value}")
        else:
            fields[key] = value
    return fields, notes_extra


def _gives_row(entry: dict) -> bool:
    """True when _build_row makes a row of the entry: it skips an entry that prints no provider,
    no type of sanction and no grounds. Builds nothing and notes no name."""
    fields, _ = _entry_fields(entry)
    return bool(fields.get("provider") or fields.get("sanction") or fields.get("grounds"))


def _build_row(entry: dict, *, role: str, page_url: str, note_names: bool = True) -> dict | None:
    fields, notes_extra = _entry_fields(entry)

    provider_raw = fields.get("provider", "")
    sanction_raw = fields.get("sanction", "")
    grounds = fields.get("grounds", "") or None
    if not provider_raw and not sanction_raw and not grounds:
        return None

    notes: list[str] = []
    service_name = clean(entry["service"]) or None

    # Provider, ABN and the individual check.
    provider_name: str | None = None
    abn: str | None = None
    redact: set[str] = set()
    withheld = False
    withheld_markers: list[str] = []  # constant phrases only, never source text
    if provider_raw:
        stripped, abn, abn_problem = split_abn(provider_raw)
        if abn_problem and not is_individual(stripped):
            notes.append(abn_problem)
        if is_individual(stripped):
            withheld = True
            redact = person_tokens(stripped)
            withheld_markers.append(WITHHELD_NOTE)
            if abn:
                withheld_markers.append("ABN not kept because the subject is an individual")
                abn = None
        else:
            provider_name = stripped or None
    else:
        notes.append("provider not printed")

    if withheld and service_name and redact & _words(service_name):
        service_name = None
        withheld_markers.append(
            "service name withheld: it repeats a word from the individual's name"
        )

    if abn:
        notes.insert(0, f"ccs_identifier: ABN {abn}")
    for key, label in NOTE_FIELDS:
        if fields.get(key):
            notes.append(f"{label}: {fields[key]}")
    notes.extend(notes_extra)

    action_type, type_note = map_action_type(sanction_raw)
    if type_note:
        notes.append(type_note)
    if not sanction_raw:
        notes.append("type of sanction not printed")
    if not fields.get("service_type"):
        notes.append("service type not printed")

    date_raw = fields.get("date", "")
    date_issued = parse_cth_date(date_raw) if date_raw else None
    if not date_raw:
        notes.append("date of effect not printed")
    elif not date_issued:
        notes.append(f"date not parsable: {date_raw!r}")

    loc = parse_location(fields.get("location", ""))
    if loc["address"]:
        notes.append(f"location as printed: {loc['address']}")
        loc["address"] = None
    if fields.get("location") and not loc["state"] and not loc["address"]:
        notes.append("state not printed in location")
    if not fields.get("location"):
        notes.append("location not printed")

    # Approval numbers are public keys of the service and provider approvals, never a name:
    # withholding a name never drops them.
    blob = " ".join([entry["service"] or "", *(v for _, v in entry["pairs"])])
    se_raw = (_SE.search(blob) or [None])[0]
    pr_raw = (_PR.search(blob) or [None])[0]
    if not (se_raw or pr_raw):
        notes.append("register prints no SE-/PR- number in this row")

    row = {
        "record_id": None,  # set by parse_page from non-name facts (assign_record_ids)
        "jurisdiction": JURISDICTION,
        "source_register": CURRENT_URL,
        "source_document": page_url,
        "source_snapshot": "",
        "captured_at": "",
        "service_approval_number": se_raw,
        "service_approval_number_raw": se_raw,
        "provider_approval_number": pr_raw,
        "provider_approval_number_raw": pr_raw,
        "service_name": service_name,
        "provider_name": provider_name,
        "address": loc["address"],
        "suburb": loc["suburb"],
        "state": loc["state"],
        "postcode": loc["postcode"],
        "action_type": action_type,
        "action_type_raw": sanction_raw or "(not printed)",
        "reason": grounds,
        "legal_references": extract_legal_references(sanction_raw, grounds),
        "date_issued": date_issued,
        "date_issued_raw": date_raw or None,
        "period_label": role,
        "notes": "; ".join(notes) or None,
        # In-memory only, never written: the printed entry, names included, so a repeated row
        # is spotted without ever using a name or a placeholder in the record_id.
        "_fingerprint": printed_fingerprint(
            entry["service"], *(f"{k}: {v}" for k, v in entry["pairs"])
        ),
    }
    # Structured facts, taken before any free text is withheld.
    row["service_type"] = SERVICE_TYPES.get(clean(fields.get("service_type", "")).lower())
    row["plea"] = PLEAS.get(clean(fields.get("plea", "")).lower())
    for key, column, label in STRUCTURED_DATES:
        printed = fields.get(key, "")
        row[column] = parse_cth_date(printed) if printed else None
        if printed and row[column] is None:
            notes.append(f"{label} printed but not parsable")
            withheld_markers.append(f"{label} printed but not parsable")
    row["notes"] = "; ".join(notes) or None
    if withheld:
        withhold_free_text(row, tuple(withheld_markers))
        if note_names:
            note_withheld_subject(provider_raw)  # in-memory name set, never written
    return row


def mark_duplicates(rows: list[dict]) -> None:
    """Append '; duplicate row in source' to later rows that print the same entry. Keeps every
    row. Rows are compared by their printed content, not by record_id."""
    seen: set[str] = set()
    for row in rows:
        if row["_fingerprint"] in seen:
            if DUPLICATE_NOTE not in (row["notes"] or ""):
                row["notes"] = (
                    f"{row['notes']}; {DUPLICATE_NOTE}" if row["notes"] else DUPLICATE_NOTE
                )
        seen.add(row["_fingerprint"])


def parse_page(
    html: str,
    *,
    role: str,
    page_url: str,
    captured_at: str = "",
    source_snapshot: str = "",
    note_names: bool = True,
) -> list[dict]:
    """Parse every register entry on one page. role is 'current' or 'past'.

    note_names=False leaves the in-memory set of withheld subjects untouched, so a trial parse
    (the check before a page is archived) changes nothing that a later parse of either page sees.
    """
    soup = BeautifulSoup(html, "lxml")
    main = soup.find("main") or soup.body or soup
    rows: list[dict] = []
    for entry in _entries(main):
        row = _build_row(entry, role=role, page_url=page_url, note_names=note_names)
        if row is None:
            continue
        row["captured_at"] = captured_at
        row["source_snapshot"] = source_snapshot
        rows.append(row)
    mark_duplicates(rows)
    assign_record_ids(rows, source_id=page_url)
    # After the ids: the id never depends on what the prose or URL rule withholds.
    withhold_prose_naming_people(rows)  # shared prose rule, every row
    return rows


# ---------------------------------------------------------------------------
# Snapshot safety: which pages may become the usable snapshot (scrapers/common.py)
# ---------------------------------------------------------------------------

# Markers verified on both genuine snapshots in data/raw/cth-ccs-enforcement/ (2026-10-29T0749Z,
# current and past). Each page names itself: <link rel="canonical"> is the URL of its role
# (PAGES[role]) and the only <h1> reads the heading of its role. Inside <main>, the register view
# prints its own total, "Now showing 1 - 149 of 149 services." and "Now showing 1 - 87 of 87
# services.", above one entry per service, and parse_page makes one row of each entry (149 and
# 87). The view's filter form (year, sanction status, type of sanction, state) has its first
# option, "- Any -" (value "All"), selected in every select. Both pages end with </html>.
#
# A filtered view (a state, a sanction type) or a paged view also prints "Now showing ... of N"
# with N counted after the filter, so the count alone does not prove the page whole: the filter
# state and "1 - N of N" are checked as well. A same-template page that is not the register (an
# error page) can still give rows, so rows alone prove nothing either.
REGISTER_HEADINGS = {
    "current": "enforcement action register",
    "past": "past enforcement action register",
}
_SHOWING = re.compile(
    r"\bnow showing\s+(\d[\d,]*)\s*[-\N{EN DASH}\N{EM DASH}]\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)",
    re.IGNORECASE,
)

# Why a page is not used: fixed phrases, never page text (a page can name individuals). A page
# that is not the register page of its role (a bot check, an error page, the other role's page)
# is told apart from a register page cut short or one this parser cannot read in full.
WRONG_PAGE = "not the {role} register page: no canonical link to the {role} register"
OTHER_ROLE_PAGE = "not the {role} register page: it is the {other} register page"
NO_HEADING = "not the {role} register page: no '{heading}' heading"
CUT_SHORT = "register page cut short: no closing html tag"
NO_MAIN = "register page the parser cannot read: no main content"
NO_COUNT = "register page the parser cannot read: no 'Now showing 1 - N of N' count"
PART_SHOWN = "register page incomplete: it shows entries {first} to {last} of {total}"
FILTERED = "register page incomplete: a filter is applied"
NO_ENTRIES = "register page lists no entries: an empty register is not accepted unchecked"
COUNT_MISMATCH = (
    "register page the parser cannot read: {found} entries found, the page says {total}"
)
ROWS_MISSING = "register page the parser cannot read: {missing} of {total} entries give no row"
SIDECAR_UNREADABLE = "snapshot sidecar could not be read"
# captured_at is read from the sidecar and never invented: a snapshot whose sidecar is missing (a
# write was interrupted) or records no capture time is skipped, as in the TAS and WA collectors.
SIDECAR_MISSING = "snapshot sidecar missing"
NO_CAPTURE_TIME = "snapshot sidecar has no capture time"

# <stamp>-<role>.html as write_page_snapshot names a snapshot, or the same-minute forms of
# common._unique_path, <stamp>-<role><SS>.html and <stamp>-<role><SS>-<n>.html. Anchored: a file
# such as <stamp>-current-rejected.html, or one with other words before the role, is not a
# snapshot of any role and is never parsed.
_SNAPSHOT_NAME = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2}T\d{4}Z)-(?P<role>"
    + "|".join(map(re.escape, PAGES))
    + r")(?:(?P<sec>\d{2})(?:-(?P<n>\d+))?)?\.html$"
)


def _filter_applied(main: Tag) -> bool:
    """True when the register view's filter form shows a filter set: a select on an option other
    than its first, "- Any -", or a filled text box. A page without the form has no filter state
    to show; its count and entries are still checked."""
    for form in main.select(".view-filters"):
        for select in form.find_all("select"):
            options = select.find_all("option")
            for option in options:
                if (
                    option.has_attr("selected")
                    and option is not options[0]
                    and option.get("value") != "All"
                ):
                    return True
        for box in form.find_all("input"):
            kind = (box.get("type") or "text").lower()
            if kind in {"text", "search", "number", "date"} and (box.get("value") or "").strip():
                return True
    return False


def _judge_page(html: str, role: str) -> tuple[str | None, int]:
    """(page_problem's reason, the number of rows parse_page makes of the page). Pure: it parses
    the markup and counts, and never builds a row, notes a name, logs or writes."""
    soup = BeautifulSoup(html, "lxml")
    canonical = soup.find("link", rel="canonical")
    href = (canonical.get("href") or "").strip().rstrip("/") if canonical else ""
    if href != PAGES[role]:
        other = next((r for r, url in PAGES.items() if r != role and href == url), None)
        if other is not None:
            return OTHER_ROLE_PAGE.format(role=role, other=other), 0
        return WRONG_PAGE.format(role=role), 0
    if not common.ends_with_closing_html(html):
        return CUT_SHORT, 0
    heading = REGISTER_HEADINGS[role]
    if not any(_text(h1).casefold() == heading for h1 in soup.find_all("h1")):
        return NO_HEADING.format(role=role, heading=heading), 0
    main = soup.find("main")
    if main is None:
        return NO_MAIN, 0
    shown = [m for header in main.select(".view-header") if (m := _SHOWING.search(_text(header)))]
    if not shown:
        return NO_COUNT, 0
    first, last, total = (int(g.replace(",", "")) for g in shown[0].groups())
    if first != 1 or last != total:
        return PART_SHOWN.format(first=first, last=last, total=total), 0
    if _filter_applied(main):
        return FILTERED, 0
    # Rows are required for both roles. The current page is a rolling 12-month register, so an
    # empty one is possible in principle, but the markup of an empty view has never been seen
    # [Verify This] (149 and 87 entries on 2026-10-29), and an empty page cannot be told apart
    # from a page this parser cannot read. Refused, the last good copy is kept and the owner checks
    # the live register.
    if total < 1:
        return NO_ENTRIES, 0
    entries = _entries(main)
    if len(entries) != total:
        return COUNT_MISMATCH.format(found=len(entries), total=total), 0
    rows = sum(1 for entry in entries if _gives_row(entry))
    if rows != total:
        return ROWS_MISSING.format(missing=total - rows, total=total), rows
    return None, rows


def page_problem(html: str, role: str) -> str | None:
    """Why `html` cannot be used as the register page of `role` ('current' or 'past'), as a short
    fixed phrase, or None.

    "not the <role> register page" means the canonical link or the heading of that role's
    register is missing (a bot check, an error page, the other role's page); "register page cut
    short", "register page incomplete" and "register page the parser cannot read" mean the page is
    the register but has no closing html tag, shows part of the register or a filtered view, or
    has entries that do not add up to its own count or give no row. Pure: it reads and judges,
    and never writes, logs or notes a name."""
    return _judge_page(html, role)[0]


def _snapshots_by_role() -> dict[str, list[Path]]:
    """Each role's snapshots, oldest first. Only files named by the anchored pattern count, so a
    file is never taken for a role because the role's name merely appears in it. Same-minute
    files are ordered by write time: the plain name, then by seconds, then by counter."""
    found: dict[str, list[tuple[tuple[str, int, int], Path]]] = {role: [] for role in PAGES}
    ignored = 0
    for path in list_snapshots(SOURCE, base_dir=RAW_DIR):
        if path.suffix != ".html":
            continue
        m = _SNAPSHOT_NAME.match(path.name)
        if m is None:
            ignored += 1
            continue
        sec = -1 if m["sec"] is None else int(m["sec"])
        found[m["role"]].append(((m["stamp"], sec, int(m["n"] or 0)), path))
    if ignored:
        # A count only: such a file name may hold anything, a person's name included.
        log.warning(
            "%d html files under data/raw/%s are not named like a snapshot of a role; ignored",
            ignored,
            SOURCE,
        )
    return {role: [path for _, path in sorted(items)] for role, items in found.items()}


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


def select_snapshot(
    role: str, candidates: list[Path]
) -> tuple[Path | None, int, list[dict[str, str]]]:
    """(newest usable snapshot of `role` or None, its row count, newer snapshots skipped).

    `candidates` are oldest first. A snapshot is usable when page_problem finds nothing, its
    sidecar can be read and records its capture time, and its rows are not below the shrink floor of the next older snapshot
    of the role that passes page_problem, unless its sidecar records "shrink_accepted": true
    (archived with --accept-shrink). Each skipped file is logged and recorded by
    common.newest_usable. Nothing is written; each file is read and judged at most once."""
    judged: dict[Path, tuple[str | None, int]] = {}

    def judge(path: Path) -> tuple[str | None, int]:
        if path not in judged:
            try:
                html = path.read_text(encoding="utf-8", errors="replace")
                judged[path] = _judge_page(html, role)
            except Exception as exc:  # a file that cannot be read is a problem, not a crash
                judged[path] = (f"could not be parsed ({type(exc).__name__})", 0)
        return judged[path]

    def problem(path: Path) -> str | None:
        reason, rows = judge(path)
        if reason is not None:
            return reason
        meta, sidecar_problem = _sidecar(path)
        if sidecar_problem is not None:
            return sidecar_problem
        if meta.get("shrink_accepted") is True:
            return None
        for older in reversed(candidates[: candidates.index(path)]):
            older_reason, older_rows = judge(older)
            if older_reason is None:
                return shrink_problem(rows, older_rows)
        return None

    already = len(skipped_snapshots())
    chosen = newest_usable(candidates, problem, source=SOURCE, unit=role)
    skipped = skipped_snapshots()[already:]
    return chosen, (judge(chosen)[1] if chosen is not None else 0), skipped


def _skipped_note(role: str, skipped: list[dict[str, str]]) -> list[str]:
    """A provenance note naming each newer snapshot of `role` skipped as unusable, and why."""
    if not skipped:
        return []
    files = "; ".join(f"{s['file']} ({s['reason']})" for s in skipped)
    return [f"Newer {role} snapshots skipped as unusable: {files}."]


# The current page is a rolling register: an action leaves it about 12 months after it took
# effect and new actions join it, so it legitimately shrinks and grows between saves. The shared
# 50% floor (common.shrink_problem) still fits it. Losing half its rows between two saves would
# take more than half of a year's actions expiring while almost none are published (149 entries
# on 2026-10-29), while a filtered view whose filter the saved markup does not show, or a server
# side change in what the register lists, prints a smaller total of its own that the count checks
# in page_problem cannot catch. When the drop is real, the owner checks the live register and
# archives the page with --accept-shrink. The past page accumulates the actions that left the
# current page, so it should only grow.
def _check_page(
    fetched: common.Fetched,
    role: str,
    last_good: Path | None,
    last_rows: int,
    accept_shrink: bool,
) -> tuple[str | None, bool]:
    """(why a fetched or browser-saved page must not be archived, or None; whether a shrink below
    the floor was accepted). Run on the bytes before anything is written."""
    try:
        reason, rows = _judge_page(fetched.text, role)
    except Exception as exc:  # a page the parser cannot read is refused, not a crash
        return f"could not be parsed ({type(exc).__name__})", False
    if reason is not None:
        return reason, False
    shrink = shrink_problem(rows, last_rows if last_good is not None else None)
    if shrink and not accept_shrink:
        return shrink, False
    # A page about to be archived must also parse without an error: once archived it is the
    # newest usable snapshot, which every --skip-fetch run (reparse_offline) parses. The trial
    # notes no name, so the output parse of each page sees the same names as before this check.
    try:
        parse_page(fetched.text, role=role, page_url=PAGES[role], note_names=False)
    except Exception as exc:
        return f"could not be parsed ({type(exc).__name__})", False
    if shrink:
        log.warning(
            "%s %s page: %d rows against %d in the last good copy; archived (--accept-shrink)",
            SOURCE,
            role,
            rows,
            last_rows,
        )
    return None, bool(shrink)


# ---------------------------------------------------------------------------
# Snapshot and run
# ---------------------------------------------------------------------------


def write_page_snapshot(
    fetched: common.Fetched, stamp: str, role: str, *, extra_meta: dict | None = None
) -> Path:
    """Write <stamp>-<role>.html plus sidecar (with `extra_meta` added). Never overwrites."""
    path = common._unique_path(RAW_DIR / SOURCE, f"{stamp}-{role}", "html")
    path.write_bytes(fetched.content)
    meta = {
        "source": SOURCE,
        "role": role,
        "url": fetched.url,
        "final_url": fetched.final_url,
        "status": fetched.status,
        "fetched_at": fetched.fetched_at,
        "content_type": fetched.content_type,
        "last_modified": fetched.last_modified,
        "etag": fetched.etag,
        "bytes": len(fetched.content),
        "sha256": fetched.sha256,
        "user_agent": common.USER_AGENT,
    }
    if extra_meta:
        meta.update(extra_meta)
    Path(f"{path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    log.info("snapshot %s (%d bytes)", path.relative_to(PROJECT_ROOT), len(fetched.content))
    return path


def _fetched_from_file(file: Path, url: str) -> common.Fetched:
    """Wrap a browser-saved HTML file as if fetched, so the snapshot sidecar is complete."""
    content = file.read_bytes()
    return common.Fetched(
        url=url,
        final_url=url,
        status=0,
        content=content,
        content_type="text/html; charset=utf-8 (saved from browser)",
        last_modified=None,
        etag=None,
        fetched_at=common.utc_now().isoformat(),
    )


BASE_NOTES = (
    "Parsed from browser-saved pages (dt/dd entry layout). ABN is in notes as "
    "'ccs_identifier: ABN ...'; individuals' names, and their ABNs, are withheld."
)


def main(argv: list[str] | None = None) -> int:
    if refuse_if_reparse_incomplete():  # an interrupted reparse_offline run (Codex round 5)
        return 3
    ensure_person_names()  # in-memory names for the prose rule (Codex round 3)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--skip-fetch", action="store_true", help="parse the newest usable local snapshots"
    )
    ap.add_argument(
        "--current-file",
        type=Path,
        help="HTML of the current register saved from a browser (education.gov.au drops non-browser clients)",
    )
    ap.add_argument(
        "--past-file", type=Path, help="HTML of the past registers page saved from a browser"
    )
    ap.add_argument(
        "--accept-shrink",
        action="store_true",
        help="archive a page with fewer than half the rows of the last good copy of its role, "
        "after checking on the live register that the actions were really removed",
    )
    args = ap.parse_args(argv)

    snaps = _snapshots_by_role()  # the copies on disk before this run writes anything
    pages: dict[str, common.Fetched] = {}
    attempted: list[str] = []  # roles this run tried to fetch or was given
    unfetched: set[str] = set()  # roles whose fetch failed (HTTP error, robots.txt, network)
    how = ""
    if args.skip_fetch:
        if args.current_file or args.past_file or args.accept_shrink:
            log.warning(
                "--current-file, --past-file and --accept-shrink are ignored with --skip-fetch"
            )
    elif args.current_file or args.past_file:
        how = "given"
        files = [
            (role, file)
            for role, file in (("current", args.current_file), ("past", args.past_file))
            if file is not None
        ]
        for role, file in files:  # every file is checked before any page is archived
            if not file.exists():
                log.error("%s file not found: %s", role, file)
                return 2
        stamp = common.utc_stamp()
        for role, file in files:
            attempted.append(role)
            pages[role] = _fetched_from_file(file, PAGES[role])
    else:
        how = "fetched"
        stamp = common.utc_stamp()
        for role, url in PAGES.items():
            attempted.append(role)
            try:
                pages[role] = fetch(url, retries=1)
            except (httpx.HTTPError, common.RobotsDisallowed) as exc:
                log.error("%s page unreachable: %r", role, exc)
                unfetched.add(role)
        # A page that could not be fetched is parsed from its last good snapshot below (exit 4),
        # even when no page was fetched at all.

    outcome = 0
    paths: dict[str, Path] = {}
    notes_extra: list[str] = []
    refused: set[str] = set()
    # Each page is judged before anything is written: a page with a problem never reaches
    # data/raw, and its role is parsed from its last good snapshot instead.
    for role, fetched in pages.items():
        last_good, last_rows, skipped = select_snapshot(role, snaps[role])
        reason, shrink_accepted = _check_page(
            fetched, role, last_good, last_rows, args.accept_shrink
        )
        if reason is None:
            paths[role] = write_page_snapshot(
                fetched,
                stamp,
                role,
                extra_meta={"shrink_accepted": True} if shrink_accepted else None,
            )
            continue
        refused.add(role)
        log.error(
            "%s %s page: fetched page refused, not archived: %s "
            "(HTTP %s, %d bytes, final_url %s, sha256 %s)",
            SOURCE,
            role,
            reason,
            fetched.status or "none, saved from a browser",
            len(fetched.content),
            fetched.final_url,
            fetched.sha256[:12],
        )
        if last_good is None:
            continue
        log.warning("%s %s page: keeping the last good snapshot %s", SOURCE, role, last_good.name)
        paths[role] = last_good
        outcome = EXIT_KEPT_LAST_GOOD
        notes_extra.append(
            f"The {role} page {how} at {fetched.fetched_at} was refused and not archived "
            f"({reason}); the last good snapshot {last_good.name} was used."
        )
        notes_extra.extend(_skipped_note(role, skipped))

    # Every other role that has been captured is parsed from its newest usable snapshot: in
    # --skip-fetch, a role whose page could not be fetched, and one not given in this run.
    for role in PAGES:
        if role in paths or role in refused or not snaps[role]:
            continue
        chosen, _, skipped = select_snapshot(role, snaps[role])
        if chosen is None:
            continue
        paths[role] = chosen
        if how == "fetched":
            log.warning("%s %s page: keeping the last good snapshot %s", SOURCE, role, chosen.name)
            outcome = EXIT_KEPT_LAST_GOOD
            notes_extra.append(
                f"The {role} page could not be fetched; the last good snapshot {chosen.name} "
                "was used."
            )
        elif how == "given":
            log.info("%s %s page not given; using the snapshot %s", SOURCE, role, chosen.name)
            notes_extra.append(
                f"The {role} page was not given in this run; its newest usable snapshot "
                f"{chosen.name} was used."
            )
        notes_extra.extend(_skipped_note(role, skipped))

    # Fail closed: a role captured before, refused now or not fetched now, with no usable snapshot
    # would vanish from the output without a trace, so nothing is written. A role never captured
    # and not tried in this run is reported as not captured, as before.
    unusable = [
        role
        for role in PAGES
        if role not in paths and (snaps[role] or role in refused or role in unfetched)
    ]
    if unusable:
        log.error(
            "no usable snapshot of the %s page under data/raw/%s; processed output not written",
            " or ".join(unusable),
            SOURCE,
        )
        return 1
    if not paths:
        log.error("no Commonwealth pages available; nothing written")
        return 2

    paths = {role: paths[role] for role in PAGES if role in paths}  # current first, as before
    rows: list[dict] = []
    per_page: dict[str, int] = {}
    for role, path in paths.items():
        # From the sidecar only, never the time of this run. Every snapshot parsed here was
        # selected with a capture time or has just been archived with one: a guard (fail closed).
        captured_at = capture_time(_sidecar(path)[0])
        if captured_at is None:
            log.error("no capture time recorded for %s; processed output not written", path.name)
            return 1
        page_rows = parse_page(
            path.read_text(encoding="utf-8", errors="replace"),
            role=role,
            page_url=PAGES[role],
            captured_at=captured_at,
            source_snapshot=path.relative_to(PROJECT_ROOT).as_posix(),
        )
        per_page[role] = len(page_rows)
        rows.extend(page_rows)
    mark_duplicates(rows)
    missing = [r for r in PAGES if r not in paths]
    if missing:
        log.warning("pages not captured: %s", ", ".join(missing))
    if not rows:
        log.error("pages captured but no register entries recognised; check the layout")
        return 1

    out_rows = [{**r, "legal_references": json.dumps(r["legal_references"])} for r in rows]
    write_processed(
        OUTPUT_NAME,
        out_rows,
        FIELDNAMES,
        raw_inputs=list(paths.values()),
        schema=SCHEMA_PATH,
        notes=" ".join(
            [
                BASE_NOTES + (f" Pages not captured: {', '.join(missing)}." if missing else ""),
                *notes_extra,
            ]
        ),
    )
    withheld = sum(1 for r in rows if WITHHELD_NOTE in (r["notes"] or ""))
    with_abn = sum(1 for r in rows if "ccs_identifier: ABN" in (r["notes"] or ""))
    dupes = sum(1 for r in rows if DUPLICATE_NOTE in (r["notes"] or ""))
    log.info("rows per page: %s", per_page)
    log.info(
        "%d rows: %d withheld as individuals, %d with an ABN kept, %d duplicate rows",
        len(rows),
        withheld,
        with_abn,
        dupes,
    )
    log.info("action_type: %s", dict(Counter(r["action_type"] for r in rows)))
    log.info("%d rows parsed from %s", len(rows), ", ".join(paths))
    if outcome == EXIT_KEPT_LAST_GOOD:
        log.warning("a page was not refreshed; its last good snapshot was used (exit %d)", outcome)
    return outcome


if __name__ == "__main__":
    raise SystemExit(main())
