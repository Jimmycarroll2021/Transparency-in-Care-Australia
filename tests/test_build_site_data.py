import json

import pytest
from scrapers import build_site_data
from scrapers.build_site_data import (
    drop_withheld,
    project,
    ratings_checked,
    read_withheld,
    record_check_date,
    simplify,
    suburb_key,
)


def test_simplify_keeps_closed_ring():
    # A closed square ring starts and ends on one point; it must not collapse to two points.
    ring = [(0, 0), (5, 0.1), (10, 0), (10, 10), (0, 10), (0, 0)]
    out = simplify(ring, tol=1)
    assert len(out) >= 4
    assert out[0] == out[-1]


def test_project_orders_east_and_south():
    sx, sy = project(151.2, -33.9)  # Sydney
    px, py = project(115.9, -31.95)  # Perth
    hx, hy = project(147.3, -42.9)  # Hobart
    assert sx > px  # east is right
    assert hy > sy  # south is down


def test_suburb_key_matches_abs_names():
    assert suburb_key("Kingston (ACT)") == suburb_key("KINGSTON")
    assert suburb_key("St Kilda East") == suburb_key("Saint Kilda East")
    assert suburb_key("Mount Druitt") == suburb_key("MT DRUITT")


def test_withheld_records_are_dropped_and_unknown_ids_reported(tmp_path):
    # A record under correction is taken off the site by its record_id (corrections runbook).
    listed = tmp_path / "withheld-records.csv"
    listed.write_text(
        "record_id,withheld_on,reason\n"
        "bbbb,2026-12-12,matching error under check\n"
        "zzzz,2026-12-12,no longer in the register\n",
        encoding="utf-8",
    )
    rows = [
        {"record_id": "aaaa", "counted_in_totals": "True"},
        {"record_id": "bbbb", "counted_in_totals": "True"},
        # A second row of the same record that the site never showed is dropped, not counted.
        {"record_id": "bbbb", "counted_in_totals": "False"},
        {"record_id": "cccc", "counted_in_totals": "True"},
    ]
    kept, dropped, unknown = drop_withheld(rows, read_withheld(listed))
    assert [r["record_id"] for r in kept] == ["aaaa", "cccc"]
    assert dropped == 1
    assert unknown == ["zzzz"]


def test_no_withheld_file_means_nothing_is_dropped(tmp_path):
    rows = [{"record_id": "aaaa"}]
    assert drop_withheld(rows, read_withheld(tmp_path / "absent.csv")) == (rows, 0, [])


def test_a_withheld_line_without_a_date_or_reason_stops_the_build(tmp_path):
    listed = tmp_path / "withheld-records.csv"
    listed.write_text("record_id,withheld_on,reason\nbbbb,,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_withheld(listed)


@pytest.mark.parametrize(
    "body",
    [
        "bbbb,2026-13-45,not a real date\n",
        "bbbb,2026-12-12,first\nbbbb,2026-12-12,listed twice\n",
    ],
)
def test_a_bad_date_or_a_repeated_id_stops_the_build(tmp_path, body):
    listed = tmp_path / "withheld-records.csv"
    listed.write_text("record_id,withheld_on,reason\n" + body, encoding="utf-8")
    with pytest.raises(ValueError):
        read_withheld(listed)


@pytest.mark.parametrize(
    ("recorded", "ratings", "expected"),
    [
        ("2026-12-22\n", "2026-12-16", "2026-12-22"),  # checked since, and nothing had changed
        ("2026-12-22\n", "2026-12-23", "2026-12-23"),  # a copy saved by hand since
        ("2026-12-22\n", None, None),
        (None, "2026-12-16", None),  # no record: the site shows only the snapshot date
    ],
)
def test_the_check_date_comes_from_the_record_and_is_never_before_the_copy(
    tmp_path, recorded, ratings, expected
):
    record = tmp_path / "checked.txt"
    if recorded:
        record.write_text(recorded, encoding="utf-8")
    assert ratings_checked(record, ratings) == expected


def test_a_check_date_that_is_not_a_date_stops_the_build(tmp_path):
    record = tmp_path / "checked.txt"
    record.write_text("yesterday\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ratings_checked(record, "2026-12-16")


def test_recording_a_check_changes_that_one_date_and_nothing_else(tmp_path, monkeypatch):
    committed = (build_site_data.SITE_DATA / "meta.json").read_text(encoding="utf-8")
    (tmp_path / "meta.json").write_text(committed, encoding="utf-8")
    record = tmp_path / "checked.txt"
    record.write_text("2099-01-02\n", encoding="utf-8")
    monkeypatch.setattr(build_site_data, "SITE_DATA", tmp_path)
    monkeypatch.setattr(build_site_data, "REGISTERS_CHECKED", record)

    record_check_date()

    before = json.loads(committed)["captured"]["ratings_checked"]
    after = (tmp_path / "meta.json").read_text(encoding="utf-8")
    assert after == committed.replace(
        f'"ratings_checked":{json.dumps(before)}', '"ratings_checked":"2099-01-02"'
    )
    assert after != committed
