"""Containment: a name the pipeline withheld because it may name a person never appears in a
committed derived file or in the published site data (CLAUDE.md, privacy: default deny).

The withheld values are not stored anywhere derived, so the test reads them from the raw National
Registers snapshot the current outputs were built from. It reports where a leak is, never the name.
"""

import csv
import gzip
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pytest
from scrapers.profile_providers import name_has_person_signal

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
SITE_DATA = ROOT / "site" / "public" / "data"


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _raw(kind: str) -> list[dict]:
    inputs = json.loads((PROCESSED / "provider-profile.provenance.json").read_text())["raw_inputs"]
    (name,) = [p for p in inputs if f"raw/{kind}/" in p and p.endswith(".csv.gz")]
    with gzip.open(ROOT / name, "rt", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'"})
_DASHES = re.compile(r"[\u2010-\u2015\u2212-]+")


def _norm(value: str) -> str:
    """Case, spacing, Unicode form, apostrophe style and hyphens do not hide a name."""
    text = unicodedata.normalize("NFKC", value).translate(_APOSTROPHES)
    return " ".join(_DASHES.sub(" ", text).split()).casefold()


def _cell_values(value: str):
    """A cell and, for the columns that hold a list of names, each entry of it."""
    yield value
    yield from re.split(r" \| |; ", value)


PERSON_FORMS = {"likely_individual", "trust_or_trustee"}
# Copies of the National Registers themselves, committed by the owner's decision of 2026-10-30.
REGISTER_COPIES = {"acecqa-providers-latest.csv", "acecqa-services-latest.csv"}
# Providers whose withheld legal name carries a person signal but is plainly an institution.
# Checked by hand on the date given; each needs its reason.
INSTITUTIONS = {
    "PR-00000702": "2026-12-12: an archdiocese's corporation of trustees, printed in full by the "
    "Queensland enforcement register",
}
# Open defect, on BOARD.md: one centre's name is withheld as a service name by the join, yet the
# same words stay as its provider's trading name, because the provider profile is written without
# the names the join knows. Not shown on the site. The test fails when this changes either way:
# fix the pipeline, then delete the entry.
KNOWN_OPEN = {
    "enforcement-by-provider.csv": {"trading_name": 1},
    "provider-profile.csv": {"trading_name": 1},
}


@pytest.fixture(scope="module")
def withheld() -> dict[str, set[str]]:
    """Names the pipeline withheld, as printed in the raw registers, in memory only.

    person: legal names of providers classed as an individual or a trust, and service names
    withheld because they may name a person. These must appear nowhere.
    trading: trading names withheld because they may name a person. The same words can be the
    legal name of a company, which the provider rule publishes, so these are checked only where
    a trading or service name is shown."""
    profile = {r["provider_approval_number"]: r for r in _rows(PROCESSED / "provider-profile.csv")}
    services = {
        r["service_approval_number"]: r for r in _rows(PROCESSED / "enforcement-by-service.csv")
    }
    person: set[str] = set()
    service_names: set[str] = set()
    trading: set[str] = set()
    for r in _raw("acecqa-providers"):
        prof = profile.get(r["Provider Approval Number"])
        if not prof:
            continue
        if prof["name_withheld"] == "true" and r["Provider Approval Number"] not in INSTITUTIONS:
            # Classed as a person or a trust, or any other person signal (a title, an estate,
            # a family trust, a company acting as trustee of a trust named after a person).
            if prof["entity_form"] in PERSON_FORMS or name_has_person_signal(r["Legal Name"]):
                person.add(_norm(r["Legal Name"]))
            # A withheld provider's trading name is nulled without its own note.
            if name_has_person_signal(r["Trading Name"]):
                trading.add(_norm(r["Trading Name"]))
        if prof["trading_name_note"]:
            trading.add(_norm(r["Trading Name"]))
    for r in _raw("acecqa-services"):
        svc = services.get(r["ServiceApprovalNumber"])
        if svc and svc["service_name_note"]:
            service_names.add(_norm(r["ServiceName"]))
    for names in (person, service_names, trading):
        names.discard("")
    # Each source found its names; an empty set would prove nothing.
    assert len(person) > 1000 and len(service_names) > 1000 and len(trading) > 100
    return {"person": person | service_names, "trading": trading}


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def _site_leaks(folder: Path, names: set[str]) -> dict[str, int]:
    leaks = {}
    for path in sorted(folder.glob("*.json")):
        n = sum(1 for s in _strings(json.loads(path.read_text())) if _norm(s) in names)
        if n:
            leaks[path.name] = n
    return leaks


def test_no_withheld_person_name_is_a_value_in_the_published_site_data(withheld):
    assert (SITE_DATA / "services.json").exists(), "site data is committed and must be present"
    leaks = _site_leaks(SITE_DATA, withheld["person"])
    assert not leaks, f"withheld names published (file: count): {leaks}"


def test_the_site_check_catches_a_planted_name(withheld, tmp_path):
    # Proof the check can fail: one withheld name, in different case, nested in a published file.
    name = sorted(withheld["person"])[0].upper().replace(" ", "  ")
    (tmp_path / "providers.json").write_text(json.dumps({"PR-0": {"n": name, "pa": []}}))
    (tmp_path / "clean.json").write_text(json.dumps({"rows": [["SE-0", "Example Early Learning"]]}))
    assert _site_leaks(tmp_path, withheld["person"]) == {"providers.json": 1}


def test_no_withheld_trading_name_is_shown_as_a_service_name(withheld):
    assert (SITE_DATA / "services.json").exists(), "site data is committed and must be present"
    raw = json.loads((SITE_DATA / "services.json").read_text())
    at = raw["fields"].index("n")
    n = sum(1 for row in raw["rows"] if row[at] and _norm(row[at]) in withheld["trading"])
    assert n == 0, f"{n} service names repeat a withheld trading name"


def test_no_withheld_person_name_is_a_cell_in_a_committed_derived_table(withheld):
    leaks = {}
    for path in sorted(PROCESSED.glob("*.csv")):
        if path.name in REGISTER_COPIES:
            continue
        hits = [
            col
            for r in _rows(path)
            for col, v in r.items()
            if v and any(_norm(part) in withheld["person"] for part in _cell_values(v))
        ]
        if hits:
            leaks[path.name] = dict(sorted(Counter(hits).items()))
    assert leaks == KNOWN_OPEN, f"withheld names in committed tables (file: column counts): {leaks}"


def test_spelling_variants_are_the_same_name():
    assert _norm("Mary-Anne  O\u2019Example") == _norm("mary anne o'example")
    assert list(_cell_values("First Name | Second Name")) == [
        "First Name | Second Name",
        "First Name",
        "Second Name",
    ]
