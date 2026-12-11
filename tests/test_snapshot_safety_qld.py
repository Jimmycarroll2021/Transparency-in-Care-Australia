"""Snapshot safety for the Queensland collector (scrapers/parse_qld_enforcement.py).

A fetched page that is not the register, a register page cut short or one the parser cannot read
is never written to data/raw; a page that lost more than half its rows is refused unless
--accept-shrink is given; and the snapshot parsed is always the newest usable one. No network:
fetch is replaced, and every path the collector writes points under tmp_path. The committed
snapshots in data/raw/qld-enforcement/ are only read. Every name below is synthetic."""

import copy
import csv
import hashlib
import json
import logging
import os
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bs4 import BeautifulSoup
from scrapers import common
from scrapers import parse_qld_enforcement as qld
from scrapers import profile_providers as pp

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / qld.SOURCE
REAL_PROCESSED = ROOT / "data" / "processed"
# The ACECQA tables the name rules read (profile_providers): in every test they point under a tmp
# root, where they do not exist, so no result depends on what data/processed/ holds today.
NAME_TABLES = ("PROVIDERS_CSV", "SERVICES_CSV", "PROVIDER_ABN_CSV")


def isolate_name_tables(mp, root: Path) -> None:
    for attr in NAME_TABLES:
        mp.setattr(pp, attr, root / "data" / "processed" / getattr(pp, attr).name)


@pytest.fixture(autouse=True)
def _name_tables_under_tmp(tmp_path, monkeypatch):
    isolate_name_tables(monkeypatch, tmp_path)


# Raw files are immutable, so these names stay valid however many snapshots are archived later.
# Every test that needs a genuine page names it here; none globs data/raw/qld-enforcement/.
PINNED_OLDER = "2026-10-29T0723Z.html"
PINNED_NEWEST = "2026-12-09T1809Z.html"
PINNED = (PINNED_OLDER, PINNED_NEWEST)
NEW_STAMP = "2026-12-10T0300Z"  # the stamp write_snapshot gives a page fetched in these tests

HEADER = (
    "<tr><th><p>Provider or individual name</p><p>Service name</p></th>"
    "<th>Date of action</th><th>Details</th><th>Breaches (if applicable)</th></tr>"
)
SWAPPED_HEADER = (
    "<tr><th>Date of action</th><th><p>Provider or individual name</p><p>Service name</p></th>"
    "<th>Details</th><th>Breaches (if applicable)</th></tr>"
)
ROW_ABOVE_HEADER = '<tr><td colspan="4">Published actions</td></tr>' + HEADER
# A page like the 10,576-byte one that became the newest Queensland snapshot on 10 Dec 2026.
BOT_CHECK = (
    "<!DOCTYPE html><html><head><title>Checking your browser</title></head><body>"
    "<h1>One moment, please</h1><script>" + "x" * 10_300 + "</script></body></html>"
)
INDIVIDUAL_ROW = (
    "<tr><td>Rina Sampleton</td><td>07/09/2026</td>"
    '<td><a href="/docs/cancellation-rina-sampleton.pdf">Cancellation of provider approval</a>'
    "</td><td>N/A</td></tr>"
)


def register_page(rows_per_year: dict[str, int], *, header=HEADER, individual=False) -> str:
    """A register page in the genuine layout: title, h1, one table per year heading."""
    parts = [
        "<!DOCTYPE html><html><head><title>Register of published enforcement actions</title>",
        f'<link rel="canonical" href="{qld.INDEX_URL}"/></head><body>',
        "<h1>Register of published enforcement actions</h1>",
    ]
    for year, n in rows_per_year.items():
        parts.append(f"<h2>{year}</h2><table>{header}")
        if individual:
            parts.append(INDIVIDUAL_ROW)
            individual = False
        for i in range(n):
            parts.append(
                f"<tr><td><p>Example Kids {year}{i:02d} Pty Ltd</p>"
                f"<p>Example Early Learning Centre {i}</p></td>"
                f"<td>{i % 28 + 1}/{i % 12 + 1}/{year}</td>"
                f'<td><a href="/docs/notice-{year}-{i}.pdf">Compliance notice</a></td>'
                "<td>N/A</td></tr>"
            )
        parts.append("</table>")
    parts.append("</body></html>")
    return "".join(parts)


def put_snapshot(src: Path, stamp: str, html: str, **meta) -> Path:
    """A snapshot and sidecar as write_snapshot leaves them (only ever under tmp_path)."""
    path = src / f"{stamp}.html"
    data = html.encode("utf-8")
    path.write_bytes(data)
    sidecar = {
        "source": qld.SOURCE,
        "url": qld.INDEX_URL,
        "final_url": qld.INDEX_URL,
        "status": 200,
        "fetched_at": f"{stamp[:10]}T{stamp[11:13]}:{stamp[13:15]}:00+00:00",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar))
    return path


def fetched(html: str) -> common.Fetched:
    return common.Fetched(
        url=qld.INDEX_URL,
        final_url=qld.INDEX_URL,
        status=200,
        content=html.encode("utf-8"),
        content_type="text/html; charset=utf-8",
        last_modified=None,
        etag=None,
        fetched_at="2026-12-10T03:00:00+00:00",
    )


def _no_network(*args, **kwargs):
    raise AssertionError("a test reached fetch")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point the collector at tmp_path for raw snapshots, processed outputs and the marker."""
    raw = tmp_path / "data" / "raw"
    src = raw / qld.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(qld, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(qld, "RAW_DIR", raw)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_stamp", lambda dt=None: NEW_STAMP)
    monkeypatch.setattr(qld, "fetch", _no_network)
    common.reset_skipped_snapshots()
    yield SimpleNamespace(
        src=src,
        processed=processed,
        csv=processed / f"{qld.OUTPUT_NAME}.csv",
        prov=processed / f"{qld.OUTPUT_NAME}.provenance.json",
    )
    common.reset_skipped_snapshots()


def copy_pinned(dest: Path, names=PINNED) -> None:
    """Copy the named genuine snapshots and their sidecars into dest."""
    for name in names:
        shutil.copy2(REAL_RAW / name, dest / name)
        shutil.copy2(REAL_RAW / f"{name}.meta.json", dest / f"{name}.meta.json")


def _newest_without_judging(candidates, *args, **kwargs):
    """The selection rule from before the checks existed: the newest candidate, unjudged."""
    return candidates[-1] if candidates else None


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    """A standalone --skip-fetch run over the pinned snapshots with the old selection rule, built
    once in a tmp root. Nothing under data/processed/ is read: that directory is written by
    reparse_offline, which withholds names across every register, so it may differ legitimately."""
    root = tmp_path_factory.mktemp("qld-reference")
    raw = root / "data" / "raw"
    src = raw / qld.SOURCE
    src.mkdir(parents=True)
    processed = root / "data" / "processed"
    copy_pinned(src)

    def reset():
        common.reset_run_names()
        common.set_person_names(None)
        common.reset_withheld_names()
        common.reset_skipped_snapshots()

    with pytest.MonkeyPatch.context() as mp:
        isolate_name_tables(mp, root)
        mp.setattr(qld, "PROJECT_ROOT", root)
        mp.setattr(qld, "RAW_DIR", raw)
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
        mp.setattr(common, "newest_usable", _newest_without_judging)
        mp.setattr(qld, "newest_usable", _newest_without_judging)
        mp.setattr(qld, "fetch", _no_network)
        reset()
        try:
            assert qld.main(["--skip-fetch"]) == 0
            csv_path = processed / f"{qld.OUTPUT_NAME}.csv"
            prov = json.loads((processed / f"{qld.OUTPUT_NAME}.provenance.json").read_text())
            result = SimpleNamespace(csv=csv_path.read_bytes(), prov=prov)
        finally:
            reset()
    return result


def serve(monkeypatch, page: common.Fetched) -> None:
    monkeypatch.setattr(qld, "fetch", lambda url, **kwargs: page)


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def listing(src: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(src.iterdir())}


def rel(path: Path) -> str:
    return f"data/raw/{qld.SOURCE}/{path.name}"


# --- the validity check ---------------------------------------------------------------------


def test_every_genuine_snapshot_on_disk_passes_the_validity_check():
    for name in PINNED:
        path = REAL_RAW / name
        assert path.exists(), "a committed Queensland snapshot is missing"
        for html in (
            path.read_text(encoding="utf-8", errors="replace"),  # as --skip-fetch reads it
            path.read_bytes().decode("utf-8", errors="replace"),  # as Fetched.text gives it
        ):
            reason, rows = qld._judge_page(html)
            assert reason is None, path.name
            # The count the shrink guard compares is the count parse_register reads.
            assert rows == len(qld.parse_register(html)), path.name


def _cut_short(page: str) -> str:
    return page[: len(page) // 2]


def _no_tables(page: str) -> str:
    return re.sub(r"<table>.*?</table>", "", page, flags=re.DOTALL)


def _dates_unreadable(page: str) -> str:
    return re.sub(r"<td>\d+/\d+/\d{4}</td>", "<td>September</td>", page)


def _dated_row_with_three_cells(page: str) -> str:
    return page.replace("<td>N/A</td></tr>", "</tr>", 1)


GOOD = register_page({"2026": 6, "2025": 4})


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        pytest.param(BOT_CHECK, qld.NOT_REGISTER_PAGE, id="bot-check"),
        pytest.param("", qld.NOT_REGISTER_PAGE, id="empty"),
        pytest.param(_cut_short(GOOD), qld.CUT_SHORT, id="cut-short"),
        pytest.param(_no_tables(GOOD), qld.NO_REGISTER_TABLE, id="no-tables"),
        pytest.param(
            GOOD.replace("Date of action", "Action date"),
            qld.NO_REGISTER_TABLE,
            id="date-heading-renamed-everywhere",
        ),
        pytest.param(
            register_page({"2026": 6, "2025": 4}, header=SWAPPED_HEADER),
            qld.HEADER_CHANGED,
            id="columns-swapped",
        ),
        # parse_register skips a table whose first row is not the headings: that year would be
        # lost without an error.
        pytest.param(
            GOOD.replace(f"<table>{HEADER}", f"<table>{ROW_ABOVE_HEADER}", 1),
            qld.HEADER_CHANGED,
            id="row-above-headings-in-one-year",
        ),
        pytest.param(
            GOOD.replace("Date of action", "Action date", 1),
            qld.HEADER_CHANGED,
            id="date-heading-renamed-in-one-year",
        ),
        pytest.param(
            _dated_row_with_three_cells(GOOD), qld.ROW_CELLS_MISSING, id="dated-row-three-cells"
        ),
        pytest.param(register_page({"2026": 0}), qld.NO_ROWS, id="no-rows"),
        pytest.param(_dates_unreadable(GOOD), qld.DATES_UNREADABLE, id="dates-unreadable"),
        pytest.param(GOOD, None, id="good"),
        pytest.param(GOOD + "\n<!-- served by node 7 -->\n", None, id="comment-after-html"),
        # An unrelated table outside the year tables is ignored, as parse_register ignores it.
        pytest.param(
            GOOD.replace("</body>", "<table><tr><th>Contact</th></tr></table></body>"),
            None,
            id="unrelated-table",
        ),
    ],
)
def test_reasons_tell_a_page_that_is_not_the_register_from_one_the_parser_cannot_read(page, reason):
    got = qld.page_problem(page)
    assert got == reason
    if got is not None:
        # A fixed phrase, never page text (rows can name individuals).
        assert "Example" not in got and "One moment" not in got
        assert got.startswith("not the register page") or got.startswith("register page")


def test_a_column_swap_on_the_genuine_page_is_refused_although_every_row_still_parses():
    # parse_row reads cells by position: swapped columns give the same row count with every
    # name and date misread, so only the headings show the page cannot be read.
    html = (REAL_RAW / PINNED_NEWEST).read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "lxml")
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        first, second = cells[0], cells[1]
        second.replace_with(copy.copy(first))
        first.replace_with(second)
    swapped = str(soup)
    assert len(qld.parse_register(swapped)) == len(qld.parse_register(html))
    assert qld.page_problem(swapped) == qld.HEADER_CHANGED


def test_judging_snapshots_writes_nothing_and_notes_no_name_in_memory(env):
    put_snapshot(env.src, "2026-12-01T0000Z", register_page({"2026": 6}, individual=True))
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 7}, individual=True))
    before = listing(env.src)

    chosen, rows, skipped = qld.select_snapshot(sorted(env.src.glob("*.html")))

    assert (chosen, rows, skipped) == (newer, 8, [])
    assert qld.page_problem(newer.read_text(encoding="utf-8")) is None
    # parse_register notes each withheld subject in memory; judging a page must not, or a name
    # from another snapshot would change what the prose rule withholds in the one parsed.
    assert common.run_person_names() is None
    assert listing(env.src) == before
    assert not env.processed.exists()


# --- fetch mode -----------------------------------------------------------------------------


def test_a_non_register_page_is_not_written_and_the_last_good_snapshot_is_used(
    env, monkeypatch, caplog
):
    good = put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    page = fetched(BOT_CHECK)
    serve(monkeypatch, page)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = qld.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert listing(env.src) == before  # nothing written to data/raw
    rows = csv_rows(env.csv)
    assert len(rows) == 10
    assert {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {"2026-12-09T18:09:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [rel(good)]
    assert prov["notes"].startswith(qld.BASE_NOTES)
    assert f"refused and not archived ({qld.NOT_REGISTER_PAGE})" in prov["notes"]
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    for part in (
        "register page",
        qld.NOT_REGISTER_PAGE,
        "HTTP 200",
        f"{len(page.content)} bytes",
        f"final_url {qld.INDEX_URL}",
        f"sha256 {page.sha256[:12]}",
    ):
        assert part in errors[0]
    assert "One moment" not in caplog.text and "One moment" not in prov["notes"]


def test_a_page_cut_short_is_never_written_even_with_accept_shrink(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    serve(monkeypatch, fetched(_cut_short(register_page({"2026": 12, "2025": 4}))))
    before = listing(env.src)

    assert qld.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert qld.CUT_SHORT in json.loads(env.prov.read_text())["notes"]


@pytest.mark.parametrize("failing", ["_judge_page", "parse_register"])
def test_a_fetched_page_the_parser_fails_on_is_refused_not_archived(env, monkeypatch, failing):
    # Archived, such a page would be the newest usable snapshot and stop every later
    # --skip-fetch run (and so reparse_offline), as the zero-row page did on 10 Dec 2026.
    good = put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    odd = register_page({"2026": 7, "2025": 4})  # only this page has a row "...202606..."
    serve(monkeypatch, fetched(odd))
    real = getattr(qld, failing)

    def fails_on_the_fetched_page(html, **kwargs):
        if "202606" in html:
            raise RecursionError("nested too deep")
        return real(html, **kwargs)

    monkeypatch.setattr(qld, failing, fails_on_the_fetched_page)
    before = listing(env.src)

    assert qld.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert "could not be parsed (RecursionError)" in json.loads(env.prov.read_text())["notes"]


def test_a_page_that_lost_most_rows_is_refused_and_accept_shrink_accepts_it(
    env, monkeypatch, caplog
):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register_page({"2026": 10, "2025": 8}))
    short = fetched(register_page({"2026": 5}))  # a complete page with 5 of 18 rows
    serve(monkeypatch, short)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert qld.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert len(csv_rows(env.csv)) == 18
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and "5 rows against 18" in errors[0]
    assert "5 rows against 18" in json.loads(env.prov.read_text())["notes"]

    # The owner checked the live register and accepts the drop.
    assert qld.main(["--accept-shrink"]) == 0
    new = env.src / f"{NEW_STAMP}.html"
    assert new.read_bytes() == short.content
    assert json.loads(Path(f"{new}.meta.json").read_text())["shrink_accepted"] is True
    rows = csv_rows(env.csv)
    assert len(rows) == 5 and {r["source_snapshot"] for r in rows} == {rel(new)}

    # The accepted copy stays the usable snapshot offline.
    common.reset_skipped_snapshots()
    assert qld.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(new)}
    assert common.skipped_snapshots() == []
    assert good.exists()


def test_a_good_page_is_archived_without_a_shrink_flag_and_exits_zero(env, monkeypatch):
    put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    page = fetched(register_page({"2026": 7, "2025": 4}))
    serve(monkeypatch, page)

    assert qld.main([]) == 0

    new = env.src / f"{NEW_STAMP}.html"
    assert new.read_bytes() == page.content
    assert "shrink_accepted" not in json.loads(Path(f"{new}.meta.json").read_text())
    rows = csv_rows(env.csv)
    assert len(rows) == 11
    assert {r["captured_at"] for r in rows} == {page.fetched_at}
    assert json.loads(env.prov.read_text())["notes"] == qld.BASE_NOTES


def test_an_unchanged_page_still_reuses_its_snapshot(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    page = fetched(GOOD)
    serve(monkeypatch, page)
    before = listing(env.src)

    assert qld.main([]) == 0

    assert listing(env.src) == before
    rows = csv_rows(env.csv)
    assert {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {page.fetched_at}  # as before this change


def test_the_shrink_guard_compares_with_the_last_good_copy_not_a_bad_newer_file(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register_page({"2026": 10, "2025": 8}))
    put_snapshot(env.src, "2026-12-09T1809Z", BOT_CHECK)  # committed before the fix

    serve(monkeypatch, fetched(register_page({"2026": 8})))  # 8 of 18: below half
    assert qld.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert not (env.src / f"{NEW_STAMP}.html").exists()

    serve(monkeypatch, fetched(register_page({"2026": 10})))  # 10 of 18
    assert qld.main([]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {
        f"data/raw/{qld.SOURCE}/{NEW_STAMP}.html"
    }


def _request() -> httpx.Request:
    return httpx.Request("GET", qld.INDEX_URL)


# What common.fetch raises after its retries: a fixed phrase is recorded for each, never the
# exception's own text.
FETCH_FAILURES = [
    pytest.param(httpx.ConnectError("refused", request=_request()), "no answer (ConnectError)"),
    pytest.param(httpx.ReadTimeout("timed out", request=_request()), "no answer (ReadTimeout)"),
    pytest.param(
        httpx.HTTPStatusError(
            "Server error", request=_request(), response=httpx.Response(503, request=_request())
        ),
        "HTTP 503",
    ),
    pytest.param(
        common.RobotsDisallowed(f"robots.txt disallows {qld.INDEX_URL}"),
        "robots.txt disallows it",
    ),
]


def fail_fetch(monkeypatch, exc: Exception) -> None:
    def failing(url, **kwargs):
        raise exc

    monkeypatch.setattr(qld, "fetch", failing)


@pytest.mark.parametrize(("exc", "phrase"), FETCH_FAILURES)
def test_a_page_that_cannot_be_fetched_keeps_the_last_good_snapshot_and_exits_4(
    env, monkeypatch, caplog, exc, phrase
):
    good = put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    bad = put_snapshot(env.src, "2026-12-09T1809Z", BOT_CHECK)  # skipped, and noted as skipped
    fail_fetch(monkeypatch, exc)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = qld.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    rows = csv_rows(env.csv)
    assert len(rows) == 10 and {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {"2026-12-01T00:00:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [rel(good)]
    assert f"was not fetched ({phrase}); the last good snapshot was used." in prov["notes"]
    assert f"{bad.name} ({qld.NOT_REGISTER_PAGE})" in prov["notes"]
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and phrase in errors[0]


@pytest.mark.parametrize(("exc", "phrase"), FETCH_FAILURES)
def test_a_page_that_cannot_be_fetched_with_nothing_usable_writes_nothing(
    env, monkeypatch, exc, phrase
):
    fail_fetch(monkeypatch, exc)
    assert qld.main([]) == 1
    assert listing(env.src) == {}
    assert not env.processed.exists()

    put_snapshot(env.src, "2026-12-09T1809Z", BOT_CHECK)
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")
    before = listing(env.src)
    assert qld.main([]) == 1
    assert listing(env.src) == before
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()


def test_a_page_matching_an_older_snapshot_is_archived_so_skip_fetch_parses_the_same_copy(
    env, monkeypatch
):
    # The register went back to an earlier page. Reusing that older file would give an output
    # that the next --skip-fetch run (reparse_offline) replaces with the newer, stale copy.
    put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    put_snapshot(env.src, "2026-12-09T1809Z", register_page({"2026": 7, "2025": 4}))
    serve(monkeypatch, fetched(GOOD))

    assert qld.main([]) == 0
    new = env.src / f"{NEW_STAMP}.html"
    assert new.read_bytes() == GOOD.encode("utf-8")
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(new)}
    fetched_csv = env.csv.read_bytes()

    common.reset_skipped_snapshots()
    assert qld.main(["--skip-fetch"]) == 0
    assert env.csv.read_bytes() == fetched_csv


def test_no_run_reads_anything_under_the_real_data_processed(env, monkeypatch):
    touched: list[str] = []
    real_processed = os.path.realpath(REAL_PROCESSED) + os.sep
    for method in ("exists", "open", "stat", "read_text", "read_bytes"):
        real = getattr(Path, method)

        def spy(self, *args, _real=real, **kwargs):
            if os.path.realpath(os.fspath(self)).startswith(real_processed):
                touched.append(os.fspath(self))
            return _real(self, *args, **kwargs)

        monkeypatch.setattr(Path, method, spy)
    put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    serve(monkeypatch, fetched(register_page({"2026": 7, "2025": 4}, individual=True)))

    assert qld.main([]) == 0
    assert qld.main(["--skip-fetch"]) == 0
    assert touched == []


# --- selection of the snapshot to parse ------------------------------------------------------


def test_a_bad_file_on_disk_is_skipped_by_skip_fetch_with_a_provenance_note(env):
    good = put_snapshot(env.src, "2026-12-09T1809Z", GOOD)
    bad = put_snapshot(env.src, NEW_STAMP, BOT_CHECK)

    assert qld.main(["--skip-fetch"]) == 0

    rows = csv_rows(env.csv)
    assert len(rows) == 10 and {r["source_snapshot"] for r in rows} == {rel(good)}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [rel(good)]
    assert prov["notes"] == (
        f"{qld.BASE_NOTES} Newer snapshots skipped as unusable: "
        f"{bad.name} ({qld.NOT_REGISTER_PAGE})."
    )
    assert common.skipped_snapshots() == [
        {"source": qld.SOURCE, "unit": "", "file": bad.name, "reason": qld.NOT_REGISTER_PAGE}
    ]


def test_a_partial_file_on_disk_is_skipped_unless_its_shrink_was_accepted(env):
    full = put_snapshot(env.src, "2026-12-01T0000Z", register_page({"2026": 10, "2025": 8}))
    partial = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 5}))

    assert qld.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(full)}
    notes = json.loads(env.prov.read_text())["notes"]
    assert f"{partial.name} (5 rows against 18" in notes

    accepted = put_snapshot(env.src, NEW_STAMP, register_page({"2026": 4}), shrink_accepted=True)
    assert qld.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(accepted)}


def test_a_snapshot_whose_sidecar_cannot_be_read_is_skipped(env):
    good = put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 7, "2025": 4}))
    Path(f"{newer}.meta.json").write_text("{not json")

    assert qld.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert f"{newer.name} ({qld.SIDECAR_UNREADABLE})" in json.loads(env.prov.read_text())["notes"]


def _no_sidecar(path: Path) -> None:
    Path(f"{path}.meta.json").unlink()


def _sidecar_edit(**changes):
    def edit(path: Path) -> None:
        meta_path = Path(f"{path}.meta.json")
        meta = json.loads(meta_path.read_text())
        for key, value in changes.items():
            if value is None:
                meta.pop(key)
            else:
                meta[key] = value
        meta_path.write_text(json.dumps(meta))

    return edit


# A snapshot whose rows would be published with no capture date: never used.
NO_CAPTURE = [
    pytest.param(_no_sidecar, qld.SIDECAR_MISSING, id="no-sidecar"),
    pytest.param(_sidecar_edit(fetched_at=None), qld.NO_CAPTURE_TIME, id="no-fetched-at"),
    pytest.param(_sidecar_edit(fetched_at=""), qld.NO_CAPTURE_TIME, id="empty"),
    pytest.param(
        _sidecar_edit(fetched_at="2026-12-09T00:00:00"), qld.NO_CAPTURE_TIME, id="no-zone"
    ),
    pytest.param(_sidecar_edit(fetched_at="9 December 2026"), qld.NO_CAPTURE_TIME, id="not-iso"),
    pytest.param(_sidecar_edit(fetched_at=20261209), qld.NO_CAPTURE_TIME, id="not-text"),
]


@pytest.mark.parametrize(("spoil", "reason"), NO_CAPTURE)
def test_a_snapshot_with_no_capture_time_is_skipped_by_name(env, spoil, reason):
    good = put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 7, "2025": 4}))
    spoil(newer)

    assert qld.main(["--skip-fetch"]) == 0
    rows = csv_rows(env.csv)
    assert {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {"2026-12-01T00:00:00+00:00"}
    assert f"{newer.name} ({reason})" in json.loads(env.prov.read_text())["notes"]
    assert common.skipped_snapshots() == [
        {"source": qld.SOURCE, "unit": "", "file": newer.name, "reason": reason}
    ]


@pytest.mark.parametrize(("spoil", "reason"), NO_CAPTURE)
def test_a_refused_page_never_falls_back_to_a_snapshot_with_no_capture_time(
    env, monkeypatch, spoil, reason
):
    good = put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 7, "2025": 4}))
    spoil(newer)
    serve(monkeypatch, fetched(BOT_CHECK))

    assert qld.main([]) == common.EXIT_KEPT_LAST_GOOD
    rows = csv_rows(env.csv)
    assert {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {"2026-12-01T00:00:00+00:00"}
    assert f"{newer.name} ({reason})" in json.loads(env.prov.read_text())["notes"]


@pytest.mark.parametrize(("spoil", "reason"), NO_CAPTURE)
def test_with_no_snapshot_holding_a_capture_time_nothing_is_written(
    env, monkeypatch, spoil, reason
):
    spoil(put_snapshot(env.src, "2026-12-09T0000Z", GOOD))
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")
    before = listing(env.src)

    assert qld.main(["--skip-fetch"]) == 1
    serve(monkeypatch, fetched(BOT_CHECK))
    assert qld.main([]) == 1
    assert listing(env.src) == before
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()


@pytest.mark.parametrize(("spoil", "reason"), NO_CAPTURE)
def test_a_selected_file_with_no_capture_time_fails_closed(env, monkeypatch, spoil, reason):
    # A guard behind the selection: were a file with no capture time ever chosen, its rows would
    # be published with no capture date, so the run stops and writes nothing.
    spoil(put_snapshot(env.src, "2026-12-09T0000Z", GOOD))
    monkeypatch.setattr(qld, "newest_usable", _newest_without_judging)
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")

    assert qld.main(["--skip-fetch"]) == 1
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()


def test_every_pinned_snapshot_has_a_capture_time():
    for name in PINNED:
        meta, reason = qld._sidecar(REAL_RAW / name)
        assert reason is None, name
        assert qld.capture_time(meta) == meta["fetched_at"], name


def test_with_only_bad_snapshots_the_collector_fails_closed(env, monkeypatch):
    put_snapshot(env.src, "2026-12-01T0000Z", BOT_CHECK)
    put_snapshot(env.src, "2026-12-09T0000Z", _cut_short(GOOD))
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")
    before = listing(env.src)

    assert qld.main(["--skip-fetch"]) == 1
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()

    serve(monkeypatch, fetched(BOT_CHECK))
    assert qld.main([]) == 1
    assert listing(env.src) == before
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()


def test_a_bad_first_page_with_no_snapshot_writes_nothing(env, monkeypatch):
    serve(monkeypatch, fetched(BOT_CHECK))
    assert qld.main([]) == 1
    assert listing(env.src) == {}
    assert not env.processed.exists()
    assert qld.main(["--skip-fetch"]) == 1


# --- unchanged output -----------------------------------------------------------------------


def test_the_csv_from_the_genuine_snapshots_is_byte_identical_to_the_old_selection(reference, env):
    # The reference is a run with the selection rule from before the checks existed.
    copy_pinned(env.src)

    assert qld.main(["--skip-fetch"]) == 0

    assert env.csv.read_bytes() == reference.csv
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == reference.prov["raw_inputs"]
    assert prov["notes"] == qld.BASE_NOTES == reference.prov["notes"]
    assert common.skipped_snapshots() == []


def test_fetching_the_genuine_page_gives_the_same_csv(reference, env, monkeypatch):
    # The checks in fetch mode (the shrink comparison with the older snapshot, the parse before
    # archiving) change nothing in the output: served the newest pinned page as if fetched now,
    # with only the older pinned snapshot on disk, the collector writes the reference CSV.
    copy_pinned(env.src, (PINNED_OLDER,))
    newest = REAL_RAW / PINNED_NEWEST
    meta = json.loads(Path(f"{newest}.meta.json").read_text())
    page = common.Fetched(
        url=meta["url"],
        final_url=meta["final_url"],
        status=meta["status"],
        content=newest.read_bytes(),
        content_type=meta["content_type"],
        last_modified=meta["last_modified"],
        etag=meta["etag"],
        fetched_at=meta["fetched_at"],
    )
    serve(monkeypatch, page)
    monkeypatch.setattr(common, "utc_stamp", lambda dt=None: newest.stem)

    assert qld.main([]) == 0

    assert (env.src / newest.name).read_bytes() == newest.read_bytes()
    assert env.csv.read_bytes() == reference.csv
