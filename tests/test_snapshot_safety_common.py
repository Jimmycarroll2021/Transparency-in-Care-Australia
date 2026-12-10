"""Shared snapshot-safety helpers: newest usable snapshot, shrink guard."""

from pathlib import Path

from scrapers import common


def files(tmp_path: Path, names):
    out = []
    for n in names:
        p = tmp_path / n
        p.write_text(n)
        out.append(p)
    return out


def test_newest_usable_skips_bad_newest_and_records_it(tmp_path):
    common.reset_skipped_snapshots()
    a, b, c = files(
        tmp_path, ["2026-10-29T0000Z.html", "2026-12-09T0000Z.html", "2026-12-10T0000Z.html"]
    )
    bad = {c.name: "not the register page"}
    got = common.newest_usable([a, b, c], lambda p: bad.get(p.name), source="qld-enforcement")
    assert got == b
    skipped = common.skipped_snapshots()
    assert skipped == [
        {"source": "qld-enforcement", "unit": "", "file": c.name, "reason": "not the register page"}
    ]


def test_newest_usable_returns_newest_when_all_good(tmp_path):
    common.reset_skipped_snapshots()
    a, b = files(tmp_path, ["2026-10-29T0000Z.html", "2026-12-09T0000Z.html"])
    assert common.newest_usable([a, b], lambda p: None, source="x") == b
    assert common.skipped_snapshots() == []


def test_newest_usable_none_when_nothing_usable_and_parse_errors_are_problems(tmp_path):
    common.reset_skipped_snapshots()
    a, b = files(tmp_path, ["2026-10-29T0000Z.html", "2026-12-09T0000Z.html"])

    def boom(p):
        raise ValueError("unreadable")

    assert common.newest_usable([a, b], boom, source="x", unit="current") is None
    reasons = [s["reason"] for s in common.skipped_snapshots()]
    assert reasons == ["could not be parsed (ValueError)"] * 2
    assert all(s["unit"] == "current" for s in common.skipped_snapshots())


def test_newest_usable_empty_list():
    assert common.newest_usable([], lambda p: None, source="x") is None


def test_shrink_problem():
    assert common.shrink_problem(946, 931) is None  # growth
    assert common.shrink_problem(70, 73) is None  # a few removed
    assert common.shrink_problem(37, 73) is None  # exactly at about half: 37 >= 36.5
    assert "15 rows against 946" in common.shrink_problem(15, 946)
    assert common.shrink_problem(0, 73) is not None
    assert common.shrink_problem(0, None) is None  # no previous copy
    assert common.shrink_problem(0, 3) is None  # too few to judge
    assert common.shrink_problem(5, 100, floor=0.9) is not None
