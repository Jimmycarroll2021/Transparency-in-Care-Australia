"""Snapshot safety for the Queensland collector (scrapers/parse_qld_enforcement.py).

A fetched page that is not the register, a register page cut short or one the parser cannot read
is never written to data/raw; a page that lost more than half its rows is refused unless
--accept-shrink is given; a page that cannot be fetched at all is handled like a refused one; and
the snapshot parsed is always the newest usable one. No network: fetch is replaced, and every path
the collector reads or writes points under tmp_path, the ACECQA name tables included, so nothing
under data/processed is read. Of the committed snapshots in data/raw/qld-enforcement/, only the
pinned ones are read, to copy or parse them. Every name below is synthetic."""

import copy
import csv
import hashlib
import json
import logging
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bs4 import BeautifulSoup
from scrapers import common, profile_providers
from scrapers import parse_qld_enforcement as qld

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / qld.SOURCE
# The tables the name rule reads its ACECQA names from (profile_providers). Every run below looks
# for them under its own tmp root, where there are none, so no test reads data/processed. A CI
# checkout loads no ACECQA names either: the two ACECQA tables are not committed.
NAME_TABLES = ("PROVIDERS_CSV", "SERVICES_CSV", "PROVIDER_ABN_CSV")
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


def name_tables_under(root: Path) -> dict[str, Path]:
    """Where the ACECQA name tables would be under `root` (nothing ever puts them there)."""
    return {
        table: root / "data" / "processed" / getattr(profile_providers, table).name
        for table in NAME_TABLES
    }


@pytest.fixture(autouse=True)
def _no_acecqa_name_tables(tmp_path, monkeypatch):
    """Every test, a direct parse_register call included, looks for the name tables under its
    tmp_path, where there are none (the reference fixture does the same under its own root)."""
    for table, path in name_tables_under(tmp_path).items():
        monkeypatch.setattr(profile_providers, table, path)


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
        mp.setattr(qld, "PROJECT_ROOT", root)
        mp.setattr(qld, "RAW_DIR", raw)
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        for table, path in name_tables_under(root).items():
            mp.setattr(profile_providers, table, path)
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


ACCEPTED_SHRINK_LINE = (
    f"{qld.SOURCE} register page: 5 rows against 18 in the last good copy; "
    "archived (--accept-shrink)"
)


def test_the_accept_shrink_warning_gives_the_counts_and_does_not_say_refused(
    env, monkeypatch, caplog
):
    # The line used to embed shrink_problem's text: "... (below 50%); refused as a likely fault,
    # last good copy kept; archived (--accept-shrink)", so it said refused, kept and archived.
    put_snapshot(env.src, "2026-12-09T1809Z", register_page({"2026": 10, "2025": 8}))
    serve(monkeypatch, fetched(register_page({"2026": 5})))

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert qld.main(["--accept-shrink"]) == 0

    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == [ACCEPTED_SHRINK_LINE]
    assert "refused" not in caplog.text and "kept" not in caplog.text
    assert (env.src / f"{NEW_STAMP}.html").exists()


def test_an_accepted_shrink_the_parser_fails_on_is_never_logged_as_archived(
    env, monkeypatch, caplog
):
    # The parse check runs after the shrink is accepted and can still refuse the page, so the
    # line that says "archived" is logged only once the page has passed it.
    good = put_snapshot(env.src, "2026-12-09T1809Z", register_page({"2026": 10, "2025": 8}))
    serve(monkeypatch, fetched(register_page({"2024": 5})))  # only this page has a 2024 row
    real = qld.parse_register

    def fails_on_the_fetched_page(html, **kwargs):
        if "202400" in html:
            raise RecursionError("nested too deep")
        return real(html, **kwargs)

    monkeypatch.setattr(qld, "parse_register", fails_on_the_fetched_page)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert qld.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert "archived (--accept-shrink)" not in caplog.text
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    assert "refused, not archived: could not be parsed (RecursionError)" in errors[0]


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


def test_a_page_that_went_back_to_an_older_snapshot_is_archived_again(env, monkeypatch):
    # An edit to the register undone: the page fetched is byte for byte the older pinned one.
    # Reusing that older file wrote these outputs from it and exited 0, while every --skip-fetch
    # run (reparse_offline) parsed the newer snapshot, which the register no longer shows. Only the
    # last good snapshot is reused, so the page is archived again and becomes the newest one.
    copy_pinned(env.src)
    older = env.src / PINNED_OLDER
    page = common.Fetched(
        url=qld.INDEX_URL,
        final_url=qld.INDEX_URL,
        status=200,
        content=older.read_bytes(),
        content_type="text/html; charset=utf-8",
        last_modified=None,
        etag=None,
        fetched_at="2026-12-10T03:00:00+00:00",
    )
    serve(monkeypatch, page)
    before = listing(env.src)

    assert qld.main([]) == 0

    new = env.src / f"{NEW_STAMP}.html"
    after = listing(env.src)
    assert set(after) == {*before, new.name, f"{new.name}.meta.json"}
    assert {name: after[name] for name in before} == before  # the held files are untouched
    assert new.read_bytes() == older.read_bytes()
    rows = csv_rows(env.csv)
    assert qld._judge_page(page.text) == (None, len(rows))  # every row of the older page
    assert {r["source_snapshot"] for r in rows} == {rel(new)}
    assert {r["captured_at"] for r in rows} == {page.fetched_at}
    fetched_csv = env.csv.read_bytes()

    # The --skip-fetch run that follows parses the same page and writes the same table.
    common.reset_skipped_snapshots()
    assert qld.main(["--skip-fetch"]) == 0
    assert env.csv.read_bytes() == fetched_csv
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [rel(new)]
    assert prov["notes"] == qld.BASE_NOTES


def test_a_held_copy_that_is_not_usable_is_never_reused(env, monkeypatch):
    # A newer copy with the same bytes as the last good one but not usable itself (5 rows against
    # 30 in the copy before it, whose sidecar cannot be read). Reusing it wrote the outputs from a
    # file every --skip-fetch run skips; the last good snapshot is the one reused.
    good = put_snapshot(env.src, "2026-12-01T0000Z", register_page({"2026": 5}))
    big = put_snapshot(env.src, "2026-12-05T0000Z", register_page({"2026": 15, "2025": 15}))
    Path(f"{big}.meta.json").write_text("{not json")
    same = put_snapshot(env.src, "2026-12-09T0000Z", register_page({"2026": 5}))
    serve(monkeypatch, fetched(register_page({"2026": 5})))
    before = listing(env.src)

    assert qld.main([]) == 0

    assert listing(env.src) == before  # reused, nothing archived
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}

    common.reset_skipped_snapshots()
    assert qld.main(["--skip-fetch"]) == 0
    assert {r["source_snapshot"] for r in csv_rows(env.csv)} == {rel(good)}
    assert [s["file"] for s in common.skipped_snapshots()] == [same.name, big.name]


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


# --- a page that cannot be fetched ----------------------------------------------------------

# What fetch raises when it cannot get the page: common.RobotsDisallowed, or an httpx.HTTPError
# once its own retries are used up. Each message here holds the address, as a real one can (httpx
# names it in a status error, fetch in a robots.txt refusal).


def _http_403() -> httpx.HTTPStatusError:
    request = httpx.Request("GET", qld.INDEX_URL)
    return httpx.HTTPStatusError(
        f"Client error '403 Forbidden' for url '{qld.INDEX_URL}'",
        request=request,
        response=httpx.Response(403, request=request),
    )


def _robots_refusal() -> common.RobotsDisallowed:
    return common.RobotsDisallowed(f"robots.txt disallows {qld.INDEX_URL} for {common.AGENT_TOKEN}")


def _no_connection() -> httpx.ConnectError:
    return httpx.ConnectError(
        f"All connection attempts failed for {qld.INDEX_URL}",
        request=httpx.Request("GET", qld.INDEX_URL),
    )


def _timeout() -> httpx.ReadTimeout:
    return httpx.ReadTimeout(
        f"The read operation timed out for {qld.INDEX_URL}",
        request=httpx.Request("GET", qld.INDEX_URL),
    )


FETCH_ERRORS = [
    pytest.param(_http_403, "HTTPStatusError", id="http-403"),
    pytest.param(_robots_refusal, "RobotsDisallowed", id="robots"),
    pytest.param(_no_connection, "ConnectError", id="connect-error"),
    pytest.param(_timeout, "ReadTimeout", id="timeout"),
]
# Text that only the exceptions above hold. The collector shows an exception's class name and
# nothing else, because the text of an exception can hold a URL and a URL can name a person.
EXCEPTION_TEXT = (
    "https://",
    "403 Forbidden",
    "robots.txt disallows",
    "connection attempts",
    "timed out",
)


def fail_fetch(monkeypatch, error: Exception) -> None:
    """Make fetch raise `error`, as common.fetch does for a page it cannot get."""

    def failing(url, **kwargs):
        raise error

    monkeypatch.setattr(qld, "fetch", failing)


def logged_lines(caplog) -> list[tuple[str, str]]:
    """(level, message) of every line the collector logged, in order."""
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "scrapers"]


def errors_and_warnings(lines: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [line for line in lines if line[0] not in ("DEBUG", "INFO")]


def showing_exception_text(lines: list[tuple[str, str]]) -> list[str]:
    """The logged messages that hold a URL or any of an exception's text: there must be none."""
    return [message for _, message in lines if any(text in message for text in EXCEPTION_TEXT)]


@pytest.mark.parametrize(("make_error", "class_name"), FETCH_ERRORS)
def test_a_page_that_cannot_be_fetched_keeps_the_last_good_snapshot(
    reference, env, monkeypatch, caplog, make_error, class_name
):
    # A 403, a robots.txt refusal, a connection error or a timeout used to end the run with a
    # traceback and exit 1, the outputs not rebuilt. It is now handled like a refused page.
    copy_pinned(env.src)
    last_good = env.src / PINNED_NEWEST
    fail_fetch(monkeypatch, make_error())
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = qld.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert listing(env.src) == before  # nothing written to data/raw
    # The outputs are those of the reference run, which parsed this snapshot alone: the same
    # bytes, so the capture time is the snapshot's own and not the time of this run.
    assert env.csv.read_bytes() == reference.csv
    sidecar = json.loads(Path(f"{last_good}.meta.json").read_text())
    assert {r["captured_at"] for r in csv_rows(env.csv)} == {sidecar["fetched_at"]}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == reference.prov["raw_inputs"] == [rel(last_good)]
    assert prov["notes"] == (
        f"{qld.BASE_NOTES} The register page could not be fetched in this run ({class_name}); "
        "the last good snapshot was used."
    )
    lines = logged_lines(caplog)
    assert errors_and_warnings(lines) == [
        ("ERROR", f"{qld.SOURCE} register page: could not be fetched ({class_name})"),
        ("WARNING", f"{qld.SOURCE}: keeping the last good snapshot {last_good.name}"),
    ]
    assert showing_exception_text(lines) == []  # the class name only: no URL, none of its text


@pytest.mark.parametrize(("make_error", "class_name"), FETCH_ERRORS)
def test_a_page_that_cannot_be_fetched_with_no_snapshot_writes_nothing(
    env, monkeypatch, caplog, make_error, class_name
):
    fail_fetch(monkeypatch, make_error())

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = qld.main([])

    assert code == 1
    assert [p for p in env.processed.parent.rglob("*") if p.is_file()] == []  # nothing written
    assert not env.processed.exists()
    lines = logged_lines(caplog)
    assert errors_and_warnings(lines) == [
        ("ERROR", f"{qld.SOURCE} register page: could not be fetched ({class_name})"),
        ("ERROR", f"no usable local snapshot under data/raw/{qld.SOURCE}; nothing written"),
    ]
    assert showing_exception_text(lines) == []


def test_a_page_that_cannot_be_fetched_with_only_bad_snapshots_fails_closed(env, monkeypatch):
    put_snapshot(env.src, "2026-12-01T0000Z", BOT_CHECK)
    put_snapshot(env.src, "2026-12-09T0000Z", _cut_short(GOOD))
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")
    before = listing(env.src)
    fail_fetch(monkeypatch, _http_403())

    assert qld.main([]) == 1

    assert listing(env.src) == before
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()


def test_a_page_that_cannot_be_fetched_still_reports_the_newer_snapshots_skipped(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-01T0000Z", GOOD)
    bad = put_snapshot(env.src, "2026-12-09T1809Z", BOT_CHECK)  # newer, and not the register
    fail_fetch(monkeypatch, _no_connection())
    before = listing(env.src)

    assert qld.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    rows = csv_rows(env.csv)
    assert len(rows) == 10 and {r["source_snapshot"] for r in rows} == {rel(good)}
    assert {r["captured_at"] for r in rows} == {"2026-12-01T00:00:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [rel(good)]
    assert prov["notes"] == (
        f"{qld.BASE_NOTES} The register page could not be fetched in this run (ConnectError); "
        "the last good snapshot was used. Newer snapshots skipped as unusable: "
        f"{bad.name} ({qld.NOT_REGISTER_PAGE})."
    )
    assert common.skipped_snapshots() == [
        {"source": qld.SOURCE, "unit": "", "file": bad.name, "reason": qld.NOT_REGISTER_PAGE}
    ]


def test_an_error_that_is_not_a_fetch_error_still_stops_the_run(env, monkeypatch):
    # Only what fetch raises for a page it cannot get is handled. Anything else, a coding error
    # for one, must not be passed off as "the last good snapshot was used".
    put_snapshot(env.src, "2026-12-09T1809Z", GOOD)

    def broken(url, **kwargs):
        raise TypeError("a coding error")

    monkeypatch.setattr(qld, "fetch", broken)
    before = listing(env.src)

    with pytest.raises(TypeError):
        qld.main([])

    assert listing(env.src) == before
    assert not env.processed.exists()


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
