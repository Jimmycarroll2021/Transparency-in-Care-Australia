"""The site's counts must agree with the actions its detail panels list (PR #15 review)."""

import json
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "site" / "public" / "data"


@pytest.fixture(scope="module")
def built():
    if not (DATA / "services.json").exists():
        pytest.skip("site data not built")
    raw = json.loads((DATA / "services.json").read_text())
    services = [dict(zip(raw["fields"], row, strict=True)) for row in raw["rows"]]
    actions = json.loads((DATA / "actions.json").read_text())
    meta = json.loads((DATA / "meta.json").read_text())
    return services, actions, meta


def test_every_counted_action_is_listed(built):
    services, actions, _ = built
    for s in services:
        assert s["at"] == len(actions.get(s["se"], [])), s["se"]


def test_window_count_uses_issue_dates(built):
    services, actions, meta = built
    start, end = meta["window"]["start"], meta["window"]["end"]
    for s in services:
        listed = actions.get(s["se"], [])
        in_window = [a for a in listed if a[0] and start <= a[0] <= end]
        assert s["a"] == len(in_window), s["se"]
        assert s["ak"] == sum(a[3] for a in in_window), s["se"]


def test_state_totals_match_services(built):
    services, _, _ = built
    states = json.loads((DATA / "states.json").read_text())
    for st in states:
        mine = [s for s in services if s["st"] == st["code"]]
        assert st["services"] == len(mine)
        # Matches by approval number and by name alone are counted apart and never added up.
        assert st["byNumber"] == sum(1 for s in mine if s["ak"] > 0)
        assert st["nameOnly"] == sum(1 for s in mine if s["a"] > 0 and s["ak"] == 0)
        assert "withActionsWindow" not in st


def test_published_actions_are_the_counted_rows_minus_the_withheld_ones(built):
    # Ties the published lists to the consolidated table and the withheld list: a withheld
    # record that still reached the site, or a count that disagrees, fails here.
    import csv

    from scrapers.build_site_data import WITHHELD, read_withheld
    from scrapers.common import PROCESSED_DIR

    _, actions, meta = built
    providers = json.loads((DATA / "providers.json").read_text())
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted_in_totals"] == "True"]
    held = read_withheld(WITHHELD)

    def placed(r):
        unlisted = r["join_key_kind"] == "service_key_unlisted" and r["service_approval_number"]
        if r["acecqa_service_approval_number"] or unlisted:
            return True
        # A provider-level action is published only for a provider with a service on the site.
        return r["acecqa_provider_approval_number"] in providers

    expected = sum(1 for r in rows if placed(r) and r["record_id"] not in held)
    published = sum(len(v) for v in actions.values()) + sum(
        len(p["pa"]) for p in providers.values()
    )
    assert published == expected
    assert meta["actions_withheld"] == sum(1 for r in rows if r["record_id"] in held)


def _off_map():
    raw = json.loads((DATA / "services.json").read_text())
    return [dict(zip(raw["fields"], row, strict=True)) for row in raw["off_map"]]


def _spine():
    import csv

    from scrapers.common import PROCESSED_DIR

    with (PROCESSED_DIR / "enforcement-by-service.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_the_register_total_counts_only_services_on_the_current_register(built):
    # The site once gave 18,327 as the number of services on the National Registers. 109 of those
    # were approval numbers printed only on an enforcement register (2026-12-15).
    services, _, meta = built
    current = [r for r in _spine() if r["spine_status"] == "current"]
    assert meta["services_in_register"] == len(current)
    assert meta["services_placed_in_register"] == sum(1 for s in services if s["live"])
    assert meta["services_placed"] == len(services)
    assert "services_total" not in meta, "this name hid the mixed count"


def test_every_service_on_the_register_can_be_found(built):
    # 353 services whose suburb could not be placed were missing from search (2027-01-01).
    services, actions, _ = built
    off_map = _off_map()
    current = {r["service_approval_number"] for r in _spine() if r["spine_status"] == "current"}
    drawn = {s["se"] for s in services if s["live"]}
    assert {s["se"] for s in off_map} == current - drawn
    assert len(off_map) == len(current - drawn), "a service is listed twice"
    providers = json.loads((DATA / "providers.json").read_text())
    for s in off_map:
        assert s["x"] is None and s["y"] is None and s["live"], s["se"]
        assert s["at"] == len(actions.get(s["se"], [])), s["se"]
        assert s["pr"] in providers, s["se"]


def test_every_published_action_read_is_accounted_for_once(built):
    import csv

    from scrapers.common import PROCESSED_DIR

    services, actions, meta = built
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        counted = sum(1 for r in csv.DictReader(fh) if r["counted_in_totals"] == "True")
    acc = meta["actions_accounting"]
    assert meta["actions_read"] == counted == sum(acc.values())
    assert acc["on_mapped_services"] == sum(s["at"] for s in services)
    assert acc["on_services_off_map"] == sum(s["at"] for s in _off_map())
    assert (
        acc["on_services_off_map"] + acc["on_services_not_shown"]
        == meta["actions_on_services_not_placed"]
    )
    providers = json.loads((DATA / "providers.json").read_text())
    assert acc["provider_only_mapped"] == sum(len(p["pa"]) for p in providers.values())
    assert acc["withheld"] == meta["actions_withheld"]


def test_a_notice_printed_over_several_rows_is_counted_once():
    # New South Wales prints a long notice over several rows. Nine notices were counted as 22, and
    # one service showed six where it had one (2027-01-01). The marks it prints vary, so this does
    # not look for them: of two compliance notices alike in number and date, the later must carry
    # the sentence every notice opens with, which a resumed row does not repeat.
    import csv
    from itertools import pairwise

    from scrapers.common import PROCESSED_DIR

    with (PROCESSED_DIR / "nsw-enforcement-actions.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["action_type"] == "compliance_notice"]
    alike = [
        b
        for a, b in pairwise(rows)
        if a["service_approval_number_raw"] == b["service_approval_number_raw"]
        and a["date_issued_raw"] == b["date_issued_raw"]
    ]
    assert alike
    assert not [r["record_id"] for r in alike if "Due to non-compliance" not in r["reason"]]


def test_no_state_register_action_is_shown_on_a_service_in_another_state(built):
    # Three Western Australian actions, one a prosecution, were shown on Queensland services
    # because the number the register printed belongs to a different service (2026-12-15).
    services, actions, _ = built
    wrong = [
        (s["se"], a[2])
        for s in services
        for a in actions.get(s["se"], [])
        if a[2] != "CTH" and a[2] != s["st"]
    ]
    assert not wrong


def test_an_action_older_than_the_last_transfer_is_flagged(built):
    # The panel names today's provider under actions issued to an earlier one, so it needs the
    # transfer date to say so (source audit, 2026-12-15).
    import csv
    import gzip

    from scrapers.build_site_data import newest_register_copy

    services, actions, _ = built
    with gzip.open(newest_register_copy(), "rt", encoding="utf-8-sig", newline="") as fh:
        moved = {
            r["ServiceApprovalNumber"]: r["Last Service Approval Transfer Date"]
            for r in csv.DictReader(fh)
        }
    flagged = 0
    for s in services:
        older = [a for a in actions.get(s["se"], []) if s["tr"] and a[0] and a[0] < s["tr"]]
        flagged += len(older)
        assert bool(s["tr"]) == bool(moved.get(s["se"])), s["se"]
    assert flagged > 0


def test_the_seven_quality_areas_are_the_registers_own_and_come_with_every_rating(built):
    import csv
    import gzip

    from scrapers.build_site_data import RATING_CODES, newest_register_copy

    services, _, _ = built
    raw = json.loads((DATA / "services.json").read_text())
    services = services + [dict(zip(raw["fields"], r, strict=True)) for r in raw["off_map"]]
    with gzip.open(newest_register_copy(), "rt", encoding="utf-8-sig", newline="") as fh:
        printed = {r["ServiceApprovalNumber"]: r for r in csv.DictReader(fh)}
    names = {str(code): name for name, code in RATING_CODES.items()}
    rated = 0
    for s in services:
        assert bool(s["q"]) == (s["r"] > 0), s["se"]
        if s["q"]:
            rated += 1
            shown = [names[code] for code in s["q"]]
            row = printed[s["se"]]
            assert shown == [row[f"QualityArea{i}Rating"] for i in range(1, 8)], s["se"]
    assert rated > 16_000


def test_no_number_match_is_shown_when_everything_else_printed_disagrees(built):
    # A register can print another service's number. Two actions inside one state were on the wrong
    # service that way: the name, the provider and the postcode printed all disagreed (2026-12-15).
    import csv
    import difflib
    import gzip

    from scrapers.build_site_data import WITHHELD, read_withheld
    from scrapers.common import PROCESSED_DIR, PROJECT_ROOT

    prov = json.loads((PROCESSED_DIR / "acecqa-services-latest.provenance.json").read_text())
    copy = next(p for p in prov["raw_inputs"] if p.endswith(".csv.gz"))
    with gzip.open(PROJECT_ROOT / copy, "rt", encoding="utf-8-sig", newline="") as fh:
        register = {r["ServiceApprovalNumber"]: r for r in csv.DictReader(fh)}
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["match_confidence"] == "exact_key"]
    held = read_withheld(WITHHELD)

    def alike(a, b):
        a, b = a.lower(), b.lower()
        return a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() > 0.6

    wrong, checked = [], 0
    for r in rows:
        g = register.get(r["acecqa_service_approval_number"])
        if not g or not r["postcode"] or r["record_id"] in held:
            continue
        agrees = [r["postcode"].zfill(4) == g["Postcode"].zfill(4)]
        if r["service_name"]:
            agrees.append(alike(r["service_name"], g["ServiceName"]))
        if r["provider_approval_number"]:
            agrees.append(r["provider_approval_number"] == g["Provider Approval Number"])
        if len(agrees) > 1:
            checked += 1
            if not any(agrees):
                wrong.append((r["record_id"], g["ServiceApprovalNumber"]))
    assert checked > 500
    assert not wrong


def test_every_source_shown_has_the_date_its_copy_was_saved(built):
    # The site prints "captured <date>" beside every rating and action, and works out which
    # registers are not refreshed from these dates. A missing date would show no warning.
    from datetime import date

    _, actions, meta = built
    providers = json.loads((DATA / "providers.json").read_text())
    shown = {a[2] for acts in actions.values() for a in acts}
    shown |= {a[2] for p in providers.values() for a in p["pa"]}
    captured = meta["captured"]
    assert shown <= set(captured["registers"]), shown - set(captured["registers"])
    built_on = date.fromisoformat(meta["built_at"][:10])
    for day in [captured["ratings"], *captured["registers"].values(), *captured["read"].values()]:
        assert date.fromisoformat(day) <= built_on


def test_each_register_says_how_far_its_records_run_and_when_it_was_last_read(built):
    # "NSW records run to 29 June 2026" is worked out from the table on every build.
    import csv

    from scrapers.common import PROCESSED_DIR, PROJECT_ROOT

    meta = built[2]
    captured = meta["captured"]
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted_in_totals"] == "True"]
    dates = {}
    for r in rows:
        if r["date_issued"]:
            dates.setdefault(r["jurisdiction"], []).append(r["date_issued"])
    assert meta["records"] == {j: [min(d), max(d)] for j, d in sorted(dates.items())}
    assert set(captured["read"]) == set(captured["registers"]) == set(meta["records"])
    for j, day in captured["registers"].items():
        if j != "NSW":
            assert captured["read"][j] == day, j
    # New South Wales keeps the copies it has when a newer save holds the same files, so its
    # importer records the day the last set it read in full was saved.
    recorded = (PROJECT_ROOT / "data" / "nsw-register-read.txt").read_text().strip()
    assert captured["read"]["NSW"] == recorded


def test_the_check_date_shown_is_the_recorded_one(built):
    from scrapers.build_site_data import REGISTERS_CHECKED, ratings_checked

    captured = built[2]["captured"]
    assert captured["ratings_checked"] == ratings_checked(REGISTERS_CHECKED, captured["ratings"])


def test_a_suspension_carries_the_period_its_register_prints_and_nothing_else_does(built):
    # An ended suspension must not read as open-ended: where the register prints a period, the
    # record carries it as printed (start, end, and for the ACT a length in place of an end).
    import csv
    import re
    from collections import Counter

    from scrapers.build_site_data import WITHHELD, read_withheld
    from scrapers.common import PROCESSED_DIR, PROJECT_ROOT

    _, actions, _ = built
    providers = json.loads((DATA / "providers.json").read_text())
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted_in_totals"] == "True"]
    held = read_withheld(WITHHELD)
    schema = json.loads((PROJECT_ROOT / "data/schemas/enforcement-action.schema.json").read_text())[
        "properties"
    ]

    def period(r):
        return (r["start_date"] or None, r["end_date"] or None, r["suspension_length"] or None)

    expected = Counter()
    for r in rows:
        se = r["acecqa_service_approval_number"] or (
            r["join_key_kind"] == "service_key_unlisted" and r["service_approval_number"]
        )
        key = se or r["acecqa_provider_approval_number"]
        printed = r["action_type"] == "approval_suspended" and any(period(r)[:2])
        if printed and r["record_id"] not in held and (se or key in providers):
            expected[(key, r["date_issued"] or None, period(r))] += 1

    shown = Counter()
    lists = {**actions, **{pr: p["pa"] for pr, p in providers.items()}}
    for key, listed in lists.items():
        for a in listed:
            if a[5] is None:
                continue
            assert a[1] == "approval_suspended", key
            start, end, length = a[5]
            assert start or end, key
            for day in (start, end):
                assert day is None or re.fullmatch(schema["start_date"]["pattern"], day), key
            assert length is None or re.fullmatch(schema["suspension_length"]["pattern"], length)
            assert not (end and length), key  # a length stands where no end is printed
            shown[(key, a[0], (start, end, length))] += 1
    assert shown == expected
    # In the table a printed length always has its start, never an end, and is a suspension's.
    for r in rows:
        if r["suspension_length"]:
            assert r["action_type"] == "approval_suspended", r["record_id"]
            assert r["start_date"] and not r["end_date"], r["record_id"]
