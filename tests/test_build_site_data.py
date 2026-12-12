import pytest
from scrapers.build_site_data import (
    drop_withheld,
    project,
    read_withheld,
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
    rows = [{"record_id": "aaaa"}, {"record_id": "bbbb"}, {"record_id": "cccc"}]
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
