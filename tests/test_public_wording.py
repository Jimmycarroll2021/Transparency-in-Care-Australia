"""Wording rules for everything the public can read (audit of 2026-12-22).

ACECQA publishes the National Registers; state and territory regulatory authorities issue the
ratings and approvals. ACECQA asked this project not to write "ACECQA rating", "ACECQA approval",
"ACECQA service" or "ACECQA provider" (docs/03-handover.md). The rule covers the site, its data
files, the committed tables and the notes the scripts write into them.

In the committed CSV tables only the columns this project writes are read. A regulator's own
words are copied as printed, and must never stop a scheduled refresh.

The dash rule covers the words this project writes. Names and text copied from a register are
left as the regulator printed them.
"""

from __future__ import annotations

import ast
import csv
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
SLIP = re.compile(r"ACECQA(?:'s|\u2019s)?\s+(?:ratings?|approvals?|services?|providers?)\b", re.I)
DASH = re.compile("[\u2012-\u2015]")

# The site's code, and the drawing the share card is made from.
SITE_SOURCE = sorted(
    p for p in (ROOT / "site" / "src").rglob("*") if p.suffix in {".ts", ".tsx", ".svg"}
)
PUBLIC_TEXT = sorted(p for p in (ROOT / "site" / "public").iterdir() if p.is_file())
WRITTEN = [ROOT / "docs" / "media-brief.md", ROOT / "README.md"]
SUMMARIES = sorted((ROOT / "data" / "processed").glob("*.json")) + sorted(
    (ROOT / "site" / "public" / "data").glob("*.json")
)
TABLES = sorted((ROOT / "data" / "processed").glob("*.csv"))
OUR_COLUMNS = {
    "note",
    "join_note",
    "trading_name_note",
    "service_name_note",
    "coverage_note",
    "service_count_basis",
    "priority_reasons",
    "caveat",
    "link_reason",
}


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def _written_strings(path: Path) -> list[str]:
    """The strings a script can write out: every string in it that is not a docstring."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


@pytest.mark.parametrize("path", SITE_SOURCE + PUBLIC_TEXT + WRITTEN + SUMMARIES, ids=_rel)
def test_no_public_file_calls_a_rating_approval_service_or_provider_acecqas(path):
    found = SLIP.findall(path.read_text(encoding="utf-8"))
    assert not found, f"{_rel(path)}: {sorted(set(found))}"


@pytest.mark.parametrize("path", TABLES, ids=_rel)
def test_no_note_this_project_writes_into_a_table_uses_that_wording(path):
    with path.open(encoding="utf-8", newline="") as handle:
        found = {
            (column, match)
            for row in csv.DictReader(handle)
            for column in OUR_COLUMNS & row.keys()
            for match in SLIP.findall(row[column] or "")
        }
    assert not found, f"{_rel(path)}: {sorted(found)}"


@pytest.mark.parametrize("path", sorted((ROOT / "scrapers").glob("*.py")), ids=_rel)
def test_no_script_writes_that_wording_into_a_table(path):
    found = [s for s in _written_strings(path) if SLIP.search(s)]
    assert not found, f"{_rel(path)}: {[s[:80] for s in found]}"


def test_the_script_check_reads_strings_and_skips_docstrings(tmp_path):
    script = tmp_path / "x.py"
    script.write_text('"""An ACECQA provider."""\nNOTE = f"no ACECQA provider for {1}"\n')
    assert _written_strings(script) == ["no ACECQA provider for "]


@pytest.mark.parametrize("path", SITE_SOURCE + PUBLIC_TEXT + WRITTEN, ids=_rel)
def test_no_em_or_en_dash_in_the_words_this_project_writes(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    found = [f"{n}: {ln.strip()[:80]}" for n, ln in enumerate(lines, 1) if DASH.search(ln)]
    assert not found, f"{_rel(path)}: {found[:5]}"


def test_no_em_or_en_dash_in_the_notes_the_site_data_carries():
    # meta.json holds this project's own coverage and attribution notes; the other data files
    # hold names as the registers print them.
    text = (ROOT / "site" / "public" / "data" / "meta.json").read_text(encoding="utf-8")
    assert not DASH.search(json.dumps(json.loads(text), ensure_ascii=False))


def _registers() -> list[tuple[str, str]]:
    src = (ROOT / "site" / "src" / "lib" / "registers.ts").read_text(encoding="utf-8")
    return re.findall(r'code: "(\w+)",\s*name: "[^"]+",\s*url: "([^"]+)"', src)


def test_every_register_link_is_an_https_government_address():
    registers = _registers()
    assert registers, "registers.ts could not be read"
    codes = [code for code, _ in registers]
    assert len(set(codes)) == len(codes)
    for code, url in registers:
        parts = urlparse(url)
        assert parts.scheme == "https" and (parts.hostname or "").endswith(".gov.au"), code


def test_the_register_counts_written_as_words_match_the_register_list():
    codes = [code for code, _ in _registers()]
    words = {6: "six", 7: "seven", 8: "eight", 9: "nine"}
    method = (ROOT / "site" / "src" / "app" / "method" / "page.tsx").read_text(encoding="utf-8")
    atlas = (ROOT / "site" / "src" / "app" / "atlas.tsx").read_text(encoding="utf-8")
    assert f"Actions come from {words[len(codes)]} enforcement registers" in method
    states = [c for c in codes if c != "CTH"]
    assert f"published by {words[len(states)]} state and territory regulatory authorities" in atlas


ACT_CREDIT = (
    "ACT entries: \u00a9 Australian Capital Territory, used under CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/). This site sorts each entry into its own "
    "categories and withholds some text."
)


@pytest.mark.parametrize(
    "name",
    [
        "site/src/lib/registers.ts",  # the method page, beside the ACT register
        "site/public/data/meta.json",  # the About panel's attribution list
        "site/public/llms.txt",
        "README.md",
        "docs/ops/AGENT-RUNBOOK.md",
    ],
)
def test_the_act_licence_credit_is_given_in_the_owners_words(name):
    # The ACT register is CC BY 4.0: the credit, the licence and the statement of what was
    # changed go wherever ACT entries are shown or described (owner approved 2026-12-22).
    text = (ROOT / name).read_text(encoding="utf-8")
    if name.endswith(".json"):
        assert ACT_CREDIT in json.loads(text)["attribution"]
    else:
        assert ACT_CREDIT in " ".join(text.split())


@pytest.mark.parametrize(
    "name",
    [
        "site/public/llms.txt",
        "docs/media-brief.md",
        "site/src/app/share-card.svg",
        "site/src/app/about/page.tsx",
    ],
)
def test_the_written_summaries_say_no_action_is_not_evidence(name):
    assert "is not evidence" in (ROOT / name).read_text(encoding="utf-8")


def test_the_coverage_notes_are_in_plain_words():
    # Shown beside every service: what its state's register covers.
    meta = json.loads((ROOT / "site" / "public" / "data" / "meta.json").read_text())
    jargon = re.compile(r"\b(?:HTML|PDFs?|CCS|ECRU|CTH|keys?|discretionary|rolling|onward|live)\b")
    assert len(meta["coverage"]) == 8
    for state, note in meta["coverage"].items():
        assert not jargon.search(note), (state, jargon.search(note).group())
