"""The WA collector reads the register in slices through its search form (the register's own
paging stopped working in December 2026). These tests run it against a fake register."""

import asyncio

import pytest
from scrapers import parse_wa_enforcement as wa


def row(year, provider, service, kind, postcode, n=0):
    cells = [
        f"Year of action: {year}",
        f"Date of action: 01/02/{year}",
        f"Provider (provider number): {provider}",
        f"Service name: {service}",
        f"Compliance action type: {kind}",
        f"Post code: {postcode}",
    ]
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + f"<!-- {n} --></tr>"


class FakeRegister:
    """Answers searches the way the form does: exact year, type and postcode; text contains;
    at most PAGE_SIZE rows back, with the full total reported."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = 0

    async def search(self, values):
        self.calls += 1
        out = []
        for r in self.rows:
            f = wa._row_fields(r)
            kind = wa._get_field(
                [td.get_text(" ", strip=True) for td in wa.BeautifulSoup(r, "html.parser")("td")],
                "Compliance action type",
                4,
            )
            if values.get(wa.YEAR_FIELD) and f["year"] != values[wa.YEAR_FIELD]:
                continue
            if values.get(wa.POSTCODE_FIELD) and f["postcode"] != values[wa.POSTCODE_FIELD]:
                continue
            if values.get(wa.TYPE_FIELD) and kind != values[wa.TYPE_FIELD]:
                continue
            if values.get(wa.PROVIDER_FIELD, "").lower() not in f["provider"].lower():
                continue
            if values.get(wa.SERVICE_FIELD, "").lower() not in f["service"].lower():
                continue
            out.append(r)
        return len(out), out[: wa.PAGE_SIZE]


TYPES = ["Compliance Notice", "Prosecution"]


def hints_for(rows, extra_postcodes=()):
    h = wa.Hints()
    for r in rows:
        f = wa._row_fields(r)
        if f["postcode"]:
            h.postcodes_by_year.setdefault(f["year"], [])
            if f["postcode"] not in h.postcodes_by_year[f["year"]]:
                h.postcodes_by_year[f["year"]].append(f["postcode"])
        else:
            m = wa._DIGITS.search(f["provider"])
            if m:
                h.no_postcode.setdefault(f["year"], []).append((wa.PROVIDER_FIELD, m.group(0)))
    seen = {pc: None for pcs in h.postcodes_by_year.values() for pc in pcs}
    for pc in extra_postcodes:
        seen.setdefault(pc)
    h.all_postcodes = list(seen)
    return h


def collect(reg, hints, last_year=2026):
    return asyncio.run(wa.collect_register(reg.search, TYPES, hints, last_year))


def big_year(year=2025, postcodes=40):
    """A year too large for one response, spread over postcodes."""
    return [
        row(year, f"Org {i} (PR-{10000000 + i})", f"Svc {i}", TYPES[i % 2], 6000 + i % postcodes, i)
        for i in range(90)
    ]


def test_small_years_need_one_search_each():
    rows = [row(2015, "A (PR-00000001)", "S", "Prosecution", "6000", i) for i in range(8)]
    reg = FakeRegister(rows)
    got, total = collect(reg, hints_for(rows))
    assert total == 8 and sorted(got) == sorted(rows)


def test_large_year_is_read_in_full_by_postcode():
    rows = big_year()
    reg = FakeRegister(rows)
    got, total = collect(reg, hints_for(rows))
    assert total == 90 and sorted(got) == sorted(rows)


def test_rows_without_a_postcode_are_found_by_their_number():
    rows = big_year() + [row(2025, "No Postcode Org (PR-77777777)", "Svc X", TYPES[0], "", 999)]
    reg = FakeRegister(rows)
    got, total = collect(reg, hints_for(rows))
    assert total == 91 and sorted(got) == sorted(rows)


def test_a_postcode_with_more_than_one_page_is_split_by_type():
    crowded = [
        row(2025, f"C{i} (PR-2000000{i % 10})", "S", TYPES[i % 2], "6999", i) for i in range(24)
    ]
    rows = big_year() + crowded
    reg = FakeRegister(rows)
    got, total = collect(reg, hints_for(rows))
    assert total == len(rows) and sorted(got) == sorted(rows)


def test_crowded_postcode_with_a_type_outside_the_drop_down():
    crowded = [
        row(2025, f"C{i} (PR-2000000{i % 10})", "S", TYPES[i % 2], "6999", i) for i in range(24)
    ]
    odd = row(2025, "Odd (PR-30000001)", "S", "Compliance Direction", "6999", 500)
    rows = big_year() + crowded + [odd]
    hints = hints_for(rows)
    hints.other_types = ["Compliance Direction"]  # printed in the last snapshot
    got, total = collect(FakeRegister(rows), hints)
    assert total == len(rows) and odd in got


def test_new_row_in_a_postcode_not_seen_before_is_found():
    old = big_year()
    new = row(2025, "New Org (PR-88888888)", "New Svc", TYPES[0], "6555", 1000)
    reg = FakeRegister(old + [new])
    # hints come from the old snapshot; 6555 is only in the wider candidate list
    got, total = collect(reg, hints_for(old, extra_postcodes=["6555"]))
    assert total == 91 and new in got


def test_identical_rows_are_all_kept():
    twin = row(2025, "Twin (PR-12121212)", "Same", TYPES[0], "6001", 5)
    rows = big_year() + [twin, twin]
    reg = FakeRegister(rows)
    got, total = collect(reg, hints_for(rows))
    assert total == len(rows) and got.count(twin) == 2


def test_refuses_when_a_new_row_cannot_be_reached():
    old = big_year()
    # no postcode, no number hint, and its type slice is too large to read whole
    hidden = row(2025, "Unreachable", "Unknown", TYPES[0], "", 1001)
    reg = FakeRegister(old + [hidden])
    with pytest.raises(wa.IncompleteRegister):
        collect(reg, hints_for(old))


def test_refuses_when_a_row_has_no_year():
    rows = [row(2015, "A (PR-00000001)", "S", "Prosecution", "6000", i) for i in range(3)]
    rows.append(row("", "B (PR-00000002)", "S", "Prosecution", "6000", 9))
    reg = FakeRegister(rows)
    with pytest.raises(wa.IncompleteRegister):
        collect(reg, hints_for(rows))


def test_parse_search_response_reads_total_and_rows():
    import json

    results = (
        '<nav><div>Records 1-15 of 946</div></nav><table class="cbResultSetTable">'
        + "".join(row(2025, "P", "S", "Prosecution", "6000", i) for i in range(15))
        + "</table>"
    )
    # The live shape: the search form on top, the results nested under reportSettings.
    live = {"responseText": "<form>search</form>", "reportSettings": {"responseText": results}}
    total, rows = wa.parse_search_response(json.dumps(live))
    assert total == 946 and len(rows) == 15
    empty = {
        "responseText": "<form>search</form>",
        "reportSettings": {"responseText": "<p>No records found</p>"},
    }
    assert wa.parse_search_response(json.dumps(empty)) == (0, [])


def test_an_unreadable_response_is_never_treated_as_empty():
    import json

    with pytest.raises(wa.IncompleteRegister):
        wa.parse_search_response("<html>not json</html>")
    with pytest.raises(wa.IncompleteRegister):
        wa.parse_search_response(json.dumps({"something": "else"}))


def test_refuses_an_empty_register():
    with pytest.raises(wa.IncompleteRegister):
        collect(FakeRegister([]), wa.Hints())
