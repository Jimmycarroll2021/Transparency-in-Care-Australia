"""Offline tests for the South Australian (ESB) enforcement parser. No network access."""

from __future__ import annotations

import json

import pytest
from scrapers import parse_sa_enforcement as sa

CURRENT_FIXTURE = """
<html><body><div class="field--name-body">
<h2>Statutory compliance actions issue by type and year</h2>
<table border="1">
<thead><tr><th scope="col">Type</th><th>2025-26</th><th>2026-27</th></tr></thead>
<tbody>
<tr><td>Emergency action notice issued</td><td>68</td><td>12</td></tr>
<tr><td>Compliance notice issued</td><td>1,162</td><td>-</td></tr>
<tr><td>Total</td><td>1,230</td><td>12</td></tr>
</tbody></table>
<p><em>Table last updated: 18 October 2026</em></p>
<h2>Happy Haven OSHC Mitcham (SE-00010642)</h2>
<p><strong>Address: </strong>41 Example Road, MITCHAM SA 5062 <br/>
<strong>Approved Provider: </strong>HAPPY HAVEN OSHC PTY LTD  (PR-40001361)</p>
<p><strong>Details:</strong> <br/>
A Delegate of the Education Standards Board (ESB) is satisfied that the Approved Provider has contravened: </p>
<ul><li>Section 167(1) &ndash; Offence relating to protection of children from harm and hazards</li>
<li>Regulation 103 - Premises to be safe</li></ul>
<p><strong>Action Taken:</strong> <br/>
Issue of Compliance Notice (Section 177 of the National Law) on Tuesday 6th October 2026 requiring the following by a specified time: </p>
<ol><li>Repair the fence.</li></ol>
<h2>St Michael's College OSHC &ndash; Extend  (SE 00010955)</h2>
<p><strong>Address:</strong> 78 East Avenue, Beverly SA 5009 <br/>
<strong>Approved Provider:</strong> Extend (Australia) Pty Ltd  (PR-00002530)</p>
<p><strong>Action Taken:</strong> <br/>
Pursuant to Section 55 of the National Law, the following conditions were imposed from 12 Aug 2026:</p>
<ol><li>No more than 59 children at any one time.</li></ol>
<h2>Citizen Family Day Care (SE-00011111)</h2>
<p><strong>Address:</strong> 5 Home Street, Elizabeth SA 5112 <br/>
<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>
<p><strong>Action Taken:</strong> <br/>
Issue of Emergency Action Notice (Section 179 of the National Law) on 1 September 2026 requiring the following:</p>
<ol><li>Supervise children.</li></ol>
<h2>Blueskies Early Learning Centre (SE&ndash;00010181)</h2>
<p><strong>Address:</strong> 17 Famechon Crescent MODBURY NORTH SA 5092 <br/>
<strong>Approved Provider:</strong> Smartcare Solutions Pty. Ltd. (PR-400366356)</p>
<p><strong>Action Taken:</strong> <br/>
Issue of Emergency Action Notice (Section 179 of the National Law) on, requiring the following:</p>
<h2>Main navigation</h2>
<p>For families and educators</p>
</div></body></html>
"""

OLD_FIXTURE = """
<html><body><div class="field--name-body">
<p>In this list, the National Law (below) means the Education and Care Services National Law.</p>
<h2>Cobbler Creek OSHC</h2>
<p><strong>Approved provider:</strong> Golden Grove Primary School Council Inc.</p>
<p><strong>Address:</strong> 140 Bicentennial Drive, Golden Grove SA 5125</p>
<p><strong>Date of action:</strong> 9/2/2021</p>
<p><strong>Type of action:</strong> Compliance notice issued pursuant to s 177 of the National Law</p>
<p><strong>Details of action:</strong> The Registrar issued a compliance notice. The matters included:</p>
<ul><li>Protection of children from harm and hazards pursuant to s 167</li>
<li>Requirement to have policies and procedures pursuant to reg 168.</li></ul>
<p><strong>The approved provider has provided evidence that they have complied.</strong></p>
<h2>Little Sprouts Family Day Care</h2>
<p><strong>Approved provider:</strong> Alex Example</p>
<p><strong>Address:</strong> 9 Private Lane, Salisbury SA 5108</p>
<p><strong>Date of action:</strong> 30/10/15</p>
<p><strong>Type of action:</strong> Suspension of service approval without show cause pursuant to s. 73 of the National Law</p>
</div></body></html>
"""


def rows_for(html: str, period: str = "Current compliance action") -> list[dict]:
    return sa.parse_actions(
        html,
        source_document="https://www.esb.sa.gov.au/example",
        captured_at="2026-10-29T03:00:00+00:00",
        period_label=period,
        source_snapshot="data/raw/sa-enforcement/x.html",
    )


def by_service(rows: list[dict], needle: str) -> dict:
    return next(r for r in rows if needle in (r["service_name"] or ""))


def test_sections_become_rows_and_navigation_is_skipped():
    rows = rows_for(CURRENT_FIXTURE)
    assert len(rows) == 4
    assert all(r["jurisdiction"] == "SA" for r in rows)


def test_both_keys_are_normalised_and_raw_kept():
    row = by_service(rows_for(CURRENT_FIXTURE), "Happy Haven")
    assert row["service_approval_number"] == "SE-00010642"
    assert row["service_approval_number_raw"] == "SE-00010642"
    assert row["provider_approval_number"] == "PR-40001361"
    assert row["provider_approval_number_raw"] == "PR-40001361"
    assert row["provider_name"] == "HAPPY HAVEN OSHC PTY LTD"
    assert row["service_name"] == "Happy Haven OSHC Mitcham"
    assert (row["suburb"], row["state"], row["postcode"]) == ("MITCHAM", "SA", "5062")


def test_se_without_hyphen_is_normalised_and_noted():
    row = by_service(rows_for(CURRENT_FIXTURE), "St Michael")
    assert row["service_approval_number"] == "SE-00010955"
    assert row["service_approval_number_raw"] == "SE 00010955"
    assert "without the hyphen" in row["notes"]
    assert row["provider_name"] == "Extend (Australia) Pty Ltd"
    assert row["service_name"] == "St Michael's College OSHC – Extend"


def test_en_dash_in_key_is_normalised_unparsable_pr_is_null():
    row = by_service(rows_for(CURRENT_FIXTURE), "Blueskies")
    assert row["service_approval_number"] == "SE-00010181"
    assert "dash other than a hyphen" in row["notes"]
    assert row["provider_approval_number"] is None
    assert row["provider_approval_number_raw"] == "PR-400366356"
    assert "unparsable" in row["notes"]
    assert "PR-4003" not in (row["provider_name"] or "")
    assert row["suburb"] == "MODBURY NORTH"


def test_individual_provider_is_withheld_everywhere():
    rows = rows_for(CURRENT_FIXTURE)
    row = by_service(rows, "Citizen Family Day Care")
    assert row["provider_name"] is None
    assert row["provider_approval_number"] == "PR-00009999"
    assert row["address"] is None
    assert row["suburb"] == "Elizabeth"
    assert "provider name withheld" in row["notes"]
    assert "Jane" not in json.dumps(rows)


def test_individual_provider_withheld_on_old_page_and_address_dropped():
    rows = rows_for(OLD_FIXTURE, "Historical compliance action 2021")
    row = by_service(rows, "Little Sprouts")
    assert row["provider_name"] is None
    assert row["address"] is None
    assert "Alex" not in json.dumps(rows)
    org = by_service(rows, "Cobbler Creek")
    assert org["provider_name"] == "Golden Grove Primary School Council Inc."


def test_dates_word_ordinal_weekday_abbreviation_numeric_and_partial():
    assert sa.find_date("on Tuesday 6th October 2026 requiring") == (
        "2026-10-06",
        "Tuesday 6th October 2026",
    )
    assert sa.find_date("from 12 Aug 2026:")[0] == "2026-08-12"
    assert sa.find_date("9/2/2021") == ("2021-02-09", "9/2/2021")
    assert sa.find_date("30/10/15")[0] == "2015-10-30"
    assert sa.find_date("31/02/2021")[0] is None
    assert sa.find_date("no date here") == (None, None)
    assert sa.find_partial_date("Notice on 24 October") == "24 October"
    assert sa.find_partial_date("on 24 October 2025") is None


def test_row_dates():
    rows = rows_for(CURRENT_FIXTURE)
    happy = by_service(rows, "Happy Haven")
    assert (happy["date_issued"], happy["date_issued_raw"]) == (
        "2026-10-06",
        "Tuesday 6th October 2026",
    )
    cond = by_service(rows, "St Michael")
    assert cond["date_issued"] == "2026-08-12"
    assert "may be an effective date" in cond["notes"]
    missing = by_service(rows, "Blueskies")
    assert missing["date_issued"] is None
    assert "date missing" in missing["notes"]
    old = rows_for(OLD_FIXTURE, "Historical compliance action 2021")
    assert by_service(old, "Cobbler")["date_issued"] == "2021-02-09"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "Issue of Compliance Notice (Section 177 of the National Law) on 1 May 2026",
            "compliance_notice",
        ),
        (
            "Issue of an Emergency Action Notice (Section 179 of the National Law)",
            "emergency_action_notice",
        ),
        ("Direction to take emergency action pursuant to s 179", "emergency_action_notice"),
        (
            "Pursuant to Section 55 of the National Law, the following conditions were imposed",
            "condition_imposed",
        ),
        (
            "Amendment of service approval by the regulatory authority. The following conditions",
            "condition_imposed",
        ),
        (
            "Suspension of service approval without show cause pursuant to s. 73",
            "approval_suspended",
        ),
        ("Cancellation of provider approval pursuant to s. 33", "approval_cancelled"),
        ("Enforceable Undertaking", "enforceable_undertaking"),
        ("Compliance direction pursuant to s 176", "compliance_direction"),
        ("Prohibition notice issued", "prohibition_notice"),
        ("Show cause notice", "show_cause_notice"),
        ("Direction to suspend staff or volunteer", "direction_to_exclude"),
        ("Enforceable undertaking and Compliance Direction", "other"),
        ("Something the register invented", "other"),
        ("", "other"),
    ],
)
def test_action_type_mapping(raw, expected):
    assert sa.map_action_type(raw) == expected


def test_action_text_and_legal_references():
    row = by_service(rows_for(CURRENT_FIXTURE), "Happy Haven")
    assert row["action_type"] == "compliance_notice"
    assert row["action_type_raw"].startswith("Issue of Compliance Notice (Section 177")
    assert "requiring" not in row["action_type_raw"]
    refs = json.loads(row["legal_references"])
    assert "Section 167(1)" in refs and "Regulation 103" in refs and "Section 177" in refs
    assert row["reason"].startswith("A Delegate of the Education Standards Board")
    assert "Repair the fence" not in row["reason"]
    cond = by_service(rows_for(CURRENT_FIXTURE), "St Michael")
    assert cond["action_type"] == "condition_imposed"
    assert cond["reason"] is None
    assert "no reason or contravention text" in cond["notes"]


def test_old_page_format_type_reason_and_outcome():
    row = by_service(rows_for(OLD_FIXTURE, "Historical compliance action 2021"), "Cobbler")
    assert row["action_type"] == "compliance_notice"
    assert row["service_approval_number"] is None
    assert "service approval number not printed" in row["notes"]
    assert "outcome printed: The approved provider has provided evidence" in row["notes"]
    refs = json.loads(row["legal_references"])
    assert "s 177" in refs and "s 167" in refs and "reg 168" not in refs
    assert "Reg 168" in refs
    assert "provided evidence" not in row["reason"]


def test_year_mismatch_note():
    rows = rows_for(OLD_FIXTURE, "Historical compliance action 2022")
    assert "differs from the 2022 page" in by_service(rows, "Cobbler")["notes"]


def test_record_id_is_stable_and_duplicates_are_marked():
    first = rows_for(CURRENT_FIXTURE)
    second = rows_for(CURRENT_FIXTURE)
    assert [r["record_id"] for r in first] == [r["record_id"] for r in second]
    assert len({r["record_id"] for r in first}) == len(first)
    both = first + second
    assert sa.mark_duplicates(both) == len(first)
    assert "duplicate row" in both[-1]["notes"]


def test_summary_counts():
    counts = sa.parse_counts(
        CURRENT_FIXTURE,
        source_document="https://www.esb.sa.gov.au/example",
        captured_at="2026-10-29T03:00:00+00:00",
    )
    assert len(counts) == 6
    first = counts[0]
    assert (first["period_label"], first["action_type_raw"], first["count"]) == (
        "2025-26",
        "Emergency action notice issued",
        68,
    )
    thousand = next(c for c in counts if c["count_raw"] == "1,162")
    assert thousand["count"] == 1162
    dash = next(c for c in counts if c["count_raw"] == "-")
    assert dash["count"] == 0
    assert any(c["action_type_raw"] == "Total" and c["count"] == 12 for c in counts)
    assert sa.table_last_updated(CURRENT_FIXTURE) == "18 October 2026"


def test_split_address():
    assert sa.split_address("78 East Avenue, Beverly SA 5009") == ("Beverly", "SA", "5009")
    assert sa.split_address("29 Jeanette Cres, Aberfoyle Park, SA 5159") == (
        "Aberfoyle Park",
        "SA",
        "5159",
    )
    assert sa.split_address("66-68 Bolton Court, FLAGSTAFF HILL, 5159") == (
        "FLAGSTAFF HILL",
        None,
        "5159",
    )
    assert sa.split_address("2-18 Golden Grove Rd, MODBURY 502") == (None, None, None)
    assert sa.split_address(None) == (None, None, None)


def test_discover_historical_pages_from_link_text_and_sitemap():
    html = """
    <div class="field--name-body">
    <a href="/node/907">Historical compliance action: 2022-23</a>
    <a href="/node/606">Historical compliance action: 2020</a>
    <a href="/node/5">Some other link</a>
    </div>"""
    sitemap = """<urlset>
    <url><loc>https://www.esb.sa.gov.au/historical-compliance-action</loc></url>
    <url><loc>https://www.esb.sa.gov.au/historical-compliance-action-2022</loc></url>
    <url><loc>https://www.esb.sa.gov.au/historical-compliance-action-2020</loc></url>
    <url><loc>https://www.esb.sa.gov.au/about-us</loc></url>
    <url><loc>https://example.org/historical-compliance-action-1999</loc></url>
    </urlset>"""
    assert sa.discover_historical(html, sitemap) == [
        "https://www.esb.sa.gov.au/historical-compliance-action-2022-23",
        "https://www.esb.sa.gov.au/historical-compliance-action-2020",
        "https://www.esb.sa.gov.au/historical-compliance-action-2022",
    ]
    assert len(sa.discover_historical(html)) == 2


def test_canonical_slug_ignores_non_register_nodes():
    page = (
        '<link rel="canonical" href="https://www.esb.sa.gov.au/historical-compliance-action-2018">'
    )
    assert sa.canonical_slug(page) == "historical-compliance-action-2018"
    pdf_node = '<link rel="canonical" href="https://www.esb.sa.gov.au/node/606">'
    assert sa.canonical_slug(pdf_node) is None


def test_slug_and_period_labels():
    assert sa.slug_for("https://www.esb.sa.gov.au/historical-compliance-action-2021") == (
        "historical-compliance-action-2021"
    )
    assert sa.period_label_for("historical-compliance-action-2022-23") == (
        "Historical compliance action 2022-23"
    )
    assert sa.period_label_for(sa.CURRENT_SLUG) == "Current compliance action"


def test_licence_note_uses_page_wording_when_present():
    note = sa.licence_note_from("<p>(c) Government of South Australia. All rights reserved.</p>")
    assert "All rights reserved" in note
    assert "consent" in note
    assert "All rights reserved" in sa.licence_note_from(None)


def test_counts_provenance_records_posix_paths_on_every_platform(tmp_path, monkeypatch):
    # A run on Windows must not write backslashes into the provenance sidecar.
    monkeypatch.setattr(sa, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sa, "PROCESSED_DIR", tmp_path / "data" / "processed")
    raw = tmp_path / "data" / "raw" / "sa-enforcement" / "2026-10-29T0800Z-current.html"
    sa.write_counts([], [raw])
    sidecar = tmp_path / "data" / "processed" / f"{sa.COUNTS_NAME}.provenance.json"
    provenance = json.loads(sidecar.read_text(encoding="utf-8"))
    assert provenance["output"] == f"data/processed/{sa.COUNTS_NAME}.csv"
    assert provenance["raw_inputs"] == ["data/raw/sa-enforcement/2026-10-29T0800Z-current.html"]


def test_person_named_trust_provider_is_withheld_by_shared_rule():
    html = CURRENT_FIXTURE.replace(
        "Smartcare Solutions Pty. Ltd. (PR-400366356)",
        "Example Holdings Pty Ltd ATF Jane Example Unit Trust (PR-400366356)",
    )
    row = by_service(rows_for(html), "Blueskies")
    assert row["provider_name"] is None
    assert "provider name withheld" in row["notes"]
    assert "Jane" not in json.dumps(row)


# --- Codex round 1: withheld rows keep no free text, keep keys, ids ignore names -------------

from scrapers.common import FREE_TEXT_WITHHELD_NOTE  # noqa: E402


def test_withheld_sa_row_keeps_no_free_text_and_keeps_keys():
    row = by_service(rows_for(CURRENT_FIXTURE), "Citizen Family Day Care")
    assert row["provider_name"] is None
    assert row["reason"] is None and row["action_type_raw"] == "(withheld)"
    assert row["legal_references"] == "[]"
    assert FREE_TEXT_WITHHELD_NOTE in row["notes"]
    assert row["provider_approval_number"] == "PR-00009999"
    assert row["service_approval_number"] == "SE-00011111"
    assert row["action_type"] == "emergency_action_notice"


def test_sa_record_ids_are_stable_and_unique():
    a, b = rows_for(CURRENT_FIXTURE), rows_for(CURRENT_FIXTURE)
    assert [r["record_id"] for r in a] == [r["record_id"] for r in b]
    assert len({r["record_id"] for r in a}) == len(a)


# --- Codex round 2, finding 4: the end of a printed date range is kept as a column ----------


def _range_rows(date_text):
    html = OLD_FIXTURE.replace(
        "<p><strong>Date of action:</strong> 30/10/15</p>",
        f"<p><strong>Date of action:</strong> {date_text}</p>",
    )
    return by_service(rows_for(html, period="2015"), "Little Sprouts")


def test_date_range_end_is_kept_and_survives_withholding():
    row = _range_rows("24/6/2015 to 23/9/2015")
    assert row["action_type_raw"] == "(withheld)"
    assert row["date_issued"] == "2015-06-24"
    assert row["end_date"] == "2015-09-23"


def test_single_date_means_null_end_date():
    assert _range_rows("30/10/15")["end_date"] is None
    assert by_service(rows_for(OLD_FIXTURE), "Cobbler Creek")["end_date"] is None


def test_prose_naming_a_person_is_withheld_on_an_organisation_row():
    # Codex round 2, finding 1: the shared rule replaces the honorific-only stripper, so a name
    # without an honorific is caught too.
    html = CURRENT_FIXTURE.replace("Repair the fence.", "Jane Example to repair the fence.")
    html = html.replace(
        "Regulation 103 - Premises to be safe",
        "Regulation 103 - Premises to be safe, per Ms Jane Example",
    )
    row = by_service(rows_for(html), "Happy Haven")
    assert row["provider_name"] is not None
    assert "free text withheld: may name an individual" in row["notes"]
    assert "Jane" not in json.dumps(row)
    assert not hasattr(sa, "strip_personal_names")


def test_same_action_on_two_pages_with_an_added_outcome_line_is_a_duplicate():
    # Regression found in the Codex round 2 regeneration: the record_id hashes the whole printed
    # section, but the same action reprinted on a second page with an extra outcome sentence is
    # still the same action. Duplicates are found on the printed action facts.
    later = OLD_FIXTURE.replace(
        "<p><strong>The approved provider has provided evidence that they have complied.</strong></p>",
        "",
    )
    a = rows_for(OLD_FIXTURE, period="Historical compliance action 2022")
    b = rows_for(later, period="Historical compliance action 2022-23")
    cobbler_a, cobbler_b = by_service(a, "Cobbler Creek"), by_service(b, "Cobbler Creek")
    assert cobbler_a["record_id"] != cobbler_b["record_id"]
    both = a + b
    assert sa.mark_duplicates(both) == len(b)
    assert "duplicate row" in by_service(b, "Cobbler Creek")["notes"]


# --- faults found on the 2026-12-15 pages (research/2026-12-22-join-residual-forensics.md) -------
# Every name and street is made up; each layout is one the register printed.

LAYOUT_FIXTURE = """
<html><body><div class="field--name-body">
<h2>Harbour Early Learning (SE-40011111)</h2>
<p><strong>Address: </strong>1 Quay Rd, North Haven SA 5018<br/>
<strong>Approved Provider: </strong>Harbour Early Learning Pty Ltd (PR-40022222)</p>
<p><strong>Details:</strong><br/>The Approved Provider has contravened:</p>
<ul><li>Regulation 103 - Premises to be safe</li></ul>
<p><strong>Action Taken:</strong><br/>
Issue of Compliance Notice (Section 177 of the National Law) on 13 July 2026 requiring the following by a specified time:</p>
<ol><li>Repair the fence.</li>
<li>Check that records are accurate and consistent.Hillside Kindergarten (SE-00033333)&nbsp;</li></ol>
<p><strong>Outcome</strong><br/>The Approved Provider carried out the actions outlined in the Compliance Notice</p>
<p><strong>Address: </strong>11 Ridge Terrace GLENALTA SA 5052<br/>
<strong>Approved Provider: </strong>Department for Education (PR-00006069)<br/><br/>
<strong>Details:</strong><br/>The Approved Provider has contravened:</p>
<ul><li>Section 167 - Offence relating to protection of children from harm and hazards</li></ul>
<p><strong>Action Taken:</strong><br/>
Issue of Compliance Notice (Section 177 of the National Law) on 2 June 2026, requiring the following by a specified time:</p>
<ol><li>Replace the gate.</li></ol>
<p><strong>Outcome</strong><br/>The Approved Provider replaced the gate</p>
<h2>Little Sprouts Academy (SE-00044444)</h2>
<p><strong>Address: </strong>10-18 Sample Crescent, Ingle Farm SA 5098<br/>
<strong>Approved Provider </strong>A.B.C EXAMPLE PTY LIMITED (PR-40055555)</p>
<p><strong>Action Taken:</strong><br/>
Issue of Emergency Action Notice (Section 179 of the National Law) on 17 July 2025 requiring the following:</p>
<ol><li>Supervise children.</li></ol>
<h2>Riverbank Early Learning Centre Example Street</h2>
<p><strong>Address: </strong>Lot 9 Example St, Renmark SA 5341(SE-40066666)<br/>
<strong>Approved Provider: </strong>Riverbank Care Pty Ltd (PR-00077777)</p>
<p><strong>Action Taken:</strong><br/>
Issue of Compliance Notice (Section 177 of the National Law) on 11 December 2025 requiring the following:</p>
<ol><li>Remove the damaged equipment.</li></ol>
<h2>Clear Skies Early Learning Centre (SE-00088888)</h2>
<p><strong>Address: </strong>17 Example Cres MODBURY NORTH SA 5092 (PR-40099999)<br/>
<strong>Approved Provider: </strong>Clear Skies Care Pty. Ltd.</p>
<p><strong>Action Taken:</strong><br/>
Issue of Compliance Notice (Section 177 of the National Law) on 2 October 2025 requiring the following:</p>
<ol><li>Review the policy.</li></ol>
</div></body></html>
"""


def test_an_entry_printed_inside_the_entry_above_it_is_its_own_row():
    rows = rows_for(LAYOUT_FIXTURE)
    assert len(rows) == 5
    first = by_service(rows, "Harbour")
    assert first["date_issued"] == "2026-07-13" and first["postcode"] == "5018"
    assert "carried out the actions" in first["notes"]
    # Nothing of the second entry is told of the first.
    assert "Ridge Terrace" not in first["notes"] and "Department" not in first["notes"]
    second = next(r for r in rows if r["service_approval_number"] == "SE-00033333")
    assert second["service_approval_number_raw"] == "SE-00033333"
    assert second["service_name"] is None  # run on from other text, so not taken
    assert second["provider_approval_number"] == "PR-00006069"
    assert second["provider_name"] == "Department for Education"
    assert (second["suburb"], second["postcode"]) == ("GLENALTA", "5052")
    assert (second["action_type"], second["date_issued"]) == ("compliance_notice", "2026-06-02")
    assert "Section 167" in second["reason"] and "Regulation 103" not in second["reason"]
    assert "replaced the gate" in second["notes"]
    assert "printed inside the entry above it" in second["notes"]
    assert second["record_id"] != first["record_id"]


def test_the_page_row_count_includes_an_entry_printed_inside_another():
    from bs4 import BeautifulSoup

    body = sa.largest_body(BeautifulSoup(LAYOUT_FIXTURE, "lxml"))
    assert sa.count_action_entries(body) == len(rows_for(LAYOUT_FIXTURE)) == 5


def test_provider_label_printed_without_a_colon_is_still_the_provider():
    row = by_service(rows_for(LAYOUT_FIXTURE), "Little Sprouts")
    assert row["provider_approval_number"] == "PR-40055555"
    assert row["provider_name"] == "A.B.C EXAMPLE PTY LIMITED"
    assert row["address"] == "10-18 Sample Crescent, Ingle Farm SA 5098"
    assert (row["suburb"], row["postcode"]) == ("Ingle Farm", "5098")


def test_service_number_printed_after_the_address_is_read_and_leaves_the_address():
    row = by_service(rows_for(LAYOUT_FIXTURE), "Riverbank")
    assert row["service_approval_number"] == "SE-40066666"
    assert row["service_approval_number_raw"] == "SE-40066666"
    assert row["address"] == "Lot 9 Example St, Renmark SA 5341"
    assert (row["suburb"], row["postcode"]) == ("Renmark", "5341")
    assert "service approval number printed after the address" in row["notes"]


def test_provider_number_printed_after_the_address_is_read_and_leaves_the_address():
    row = by_service(rows_for(LAYOUT_FIXTURE), "Clear Skies")
    assert row["provider_approval_number"] == "PR-40099999"
    assert row["provider_approval_number_raw"] == "PR-40099999"
    assert row["provider_name"] == "Clear Skies Care Pty. Ltd."
    assert row["address"] == "17 Example Cres MODBURY NORTH SA 5092"
    assert (row["suburb"], row["postcode"]) == ("MODBURY NORTH", "5092")
    assert "provider approval number printed after the address" in row["notes"]


PERSON_SECTION = """
<html><body><div class="field--name-body">
<h2>Citizen Family Day Care (SE-00011111)</h2>
<p><strong>Address:</strong> 5 Home Street, Elizabeth SA 5112<br/>
<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>
<p><strong>Action Taken:</strong><br/>
Issue of Emergency Action Notice (Section 179 of the National Law) on 1 September 2026 requiring the following:</p>
<ol><li>Supervise children at the venue (SE-00011111).</li></ol>
{more}
</div></body></html>
"""


@pytest.mark.parametrize(
    "more",
    [
        "<p><strong>Address:</strong> 7 Second Street, Elizabeth SA 5112</p>",
        "<p><strong>Address:</strong> 7 Second Street, Elizabeth SA 5112<br/>"
        "<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>",
        "<p><strong>Address:</strong> 7 Second Street, Elizabeth SA 5112</p>"
        "<p><strong>Action Taken:</strong><br/>Issue of Compliance Notice on 2 September 2026</p>",
        "<p><strong>Address:</strong> 7 Second Street, Elizabeth SA 5112<br/>"
        "<strong>Approved Provider:</strong></p>"
        "<p><strong>Action Taken:</strong><br/>Issue of Compliance Notice on 2 September 2026</p>",
    ],
    ids=["address", "address and provider", "address and action", "provider label left empty"],
)
def test_a_label_printed_twice_is_not_a_second_entry_without_its_own_provider_and_action(more):
    # Release review, 2026-12-22: a second row with no provider of its own would not be
    # withheld, and would print the street of a person's home.
    (row,) = rows_for(PERSON_SECTION.format(more=more))
    assert row["provider_name"] is None and row["address"] is None
    assert "Street" not in str(row)


def test_an_entry_inside_a_persons_entry_is_withheld_by_its_own_provider():
    more = (
        "<p><strong>Address:</strong> 7 Second Street, Elizabeth SA 5112<br/>"
        "<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>"
        "<p><strong>Action Taken:</strong><br/>Issue of Compliance Notice on 2 September 2026</p>"
    )
    first, second = rows_for(PERSON_SECTION.format(more=more))
    assert second["date_issued"] == "2026-09-02"
    for row in (first, second):
        assert row["provider_name"] is None and row["address"] is None
        assert "Street" not in str(row)


def test_labels_printed_twice_before_the_only_action_are_one_entry():
    # Release review, second pass: the first part would have become an undated row of type other.
    html = """
<html><body><div class="field--name-body">
<h2>Citizen Family Day Care</h2>
<p><strong>Address:</strong> 5 Home Street, Elizabeth SA 5112 (SE-00011111)<br/>
<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>
<p><strong>Address:</strong> 5 Home Street, Elizabeth SA 5112<br/>
<strong>Approved Provider:</strong> Jane Citizen (PR-00009999)</p>
<p><strong>Action Taken:</strong><br/>
Issue of Emergency Action Notice (Section 179 of the National Law) on 1 September 2026 requiring the following:</p>
<ol><li>Supervise children.</li></ol>
</div></body></html>
"""
    (row,) = rows_for(html)
    assert (row["action_type"], row["date_issued"]) == ("emergency_action_notice", "2026-09-01")
    assert row["provider_name"] is None and row["address"] is None
    assert "Street" not in str(row)
