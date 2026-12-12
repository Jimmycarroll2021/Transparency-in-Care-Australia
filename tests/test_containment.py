"""Containment: a name the pipeline withheld because it may name a person never appears in a
committed derived file or in the published site data (CLAUDE.md, privacy: default deny).

The withheld values are not stored anywhere derived, so the test reads them from the raw National
Registers snapshot the current outputs were built from. It reports where a leak is, never the name.
"""

import csv
import gzip
import json
from collections import Counter
from pathlib import Path

import pytest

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


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()


PERSON_FORMS = {"likely_individual", "trust_or_trustee"}
# Copies of the National Registers themselves, committed by the owner's decision of 2026-10-30.
REGISTER_COPIES = {"acecqa-providers-latest.csv", "acecqa-services-latest.csv"}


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
    trading: set[str] = set()
    for r in _raw("acecqa-providers"):
        prof = profile.get(r["Provider Approval Number"])
        if not prof:
            continue
        if prof["name_withheld"] == "true" and prof["entity_form"] in PERSON_FORMS:
            person.add(_norm(r["Legal Name"]))
        if prof["trading_name_note"]:
            trading.add(_norm(r["Trading Name"]))
    for r in _raw("acecqa-services"):
        svc = services.get(r["ServiceApprovalNumber"])
        if svc and svc["service_name_note"]:
            person.add(_norm(r["ServiceName"]))
    person.discard("")
    trading.discard("")
    # The fixture found the withheld names; an empty set would prove nothing.
    assert len(person) > 1000 and len(trading) > 100
    return {"person": person, "trading": trading}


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
    if not (SITE_DATA / "services.json").exists():
        pytest.skip("site data not built")
    leaks = _site_leaks(SITE_DATA, withheld["person"])
    assert not leaks, f"withheld names published (file: count): {leaks}"


def test_the_site_check_catches_a_planted_name(withheld, tmp_path):
    # Proof the check can fail: one withheld name, in different case, nested in a published file.
    name = sorted(withheld["person"])[0].upper()
    (tmp_path / "providers.json").write_text(json.dumps({"PR-0": {"n": name, "pa": []}}))
    (tmp_path / "clean.json").write_text(json.dumps({"rows": [["SE-0", "Example Early Learning"]]}))
    assert _site_leaks(tmp_path, withheld["person"]) == {"providers.json": 1}


def test_no_withheld_trading_name_is_shown_as_a_service_name(withheld):
    if not (SITE_DATA / "services.json").exists():
        pytest.skip("site data not built")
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
            col for r in _rows(path) for col, v in r.items() if v and _norm(v) in withheld["person"]
        ]
        if hits:
            leaks[path.name] = dict(sorted(Counter(hits).items()))
    assert not leaks, f"withheld names in committed tables (file: column counts): {leaks}"
