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


# Providers whose trading name reads as a run of capitalised words, as a person's name does, and is
# plainly a business name that a centre of theirs also carries. The owner keeps those (2027-01-01:
# "if it's a business name you keep it"). Each was read by hand on 2027-01-02: none gives a person's
# name. A provider not listed here fails the check until someone has read its trading name.
BUSINESS_TRADING_NAMES = frozenset(
    """
    PR-00000994 PR-00001046 PR-00002549 PR-00007591 PR-00007691
    PR-00008289 PR-00009917 PR-00010170 PR-00011049 PR-00011377
    PR-00012020 PR-00012118 PR-40000381 PR-40000557 PR-40003049
    PR-40005595 PR-40005963 PR-40006324 PR-40006938 PR-40007425
    PR-40009134 PR-40013247 PR-40026021 PR-40027155 PR-40027540
    PR-40033333
    """.split()
)


def _name_words(value: str) -> list[str]:
    """The words of a name, a possessive as the name it is made from."""
    return [w.removesuffix("'s") for w in re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)*", _norm(value))]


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
            # Those read by hand as business names are left out.
            if (
                name_has_person_signal(r["Trading Name"])
                and r["Provider Approval Number"] not in BUSINESS_TRADING_NAMES
            ):
                trading.add(_norm(r["Trading Name"]))
        if prof["trading_name_note"]:
            trading.add(_norm(r["Trading Name"]))
    for r in _raw("acecqa-services"):
        svc = services.get(r["ServiceApprovalNumber"])
        if svc and svc["service_name_note"]:
            service_names.add(_norm(r["ServiceName"]))
    for names in (person, service_names, trading):
        names.discard("")
    # Each source found its names; an empty set would prove nothing. Few service names are left
    # since business names are kept: those that give a full name.
    assert len(person) > 1000 and len(service_names) > 40 and len(trading) > 100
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


def _shown_services() -> list[tuple[str, str]]:
    """Approval number and name of each service the site names, on the map or not."""
    assert (SITE_DATA / "services.json").exists(), "site data is committed and must be present"
    raw = json.loads((SITE_DATA / "services.json").read_text())
    at = raw["fields"].index("n")
    return [(row[0], row[at]) for row in raw["rows"] + raw["off_map"] if row[at]]


def _repeats(shown: list[tuple[str, str]], names: set[str]) -> int:
    return sum(1 for _, name in shown if _norm(name) in names)


def test_no_withheld_trading_name_is_shown_as_a_service_name(withheld):
    n = _repeats(_shown_services(), withheld["trading"])
    assert n == 0, f"{n} service names repeat a withheld trading name"


def test_the_trading_name_check_catches_each_planted_name(withheld):
    assert all(
        _repeats([("SE-0", name.upper())], withheld["trading"]) for name in withheld["trading"]
    )


@pytest.mark.parametrize("table", ["provider-profile", "enforcement-by-provider"])
def test_a_trading_name_that_reads_as_a_persons_is_shown_only_when_a_centre_carries_it(table):
    # Two companies trade under a person's full name, and a first version of the rule showed them.
    # Read from the name alone, so it does not rest on what the pipeline noted as withheld.
    centres = {_norm(name) for _, name in _shown_services()}
    shown = {
        r["provider_approval_number"]: r["trading_name"]
        for r in _rows(PROCESSED / f"{table}.csv")
        if r["trading_name"]
    }
    assert len(shown) > 300
    leaks = [
        pr
        for pr, name in shown.items()
        if name_has_person_signal(name) and _norm(name) not in centres
    ]
    assert not leaks, f"{leaks} show a trading name that may be a person's"


def _gives(name: str, person: str) -> bool:
    """True when a name holds the first word of a person's name and, whole or as 'Examples', the
    last: 'Jane Examples - Sunbeams' gives 'Jane Ann Example'."""
    words, own = _name_words(name), _name_words(person)
    return len(own) > 1 and own[0] in words and bool({own[-1], f"{own[-1]}s"} & set(words))


def test_no_service_shown_gives_the_name_of_the_person_who_holds_its_approval():
    people = {
        r["Provider Approval Number"]: r["Legal Name"]
        for r in _raw("acecqa-providers")
        if name_has_person_signal(r["Legal Name"]) and "pty" not in r["Legal Name"].lower()
    }
    del people["PR-00003468"]  # Gowrie NSW: an organisation registered without a legal form
    holder = {
        r["ServiceApprovalNumber"]: people.get(r["Provider Approval Number"])
        for r in _raw("acecqa-services")
    }
    assert len(people) > 500
    leaks = [se for se, name in _shown_services() if holder.get(se) and _gives(name, holder[se])]
    assert not leaks, f"{leaks} give the name of the person who holds the approval"


def test_a_persons_name_is_found_in_a_service_name():
    assert _gives("Jane Examples - Sunbeams", "Jane Ann Example")
    assert _gives("JANE O\u2019EXAMPLE'S OOSH", "Jane O'Example")
    assert not _gives("Jane Street OOSH", "Jane Example")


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
    assert not leaks, f"withheld names in committed tables (file: column counts): {leaks}"


def test_spelling_variants_are_the_same_name():
    assert _norm("Mary-Anne  O\u2019Example") == _norm("mary anne o'example")
    assert list(_cell_values("First Name | Second Name")) == [
        "First Name | Second Name",
        "First Name",
        "Second Name",
    ]
