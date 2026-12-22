"""The ACT (CECA) Enforcement Actions register: parsing and snapshot safety.

Every page here is synthetic, written in the shape of the genuine pages (an index with one table
per region, and one page per entry of labelled paragraphs). No real service, provider or person is
named and no real approval number is used. Nothing is fetched: fetch is replaced in every test, and
snapshots, sidecars and processed outputs are written under tmp_path only.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from scrapers import common, reparse_offline
from scrapers import parse_act_enforcement as act
from scrapers.common import Fetched

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2099, 1, 1, 5, 0, tzinfo=timezone.utc)
WRITTEN = "2099-01-01T0500Z.json.gz"  # the name write_snapshot gives a capture finished at NOW
PLANTED = "2099-01-01T0300Z.json.gz"
OLDER_PLANTED = "2099-01-01T0200Z.json.gz"
BASE = act.INDEX_URL + "/regions"
# Text that appears only in the body of the fake bad pages: it must never reach a log or a note.
PAGE_TEXT = "Incident reference QX7 for this request"
# A made-up individual, for the withholding tests. No part of it may reach any output or log.
PERSON = "Zorvane Quillfeather"
NOTICE = "<p>Families wishing to see a record should approach the service directly.</p>"
FOOTER = '<footer class="act-footer"><p>Acknowledgement of Country</p></footer>'


# ---- pages ------------------------------------------------------------------------------------


def entry_url(i: int, region: str = "northside") -> str:
    return f"{BASE}/{region}/example-early-learning-{i}"


def entry_page(i: int = 1, *, url: str | None = None, **fields) -> str:
    """One entry page. `fields` replaces a printed value by label; None leaves the line out."""
    url = url or entry_url(i)
    printed = {
        "Suburb": "Exampleton",
        "Service ID": f"SE-{40000000 + i:08d}",
        "Service Name": f"Example Early Learning Centre {i}",
        "Provider Name": "Example Early Learning Pty Ltd",
        "Provider ID": f"PR-{40000000 + i:08d}",
        "Reason for Enforcement Action (summarised)": "Children were not adequately supervised.",
        "Areas of Breach": "</p><p>s 165(1) \u2014 Offence to inadequately supervise children</p>"
        "<p>167(1) Offence relating to protection of children from harm and hazards",
        "Date of Enforcement Action": "21/09/2098",
        "Type of Enforcement": "Compliance notice issued",
        "Details of Enforcement Action Taken (summarised)": "The provider must:</p>"
        "<ul><li>review its supervision plan;</li><li>train its staff.</li></ul><p>",
        **fields,
    }
    lines = "".join(
        f"<p><strong>{label}</strong>: {value}</p>"
        for label, value in printed.items()
        if value is not None
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Example Early Learning Centre {i} - ACT Government</title>
<meta name="dcterms.identifier" content="{url}">
</head><body>
<main class="act-body"><h1>Example Early Learning Centre {i}</h1>
<div class="toc"></div>
<div id="TOCScannableArea">{lines}<hr>{NOTICE}</div>
</main>
{FOOTER}
</body>
</html>
"""


def index_page(urls: list[str], *, empty_regions: int = 1) -> str:
    """The register index: one table for the entries, `empty_regions` regions with none, and the
    summary count table, which is not a table of entries."""
    rows = "".join(
        f'<tr><td>Example Early Learning Centre</td><td><a href="{u}">30 November 2098</a></td></tr>'
        for u in urls
    )
    table = (
        "<table><thead><tr><th>Title</th><th>Date released</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        if urls
        else "<p>No results were found</p>"
    )
    empty = "".join(
        '<div class="act-accordion__section"><a class="act-accordion__section__heading">'
        f"<span>Emptyside {n}</span></a><div><p>No results were found</p></div></div>"
        for n in range(empty_regions)
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{act.REGISTER_HEADING} - ACT Government</title>
<meta name="dcterms.identifier" content="{act.INDEX_URL}">
</head><body>
<nav><a href="{act.INDEX_URL}">{act.REGISTER_HEADING}</a></nav>
<main class="act-body"><h1>{act.REGISTER_HEADING}</h1>
<h2>Enforcement actions by region</h2>
<div class="act-accordion__section"><a class="act-accordion__section__heading">
<span>Northside</span></a><div>{table}</div></div>
{empty}
<h2>Enforcement actions summary</h2>
<table><thead><tr><th>Type</th><th>2098-99 (FYTD)</th></tr></thead>
<tbody><tr><td>Compliance notice</td><td>14</td></tr></tbody></table>
</main>
{FOOTER}
</body>
</html>
"""


def challenge_page() -> str:
    """A bot-check page answered with HTTP 200."""
    return (
        "<!DOCTYPE html><html><head><title>Request unsuccessful</title></head><body>"
        f"<h1>Please wait</h1><p>{PAGE_TEXT}</p></body></html>"
    )


def site(n: int, **page_fields) -> dict[str, str]:
    """address -> html for a register of `n` entries."""
    urls = [entry_url(i) for i in range(1, n + 1)]
    pages = {u: entry_page(i, url=u, **page_fields) for i, u in enumerate(urls, 1)}
    return {act.INDEX_URL: index_page(urls), **pages}


def saved(url: str, html: str, **over) -> dict:
    """One page as the bundle holds it."""
    return {
        "url": url,
        "final_url": url,
        "status": 200,
        "fetched_at": NOW.isoformat(),
        "sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
        "body": html,
        **over,
    }


def bundle_of(pages: dict[str, str]) -> dict:
    index = pages[act.INDEX_URL]
    return {
        "index": saved(act.INDEX_URL, index),
        "pages": [saved(u, h) for u, h in pages.items() if u != act.INDEX_URL],
    }


def rows_of(pages: dict[str, str]) -> list[dict]:
    return act.parse_bundle(
        bundle_of(pages),
        captured_at=NOW.isoformat(),
        source_snapshot=f"data/raw/{act.SOURCE}/{WRITTEN}",
    )


def one_row(**fields) -> dict:
    (row,) = rows_of(site(1, **fields))
    return row


# ---- set-up for main() ------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path, monkeypatch):
    """main() pointed at tmp_path: raw snapshots, processed outputs, reparse marker; no network."""
    raw = tmp_path / "data" / "raw"
    src = raw / act.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(act, "RAW_DIR", raw)
    monkeypatch.setattr(act, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_now", lambda: NOW)
    monkeypatch.setattr(act, "fetch", lambda *a, **k: pytest.fail("no network in tests"))
    common.reset_skipped_snapshots()
    yield SimpleNamespace(root=tmp_path, src=src, processed=processed)
    common.reset_skipped_snapshots()


def serve(monkeypatch, pages: dict, *, final: dict[str, str] | None = None) -> list[str]:
    """Answer fetch from `pages` (address -> html, or an exception to raise). Returns the list
    of addresses asked for, in order."""
    asked: list[str] = []

    def fetch(url, **kwargs):
        asked.append(url)
        answer = pages[url]
        if isinstance(answer, Exception):
            raise answer
        return Fetched(
            url=url,
            final_url=(final or {}).get(url, url),
            status=200,
            content=answer if isinstance(answer, bytes) else answer.encode("utf-8"),
            content_type="text/html; charset=utf-8",
            last_modified=None,
            etag=None,
            fetched_at=NOW.isoformat(),
        )

    monkeypatch.setattr(act, "fetch", fetch)
    return asked


def put(src: Path, name: str, pages: dict[str, str] | str | bytes, **meta) -> Path:
    """A capture and its sidecar, as the collector leaves them. `pages` may instead be the text
    to save (gzipped here) or the file's bytes as they are."""
    path = src / name
    if isinstance(pages, dict):
        pages = json.dumps(bundle_of(pages))
    path.write_bytes(pages if isinstance(pages, bytes) else gzip.compress(pages.encode("utf-8")))
    sidecar = {
        "source": act.SOURCE,
        "url": act.INDEX_URL,
        "final_url": act.INDEX_URL,
        "status": 200,
        "fetched_at": f"{name[:10]}T00:00:00+00:00",
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return path


def data_files(src: Path) -> list[str]:
    return sorted(p.name for p in src.iterdir() if not p.name.endswith(".meta.json"))


def published(env) -> list[dict[str, str]]:
    with (env.processed / f"{act.OUTPUT_NAME}.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def provenance(env) -> dict:
    return json.loads((env.processed / f"{act.OUTPUT_NAME}.provenance.json").read_text())


def http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", act.INDEX_URL)
    return httpx.HTTPStatusError(
        "refused", request=request, response=httpx.Response(status, request=request)
    )


# ---- parsing ----------------------------------------------------------------------------------


def test_an_entry_is_read_field_by_field():
    row = one_row()
    assert row["jurisdiction"] == "ACT"
    assert row["source_register"] == act.INDEX_URL
    assert row["source_document"] == act.INDEX_URL  # never the entry's own address
    assert row["source_snapshot"] == f"data/raw/{act.SOURCE}/{WRITTEN}"
    assert row["captured_at"] == NOW.isoformat()
    assert row["service_approval_number"] == "SE-40000001"
    assert row["provider_approval_number"] == "PR-40000001"
    assert row["service_name"] == "Example Early Learning Centre 1"
    assert row["provider_name"] == "Example Early Learning Pty Ltd"
    assert (row["address"], row["suburb"], row["state"], row["postcode"]) == (
        None,
        "Exampleton",
        "ACT",
        None,
    )
    assert row["action_type"] == "compliance_notice"
    assert row["action_type_raw"] == "Compliance notice issued"
    assert row["reason"] == "Children were not adequately supervised."
    assert (
        row["legal_references"]
        == [
            "s 165(1) \u2014 Offence to inadequately supervise children",  # the long dash is the register's
            "167(1) Offence relating to protection of children from harm and hazards",
        ]
    )
    assert (row["date_issued"], row["date_issued_raw"]) == ("2098-09-21", "21/09/2098")
    assert row["notes"] is None
    assert len(row["record_id"]) >= 12


def test_the_families_notice_after_the_rule_is_not_part_of_the_entry():
    """Not in any field, and not in the record id: a reworded notice must not move every id."""
    row = one_row()
    assert all("Families wishing" not in str(v) for v in row.values())
    pages = {u: h.replace(NOTICE, "<p>A reworded notice.</p>") for u, h in site(1).items()}
    assert rows_of(pages)[0]["record_id"] == row["record_id"]


def test_approval_numbers_are_normalised_and_the_printed_value_is_kept():
    row = one_row(**{"Service ID": "se 40000077", "Provider ID": "PR40000088"})
    assert (row["service_approval_number"], row["service_approval_number_raw"]) == (
        "SE-40000077",
        "se 40000077",
    )
    assert (row["provider_approval_number"], row["provider_approval_number_raw"]) == (
        "PR-40000088",
        "PR40000088",
    )


def test_a_value_that_is_not_printed_stays_null_with_a_note():
    fields = {"Service ID": "", "Provider ID": "", "Provider Name": ""}
    assert act.entry_problem(entry_page(1, **fields), url=entry_url(1), status=200) is None
    row = one_row(**fields)
    assert row["service_approval_number"] is None and row["service_approval_number_raw"] is None
    assert row["provider_approval_number"] is None and row["provider_approval_number_raw"] is None
    assert row["provider_name"] is None
    assert row["notes"] == (
        "no service approval number read; no provider approval number read; "
        "provider name not printed"
    )


def test_a_date_that_is_not_a_day_month_year_is_not_guessed():
    row = one_row(**{"Date of Enforcement Action": "September 2098"})
    assert (row["date_issued"], row["date_issued_raw"]) == (None, None)
    assert row["notes"] == "date of enforcement action not read"
    row = one_row(**{"Date of Enforcement Action": "31/02/2098"})
    assert (row["date_issued"], row["date_issued_raw"]) == (None, "31/02/2098")


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("Compliance notice issued", "compliance_notice"),
        ("Notice of suspension issued", "approval_suspended"),
        ("Condition imposed", "condition_imposed"),
        ("Emergency Action Notice issued", "emergency_action_notice"),
        ("Enforceable undertaking", "enforceable_undertaking"),
        ("Cancellation of service approval", "approval_cancelled"),
        ("Amendment of provider approval", "approval_amended"),
        ("Prosecution", "prosecution"),
        # Not a new action of that kind, or not a wording seen on the register: never guessed.
        ("Notice of suspension lifted", "other"),
        ("Compliance notice withdrawn", "other"),
        ("Letter about a compliance notice", "other"),
        ("Something new", "other"),
    ],
)
def test_the_printed_type_is_mapped_only_when_its_wording_is_known(printed, expected):
    row = one_row(**{"Type of Enforcement": printed})
    assert (row["action_type"], row["action_type_raw"]) == (expected, printed)


def test_a_provider_who_is_an_individual_is_withheld():
    url = f"{BASE}/northside/zorvane-quillfeather-family-day-care"
    pages = {
        act.INDEX_URL: index_page([url]),
        url: entry_page(
            1,
            url=url,
            **{
                "Provider Name": PERSON,
                "Service Name": "Quillfeather Family Day Care",
                "Reason for Enforcement Action (summarised)": f"{PERSON} did not supervise.",
            },
        ),
    }
    (row,) = rows_of(pages)
    assert row["provider_name"] is None and row["service_name"] is None
    assert row["reason"] is None and row["legal_references"] == []
    assert row["action_type_raw"] == common.ACTION_TYPE_RAW_WITHHELD
    assert row["action_type"] == "compliance_notice"  # structured values stay
    assert row["service_approval_number"] == "SE-40000001"
    for fixed in (act.INDIVIDUAL_NOTE, common.FREE_TEXT_WITHHELD_NOTE):
        assert fixed in row["notes"]
    text = json.dumps(row, default=str).lower()
    assert "zorvane" not in text and "quillfeather" not in text


def test_a_name_withheld_on_one_entry_is_not_printed_by_another():
    """The prose rule: the second entry's reason repeats the first entry's individual."""
    first, second = entry_url(1), entry_url(2)
    pages = {
        act.INDEX_URL: index_page([first, second]),
        first: entry_page(1, url=first, **{"Provider Name": PERSON}),
        second: entry_page(
            2,
            url=second,
            **{"Reason for Enforcement Action (summarised)": f"Staff of {PERSON} were absent."},
        ),
    }
    rows = rows_of(pages)
    assert rows[1]["reason"] is None and common.PROSE_WITHHELD_NOTE in rows[1]["notes"]
    assert "quillfeather" not in json.dumps(rows, default=str).lower()


def test_no_row_carries_an_entry_page_address():
    """An entry's address is built from its title, and the name rules may withhold that title
    (the shared name rule runs when the table is written, after this parser). So the address is
    never written, and every row links to the register page."""
    rows = rows_of(site(3))
    assert {r["source_document"] for r in rows} == {act.INDEX_URL}
    assert "example-early-learning" not in json.dumps(rows, default=str)


def test_record_ids_are_unique_and_do_not_move_when_the_order_changes():
    pages = site(4)
    forward = {r["service_approval_number"]: r["record_id"] for r in rows_of(pages)}
    index, *entries = pages.items()
    backward = {
        r["service_approval_number"]: r["record_id"] for r in rows_of(dict([index, *entries[::-1]]))
    }
    assert len(set(forward.values())) == 4
    assert forward == backward


def test_no_working_column_is_written_and_the_columns_match_the_schema():
    schema = json.loads((ROOT / act.SCHEMA_PATH).read_text())
    assert set(act.FIELDNAMES) <= set(schema["properties"])
    assert set(schema["required"]) <= set(act.FIELDNAMES)
    assert not [name for name in act.FIELDNAMES if name.startswith("_")]


# ---- the index --------------------------------------------------------------------------------


def test_the_index_lists_each_entry_once_in_order_and_ignores_the_summary_table():
    urls = [entry_url(i) for i in (3, 1, 2)]
    html = index_page([*urls, urls[0]], empty_regions=2)
    assert act.check_index(html, status=200, final_url=act.INDEX_URL) == (None, urls)


def test_an_index_with_no_entry_passes_the_check_with_no_links():
    assert act.check_index(index_page([]), status=200, final_url=act.INDEX_URL) == (None, [])


@pytest.mark.parametrize(
    "link",
    [
        "https://example.org/enforcement-actions-register/regions/northside/elsewhere",
        "https://www.act.gov.au/form/enforcement-actions-register/regions/northside/elsewhere",
        "http://www.act.gov.au/education-and-training/education-service-providers/"
        "regulating-early-childhood-education-and-care/enforcement-actions-register/regions/n/x",
        f"{BASE}/northside/%2e%2e/%2e%2e/x",
        f"{BASE}/northside/..%2fx",
        f"{BASE}/northside/../../../../form/x",
        f"{BASE}/northside/x?sq_content_src=1",
    ],
)
def test_an_entry_link_outside_the_register_is_never_followed(link):
    problem, links = act.check_index(index_page([entry_url(1), link]), status=200)
    assert problem == act.LINK_OUTSIDE_REGISTER and links == []


def test_an_entry_the_index_prints_outside_its_tables_is_a_page_the_parser_cannot_read():
    html = index_page([entry_url(1)]).replace(
        "<h2>Enforcement actions summary</h2>",
        f'<p><a href="{entry_url(9)}">Another entry</a></p><h2>Enforcement actions summary</h2>',
    )
    problem, links = act.check_index(html, status=200)
    assert problem.startswith("register page the parser cannot read") and links == []


@pytest.mark.parametrize(
    ("html", "kwargs", "starts"),
    [
        (challenge_page(), {}, "not the register page"),
        (index_page([entry_url(1)]), {"status": 403}, "not the register page: HTTP status 403"),
        (
            index_page([entry_url(1)]),
            {"final_url": "https://www.act.gov.au/search"},
            "not the register page: answered from another address",
        ),
        (index_page([entry_url(1)]).split("<h2>Enforcement actions summary")[0], {}, "page cut"),
        (
            index_page([entry_url(1)]).replace("Enforcement actions by region", "Other things"),
            {},
            "not the register page: no entries by region section",
        ),
    ],
)
def test_an_index_that_is_not_the_whole_register_page_is_refused(html, kwargs, starts):
    problem, links = act.check_index(html, **{"status": 200, **kwargs})
    assert problem.startswith(starts) and links == []
    assert PAGE_TEXT not in problem


# ---- an entry page ----------------------------------------------------------------------------


def test_a_genuine_shaped_entry_page_passes_the_check():
    assert act.entry_problem(entry_page(1), url=entry_url(1), status=200) is None


@pytest.mark.parametrize(
    ("html", "kwargs", "starts"),
    [
        (challenge_page(), {}, "not a register entry page"),
        (entry_page(1), {"status": 500}, "not a register entry page: HTTP status 500"),
        (
            entry_page(1),
            {"final_url": act.INDEX_URL},
            "not a register entry page: answered from another address",
        ),
        (entry_page(1, url=entry_url(2)), {}, "not a register entry page: the page names another"),
        (entry_page(1).split("<strong>Type of Enforcement")[0], {}, "page cut short"),
        (
            entry_page(1).split("<strong>Type of Enforcement")[0] + "</div></main></body></html>",
            {},
            "page cut short",
        ),
        (entry_page(1, **{"Type of Enforcement": None}), {}, "register entry page the parser"),
        (
            entry_page(1).replace('<meta name="dcterms.identifier"', '<meta name="x"'),
            {},
            "not a register entry page: the page does not name its own address",
        ),
        (
            entry_page(1).replace(
                "<hr>", "<p><strong>Type of Enforcement</strong>: Condition imposed</p><hr>"
            ),
            {},
            "register entry page the parser cannot read",
        ),
    ],
)
def test_an_entry_page_that_is_not_one_whole_entry_is_refused(html, kwargs, starts):
    problem = act.entry_problem(html, **{"url": entry_url(1), "status": 200, **kwargs})
    assert problem.startswith(starts)
    assert PAGE_TEXT not in problem and "example-early-learning" not in problem


def odd_layouts() -> dict[str, str]:
    """Entry pages laid out in a way the register has not used. Each would put text into a
    column that nothing screens for a name (a number as printed, the suburb, the service name),
    so each is refused whole, not read."""
    page = entry_page(1)
    provider_id = "<p><strong>Provider ID</strong>: PR-40000001</p>"
    suburb = "<p><strong>Suburb</strong>: Exampleton</p>"
    assert provider_id in page and suburb in page
    return {
        "a plain paragraph after the provider number": page.replace(
            provider_id, f"{provider_id}<p>{PERSON}</p>"
        ),
        "a name inside the provider number": entry_page(
            1, **{"Provider ID": f"PR-40000001 {PERSON}"}
        ),
        "a name inside the service number": entry_page(
            1, **{"Service ID": f"SE-40000001 ({PERSON})"}
        ),
        "a provider number in the service number field": entry_page(
            1, **{"Service ID": "PR-40000001"}
        ),
        "two fields in one paragraph": entry_page(
            1, **{"Suburb": f"Exampleton <strong>Provider Name</strong>: {PERSON}"}
        ),
        "a second line under the suburb": page.replace(suburb, f"{suburb}<p>{PERSON}</p>"),
        "the provider label printed without bold": page.replace(
            "<strong>Provider Name</strong>:", "Provider Name:"
        ),
        "the provider label renamed": page.replace("Provider Name", "Approved Provider"),
        "a label the register has not used": page.replace(
            "<hr>", f"<p><strong>Nominated Supervisor</strong>: {PERSON}</p><hr>"
        ),
        "a field left out": entry_page(1, **{"Suburb": None}),
        "a line break inside the service name": entry_page(
            1, **{"Service Name": f"Example Centre<br>Contact: {PERSON}"}
        ),
        "a line break inside the provider name": entry_page(
            1, **{"Provider Name": f"Example Early Learning Pty Ltd<br>{PERSON}"}
        ),
        "a line break inside the suburb": entry_page(1, **{"Suburb": f"Exampleton<br>{PERSON}"}),
        "a second label in plain bold": entry_page(
            1, **{"Suburb": f"Exampleton <b>Provider Name</b> {PERSON}"}
        ),
        "a link inside the service name": entry_page(
            1, **{"Service Name": f'Example Centre <a href="/x">{PERSON}</a>'}
        ),
        "a second label typed into a one-line value": entry_page(
            1, **{"Service Name": f"Example Centre Contact: {PERSON}"}
        ),
        "a second action after the closing rule": page.replace(
            NOTICE, f"<p><strong>Type of Enforcement</strong>: Condition imposed</p>{NOTICE}"
        ),
    }


@pytest.mark.parametrize("layout", list(odd_layouts()))
def test_an_entry_page_laid_out_another_way_is_refused_not_read(layout, env, monkeypatch):
    html = odd_layouts()[layout]
    problem = act.entry_problem(html, url=entry_url(1), status=200)
    assert problem.startswith("register entry page the parser cannot read")
    assert "Quillfeather" not in problem
    # And so the whole capture is refused: nothing is written.
    serve(monkeypatch, {**site(2), entry_url(1): html})
    assert act.main([]) == 1
    assert data_files(env.src) == [] and not env.processed.exists()


def test_bold_text_inside_a_reason_is_text_not_a_field():
    reason = "The provider did not <strong>adequately</strong> supervise children."
    html = entry_page(1, **{"Reason for Enforcement Action (summarised)": reason})
    assert act.entry_problem(html, url=entry_url(1), status=200) is None
    row = one_row(**{"Reason for Enforcement Action (summarised)": reason})
    assert row["reason"] == "The provider did not adequately supervise children."


# ---- a capture --------------------------------------------------------------------------------


def test_a_whole_capture_passes_with_one_row_per_entry():
    assert act.check_bundle(json.dumps(bundle_of(site(3)))) == (None, 3)


def test_a_capture_missing_a_listed_page_is_incomplete():
    bundle = bundle_of(site(3))
    del bundle["pages"][1]
    problem, rows = act.check_bundle(json.dumps(bundle))
    assert problem == "capture incomplete: 2 pages saved for the 3 entries the index lists"
    assert rows is None


def test_one_page_answered_for_two_addresses_is_refused():
    pages = site(3)
    pages[entry_url(3)] = pages[entry_url(2)]
    problem, _ = act.check_bundle(json.dumps(bundle_of(pages)))
    # Every entry page must print its own address, so a page cannot pass for another's.
    assert problem == "entry 3 of 3: not a register entry page: the page names another address"


def test_a_saved_page_that_no_longer_matches_its_checksum_is_refused():
    bundle = bundle_of(site(2))
    bundle["pages"][0]["body"] = bundle["pages"][0]["body"].replace("Exampleton", "Elsewhere")
    assert act.check_bundle(json.dumps(bundle))[0] == act.DAMAGED


def test_the_checks_are_pure(monkeypatch):
    monkeypatch.setattr(common, "_RUN_NAMES", None)
    pages = site(2, **{"Provider Name": PERSON})
    act.check_bundle(json.dumps(bundle_of(pages)))
    assert common.run_person_names() is None


# ---- main(): fetch mode -----------------------------------------------------------------------


def test_a_good_capture_is_written_once_whole_and_parsed(env, monkeypatch):
    pages = site(3)
    asked = serve(monkeypatch, pages)
    assert act.main([]) == 0
    assert asked == list(pages)  # the index, then each entry it lists, once
    assert data_files(env.src) == [WRITTEN]
    sidecar = json.loads((env.src / f"{WRITTEN}.meta.json").read_text())
    assert sidecar["url"] == act.INDEX_URL and sidecar["fetched_at"] == NOW.isoformat()
    assert sidecar["pages"] == 3
    bundle = json.loads(gzip.decompress((env.src / WRITTEN).read_bytes()))
    assert [p["url"] for p in bundle["pages"]] == list(pages)[1:]
    assert bundle["pages"][0]["body"] == pages[entry_url(1)]
    rows = published(env)
    assert [r["service_approval_number"] for r in rows] == [
        "SE-40000001",
        "SE-40000002",
        "SE-40000003",
    ]
    assert {r["source_document"] for r in rows} == {act.INDEX_URL}
    assert {r["captured_at"] for r in rows} == {NOW.isoformat()}
    assert {r["source_snapshot"] for r in rows} == {f"data/raw/{act.SOURCE}/{WRITTEN}"}
    assert provenance(env)["raw_inputs"] == [f"data/raw/{act.SOURCE}/{WRITTEN}"]
    assert provenance(env)["rows"] == 3


def refused_captures() -> dict[str, dict]:
    good = site(3)
    cut = good[entry_url(2)].split("<strong>Type of Enforcement")[0]
    return {
        "the index is a bot-check page": {**good, act.INDEX_URL: challenge_page()},
        "the index is cut short": {
            **good,
            act.INDEX_URL: good[act.INDEX_URL].split("<h2>Enforcement actions summary")[0],
        },
        "the index answers 403": {**good, act.INDEX_URL: http_error(403)},
        "robots.txt refuses the index": {**good, act.INDEX_URL: common.RobotsDisallowed("no")},
        "the index lists no entry": {act.INDEX_URL: index_page([])},
        "an entry page is cut short": {**good, entry_url(2): cut},
        "an entry page is cut short and closed": {
            **good,
            entry_url(2): cut + "</div></main></body></html>",
        },
        "an entry page is a bot-check page": {**good, entry_url(2): challenge_page()},
        "an entry page answers 500": {**good, entry_url(3): http_error(500)},
        "robots.txt refuses an entry page": {**good, entry_url(1): common.RobotsDisallowed("no")},
        "a connection fails": {**good, entry_url(3): httpx.ConnectError("down")},
        "an entry page is not UTF-8 text": {**good, entry_url(1): b"\xff\xfe\x00bad"},
        "one page answers for two addresses": {**good, entry_url(3): good[entry_url(2)]},
    }


@pytest.mark.parametrize("case", list(refused_captures()))
def test_a_capture_that_is_not_whole_writes_nothing_and_keeps_the_last_good_one(
    env, monkeypatch, caplog, case
):
    put(env.src, PLANTED, site(2))
    serve(monkeypatch, refused_captures()[case])
    with caplog.at_level(logging.DEBUG):
        assert act.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert data_files(env.src) == [PLANTED]  # nothing new in data/raw
    rows = published(env)
    assert len(rows) == 2
    assert {r["source_snapshot"] for r in rows} == {f"data/raw/{act.SOURCE}/{PLANTED}"}
    assert f"last good snapshot {PLANTED} used" in provenance(env)["notes"]
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert PAGE_TEXT not in logged and PAGE_TEXT not in provenance(env)["notes"]
    assert "example-early-learning" not in logged  # an entry's address may carry a name


@pytest.mark.parametrize("case", list(refused_captures()))
def test_a_capture_that_is_not_whole_with_no_good_one_to_keep_changes_nothing(
    env, monkeypatch, case
):
    env.processed.mkdir(parents=True)
    out = env.processed / f"{act.OUTPUT_NAME}.csv"
    out.write_text("previous good csv\n", encoding="utf-8")
    serve(monkeypatch, refused_captures()[case])
    assert act.main([]) == 1
    assert data_files(env.src) == []
    assert out.read_text(encoding="utf-8") == "previous good csv\n"


def test_no_entry_page_is_asked_for_when_the_index_is_refused(env, monkeypatch):
    asked = serve(monkeypatch, {**site(3), act.INDEX_URL: challenge_page()})
    assert act.main([]) == 1
    assert asked == [act.INDEX_URL]


def test_an_entry_redirected_to_another_address_is_refused(env, monkeypatch):
    pages = site(2)
    serve(monkeypatch, pages, final={entry_url(2): act.INDEX_URL})
    assert act.main([]) == 1
    assert data_files(env.src) == []


def test_a_shrunk_capture_is_refused_unless_accept_shrink(env, monkeypatch):
    put(env.src, PLANTED, site(6))
    serve(monkeypatch, site(2))
    assert act.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert data_files(env.src) == [PLANTED] and len(published(env)) == 6
    assert act.main(["--accept-shrink"]) == 0
    assert data_files(env.src) == [PLANTED, WRITTEN] and len(published(env)) == 2
    assert json.loads((env.src / f"{WRITTEN}.meta.json").read_text())["shrink_accepted"] is True
    # The accepted capture stays usable for a later offline run.
    assert act.main(["--skip-fetch"]) == 0 and len(published(env)) == 2


def test_a_refused_capture_does_not_bring_back_an_entry_the_register_dropped(env, monkeypatch):
    """The last good capture decides what is published, not an older one."""
    put(env.src, OLDER_PLANTED, site(5))
    put(env.src, PLANTED, site(4))
    serve(monkeypatch, {**site(4), entry_url(2): challenge_page()})
    assert act.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert [r["service_approval_number"] for r in published(env)] == [
        f"SE-{40000000 + i:08d}" for i in (1, 2, 3, 4)
    ]


# ---- the real reader over a pretend site: what is logged, and how fast --------------------------


def pretend_site(monkeypatch, pages: dict, *, robots: str = "User-agent: *\nCrawl-delay: 20\n"):
    """Point httpx at an in-memory site and let the collector use the project's real reader, so
    that httpx's own request log and the reader's retry and robots code all run. `pages` maps an
    address to html, to an HTTP status, or to another address to redirect to. Returns the list of
    waits the reader asked for."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        page = pages[str(request.url)]
        if isinstance(page, int):
            return httpx.Response(page)
        if page.startswith("https://"):
            return httpx.Response(302, headers={"Location": page})
        return httpx.Response(200, html=page)

    client = httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=True)
    waits: list[float] = []
    monkeypatch.setattr(act, "fetch", common.fetch)
    monkeypatch.setattr(common, "_robots", {})
    monkeypatch.setattr(common, "_crawl_delay", {})
    monkeypatch.setattr(common, "_last_request_at", {})
    monkeypatch.setattr(
        common.httpx, "get", lambda url, **kw: client.get(url, headers=kw["headers"])
    )
    monkeypatch.setattr(common.time, "sleep", waits.append)
    return waits


NAMED = f"{BASE}/northside/zorvane-quillfeather-family-day-care"
MOVED = "https://www.act.gov.au/moved/zorvane-quillfeather"


def named_site() -> dict[str, str]:
    """A register whose first entry page has a made-up person's name in its address."""
    return {
        act.INDEX_URL: index_page([NAMED, entry_url(2)]),
        NAMED: entry_page(1, url=NAMED),
        entry_url(2): entry_page(2),
    }


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({}, 0),
        ({NAMED: 500}, 1),  # the reader tries again, then gives up
        ({NAMED: 403}, 1),
        ({NAMED: challenge_page()}, 1),
        ({NAMED: MOVED, MOVED: 500}, 1),  # sent to another address, which then fails
        ({NAMED: MOVED, MOVED: entry_page(1, url=MOVED)}, 1),
        ("apostrophe", 1),  # an address no pattern for "the entry's part" would match whole
    ],
)
def test_no_entry_page_address_is_logged(env, monkeypatch, caplog, change, code):
    if change == "apostrophe":
        odd = f"{BASE}/northside/o'zorvane-quillfeather"
        change = {act.INDEX_URL: index_page([odd]), odd: 500}
    pretend_site(monkeypatch, {**named_site(), **change})
    with caplog.at_level(logging.DEBUG):
        assert act.main([]) == code
    logged = "\n".join(r.getMessage() for r in caplog.records).lower()
    assert "snapshot" in logged or "refused" in logged  # the run did log something
    assert "quillfeather" not in logged and "zorvane" not in logged
    assert "example-early-learning" not in logged


def test_a_refused_entry_address_is_not_logged_either(env, monkeypatch, caplog):
    robots = "User-agent: *\nDisallow: /*zorvane\n"
    pretend_site(monkeypatch, named_site(), robots=robots)
    with caplog.at_level(logging.DEBUG):
        assert act.main([]) == 1
    assert "quillfeather" not in "\n".join(r.getMessage() for r in caplog.records).lower()
    assert data_files(env.src) == []


def test_every_request_waits_the_crawl_delay_the_first_page_included(env, monkeypatch):
    """robots.txt is a request too: the index is asked for a full delay after it."""
    waits = pretend_site(monkeypatch, site(2))
    assert act.main([]) == 0
    assert len(waits) == 3 and all(19.5 < w <= 20 for w in waits)


# ---- main(): --skip-fetch ---------------------------------------------------------------------


def test_skip_fetch_with_no_capture_on_disk_changes_nothing(env):
    assert act.main(["--skip-fetch"]) == 2
    assert not env.processed.exists()


def bad_files() -> dict[str, str | bytes]:
    whole = bundle_of(site(3))
    missing = json.loads(json.dumps(whole))
    del missing["pages"][0]
    cut = json.loads(json.dumps(whole))
    body = cut["pages"][1]["body"].split("<strong>Type of Enforcement")[0]
    cut["pages"][1].update(body=body, sha256=hashlib.sha256(body.encode()).hexdigest())
    return {
        "a file cut short": gzip.compress(json.dumps(whole).encode("utf-8"))[:900],
        "a file that is not gzip": json.dumps(whole).encode("utf-8"),
        "a capture missing a page": json.dumps(missing),
        "a capture holding a page cut short": json.dumps(cut),
        "a capture with no entry": json.dumps(bundle_of({act.INDEX_URL: index_page([])})),
        "not a capture": json.dumps({"something": "else"}),
    }


@pytest.mark.parametrize("kind", list(bad_files()))
def test_a_bad_file_on_disk_is_skipped_by_skip_fetch(env, kind):
    put(env.src, OLDER_PLANTED, site(2))
    put(env.src, PLANTED, bad_files()[kind])
    assert act.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in published(env)} == {
        f"data/raw/{act.SOURCE}/{OLDER_PLANTED}"
    }
    notes = provenance(env)["notes"]
    assert f"parsed {OLDER_PLANTED}" in notes and PLANTED in notes
    assert data_files(env.src) == [OLDER_PLANTED, PLANTED]  # raw files are never changed


@pytest.mark.parametrize("kind", list(bad_files()))
def test_skip_fetch_with_no_usable_capture_changes_nothing(env, kind):
    put(env.src, PLANTED, bad_files()[kind])
    assert act.main(["--skip-fetch"]) == 1
    assert not env.processed.exists()


def test_a_shrunk_file_on_disk_is_skipped_unless_its_sidecar_accepts_it(env):
    put(env.src, OLDER_PLANTED, site(6))
    put(env.src, PLANTED, site(2))
    assert act.main(["--skip-fetch"]) == 0 and len(published(env)) == 6
    put(env.src, PLANTED, site(2), shrink_accepted=True)
    assert act.main(["--skip-fetch"]) == 0 and len(published(env)) == 2


def test_a_capture_with_no_recorded_capture_time_is_passed_over_for_an_older_good_one(env):
    put(env.src, OLDER_PLANTED, site(2))
    path = put(env.src, PLANTED, site(3))
    Path(f"{path}.meta.json").write_text(json.dumps({"url": act.INDEX_URL}), encoding="utf-8")
    assert act.main(["--skip-fetch"]) == 0
    assert len(published(env)) == 2 and f"parsed {OLDER_PLANTED}" in provenance(env)["notes"]


def test_a_capture_with_no_recorded_capture_time_is_never_parsed(env):
    path = put(env.src, PLANTED, site(2))
    Path(f"{path}.meta.json").write_text(json.dumps({"url": act.INDEX_URL}), encoding="utf-8")
    assert act.main(["--skip-fetch"]) == 1
    Path(f"{path}.meta.json").unlink()
    assert act.main(["--skip-fetch"]) == 1
    assert not env.processed.exists()


# ---- a suspension's period ---------------------------------------------------------------------

DETAILS = "Details of Enforcement Action Taken (summarised)"
SUSPENSION = "Notice of suspension issued"
THREE_MONTHS = "The service approval was suspended for three months commencing 3 September 2098."


def suspended(details: str, **fields) -> dict:
    return one_row(**{"Type of Enforcement": SUSPENSION, DETAILS: details, **fields})


@pytest.mark.parametrize(
    ("details", "length", "start"),
    [
        (THREE_MONTHS, "three months", "2098-09-03"),
        (
            "The Provider Approval was involuntarily suspended for six months commencing "
            "22 September 2098.",
            "six months",
            "2098-09-22",
        ),
        (
            "The service approval was involuntarily suspended for 32 days commencing 16 July 2098.",
            "32 days",
            "2098-07-16",
        ),
        (
            "The provider must act.</p><ul><li>The service approval was suspended for 1 year "
            "commencing 1 January 2098.</li><li>Families were told.</li></ul><p>",
            "1 year",
            "2098-01-01",
        ),
        (THREE_MONTHS + " " + THREE_MONTHS, "three months", "2098-09-03"),  # printed twice
    ],
)
def test_a_suspension_keeps_the_length_and_start_the_register_prints(details, length, start):
    row = suspended(details)
    assert row["action_type"] == "approval_suspended"
    assert (row["suspension_length"], row["start_date"]) == (length, start)
    assert row["date_issued"] == "2098-09-21"  # the date of the notice stays its own


@pytest.mark.parametrize(
    "details",
    [
        "The service approval was suspended.",
        "The service approval was suspended for three months.",
        "The service approval was suspended for some time commencing 3 September 2098.",
        "The service approval was suspended for three months commencing September 2098.",
        "The service approval was suspended for three months commencing 31 February 2098.",
        "The service approval was suspended for three months commencing 3 Sept 2098.",
        # Two different periods: the entry is not read as either.
        THREE_MONTHS + " The provider approval was suspended for six months commencing "
        "4 October 2098.",
    ],
)
def test_a_suspension_period_not_printed_whole_and_once_is_not_guessed(details):
    row = suspended(details)
    assert row["action_type"] == "approval_suspended"
    assert row["suspension_length"] is None and row["start_date"] is None


def test_only_a_suspension_carries_a_period_and_no_end_date_is_worked_out():
    row = one_row(**{DETAILS: THREE_MONTHS})  # a compliance notice whose details mention one
    assert row["action_type"] == "compliance_notice"
    assert row["suspension_length"] is None and row["start_date"] is None
    assert "end_date" not in act.FIELDNAMES and "end_date" not in suspended(THREE_MONTHS)


def test_a_withheld_provider_keeps_the_period_and_none_of_the_text_around_it():
    row = suspended(
        f"{THREE_MONTHS} {PERSON} was told on 5 September 2098.", **{"Provider Name": PERSON}
    )
    assert (row["suspension_length"], row["start_date"]) == ("three months", "2098-09-03")
    assert row["provider_name"] is None
    text = json.dumps(row, default=str).lower()
    assert not any(word.lower() in text for word in PERSON.split())


def test_the_period_is_written_to_the_table_and_fits_the_schema(env):
    put(env.src, PLANTED, site(1, **{"Type of Enforcement": SUSPENSION, DETAILS: THREE_MONTHS}))
    assert act.main(["--skip-fetch"]) == 0
    (row,) = published(env)
    assert (row["suspension_length"], row["start_date"]) == ("three months", "2098-09-03")
    props = json.loads((ROOT / act.SCHEMA_PATH).read_text())["properties"]
    assert re.fullmatch(props["suspension_length"]["pattern"], row["suspension_length"])
    assert not re.fullmatch(props["suspension_length"]["pattern"], "three months and a day")


# ---- the release -----------------------------------------------------------------------------


def test_the_act_register_is_collected_every_week_and_rebuilt_offline():
    """The owner said "publish ACT" on 2026-12-22 (docs/decisions.md). The weekly job runs this
    collector, the offline rebuild parses its captures, and a capture and its table are
    committed. Before that word a test here held the opposite."""
    weekly = (ROOT / ".github" / "workflows" / "refresh-site.yml").read_text(encoding="utf-8")
    assert "python3 scrapers/parse_act_enforcement.py" in weekly
    assert "ACT=${{ steps.act.outcome }}" in weekly  # a week it is not refreshed is reported
    assert act in reparse_offline.PARSERS
    assert (ROOT / "data" / "processed" / f"{act.OUTPUT_NAME}.csv").exists()
    assert any((ROOT / "data" / "raw" / act.SOURCE).glob("*.json.gz"))
