"""Snapshot safety for the Western Australian collector (scrapers/parse_wa_enforcement.py).

The register is read through its search form (about 500 searches) and assembled into one table in
memory. A read that stops part way (the register answers a bot check, an error page or the empty
search form, or a page never loads), one that is not the assembled register table, one the parser
cannot read in full, one whose rows differ from the total the register reported, or one that lost
more than half its rows (unless --accept-shrink is given) is never written to data/raw. The
snapshot parsed, and the one whose rows order the next read, is always the newest usable one, and
a usable snapshot has a sidecar recording when it was captured. No network and no browser: the
read is replaced (at most its browser is), and every path the collector writes points under
tmp_path. The committed snapshots in data/raw/wa-enforcement/ are only read. Every name below is
synthetic."""

import asyncio
import csv
import hashlib
import json
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from scrapers import common
from scrapers import parse_wa_enforcement as wa

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / wa.SOURCE
NEW_STAMP = "2026-12-10T0300Z"  # the stamp a read archived in these tests is given
# The files on disk on 10 Dec 2026: two complete reads and the two December failures. Raw files
# are immutable and never deleted, so these names stay valid whatever is archived later. Tests
# name their inputs; none globs the raw directory or assumes which file there is newest.
OCT_931 = "2026-10-29T0842Z.html"
DEC09_15 = "2026-12-09T1816Z.html"
DEC10_EMPTY = "2026-12-10T0134Z.html"
DEC10_946 = "2026-12-10T0322Z.html"
PINNED = (OCT_931, DEC09_15, DEC10_EMPTY, DEC10_946)

# A page like the one that became the newest Queensland snapshot on 10 Dec 2026.
BOT_CHECK = (
    "<!DOCTYPE html><html><head><title>Checking your browser</title></head><body>"
    "<h1>One moment, please</h1><script>" + "x" * 10_300 + "</script></body></html>"
)


def cell(label: str, value: str, css: str, *, labelled: bool = True) -> str:
    span = (
        f'<span class="cbResultSetLabel" data-tabular-html-cell-label="">{label}:</span>'
        if labelled
        else ""
    )
    return f'<td class="cbResultSetData {css}">{span}{value}</td>'


def row(
    i: int,
    *,
    year: int = 2025,
    provider: str | None = None,
    service: str | None = None,
    kind: str = "Compliance Notice",
    cells: int = 6,
    labelled: bool = True,
) -> str:
    """One result row in the register's markup (as in data/raw/wa-enforcement/), synthetic text."""
    if provider is None:
        provider = f"Example Kids {i:03d} Pty Ltd (PR-{40000000 + i})"
    if service is None:
        service = f"Example Early Learning {i:03d} (SE-{40100000 + i})"
    date = f'<time datetime="{year}-02-01">01/02/{year}</time>'
    values = [
        ("Year of action", str(year), "cbResultSetTableCellNumberDate"),
        ("Date of action", date, "cbResultSetTableCellNumberDate"),
        ("Provider (provider number)", provider, "cbResultSetTableCell"),
        ("Service name", service, "cbResultSetTableCell"),
        ("Compliance action type", kind, "cbResultSetTableCell"),
        ("Post code", str(6000 + i % 40), "cbResultSetTableCellNumberDate"),
    ][:cells]
    tds = "".join(cell(label, value, css, labelled=labelled) for label, value, css in values)
    return f'<tr class="cbResultSetDataRow" data-cb-name="data" id="DataRow1_{i:06x}">{tds}</tr>'


def register(n: int, *, start: int = 0, **kwargs) -> str:
    """A snapshot as the collector assembles it, with n result rows."""
    return wa.assemble_register_html([row(i, **kwargs) for i in range(start, start + n)])


def put_snapshot(src: Path, stamp: str, html: str, **meta) -> Path:
    """A snapshot and sidecar as the collector writes them (only ever under tmp_path)."""
    path = src / f"{stamp}.html"
    data = html.encode("utf-8")
    path.write_bytes(data)
    sidecar = {
        "source": wa.SOURCE,
        "url": wa.INDEX_URL,
        "final_url": wa.INDEX_URL,
        "status": 200,
        "fetched_at": f"{stamp[:10]}T{stamp[11:13]}:{stamp[13:15]}:00+00:00",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar))
    return path


def copy_real(env, *names: str) -> dict[str, Path]:
    """Copies of committed snapshots and their sidecars under tmp_path."""
    for name in names:
        for suffix in ("", ".meta.json"):
            shutil.copy2(REAL_RAW / f"{name}{suffix}", env.src / f"{name}{suffix}")
    return {name: env.src / name for name in names}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point the collector at tmp_path for raw snapshots, processed outputs and the marker, and
    replace the read so that no test can reach the register or start a browser."""
    raw = tmp_path / "data" / "raw"
    src = raw / wa.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(wa, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(wa, "RAW_DIR", raw)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_stamp", lambda dt=None: NEW_STAMP)

    async def no_network(hints_from, answers):
        raise AssertionError("a test reached the live register")

    monkeypatch.setattr(wa, "fetch_all_wa_playwright", no_network)
    # The collector asks the data host's robots.txt before it starts a browser. The answer is
    # replaced (allowed, unless a test says otherwise), so no test requests that file.
    robots_asked: list[str] = []

    def robots_allows(url, user_agent=None):
        robots_asked.append(url)
        return True

    monkeypatch.setattr(common, "robots_allows", robots_allows)
    common.reset_skipped_snapshots()
    yield SimpleNamespace(
        src=src,
        processed=processed,
        csv=processed / f"{wa.OUTPUT_NAME}.csv",
        prov=processed / f"{wa.OUTPUT_NAME}.provenance.json",
        reads=[],  # the snapshot each read took its search hints from
        robots_asked=robots_asked,  # each address the collector asked robots.txt about
    )
    common.reset_skipped_snapshots()


def _only_the_newest(candidates, problem, *, source, unit=""):
    """The selection rule from before the checks existed: the newest candidate, unjudged."""
    return candidates[-1] if candidates else None


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    """The CSV and provenance a standalone run gives over OCT_931 and DEC10_946, the two complete
    reads, selecting the newest as the rule before the checks did. Built once, in a tmp root,
    from copies of the pinned raw files; nothing under data/processed is read."""
    root = tmp_path_factory.mktemp("wa-reference")
    src = root / "data" / "raw" / wa.SOURCE
    src.mkdir(parents=True)
    for name in (OCT_931, DEC10_946):
        for suffix in ("", ".meta.json"):
            shutil.copy2(REAL_RAW / f"{name}{suffix}", src / f"{name}{suffix}")
    processed = root / "data" / "processed"

    async def no_network(hints_from, answers):
        raise AssertionError("the reference build reached the live register")

    def reset_names():
        common.reset_run_names()
        common.set_person_names(None)
        common.reset_withheld_names()
        common.reset_skipped_snapshots()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(wa, "PROJECT_ROOT", root)
        mp.setattr(wa, "RAW_DIR", root / "data" / "raw")
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
        mp.setattr(wa, "fetch_all_wa_playwright", no_network)
        mp.setattr(common, "newest_usable", _only_the_newest)
        mp.setattr(wa, "newest_usable", _only_the_newest)
        reset_names()
        try:
            assert wa.main(["--skip-fetch"]) == 0
        finally:
            reset_names()
    csv_path = processed / f"{wa.OUTPUT_NAME}.csv"
    prov_path = processed / f"{wa.OUTPUT_NAME}.provenance.json"
    prov = json.loads(prov_path.read_text())
    assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{DEC10_946}"]
    return SimpleNamespace(csv=csv_path.read_bytes(), prov=prov)


def serve(monkeypatch, env, html: str, total: int) -> wa.RegisterRead:
    """Replace the read: it returns `html` and the total the register reported."""
    read = wa.RegisterRead(html=html, total=total)

    async def fake_read(hints_from, answers):
        env.reads.append(hints_from)
        return read

    monkeypatch.setattr(wa, "fetch_all_wa_playwright", fake_read)
    return read


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def snapshots_used(env) -> set[str]:
    return {r["source_snapshot"] for r in csv_rows(env.csv)}


def listing(src: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(src.iterdir())}


def errors_logged(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


# --- the register's search form, answered without a browser or network -------------------------

ANSWER_URL = f"{wa.CASPIO_DIRECT_URL}?rnd=1765340000000"  # as the form's own submission is sent
CHALLENGE_URL = "https://c0hcb777.caspio.com/challenge?token=tok3n5ecret"  # a synthetic redirect
# 20 actions in two years, each small enough to come back in one answer.
REGISTER_ROWS = [row(i, year=2015) for i in range(10)] + [row(i, year=2025) for i in range(10, 20)]


def caspio_answer(rows: list[str], total: int) -> str:
    """A search answer as the register sends it (the live shape: the search form on top, the
    results nested under reportSettings), reporting `total` with `rows` on the page."""
    head = (
        f"<nav><div>Records 1-{len(rows)} of {total}</div></nav>"
        if total
        else "<p>No records found</p>"
    )
    results = f'{head}<table class="cbResultSetTable">{"".join(rows)}</table>'
    return json.dumps(
        {"responseText": "<form>search</form>", "reportSettings": {"responseText": results}}
    )


# Answers that are not the register's results, each given with HTTP status and final URL.
NOT_RESULTS = {
    "bot-check": (200, CHALLENGE_URL, BOT_CHECK),
    "empty-search-form": (200, ANSWER_URL, json.dumps({"responseText": "<form>Search</form>"})),
    "answer-cut-short": (200, ANSWER_URL, caspio_answer(REGISTER_ROWS[:15], 20)[:900]),
    "http-403": (403, ANSWER_URL, "<html><body>Forbidden: One moment</body></html>"),
}


class FakeForm:
    """The register's search form: each search is filtered by year and answered as the register
    answers it (at most PAGE_SIZE rows, the full total reported), until `good_answers` answers have
    been given; every answer after that is `bad`, a (status, final URL, text) triple."""

    def __init__(self, rows: list[str], *, bad=None, good_answers: int = 0) -> None:
        self.rows, self.bad, self.good_answers = rows, bad, good_answers
        self.posts = 0
        self.reopened = 0
        self.waits: list[int] = []

    async def post(self, values):
        self.posts += 1
        if self.bad is not None and self.posts > self.good_answers:
            return self.bad
        year = values.get(wa.YEAR_FIELD)
        hits = [r for r in self.rows if not year or wa._row_fields(r)["year"] == year]
        return 200, ANSWER_URL, caspio_answer(hits[: wa.PAGE_SIZE], len(hits))

    async def reopen(self):
        self.reopened += 1

    async def wait(self, ms):
        self.waits.append(ms)


def read_through(monkeypatch, env, form: FakeForm) -> None:
    """Replace only the browser: the read runs the real read_register (load_hints,
    collect_register, assemble_register_html) and the real search_with_retries (its retries, the
    record of each answer, parse_search_response) against `form`."""

    async def read(hints_from, answers):
        env.reads.append(hints_from)

        async def search(values):
            return await wa.search_with_retries(
                values, post=form.post, reopen=form.reopen, wait=form.wait, answers=answers
            )

        return await wa.read_register(search, ["Compliance Notice"], hints_from)

    monkeypatch.setattr(wa, "fetch_all_wa_playwright", read)


def assert_one_refusal_line(caplog, reason: str, status, size, final_url, digest) -> None:
    errors = errors_logged(caplog)
    assert len(errors) == 1, errors
    for part in (
        f"{wa.SOURCE} {wa.UNIT}: read refused, not written to data/raw: {reason}",
        f"(HTTP {status}, {size} bytes, final_url {final_url}, sha256 {digest})",
    ):
        assert part in errors[0], errors[0]


# --- the validity check ---------------------------------------------------------------------


def test_every_genuine_snapshot_on_disk_passes_the_validity_check():
    snaps = [REAL_RAW / name for name in PINNED]
    assert all(p.exists() for p in snaps), "the committed WA snapshots are missing"
    head, tail = wa.assemble_register_html([]).split("</table>")
    for path in snaps:
        html = path.read_text(encoding="utf-8")  # as --skip-fetch reads it
        # Every file on disk has exactly the layout the collector assembles, and a sidecar that
        # records when it was captured.
        assert html.startswith(head) and html.endswith("</table>" + tail), path.name
        assert wa._sidecar(path)[1] is None, path.name
        reason, rows = wa._judge_html(html)
        # The count the shrink guard compares is the count the parser reads.
        assert rows == len(wa.parse_wa_html_table(html, path.name, "x")), path.name
        if path.name == DEC10_EMPTY:
            assert reason == wa.NO_ROWS  # the empty read of 10 Dec 2026
        else:
            # Includes the 15-row read of 9 Dec 2026: a register table the parser reads in full,
            # refused by the shrink guard (test_the_december_failures_are_refused_...).
            assert reason is None, path.name
            assert wa.page_problem(html) is None, path.name


GOOD = register(10)


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        pytest.param(BOT_CHECK, wa.NOT_REGISTER_PAGE, id="bot-check"),
        pytest.param("", wa.NOT_REGISTER_PAGE, id="empty-file"),
        pytest.param(
            GOOD.replace(wa.ASSEMBLED_TITLE, "Education and Care Regulatory Unit"),
            wa.NOT_REGISTER_PAGE,
            id="a-register-page-saved-by-hand",
        ),
        pytest.param(
            wa.assemble_register_html([]).replace(
                '<table class="cbResultSetTable"></table>', "<p>No records found</p>"
            ),
            wa.NO_RESULTS_TABLE,
            id="no-results-table",
        ),
        pytest.param(GOOD[: len(GOOD) // 2], wa.CUT_SHORT, id="cut-short"),
        pytest.param(wa.assemble_register_html([]), wa.NO_ROWS, id="empty-table-as-on-10-dec"),
        pytest.param(
            wa.assemble_register_html(
                [row(i) for i in range(7)] + [row(i, cells=4) for i in range(7, 10)]
            ),
            "register page the parser cannot read: 3 of 10 rows skipped",
            id="rows-with-four-cells",
        ),
        pytest.param(
            wa.assemble_register_html(
                [row(i) for i in range(9)] + [row(9, provider="", service="", kind="")]
            ),
            "register page the parser cannot read: 1 of 10 rows skipped",
            id="row-with-empty-key-cells",
        ),
        pytest.param(register(10, labelled=False), wa.LABELS_MISSING, id="cells-without-labels"),
        pytest.param(
            wa.assemble_register_html([row(i) for i in range(9)] + [row(9, cells=5)]),
            wa.LABELS_MISSING,
            id="a-row-without-its-post-code-cell",
        ),
        pytest.param(GOOD, None, id="good"),
        pytest.param(GOOD + "\n", None, id="good-with-a-final-newline"),
    ],
)
def test_reasons_tell_a_file_that_is_not_the_register_from_one_the_parser_cannot_read(page, reason):
    got = wa.page_problem(page)
    assert got == reason
    if got is not None:
        # A fixed phrase (with counts at most), never page text: rows can name individuals.
        assert "Example" not in got and "One moment" not in got
        assert got.startswith(("not the register page", "register page"))


def test_unlabelled_rows_parse_without_error_so_only_the_labels_show_the_change():
    # parse_wa_html_table reads an unlabelled cell by its position: a reordered layout would be
    # misread, not refused, so page_problem refuses rows without the register's labels.
    page = register(10, labelled=False)
    assert len(wa.parse_wa_html_table(page, "s.html", "x")) == 10
    assert wa.page_problem(page) == wa.LABELS_MISSING


def test_judging_snapshots_writes_nothing_and_notes_no_name_in_memory(env):
    individual = "Mara Sampleton (PR-00008204)"
    put_snapshot(env.src, "2026-12-01T0000Z", register(6, provider=individual))
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register(7, provider=individual))
    before = listing(env.src)

    assert wa.select_snapshot() == (newer, [])
    assert wa.page_problem(newer.read_text(encoding="utf-8")) is None

    # The parser notes each withheld subject in memory; judging a page must not, or a name from
    # another snapshot would change what the prose rule withholds in the one parsed.
    assert common.run_person_names() is None
    assert listing(env.src) == before
    assert not env.processed.exists()
    wa.parse_wa_html_table(newer.read_text(encoding="utf-8"), newer.name, "x")
    assert common.run_person_names() is not None  # so the check above is not vacuous


# --- fetch mode: a read that stops part way is refused, never written ------------------------


@pytest.mark.parametrize("kind", list(NOT_RESULTS))
def test_a_register_answering_something_that_is_not_its_results_keeps_the_last_good(
    env, monkeypatch, caplog, kind
):
    # The realistic bad answer for WA: the register answers a search with a bot check, an error
    # page, the empty search form or an answer cut short. The read stops inside collect_register
    # or the search retries, before anything is assembled or written.
    status, url, text = NOT_RESULTS[kind]
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    read_through(monkeypatch, env, FakeForm(REGISTER_ROWS, bad=NOT_RESULTS[kind]))
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD == 4

    assert listing(env.src) == before  # nothing written to data/raw
    assert env.reads == [good]
    rows = csv_rows(env.csv)  # the outputs are rebuilt from the last good snapshot
    assert len(rows) == 20 and {r["source_snapshot"] for r in rows} == {good.name}
    assert {r["captured_at"] for r in rows} == {"2026-12-09T18:09:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{good.name}"]
    reason = "register read failed (IncompleteRegister)"
    assert prov["notes"] == (
        f"Register read refused, not archived ({reason}); last good snapshot {good.name} used."
    )
    # One ERROR line, with the status, size, final URL (query dropped) and hash of the last answer.
    final_url = urlsplit(url)._replace(query="").geturl()
    assert_one_refusal_line(caplog, reason, status, len(text.encode()), final_url, sha12(text))
    for page_text in ("One moment", "Forbidden", "tok3n5ecret", "Example"):
        assert page_text not in caplog.text and page_text not in prov["notes"]


def test_a_read_that_stops_part_way_reports_the_last_answer_after_every_retry(
    env, monkeypatch, caplog
):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    # The grand total and five years are answered; then the register serves a bot check.
    form = FakeForm(REGISTER_ROWS, bad=NOT_RESULTS["bot-check"], good_answers=6)
    read_through(monkeypatch, env, form)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    attempts = len(wa.RETRY_PAUSES_MS)
    assert form.posts == 6 + attempts  # the failing search was tried in full, then the read stopped
    assert form.reopened == attempts - 1  # a fresh form before each retry
    assert form.waits[-attempts:] == [1500 + pause for pause in wa.RETRY_PAUSES_MS]
    assert listing(env.src) == before
    assert snapshots_used(env) == {good.name}
    assert_one_refusal_line(
        caplog,
        "register read failed (IncompleteRegister)",
        200,
        len(BOT_CHECK.encode()),
        "https://c0hcb777.caspio.com/challenge",
        sha12(BOT_CHECK),
    )
    stopped = [r.getMessage() for r in caplog.records if "the read stopped" in r.getMessage()]
    assert stopped and f"after {6 + attempts} search answers" in stopped[0]
    assert "search response is not JSON" in stopped[0]  # our own message, not the page's
    assert "One moment" not in caplog.text and "tok3n5ecret" not in caplog.text


def test_a_page_that_never_loads_is_refused_with_no_answer_to_report(env, monkeypatch, caplog):
    playwright = pytest.importorskip("playwright.async_api")
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))

    async def never_loads(hints_from, answers):
        # As open_form does when the form page is a bot check: no search button ever appears.
        raise playwright.TimeoutError("Locator.wait_for: Timeout 15000ms exceeded.")

    monkeypatch.setattr(wa, "fetch_all_wa_playwright", never_loads)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert snapshots_used(env) == {good.name}
    reason = "register read failed (TimeoutError)"
    assert_one_refusal_line(caplog, reason, "n/a", "n/a", "n/a", "n/a")
    assert json.loads(env.prov.read_text())["notes"] == (
        f"Register read refused, not archived ({reason}); last good snapshot {good.name} used."
    )


def test_a_connection_lost_on_every_retry_is_refused(env, monkeypatch, caplog):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    form = FakeForm(REGISTER_ROWS)

    async def connection_lost(values):
        # In the browser this is a Playwright error from page.evaluate; the retries catch any.
        form.posts += 1
        raise ConnectionResetError("Failed to fetch")

    form.post = connection_lost
    read_through(monkeypatch, env, form)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert form.posts == len(wa.RETRY_PAUSES_MS)
    assert snapshots_used(env) == {good.name}
    # No answer came back, so there is no status, size or hash to report.
    reason = "register read failed (IncompleteRegister)"
    assert_one_refusal_line(caplog, reason, "n/a", "n/a", "n/a", "n/a")


def test_without_playwright_installed_a_stopped_read_still_keeps_the_last_good(env, monkeypatch):
    # The jobs that run these tests do not install Playwright: the read can then only stop with
    # IncompleteRegister, and that is still refused.
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    assert wa._read_failures() == (wa.IncompleteRegister,)
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    read_through(monkeypatch, env, FakeForm(REGISTER_ROWS, bad=NOT_RESULTS["bot-check"]))

    assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert snapshots_used(env) == {good.name}


def test_a_data_host_whose_robots_file_disallows_reading_is_never_opened(env, monkeypatch, caplog):
    # The register's rows come from the Caspio host, whose robots.txt on 10 Dec 2026 disallowed
    # every address. The env fixture's read raises if a browser is ever started.
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    monkeypatch.setattr(common, "robots_allows", lambda url, user_agent=None: False)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert snapshots_used(env) == {good.name}
    assert len(csv_rows(env.csv)) == 20
    assert_one_refusal_line(caplog, wa.ROBOTS_DISALLOWS, "n/a", "n/a", "n/a", "n/a")
    assert json.loads(env.prov.read_text())["notes"] == (
        f"Register read refused, not archived ({wa.ROBOTS_DISALLOWS}); "
        f"last good snapshot {good.name} used."
    )


def test_a_disallowed_data_host_with_no_usable_snapshot_writes_nothing(env, monkeypatch, caplog):
    monkeypatch.setattr(common, "robots_allows", lambda url, user_agent=None: False)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == 1

    assert listing(env.src) == {}
    assert not env.processed.exists()
    assert wa.ROBOTS_DISALLOWS in errors_logged(caplog)[0]


def test_the_robots_file_asked_about_is_the_data_hosts_and_only_when_reading(env, monkeypatch):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    assert wa.main(["--skip-fetch"]) == 0
    assert env.robots_asked == []  # an offline parse asks nothing

    html = register(21)
    serve(monkeypatch, env, html, 21)
    assert wa.main([]) == 0
    assert env.robots_asked == [wa.CASPIO_DIRECT_URL]
    assert urlsplit(wa.CASPIO_DIRECT_URL).netloc != urlsplit(wa.INDEX_URL).netloc


def test_a_stopped_read_with_no_usable_snapshot_writes_nothing_and_fails(env, monkeypatch, caplog):
    read_through(monkeypatch, env, FakeForm(REGISTER_ROWS, bad=NOT_RESULTS["bot-check"]))

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == 1  # as before: nothing to fall back on

    assert env.reads == [None]  # no usable snapshot: the read had no snapshot hints
    assert listing(env.src) == {}
    assert not env.processed.exists()
    assert "register read failed (IncompleteRegister)" in errors_logged(caplog)[0]


@pytest.mark.parametrize(
    "error",
    [TypeError("a coding error"), ModuleNotFoundError("No module named 'playwright'")],
    ids=["coding-error", "playwright-not-installed"],
)
def test_any_other_error_in_the_read_still_stops_the_run_loudly(env, monkeypatch, error):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    before = listing(env.src)

    async def broken(hints_from, answers):
        raise error

    monkeypatch.setattr(wa, "fetch_all_wa_playwright", broken)
    with pytest.raises(type(error)):
        wa.main([])
    assert listing(env.src) == before
    assert not env.processed.exists()


def test_each_answer_is_recorded_by_size_and_hash_and_never_by_its_text():
    form = FakeForm(REGISTER_ROWS, bad=NOT_RESULTS["bot-check"])
    answers = wa.SearchAnswers()
    search = wa.search_with_retries(
        {}, post=form.post, reopen=form.reopen, wait=form.wait, answers=answers
    )
    with pytest.raises(wa.IncompleteRegister, match="search failed after retries"):
        asyncio.run(search)

    assert answers.answered == len(wa.RETRY_PAUSES_MS)
    assert (answers.status, answers.final_url, answers.bytes, answers.sha256) == (
        200,
        "https://c0hcb777.caspio.com/challenge",
        len(BOT_CHECK.encode()),
        hashlib.sha256(BOT_CHECK.encode()).hexdigest(),
    )
    assert "One moment" not in repr(vars(answers)) and "tok3n5ecret" not in repr(vars(answers))


def test_a_complete_read_through_the_search_form_is_archived(env, monkeypatch):
    put_snapshot(env.src, "2026-12-09T1809Z", register(18))
    form = FakeForm(REGISTER_ROWS)
    read_through(monkeypatch, env, form)

    assert wa.main([]) == 0

    # The grand total, then one search per year, each answered at the first attempt.
    assert form.posts == 1 + wa.utc_now().year - wa.FIRST_YEAR + 1 and form.reopened == 0
    new = env.src / f"{NEW_STAMP}.html"
    assert wa.page_problem(new.read_text(encoding="utf-8")) is None
    meta = json.loads(Path(f"{new}.meta.json").read_text())
    assert (meta["register_total"], meta["rows_parsed"]) == (20, 20)
    rows = csv_rows(env.csv)
    assert len(rows) == 20 and {r["source_snapshot"] for r in rows} == {new.name}
    assert json.loads(env.prov.read_text())["notes"] is None


# --- fetch mode: a complete read is checked before it is written -------------------------------


def test_an_assembled_read_that_is_not_the_register_table_is_not_written(env, monkeypatch, caplog):
    # The read always assembles the rows it found into the register table, so this guards the
    # check itself: a read whose html were anything else is refused like a bad file on disk.
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    read = serve(monkeypatch, env, BOT_CHECK, 20)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = wa.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert listing(env.src) == before  # nothing written to data/raw
    rows = csv_rows(env.csv)
    assert len(rows) == 20
    assert {r["source_snapshot"] for r in rows} == {good.name}
    assert {r["captured_at"] for r in rows} == {"2026-12-09T18:09:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{good.name}"]
    assert prov["notes"] == (
        f"Register read refused, not archived ({wa.NOT_REGISTER_PAGE}); "
        f"last good snapshot {good.name} used."
    )
    assert_one_refusal_line(
        caplog,
        wa.NOT_REGISTER_PAGE,
        200,
        len(read.html.encode("utf-8")),
        wa.CASPIO_DIRECT_URL,
        sha12(read.html),
    )
    assert "One moment" not in caplog.text and "One moment" not in prov["notes"]


def test_rows_the_parser_would_skip_are_refused_although_the_register_totals_agree(
    env, monkeypatch, caplog
):
    # Another Caspio markup change like December's: the collector counts every result row, so
    # its totals agree, but each row has four cells and the parser would read none of them. Before
    # this check the read was written and an empty table published with exit 0.
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    serve(monkeypatch, env, wa.assemble_register_html([row(i, cells=4) for i in range(21)]), 21)
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert len(csv_rows(env.csv)) == 20 and snapshots_used(env) == {good.name}
    errors = errors_logged(caplog)
    assert len(errors) == 1
    assert "register page the parser cannot read: 21 of 21 rows skipped" in errors[0]
    assert "Example" not in caplog.text  # no row text is ever logged


def test_a_read_whose_rows_differ_from_the_register_total_is_refused(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    serve(monkeypatch, env, register(20), 21)
    before = listing(env.src)

    assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert snapshots_used(env) == {good.name}
    notes = json.loads(env.prov.read_text())["notes"]
    assert "rows differ from the register's total: 20 read, 21 reported" in notes


def test_a_read_that_lost_most_rows_is_refused_and_accept_shrink_archives_it(
    env, monkeypatch, caplog
):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    short = serve(monkeypatch, env, register(5), 5)  # a complete, consistent read of 5 rows
    before = listing(env.src)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert len(csv_rows(env.csv)) == 20
    errors = errors_logged(caplog)
    assert len(errors) == 1 and "5 rows against 20" in errors[0]
    assert "5 rows against 20" in json.loads(env.prov.read_text())["notes"]

    # The owner checked the live register and accepts the drop.
    assert wa.main(["--accept-shrink"]) == 0
    new = env.src / f"{NEW_STAMP}.html"
    assert new.read_bytes() == short.html.encode("utf-8")
    meta = json.loads(Path(f"{new}.meta.json").read_text())
    assert meta["shrink_accepted"] is True
    assert (meta["register_total"], meta["rows_parsed"]) == (5, 5)
    assert len(csv_rows(env.csv)) == 5 and snapshots_used(env) == {new.name}
    assert json.loads(env.prov.read_text())["notes"] is None

    # The accepted copy stays the usable snapshot offline.
    common.reset_skipped_snapshots()
    assert wa.main(["--skip-fetch"]) == 0
    assert snapshots_used(env) == {new.name}
    assert common.skipped_snapshots() == []
    assert good.exists()


def test_a_read_cut_short_is_never_written_even_with_accept_shrink(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    page = register(30)
    serve(monkeypatch, env, page[: len(page) // 2], 30)
    before = listing(env.src)

    assert wa.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert snapshots_used(env) == {good.name}
    assert wa.CUT_SHORT in json.loads(env.prov.read_text())["notes"]


def test_a_good_read_is_archived_with_its_total_and_exits_zero(env, monkeypatch):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    read = serve(monkeypatch, env, register(21), 21)

    assert wa.main([]) == 0

    new = env.src / f"{NEW_STAMP}.html"
    assert new.read_bytes() == read.html.encode("utf-8")
    meta = json.loads(Path(f"{new}.meta.json").read_text())
    assert (meta["register_total"], meta["rows_parsed"]) == (21, 21)
    assert "shrink_accepted" not in meta
    # The sidecar's other fields are as before.
    assert (meta["url"], meta["final_url"], meta["status"]) == (wa.INDEX_URL, wa.INDEX_URL, 200)
    assert meta["sha256"] == hashlib.sha256(new.read_bytes()).hexdigest()
    rows = csv_rows(env.csv)
    assert len(rows) == 21 and {r["source_snapshot"] for r in rows} == {new.name}
    assert {r["captured_at"] for r in rows} == {meta["fetched_at"]}
    assert json.loads(env.prov.read_text())["notes"] is None


def test_the_read_takes_its_hints_and_its_shrink_base_from_the_last_usable_snapshot(
    env, monkeypatch
):
    # A short or empty newest file must not feed the hints (rows that print no postcode would
    # become unreachable and every later read refused) nor lower the shrink guard's base.
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    short = put_snapshot(env.src, "2026-12-08T0000Z", register(5))
    empty = put_snapshot(env.src, "2026-12-09T0000Z", wa.assemble_register_html([]))
    serve(monkeypatch, env, register(8), 8)  # 8 of 20 is below half; against 5 it would pass

    assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert env.reads == [good]
    assert not (env.src / f"{NEW_STAMP}.html").exists()
    assert snapshots_used(env) == {good.name}
    notes = json.loads(env.prov.read_text())["notes"]
    assert "8 rows against 20" in notes
    assert f"{empty.name} ({wa.NO_ROWS})" in notes
    assert f"{short.name} (5 rows against 20" in notes

    serve(monkeypatch, env, register(12), 12)
    assert wa.main([]) == 0
    assert env.reads == [good, good]
    assert snapshots_used(env) == {f"{NEW_STAMP}.html"}


def test_load_hints_reads_only_the_snapshot_it_is_given(env):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(3, year=2024))
    put_snapshot(env.src, "2026-12-09T0000Z", register(1, start=30, year=2024))

    assert wa.load_hints(good).postcodes_by_year == {"2024": ["6000", "6001", "6002"]}
    assert wa.load_hints(None).postcodes_by_year == {}


# --- selection of the snapshot to parse ------------------------------------------------------


def test_a_bad_file_on_disk_is_skipped_by_skip_fetch_with_a_provenance_note(env, caplog):
    good = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    bad = put_snapshot(env.src, NEW_STAMP, BOT_CHECK)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main(["--skip-fetch"]) == 0

    rows = csv_rows(env.csv)
    assert len(rows) == 20 and {r["source_snapshot"] for r in rows} == {good.name}
    assert {r["captured_at"] for r in rows} == {"2026-12-09T18:09:00+00:00"}
    prov = json.loads(env.prov.read_text())
    assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{good.name}"]
    assert prov["notes"] == (
        f"Newer snapshots skipped as unusable: {bad.name} ({wa.NOT_REGISTER_PAGE})."
    )
    assert common.skipped_snapshots() == [
        {"source": wa.SOURCE, "unit": wa.UNIT, "file": bad.name, "reason": wa.NOT_REGISTER_PAGE}
    ]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(bad.name in w and wa.NOT_REGISTER_PAGE in w for w in warnings)
    assert errors_logged(caplog) == []
    assert "One moment" not in caplog.text


def test_a_partial_file_on_disk_is_skipped_unless_its_shrink_was_accepted(env):
    full = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    partial = put_snapshot(env.src, "2026-12-09T0000Z", register(5))

    # --accept-shrink applies to a fetched read only: an archived partial file stays skipped.
    assert wa.main(["--skip-fetch", "--accept-shrink"]) == 0
    assert snapshots_used(env) == {full.name}
    notes = json.loads(env.prov.read_text())["notes"]
    assert f"{partial.name} (5 rows against 20" in notes

    accepted = put_snapshot(env.src, NEW_STAMP, register(4), shrink_accepted=True)
    assert wa.main(["--skip-fetch"]) == 0
    assert snapshots_used(env) == {accepted.name}


def test_a_snapshot_on_the_hand_kept_list_is_still_never_parsed(env, monkeypatch):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    listed = put_snapshot(env.src, "2026-12-09T0000Z", register(21))  # passes every check
    monkeypatch.setattr(wa, "INCOMPLETE_SNAPSHOTS", {listed.name: "checked by hand: incomplete"})

    assert wa.main(["--skip-fetch"]) == 0

    assert snapshots_used(env) == {good.name}
    assert json.loads(env.prov.read_text())["notes"] == (
        f"Newer snapshots skipped as unusable: {listed.name} "
        "(known incomplete snapshot: checked by hand: incomplete)."
    )


def test_a_snapshot_whose_sidecar_cannot_be_read_or_disagrees_with_its_total_is_skipped(env):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    unreadable = put_snapshot(env.src, "2026-12-08T0000Z", register(21))
    Path(f"{unreadable}.meta.json").write_text("{not json")
    disagrees = put_snapshot(
        env.src, "2026-12-09T0000Z", register(20), register_total=25, rows_parsed=25
    )

    assert wa.main(["--skip-fetch"]) == 0

    assert snapshots_used(env) == {good.name}
    assert [(s["file"], s["reason"]) for s in common.skipped_snapshots()] == [
        (disagrees.name, "rows differ from the register's total: 20 read, 25 reported"),
        (unreadable.name, wa.SIDECAR_UNREADABLE),
    ]


def test_a_snapshot_without_a_sidecar_is_never_parsed_so_no_capture_date_is_invented(
    env, monkeypatch, caplog
):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    # A complete read whose sidecar was never written (an interrupted write, or a file copied in
    # by hand). Parsed, its rows would carry the time of the parse as their capture date.
    bare = env.src / "2026-12-09T0000Z.html"
    bare.write_text(register(21), encoding="utf-8")

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert wa.main(["--skip-fetch"]) == 0

    rows = csv_rows(env.csv)
    assert {r["source_snapshot"] for r in rows} == {good.name}
    assert {r["captured_at"] for r in rows} == {"2026-12-01T00:00:00+00:00"}
    assert json.loads(env.prov.read_text())["notes"] == (
        f"Newer snapshots skipped as unusable: {bare.name} ({wa.SIDECAR_MISSING})."
    )
    assert errors_logged(caplog) == []

    # Nor does it order a read's searches or set the shrink guard's base.
    serve(monkeypatch, env, register(22), 22)
    assert wa.main([]) == 0
    assert env.reads == [good]


MISSING = object()


@pytest.mark.parametrize(
    "fetched_at",
    [MISSING, None, "", "not a time", "2026-12-09T00:00:00"],
    ids=["no-fetched-at", "null", "empty", "not-a-time", "no-time-zone"],
)
def test_a_snapshot_whose_sidecar_records_no_capture_time_is_skipped(env, fetched_at):
    good = put_snapshot(env.src, "2026-12-01T0000Z", register(20))
    newer = put_snapshot(env.src, "2026-12-09T0000Z", register(21))
    meta_path = Path(f"{newer}.meta.json")
    meta = json.loads(meta_path.read_text())
    if fetched_at is MISSING:
        del meta["fetched_at"]
    else:
        meta["fetched_at"] = fetched_at
    meta_path.write_text(json.dumps(meta))

    assert wa.main(["--skip-fetch"]) == 0

    assert snapshots_used(env) == {good.name}
    assert common.skipped_snapshots() == [
        {"source": wa.SOURCE, "unit": wa.UNIT, "file": newer.name, "reason": wa.NO_CAPTURE_TIME}
    ]


def test_with_only_bad_snapshots_the_collector_fails_closed(env, monkeypatch):
    put_snapshot(env.src, "2026-12-01T0000Z", BOT_CHECK)
    put_snapshot(env.src, "2026-12-08T0000Z", wa.assemble_register_html([]))
    (env.src / "2026-12-09T0000Z.html").write_text(register(20), encoding="utf-8")  # no sidecar
    env.processed.mkdir(parents=True)
    env.csv.write_text("previous good csv\n")
    before = listing(env.src)

    assert wa.main(["--skip-fetch"]) == 2  # as before when no snapshot is usable
    assert env.csv.read_text() == "previous good csv\n"
    assert not env.prov.exists()

    for bad_read in (
        lambda: serve(monkeypatch, env, BOT_CHECK, 20),  # a read refused
        lambda: read_through(  # a read that stopped
            monkeypatch, env, FakeForm(REGISTER_ROWS, bad=NOT_RESULTS["bot-check"])
        ),
    ):
        bad_read()
        assert wa.main([]) == 1
        assert listing(env.src) == before
        assert env.csv.read_text() == "previous good csv\n"
        assert not env.prov.exists()
    assert env.reads == [None, None]


def test_with_no_snapshot_a_bad_read_writes_nothing(env, monkeypatch):
    serve(monkeypatch, env, BOT_CHECK, 20)

    assert wa.main([]) == 1

    assert env.reads == [None]  # no usable snapshot: the read had no snapshot hints
    assert listing(env.src) == {}
    assert not env.processed.exists()
    assert wa.main(["--skip-fetch"]) == 2


# --- the committed snapshots ------------------------------------------------------------------


def test_the_december_failures_are_refused_by_the_checks_without_the_hand_kept_list(
    env, monkeypatch
):
    paths = copy_real(env, OCT_931, DEC09_15, DEC10_EMPTY, DEC10_946)
    listed = dict(wa.INCOMPLETE_SNAPSHOTS)
    monkeypatch.setattr(wa, "INCOMPLETE_SNAPSHOTS", {})

    assert wa.select_snapshot() == (paths[DEC10_946], [])

    # As on the morning of 10 Dec 2026, before the complete read: both bad reads are skipped.
    before_fix = [paths[name] for name in (OCT_931, DEC09_15, DEC10_EMPTY)]
    chosen, skipped = wa.select_snapshot(before_fix)
    assert chosen == paths[OCT_931]
    assert [(s["file"], s["reason"]) for s in skipped] == [
        (DEC10_EMPTY, wa.NO_ROWS),
        (DEC09_15, common.shrink_problem(15, 931)),
    ]

    # The hand-kept list still applies, and names its own reasons.
    monkeypatch.setattr(wa, "INCOMPLETE_SNAPSHOTS", listed)
    chosen, skipped = wa.select_snapshot(before_fix)
    assert chosen == paths[OCT_931]
    assert [s["reason"] for s in skipped] == [
        f"known incomplete snapshot: {listed[DEC10_EMPTY]}",
        f"known incomplete snapshot: {listed[DEC09_15]}",
    ]


def test_the_december_reads_would_not_have_been_written(env, monkeypatch):
    copy_real(env, OCT_931)
    before = listing(env.src)

    for name, total in ((DEC09_15, 15), (DEC10_EMPTY, 0)):
        serve(monkeypatch, env, (REAL_RAW / name).read_text(encoding="utf-8"), total)
        assert wa.main([]) == common.EXIT_KEPT_LAST_GOOD, name
        assert listing(env.src) == before, name
        prov = json.loads(env.prov.read_text())
        assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{OCT_931}"], name
        assert len(csv_rows(env.csv)) == 931, name


def test_the_processed_csv_from_the_genuine_snapshots_is_byte_identical(env, reference):
    copy_real(env, *PINNED)

    assert wa.main(["--skip-fetch"]) == 0

    assert env.csv.read_bytes() == reference.csv
    prov = json.loads(env.prov.read_text())
    for key in ("output", "rows", "schema", "raw_inputs", "notes", "names_withheld"):
        assert prov[key] == reference.prov[key], key
    assert prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{DEC10_946}"]
    assert prov["notes"] is None
    assert common.skipped_snapshots() == []


def test_fetching_the_newest_genuine_read_again_gives_the_same_csv(env, monkeypatch, reference):
    # The checks in fetch mode change nothing in the output: served the read the reference was
    # built from as if it were read now, with only the older pinned snapshots on disk, the
    # collector archives the same bytes under the same name and writes the same CSV.
    newest = REAL_RAW / DEC10_946
    copy_real(env, OCT_931, DEC09_15, DEC10_EMPTY)
    meta = json.loads(Path(f"{newest}.meta.json").read_text())
    monkeypatch.setattr(common, "utc_stamp", lambda dt=None: newest.stem)
    monkeypatch.setattr(wa, "utc_now", lambda: datetime.fromisoformat(meta["fetched_at"]))
    html = newest.read_text(encoding="utf-8")
    serve(monkeypatch, env, html, wa._judge_html(html)[1])

    assert wa.main(["--accept-shrink"] if meta.get("shrink_accepted") else []) == 0

    assert (env.src / newest.name).read_bytes() == newest.read_bytes()
    assert env.csv.read_bytes() == reference.csv
    prov = json.loads(env.prov.read_text())
    assert (
        prov["raw_inputs"] == reference.prov["raw_inputs"] == [f"data/raw/{wa.SOURCE}/{DEC10_946}"]
    )
    assert prov["notes"] is None


# ---- import from a folder of saved result pages -----------------------------------------------


def saved_pages(tmp_path, pages: list[list[int]], total: int, name: str = "2026-12-18") -> Path:
    """A folder of result pages as saved from the website: each holds the rows numbered in one
    entry of `pages`, and reports `total` and the records it shows, counted from the pages
    before it (as the register does, whatever rows it then prints)."""
    folder = tmp_path / name
    folder.mkdir()
    shown = 0
    for n, numbers in enumerate(pages, 1):
        table = f'<table class="cbResultSetTable">{"".join(row(i) for i in numbers)}</table>'
        footer = f"<span>Records {shown + 1}-{shown + len(numbers)} of {total}</span>"
        shown += len(numbers)
        html = (
            "<!DOCTYPE html><html><head><title>Search</title></head>"
            f"<body>{table}{footer}</body></html>"
        )
        (folder / f"wa-page-{n:03d}.html").write_text(html, encoding="utf-8")
    return folder


def test_saved_pages_that_add_up_are_archived_as_an_import_without_any_request(env, tmp_path):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    folder = saved_pages(tmp_path, [list(range(0, 15)), list(range(15, 21))], 21)

    assert wa.main(["--import-dir", str(folder)]) == 0  # env fails the test on any read
    assert env.robots_asked == []
    new = env.src / f"{NEW_STAMP}.html"
    meta = json.loads(Path(f"{new}.meta.json").read_text())
    assert (meta["register_total"], meta["rows_parsed"]) == (21, 21)
    assert (meta["imported"], meta["import_folder"], meta["status"]) == (True, "2026-12-18", 0)
    assert meta["user_agent"] == wa.IMPORT_READER
    assert wa.page_problem(new.read_text(encoding="utf-8")) is None
    assert len(csv_rows(env.csv)) == 21 and snapshots_used(env) == {new.name}


def test_saved_pages_lacking_many_held_rows_are_refused_although_they_add_up(env, tmp_path, caplog):
    held = put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    before = listing(env.src)
    # Five rows of the last good copy are absent and five others stand in their place: 20 of 20.
    folder = saved_pages(tmp_path, [list(range(0, 15)), list(range(100, 105))], 20)

    assert wa.main(["--import-dir", str(folder)]) == wa.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert snapshots_used(env) == {held.name}
    assert any("saved pages lack 5 of the 20 rows" in line for line in errors_logged(caplog))


def test_saved_pages_reporting_different_totals_are_refused(env, tmp_path, caplog):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    before = listing(env.src)
    folder = saved_pages(tmp_path, [list(range(0, 15))], 21)
    (folder / "wa-page-002.html").write_text(
        (folder / "wa-page-001.html").read_text().replace("of 21", "of 22"), encoding="utf-8"
    )

    assert wa.main(["--import-dir", str(folder)]) == wa.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert any("report different totals" in line for line in errors_logged(caplog))


def test_a_page_saved_twice_in_place_of_another_is_refused_although_it_adds_up(
    env, tmp_path, caplog
):
    put_snapshot(env.src, "2026-12-09T1809Z", register(200))
    before = listing(env.src)
    pages = [list(range(i, i + 15)) for i in range(0, 195, 15)] + [list(range(195, 200))]
    folder = saved_pages(tmp_path, pages, 200)
    # Page 3 is saved over page 4: 200 rows of 200, and only 15 of the held rows are absent.
    (folder / "wa-page-004.html").write_text(
        (folder / "wa-page-003.html").read_text(encoding="utf-8"), encoding="utf-8"
    )

    assert wa.main(["--import-dir", str(folder)]) == wa.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert any("a gap or an overlap" in line for line in errors_logged(caplog))


def test_saved_pages_that_stop_early_or_miscount_their_rows_are_refused(env, tmp_path, caplog):
    put_snapshot(env.src, "2026-12-09T1809Z", register(20))
    before = listing(env.src)
    short = saved_pages(tmp_path, [list(range(0, 15))], 20, name="short")
    assert wa.main(["--import-dir", str(short)]) == wa.EXIT_KEPT_LAST_GOOD
    miscounted = saved_pages(tmp_path, [list(range(0, 15)), list(range(15, 20))], 20, name="mis")
    page = miscounted / "wa-page-002.html"
    page.write_text(page.read_text().replace("Records 16-20", "Records 16-19"), encoding="utf-8")
    assert wa.main(["--import-dir", str(miscounted)]) == wa.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    logged = " ".join(errors_logged(caplog))
    assert "stop before the register's last record" in logged
    assert "rows differ from the records it reports" in logged


def test_a_page_printing_another_pages_rows_under_its_own_numbers_is_refused(env, tmp_path, caplog):
    put_snapshot(env.src, "2026-12-09T1809Z", register(200))
    before = listing(env.src)
    pages = [list(range(i, i + 15)) for i in range(0, 195, 15)] + [list(range(195, 200))]
    pages[3] = pages[2]  # the fourth page reports records 46 to 60 and prints the third's rows
    folder = saved_pages(tmp_path, pages, 200)

    assert wa.main(["--import-dir", str(folder)]) == wa.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert any("print 15 row(s) more often" in line for line in errors_logged(caplog))
    # The manual override is for rows the register removed, never for repeats.
    assert wa.main(["--import-dir", str(folder), "--accept-shrink"]) == wa.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before


def test_a_row_the_register_prints_twice_and_one_new_row_are_accepted(env, tmp_path):
    twice = wa.assemble_register_html([row(i) for i in [*range(20), 7]])  # row 7 printed twice
    put_snapshot(env.src, "2026-12-09T1809Z", twice)
    folder = saved_pages(tmp_path, [list(range(15)), [*range(15, 20), 7, 20]], 22)

    assert wa.main(["--import-dir", str(folder)]) == 0
    assert len(csv_rows(env.csv)) == 22
