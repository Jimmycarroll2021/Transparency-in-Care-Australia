"""Shared snapshot-safety helpers: newest usable snapshot, shrink guard, end of page."""

import time
from pathlib import Path

import pytest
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


@pytest.mark.parametrize(
    ("page", "whole"),
    [
        ("<html><body>x</body></html>", True),
        ("<html><body>x</body></html>\n", True),
        ("<HTML><BODY>x</BODY></HTML >\r\n", True),
        ("<html>x</html>\n<!-- cache: hit -->\n<!-- 0.12 s -->\n", True),
        # A later closing tag inside a trailing comment does not hide the real one.
        ("<html>x</html><!-- old </html> copy -->", True),
        ("<html><body>x</body>", False),  # cut short
        ("<html><body>x</body></ht", False),
        ("<html>x</html><script>late()</script>", False),
        ("<html>x</html><!-- never closed", False),
        ("<html>x</html><!-- a --> b -->", False),
        ("<html>x</htmlx>", False),
        ("", False),
    ],
)
def test_ends_with_closing_html(page, whole):
    assert common.ends_with_closing_html(page) is whole


def test_ends_with_closing_html_is_linear_on_a_run_of_comments():
    # The pattern this replaced took about 0.4 s at 22 comments and doubled with each one more.
    page = "<html></html>" + "<!-- a -->" * 5000 + "x"
    started = time.monotonic()
    assert common.ends_with_closing_html(page) is False
    assert common.ends_with_closing_html(page[:-1]) is True
    assert time.monotonic() - started < 1.0


def test_ends_with_closing_html_is_linear_on_many_closing_tags():
    page = "<html>" + "<!--</html>" * 20000 + "-->x"
    started = time.monotonic()
    assert common.ends_with_closing_html(page) is False
    assert time.monotonic() - started < 1.0
