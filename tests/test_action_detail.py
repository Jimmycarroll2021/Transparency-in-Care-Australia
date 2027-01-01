"""Why the regulator acted: what the site shows beside each action (2027-01-01)."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

import pytest
from scrapers.action_detail import (
    _LIST,
    action_detail,
    label_for,
    read_topics,
    split_citations,
)
from scrapers.build_site_data import LAW_TOPICS, WITHHELD, read_withheld
from scrapers.common import PROCESSED_DIR

TOPICS = read_topics(LAW_TOPICS)
DATA = Path(__file__).resolve().parent.parent / "site" / "public" / "data"


def detail(jurisdiction, reason="", notes="", refs="[]", action="compliance_notice"):
    row = {
        "jurisdiction": jurisdiction,
        "reason": reason,
        "notes": notes,
        "legal_references": refs,
        "action_type": action,
    }
    return action_detail(row, TOPICS)


def test_a_list_of_laws_becomes_plain_labels_with_the_numbers_printed():
    assert detail(
        "NSW",
        "Due to non-compliance with the National Law and/or National Regulations: "
        "Regulation 97(3) Emergency and evacuation procedures Law 172(3) Offence to fail to display "
        "prescribed information Regulation 97(2) Emergency and evacuation procedures",
    ) == {
        "l": [
            ["Emergency and evacuation procedures", ["Regulation 97(3)", "Regulation 97(2)"]],
            ["Displaying required information", ["Section 172(3)"]],
        ]
    }


def test_the_sentence_before_a_list_is_kept_as_printed():
    opening = "An education and care service is operating in a manner that poses an immediate risk."
    shown = detail(
        "NSW",
        f"{opening} Due to non-compliance with the National Law and/or National Regulations: "
        "Law 165 Offence to inadequately supervise children",
    )
    assert shown == {"t": opening, "l": [["Supervising children properly", ["Section 165"]]]}


def test_a_heading_that_is_not_the_laws_own_is_shown_as_printed():
    # NSW prints "Regulation 84 Risk assessment for purposes of sleep and rest" (the heading of 84C).
    sleep = "Risk assessment for purposes of sleep and rest policies and procedures"
    assert label_for("Reg 84", sleep, TOPICS) == f"“{sleep}”"
    assert label_for("Reg 84C", sleep, TOPICS) == "Assessing the risks of sleep and rest"
    extra = "Offence to inadequately supervise children (five counts)"
    assert label_for("Law 165", extra, TOPICS) == f"“{extra}”"
    assert label_for("Law 999", "A heading", TOPICS) == "“A heading”"
    assert label_for("Law 999", "", TOPICS) == ""


def test_a_law_named_inside_another_laws_heading_is_not_listed_as_not_followed():
    # NSW, SE-00007780, 12 May 2026: one law, whose heading mentions another.
    opening = "Due to non-compliance with the National Law and/or National Regulations: "
    heading = (
        "[NSW] Approved provider must notify Regulatory Authority of event under Section 174(a)"
    )
    assert detail("NSW", f"{opening}Law 174A(b) {heading}.") == {
        "l": [[f"“{heading}”", ["Section 174A(b)"]]]
    }
    # South Australia, SE-00010661, 27 October 2025.
    listed = "A Delegate is satisfied that the Approved Provider has contravened: "
    assert detail(
        "SA",
        listed + "Regulation 104 – Fencing, including procedures complying with "
        "Regulation 99;; Regulation 97 – Emergency and evacuation procedures",
    )["l"] == [
        ["Fencing", ["Regulation 104"]],
        ["Emergency and evacuation procedures", ["Regulation 97"]],
    ]
    # A heading the register cut short at "or under" is followed by the next law on its list.
    cut = "Regulation 999 A notice given by or under Law 165 Offence to inadequately supervise children"
    assert [refs for _, refs in detail("NSW", opening + cut)["l"]] == [
        ["Regulation 999"],
        ["Section 165"],
    ]


def test_words_that_join_two_listed_laws_are_not_part_of_the_heading():
    # NSW, SE-00008740, 4 June 2025.
    keeping = "Offence relating to requirement to keep enrolment and other documents"
    for joined in (
        "as prescribed by",
        "as set out in",
        "In conjunction with",
        "(In conjunction with",
    ):
        assert label_for("Law 175", f"{keeping} {joined} ", TOPICS) == TOPICS["Law 175"][1]


def test_a_list_this_site_cannot_read_from_its_first_word_is_shown_whole():
    printed = (
        "Due to non-compliance with the National Law and/or National Regulations: "
        "165(1) Offence to inadequately supervise children Law 167 Offence"
    )
    assert detail("NSW", printed) == {"t": printed}


def test_another_acts_numbers_are_never_given_national_law_labels():
    printed = (
        "Due to non-compliance with the Children's Services Act and/or Children's Services "
        "Regulations: Regulation 97 - A heading"
    )
    assert detail("VIC", printed) == {"t": printed}


def test_south_australian_sentences_are_never_published():
    notes = (
        "outcome printed: The Approved Provider carried out the actions outlined in the "
        "Compliance Notice."
    )
    assert detail(
        "SA",
        "The Registrar issued a notice. The matters included: Protection of children pursuant to "
        "s. 167; Health, hygiene and safe food practices pursuant to r. 77; Sleep and rest pursuant "
        "to reg 81 of the Education and Care Services National Regulations 2011",
        notes,
    ) == {
        "l": [
            ["Protecting children from harm and hazards", ["Section 167"]],
            ["Health, hygiene and safe food", ["Regulation 77"]],
            ["", ["Regulation 81"]],
        ],
        "q": 1,
        "o": "The register says the provider did what the compliance notice required.",
    }
    listed = "A Delegate is satisfied that the Approved Provider has contravened: "
    assert detail("SA", listed + "Regulation 104 – Fencing") == {
        "l": [["Fencing", ["Regulation 104"]]]
    }
    assert detail("SA", listed + "Regulation 117 – Words of the register's own") == {
        "l": [["", ["Regulation 117"]]]
    }


def test_a_suspension_shows_the_ground_the_register_gives():
    assert detail(
        "SA",
        "A Delegate is satisfied that pursuant to Section 73 of the National Law, it would not be "
        "in the best interests of children for the service to continue.",
        action="approval_suspended",
    ) == {"l": [[TOPICS["Law 73"][1], ["Section 73"]]], "q": 1}


def test_an_outcome_names_the_notice_it_is_about():
    done = "outcome printed: The Approved Provider carried out the actions outlined in the {}."
    shown = detail("SA", notes=done.format("Compliance Notice"), action="approval_suspended")
    assert shown["o"] == (
        "The register says the provider did what a compliance notice required. "
        "That is about the compliance notice, not this action."
    )
    shown = detail("SA", notes=done.format("Emergency Action Notice"))
    assert shown["o"] == (
        "The register says the provider did what an emergency action notice required. "
        "That is about the emergency action notice, not this action."
    )
    evidence = (
        "outcome printed: The approved provider has provided evidence that they have complied with "
        "the provisions of the National Law and Regulations in relation to the emergency action notice."
    )
    assert detail("SA", notes=evidence, action="emergency_action_notice")["o"] == (
        "The register says the provider gave evidence that it has complied, in relation to the "
        "emergency action notice."
    )


def test_evidence_that_was_not_provided_is_never_shown_as_provided():
    notes = (
        "outcome printed: The approved provider has not provided evidence that they have complied "
        "with the provisions of the National Law in relation to the compliance notice."
    )
    assert detail("SA", notes=notes) is None


def test_tasmanias_printed_outcome_is_shown_even_where_the_reason_is_withheld():
    met = "outcome printed: requirements of the Emergency Action Notice satisfied"
    sentence = (
        "The register says the provider sent the evidence required in time and has satisfied the "
        "requirements of the emergency action notice."
    )
    kind = "emergency_action_notice"
    assert detail("TAS", "What was seen.", met, action=kind) == {
        "t": "What was seen.",
        "o": sentence,
    }
    withheld = f"{met}; free text withheld: subject may be an individual"
    assert detail("TAS", notes=withheld, action=kind) == {"w": 1, "o": sentence}


def test_a_count_of_breaches_is_shown_where_queensland_names_none():
    notes = "register prints no approval number; breaches column printed: 14 breaches"
    assert detail("QLD", notes=notes) == {"b": "14 breaches"}


def test_no_reason_and_a_withheld_reason_are_told_apart():
    withheld = "free text withheld: may name an individual"
    assert detail("WA") is None
    assert detail("WA", notes=withheld) is None  # its register prints no reasons at all
    assert detail("VIC", notes=withheld) == {"w": 1}


def test_act_and_queensland_entries_give_the_words_and_the_laws():
    assert detail(
        "QLD", "Fined $1", refs='["NL s.165—Offence to inadequately supervise children"]'
    )["l"] == [["Supervising children properly", ["Section 165"]]]
    assert detail("ACT", "A child left.", refs='["51 Conditions on service approval", "N/A"]') == {
        "t": "A child left.",
        "l": [["Conditions on the service's approval", ["Section 51"]]],
    }


def test_every_law_has_one_label():
    with LAW_TOPICS.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len({r["law"] for r in rows}) == len(rows)
    for r in rows:
        assert re.fullmatch(r"(Law|Reg) \d+[A-Z]{0,4}", r["law"]) and r["heading"] and r["plain"], r
        assert label_for(r["law"], r["heading"], TOPICS) == r["plain"]


# --- the published files ------------------------------------------------------


@pytest.fixture(scope="module")
def published():
    actions = json.loads((DATA / "actions.json").read_text())
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted_in_totals"] == "True"]
    held = read_withheld(WITHHELD)
    return actions, [r for r in rows if r["record_id"] not in held]


def test_every_law_a_register_prints_is_shown(published):
    # Counted from the table's own legal_references column, which another regular expression wrote.
    def numbers(text):
        return set(re.findall(r"\d+[A-Z]*", re.sub(r"\([^)]*\)", " ", text)))

    for r in published[1]:
        shown = action_detail(r, TOPICS) or {}
        if r["jurisdiction"] not in ("NSW", "VIC") or not shown.get("l"):
            continue
        refs = " ".join(ref for _, group in shown["l"] for ref in group)
        # The notice's own section ("under section 177") is not one of the laws breached.
        missing = numbers(r["legal_references"]) - numbers(refs) - {"177", "179", "179A"}
        printed = " ".join([shown.get("t", ""), *(label for label, _ in shown["l"])])
        assert not missing - numbers(printed), (r["record_id"], missing)


def test_no_word_of_a_register_is_changed(published):
    for r in published[1]:
        shown = action_detail(r, TOPICS) or {}
        assert shown.get("t", "") in r["reason"], r["record_id"]
        if r["jurisdiction"] == "SA":
            assert "t" not in shown, r["record_id"]
            plain = {label for _, label in TOPICS.values()} | {""}
            assert {label for label, _ in shown.get("l", [])} <= plain, r["record_id"]


def test_every_outcome_a_register_prints_is_shown(published):
    printed = [r for r in published[1] if "outcome printed:" in r["notes"]]
    assert {"SA", "TAS"} <= {r["jurisdiction"] for r in printed}
    for r in printed:
        assert (action_detail(r, TOPICS) or {}).get("o"), (r["record_id"], r["notes"])


def test_no_listed_law_was_cut_out_of_another_laws_heading(published):
    # The words before a law on the list end a heading. These endings are how the registers join
    # two laws, cut a heading short or end one; any other joining word means the law after it was
    # only mentioned.
    joins = re.compile(
        r"\b(?:or under|in conjunction with|as prescribed by|as set out in|not been complied with)$",
        re.I,
    )
    linking = re.compile(r"\b(?:under|by|in|with|of|to|and|or|see|from|section|regulation)$", re.I)
    for r in published[1]:
        if r["jurisdiction"] in ("NSW", "VIC", "SA") and (start := _LIST.search(r["reason"])):
            for *_, heading in split_citations(r["reason"][start.end() :]):
                end = heading.rstrip(" ;,.–—-(")
                assert joins.search(end) or not linking.search(end), (
                    r["record_id"],
                    end[-60:],
                )


def test_the_published_details_are_the_tables(published):
    actions, rows = published
    expected = Counter()
    for r in rows:
        unlisted = r["join_key_kind"] == "service_key_unlisted" and r["service_approval_number"]
        if se := r["acecqa_service_approval_number"] or unlisted:
            page = f"#page={r['source_page']}" if r["source_page"] else ""
            shown = json.dumps(action_detail(r, TOPICS), sort_keys=True)
            expected[(se, r["source_document"] + page, shown)] += 1
    found = Counter(
        (se, a[4], json.dumps(a[6], sort_keys=True))
        for se, listed in actions.items()
        for a in listed
    )
    assert found == expected


def test_published_reasons_hold_no_contact_details_or_street_addresses(published):
    private = re.compile(
        r"@|\bwww\.|https?:|\b(?:\+?61|0)[2-478](?:[ -]?\d){8}\b|\b\d{4} \d{3} \d{3}\b"
        r"|\b\d+[A-Za-z]? [A-Z][a-z]+ (?:St|Street|Rd|Road|Ave|Avenue|Dr|Drive|Ct|Court|Cres|Lane|Pde)\b"
        r"|\b(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.? [A-Z]"
    )
    for se, listed in published[0].items():
        for a in listed:
            text = json.dumps(a[6], ensure_ascii=False)
            assert not private.search(text), (se, text[:200])
