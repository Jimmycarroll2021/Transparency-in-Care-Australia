"""Snapshot safety for the VECRA collector (scrapers/parse_vecra_enforcement.py).

Each page is its own unit: the index, the summary table and each monthly page. A fetched page that
is not the page asked for, a page cut short or one whose table the parser cannot read is never
written to data/raw; a page whose detail table or summary count table lost more than half its rows
is refused unless --accept-shrink is given; a page that cannot be fetched keeps its last good
snapshot; and the snapshot parsed for each page is its newest usable one.

No network: fetch is replaced, and every path the collector writes points under tmp_path. No test
reads data/processed (reparse_offline writes it with cross-register name rules, and CI rebuilds it)
or globs data/raw. Every test starts from a fixed, named set of committed snapshots (PINNED: raw
files are immutable and never deleted), serves only the pages its index lists, and compares with a
--skip-fetch build of that same set, so snapshots the weekly job adds later cannot change what
these tests see. One test checks that every pinned snapshot passes the validity check, and one that
the checked build is byte-identical to a standalone build made in the session with the selection
rule that applied before the checks existed (the newest snapshot of each page, judged by nothing).
No assertion prints page text."""

import csv
import io
import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bs4 import BeautifulSoup
from scrapers import common
from scrapers import parse_vecra_enforcement as vecra

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / vecra.SOURCE

# The committed captures of 29 October and 9 December 2026 (each with its .meta.json sidecar).
OCTOBER = (
    "2026-10-29T0720Z-index.html",
    "2026-10-29T0720Z-january-march-2026.html",
    "2026-10-29T0720Z-april-may-2026.html",
    "2026-10-29T0720Z-june-2026.html",
    "2026-10-29T0720Z-july-2026.html",
    "2026-10-29T0720Z-august-2026.html",
    "2026-10-29T0721Z-summary-table.html",
)
DECEMBER = (
    "2026-12-09T1809Z-index.html",
    "2026-12-09T1809Z-summary-table.html",
    "2026-12-09T1809Z-september-2026.html",
    "2026-12-09T1809Z-august-2026.html",
    "2026-12-09T1809Z-july-2026.html",
    "2026-12-09T1809Z-june-2026.html",
    "2026-12-09T1809Z-april-may-2026.html",
    "2026-12-09T1809Z-january-march-2026.html",
)
PINNED = OCTOBER + DECEMBER

# Pages fetched or placed by these tests are dated after every pinned snapshot.
NEW_STAMP = "2099-01-01T0300Z"  # the stamp a page archived in these tests gets
NOW = datetime(2099, 1, 1, 3, 0, tzinfo=timezone.utc)  # noqa: UP017 (Python 3.10 support)
NEW_FETCHED_AT = NOW.isoformat()
NEW_MONTH = "december-2099"  # a page no pinned index lists
AUGUST = "august-2026"
SUMMARY = vecra.SUMMARY_SLUG
INDEX = vecra.INDEX_SLUG
DETAIL = vecra.DETAIL_TABLE
COUNTS = vecra.COUNT_TABLE

# A bot check answered with HTTP 200, as registers sometimes serve (synthetic).
BOT_PAGE = (
    "<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>"
    "<h1>Checking your browser before accessing the site</h1>"
    "<p>Enable JavaScript and cookies to continue.</p></body></html>"
)
BOT_WORDS = ("Just a moment", "Checking your browser")


# --- helpers --------------------------------------------------------------------------------


def _sidecar(path: Path) -> dict:
    return json.loads(Path(f"{path}.meta.json").read_text())


def pinned_newest() -> dict[str, Path]:
    """{page_slug: its December copy}: the newest pinned snapshot of every page."""
    return {_sidecar(REAL_RAW / name)["page_slug"]: REAL_RAW / name for name in DECEMBER}


def genuine(slug: str) -> str:
    return pinned_newest()[slug].read_text(encoding="utf-8", errors="replace")


def edited(slug: str, edit) -> str:
    """The pinned copy of a page with `edit(soup)` applied, as text."""
    soup = BeautifulSoup(genuine(slug), "lxml")
    edit(soup)
    return str(soup)


def keep_rows(slug: str, keep: int) -> str:
    """A page that still closes its html but kept only its first `keep` data rows (of its detail
    table for a monthly page, of its count table for the summary page)."""

    def edit(soup):
        summary, detail = vecra.find_tables(soup)
        if vecra.is_monthly(slug):
            data = [tr for tr in detail.find_all("tr") if len(tr.find_all("td")) >= 4]
        else:
            data = summary.find_all("tr")[1:]
        for tr in data[keep:]:
            tr.decompose()

    return edited(slug, edit)


def drop_count_table(soup) -> None:
    vecra.find_tables(soup)[0].decompose()


def cut_short(slug: str) -> str:
    text = genuine(slug)
    return text[: len(text) // 2]


def url_of(slug: str) -> str:
    return f"https://www.vecra.vic.gov.au{vecra.page_path(slug)}"


def renamed_as(slug: str, html: str) -> str:
    """A genuine monthly page made to name itself as the page `slug` (canonical link, h1, title)."""
    soup = BeautifulSoup(html, "lxml")
    heading = f"Enforcement actions - {vecra.slug_to_label(slug)}"
    for link in soup.find_all("link", href=True):
        if "canonical" in (link.get("rel") or []):
            link["href"] = url_of(slug)
    for h1 in soup.find_all("h1"):
        h1.string = heading
    if soup.title is not None:
        soup.title.string = f"{heading} | VECRA"
    return str(soup)


def add_link(slug: str):
    """An edit that adds a link to the page `slug` to an index."""

    def edit(soup):
        link = soup.new_tag("a", href=vecra.page_path(slug))
        link.string = "A new month"
        soup.body.append(link)

    return edit


def page(slug: str, content, *, final_url: str | None = None) -> common.Fetched:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return common.Fetched(
        url=url_of(slug),
        final_url=final_url or url_of(slug),
        status=200,
        content=data,
        content_type="text/html;charset=utf-8",
        last_modified=None,
        etag=None,
        fetched_at=NEW_FETCHED_AT,
    )


def listed() -> list[str]:
    """The pages the pinned index lists, in its order."""
    return list(vecra.discover_pages(genuine(INDEX)))


def genuine_pages() -> dict[str, common.Fetched]:
    """The pinned copy of the index and of every page it lists, as if fetched now (unchanged)."""
    newest = pinned_newest()
    for slug, url in vecra.discover_pages(genuine(INDEX)).items():
        assert slug in newest and url == url_of(slug), slug
    return {slug: page(slug, newest[slug].read_bytes()) for slug in (INDEX, *listed())}


def http_error(slug: str, status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url_of(slug))
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError(
        f"HTTP {status} for {url_of(slug)}", request=request, response=response
    )


def no_answer(slug: str) -> httpx.ConnectTimeout:
    return httpx.ConnectTimeout("timed out", request=httpx.Request("GET", url_of(slug)))


def _no_network(*args, **kwargs):
    raise AssertionError("a test reached fetch")


def serve(monkeypatch, pages: dict[str, common.Fetched], errors=None) -> list[str]:
    """Replace fetch: each URL answers with its page or raises its error (`errors`: {slug: exc}).
    A URL with neither is a fault in the test and fails it. Returns the URLs asked for, in order."""
    asked: list[str] = []
    by_url = {p.url: p for p in pages.values()}
    raising = {url_of(slug): exc for slug, exc in (errors or {}).items()}

    def fake_fetch(url, **kwargs):
        asked.append(url)
        if url in raising:
            raise raising[url]
        if url not in by_url:
            raise AssertionError(f"this test serves no page for {url}")
        return by_url[url]

    monkeypatch.setattr(vecra, "fetch", fake_fetch)
    return asked


def copy_pinned(src: Path, keep=lambda name: True) -> None:
    for name in PINNED:
        if keep(name):
            for file in (name, f"{name}.meta.json"):
                shutil.copy2(REAL_RAW / file, src / file)


def put(src: Path, slug: str, content: str, *, stamp: str = NEW_STAMP, **meta) -> Path:
    """Write a snapshot and its sidecar into the fake raw directory, as an old run would have."""
    path = src / f"{stamp}-{slug}.html"
    path.write_text(content, encoding="utf-8")
    sidecar = {
        "source": vecra.SOURCE,
        "url": url_of(slug),
        "final_url": url_of(slug),
        "status": 200,
        "fetched_at": NEW_FETCHED_AT,
        "page_slug": slug,
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar, indent=2) + "\n")
    return path


def listing(src: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(src.iterdir())}


def csv_rows(path: Path) -> list[dict[str, str]]:
    return rows_of(path.read_bytes())


def rows_of(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


def notes(path: Path) -> str:
    return json.loads(path.read_text())["notes"]


def errors_logged(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def fresh_process() -> None:
    """Forget what an earlier run noted in memory, as a new process does (each job step is one)."""
    common.reset_skipped_snapshots()
    common.reset_run_names()
    common.set_person_names(None)
    common.reset_withheld_names()


def point_at(mp, root: Path) -> SimpleNamespace:
    """Point the collector at `root` for raw snapshots, processed outputs and the marker."""
    raw = root / "data" / "raw"
    src = raw / vecra.SOURCE
    src.mkdir(parents=True)
    processed = root / "data" / "processed"
    for module in (vecra, common):
        mp.setattr(module, "PROJECT_ROOT", root)
        mp.setattr(module, "RAW_DIR", raw)
        mp.setattr(module, "PROCESSED_DIR", processed)
    mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
    mp.setattr(vecra, "utc_stamp", lambda dt=None: NEW_STAMP)
    mp.setattr(vecra, "fetch", _no_network)
    return SimpleNamespace(
        src=src,
        processed=processed,
        actions=processed / f"{vecra.ACTIONS_NAME}.csv",
        counts=processed / f"{vecra.COUNTS_NAME}.csv",
        prov=processed / f"{vecra.ACTIONS_NAME}.provenance.json",
        counts_prov=processed / f"{vecra.COUNTS_NAME}.provenance.json",
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    out = point_at(monkeypatch, tmp_path)
    monkeypatch.setattr(common, "utc_now", lambda: NOW)
    common.reset_skipped_snapshots()
    yield out
    common.reset_skipped_snapshots()


@pytest.fixture(scope="module")
def expected(tmp_path_factory):
    """A --skip-fetch build of the pinned snapshots from a fresh state: the outputs every pinned
    test expects when no page changed."""
    with pytest.MonkeyPatch.context() as mp:
        built = point_at(mp, tmp_path_factory.mktemp("pinned-build"))
        copy_pinned(built.src)
        fresh_process()
        assert vecra.main(["--skip-fetch"]) == 0
        out = SimpleNamespace(
            actions=built.actions.read_bytes(),
            counts=built.counts.read_bytes(),
            prov=json.loads(built.prov.read_text()),
            counts_prov=json.loads(built.counts_prov.read_text()),
            skipped=common.skipped_snapshots(),
        )
    fresh_process()
    return out


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    """A standalone --skip-fetch build of copies of the pinned snapshots with the selection rule
    that applied before the checks existed: the newest candidate, judged by nothing. Built inside
    the session, so it never depends on data/processed (which reparse_offline writes with
    cross-register name rules, and CI rebuilds)."""

    def newest_without_judging(candidates, *args, **kwargs):
        return candidates[-1] if candidates else None

    with pytest.MonkeyPatch.context() as mp:
        built = point_at(mp, tmp_path_factory.mktemp("reference-build"))
        mp.setattr(common, "newest_usable", newest_without_judging)
        if hasattr(vecra, "newest_usable"):
            mp.setattr(vecra, "newest_usable", newest_without_judging)
        copy_pinned(built.src)
        fresh_process()
        assert vecra.main(["--skip-fetch"]) == 0
        out = SimpleNamespace(
            actions=built.actions.read_bytes(),
            counts=built.counts.read_bytes(),
            prov=json.loads(built.prov.read_text()),
            counts_prov=json.loads(built.counts_prov.read_text()),
            skipped=common.skipped_snapshots(),
        )
    fresh_process()
    return out


# --- the committed pinned data --------------------------------------------------------------


def test_every_committed_snapshot_passes_the_validity_check():
    # Iterates the pinned names, not a glob: raw files are immutable, so these names stay valid,
    # and snapshots the weekly job archives later cannot change what this test sees.
    kinds = set()
    for name in PINNED:
        path = REAL_RAW / name
        meta_path = Path(f"{path}.meta.json")
        assert path.is_file() and meta_path.is_file(), f"{name} is missing"
        meta = json.loads(meta_path.read_text())
        html = path.read_text(encoding="utf-8", errors="replace")  # as parse_all reads it
        slug = meta["page_slug"]
        reason, rows = vecra.judge_page(slug, html, meta.get("final_url"))
        assert reason is None, path.name
        assert vecra.page_problem(slug, html) is None, path.name  # with no address known too
        kwargs = {"source_document": meta["url"], "captured_at": meta["fetched_at"]}
        counts = len(vecra.parse_counts(html, page_period_label="x", **kwargs))
        if slug == INDEX:
            kinds.add("index")
            assert rows == {vecra.PAGES_LISTED: len(vecra.discover_pages(html))}, path.name
        elif slug == SUMMARY:
            kinds.add("summary")
            assert rows == {COUNTS: counts} and counts > 0, path.name
        else:
            kinds.add("monthly")
            # The shrink guard counts exactly the rows the parser reads (a page may have none).
            actions = len(vecra.parse_actions(html, period_label="x", **kwargs))
            assert rows == {DETAIL: actions, COUNTS: counts}, path.name
    assert kinds == {"index", "summary", "monthly"}


def test_the_checked_selection_gives_the_same_outputs_as_newest_snapshot_selection(env, reference):
    # The full checks change nothing when every pinned snapshot is good: every output (both CSVs
    # and the counts file, and what the provenance records) equals that of the rule that applied
    # before the checks existed (the newest snapshot of each page, judged by nothing).
    copy_pinned(env.src)
    fresh_process()
    assert vecra.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions
    assert env.counts.read_bytes() == reference.counts
    prov = json.loads(env.prov.read_text())
    counts_prov = json.loads(env.counts_prov.read_text())
    assert prov["raw_inputs"] == reference.prov["raw_inputs"]
    assert counts_prov["raw_inputs"] == reference.counts_prov["raw_inputs"]
    assert prov["notes"] == reference.prov["notes"] == vecra.ACTIONS_NOTES
    assert counts_prov["notes"] == reference.counts_prov["notes"] == vecra.COUNTS_NOTES
    assert common.skipped_snapshots() == [] == reference.skipped


# --- the pinned set and the validity check --------------------------------------------------


def test_the_pinned_snapshots_are_all_usable_and_build_without_notes(expected):
    assert expected.skipped == []
    assert expected.prov["notes"] == vecra.ACTIONS_NOTES
    assert expected.counts_prov["notes"] == vecra.COUNTS_NOTES
    assert sorted(expected.prov["raw_inputs"]) == sorted(
        f"data/raw/{vecra.SOURCE}/{name}" for name in DECEMBER
    )
    months = {vecra.slug_to_label(s) for s in pinned_newest() if vecra.is_monthly(s)}
    assert {r["period_label"] for r in rows_of(expected.actions)} == months


def test_choosing_snapshots_picks_the_newest_writes_nothing_and_notes_no_name(env):
    copy_pinned(env.src)
    before = listing(env.src)
    chosen = vecra.latest_snapshots()
    assert {slug: snap.path.name for slug, snap in chosen.items()} == {
        slug: path.name for slug, path in pinned_newest().items()
    }
    assert common.skipped_snapshots() == []
    assert listing(env.src) == before
    assert not env.processed.exists()
    assert common.run_person_names() is None  # judging notes no name in memory


@pytest.mark.parametrize(
    "slug, make, final_url, reason",
    [
        # not the page asked for
        (AUGUST, lambda: BOT_PAGE, None, vecra.NOT_REGISTER_PAGE),
        (SUMMARY, lambda: BOT_PAGE, None, vecra.NOT_REGISTER_PAGE),
        (INDEX, lambda: BOT_PAGE, None, vecra.NOT_REGISTER_PAGE),
        (AUGUST, lambda: genuine("july-2026"), None, vecra.NOT_REGISTER_PAGE),
        (AUGUST, lambda: genuine(INDEX), None, vecra.NOT_REGISTER_PAGE),
        (SUMMARY, lambda: genuine(AUGUST), None, vecra.NOT_REGISTER_PAGE),
        (AUGUST, lambda: genuine(AUGUST), url_of("july-2026"), vecra.REDIRECTED),
        (AUGUST, lambda: genuine(AUGUST), "https://example.org/challenge", vecra.REDIRECTED),
        # the page asked for, which the parser cannot read in full
        (AUGUST, lambda: cut_short(AUGUST), None, vecra.CUT_SHORT),
        (SUMMARY, lambda: cut_short(SUMMARY), None, vecra.CUT_SHORT),
        (INDEX, lambda: cut_short(INDEX), None, vecra.CUT_SHORT),
        (
            AUGUST,
            lambda: edited(AUGUST, lambda s: vecra.find_tables(s)[1].decompose()),
            None,
            vecra.NO_DETAIL_TABLE,
        ),
        (SUMMARY, lambda: edited(SUMMARY, drop_count_table), None, vecra.NO_COUNT_TABLE),
        (SUMMARY, lambda: keep_rows(SUMMARY, 0), None, vecra.NO_COUNT_ROWS),
        (
            INDEX,
            lambda: edited(INDEX, lambda s: [a.decompose() for a in s.find_all("a")]),
            None,
            vecra.NO_PAGES_LISTED,
        ),
    ],
)
def test_reasons_tell_a_page_that_is_not_the_register_from_one_the_parser_cannot_read(
    slug, make, final_url, reason
):
    assert vecra.page_problem(slug, make(), final_url) == reason


def test_a_genuine_page_reworded_or_reserialised_still_passes():
    # Any one of the canonical link, the h1 and the title names the page, so a reworded heading
    # alone does not refuse a genuine page.
    def drop(*names):
        """Remove the named markers: link means the canonical link only."""

        def edit(soup):
            for tag in soup.find_all(list(names)):
                if tag.name != "link" or "canonical" in (tag.get("rel") or []):
                    tag.decompose()

        return edit

    for slug in (AUGUST, SUMMARY, INDEX):
        assert vecra.page_problem(slug, edited(slug, lambda s: None)) is None
        assert vecra.page_problem(slug, edited(slug, drop("h1", "title"))) is None
        assert vecra.page_problem(slug, edited(slug, drop("link", "title"))) is None
        assert vecra.page_problem(slug, edited(slug, drop("link", "h1"))) is None
        assert vecra.page_problem(slug, edited(slug, drop("link", "h1", "title"))) == (
            vecra.NOT_REGISTER_PAGE
        )


def test_a_monthly_page_may_have_no_count_table_and_no_detail_rows():
    # The January to March, April to May and June pages have no count table of their own, and a
    # genuine page may have no detail row (every action of a month withdrawn): both are register
    # pages. The rows go to the shrink guard, which compares them with the last good copy.
    full = vecra.judge_page(AUGUST, genuine(AUGUST))[1]
    assert set(full) == {DETAIL, COUNTS} and full[DETAIL] > 0 and full[COUNTS] > 0
    no_counts = edited(AUGUST, drop_count_table)
    assert vecra.judge_page(AUGUST, no_counts) == (None, {DETAIL: full[DETAIL], COUNTS: 0})
    assert vecra.judge_page(AUGUST, keep_rows(AUGUST, 0)) == (
        None,
        {DETAIL: 0, COUNTS: full[COUNTS]},
    )
    assert vecra.judge_page("june-2026", genuine("june-2026"))[1][COUNTS] == 0


# --- fetch mode: a bad page is never written ------------------------------------------------


@pytest.mark.parametrize(
    "make, final_url, reason",
    [
        (lambda: BOT_PAGE, None, vecra.NOT_REGISTER_PAGE),
        (lambda: genuine("july-2026"), url_of("july-2026"), vecra.REDIRECTED),
        (lambda: genuine("july-2026"), None, vecra.NOT_REGISTER_PAGE),
        (lambda: cut_short(AUGUST), None, vecra.CUT_SHORT),
        (
            lambda: edited(AUGUST, lambda s: vecra.find_tables(s)[1].decompose()),
            None,
            vecra.NO_DETAIL_TABLE,
        ),
    ],
)
def test_a_bad_page_is_not_written_and_the_last_good_snapshot_is_used(
    env, monkeypatch, caplog, expected, make, final_url, reason
):
    copy_pinned(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    bad = page(AUGUST, make(), final_url=final_url)
    pages[AUGUST] = bad
    serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before  # nothing written: not the bad page, nor unchanged ones
    # August comes from its last good snapshot, so the outputs are those of the pinned build.
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    errors = errors_logged(caplog)
    assert len(errors) == 1
    for part in (
        f"{vecra.SOURCE} {AUGUST}",
        reason,
        "HTTP 200",
        f"{len(bad.content)} bytes",
        f"final_url {bad.final_url}",
        f"sha256 {bad.sha256[:12]}",
    ):
        assert part in errors[0]
    assert not any(word in caplog.text for word in BOT_WORDS)  # no page text logged
    extra = (
        f"Fetched pages refused and not archived: {AUGUST} fetched at {NEW_FETCHED_AT} "
        f"({reason}), last good snapshot {pinned_newest()[AUGUST].name} used."
    )
    assert notes(env.prov) == f"{vecra.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{vecra.COUNTS_NOTES} {extra}"


def test_a_refused_index_is_not_written_and_its_last_good_snapshot_lists_the_pages(
    env, monkeypatch, expected
):
    copy_pinned(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, BOT_PAGE)
    asked = serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    # Every page the last good index lists is still fetched.
    assert asked == [vecra.INDEX_URL, *(url_of(slug) for slug in listed())]
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts


def test_a_new_page_refused_on_its_first_fetch_is_left_out_and_reported(env, monkeypatch, expected):
    # The index now lists a new month; its first fetch answers with a bot check.
    copy_pinned(env.src)
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, edited(INDEX, add_link(NEW_MONTH)))
    pages[NEW_MONTH] = page(NEW_MONTH, BOT_PAGE)
    serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert sorted(p.name for p in env.src.glob(f"{NEW_STAMP}-*")) == [
        f"{NEW_STAMP}-index.html",  # the new index is good and archived
        f"{NEW_STAMP}-index.html.meta.json",
    ]
    assert env.actions.read_bytes() == expected.actions
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Fetched pages refused and not archived: {NEW_MONTH} fetched at "
        f"{NEW_FETCHED_AT} ({vecra.NOT_REGISTER_PAGE}), no usable earlier snapshot, left out."
    )

    # The state this leaves (an archived index listing a page with no snapshot) rebuilds, as
    # reparse_offline does after the weekly fetch, and the page left out is still named.
    fresh_process()
    assert vecra.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Pages the index lists with no snapshot, left out: {NEW_MONTH}."
    )


# --- fetch mode: the shrink guard -----------------------------------------------------------


@pytest.mark.parametrize(
    "slug, keep, table", [(AUGUST, 3, DETAIL), (AUGUST, 0, DETAIL), (SUMMARY, 3, COUNTS)]
)
def test_a_page_that_lost_most_of_its_rows_is_refused_and_accept_shrink_accepts_it(
    env, monkeypatch, expected, slug, keep, table
):
    copy_pinned(env.src)
    before = listing(env.src)
    full = vecra.judge_page(slug, genuine(slug))[1][table]
    short_html = keep_rows(slug, keep)
    reason, rows = vecra.judge_page(slug, short_html)
    short = rows[table]
    assert reason is None and short < full / 2  # a readable page that lost most (or all) rows
    pages = genuine_pages()
    pages[slug] = page(slug, short_html)
    serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert f"({table}: {common.shrink_problem(short, full)})" in notes(env.prov)

    fresh_process()
    assert vecra.main(["--accept-shrink"]) == 0
    new = env.src / f"{NEW_STAMP}-{slug}.html"
    assert set(listing(env.src)) - set(before) == {new.name, f"{new.name}.meta.json"}
    assert new.read_bytes() == pages[slug].content
    assert _sidecar(new)["shrink_accepted"] is True
    assert notes(env.prov) == vecra.ACTIONS_NOTES

    # Later runs (reparse_offline uses --skip-fetch) keep the accepted page and skip nothing.
    fresh_process()
    assert vecra.main(["--skip-fetch"]) == 0
    assert common.skipped_snapshots() == []
    if vecra.is_monthly(slug):
        label = vecra.slug_to_label(slug)
        got = [r for r in csv_rows(env.actions) if r["period_label"] == label]
    else:
        label = "Summary table comparison"
        got = [r for r in csv_rows(env.counts) if r["page_period_label"] == label]
    assert len(got) == short


def test_a_monthly_page_that_lost_its_own_count_table_is_refused_unless_accepted(
    env, monkeypatch, expected
):
    # The detail rows are all there, but the month's count rows (the denominator) went.
    copy_pinned(env.src)
    before = listing(env.src)
    full = vecra.judge_page(AUGUST, genuine(AUGUST))[1]
    assert full[COUNTS] >= common.SHRINK_MIN_PREVIOUS
    html = edited(AUGUST, drop_count_table)
    pages = genuine_pages()
    pages[AUGUST] = page(AUGUST, html)
    serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.counts.read_bytes() == expected.counts  # August's count rows are kept
    assert env.actions.read_bytes() == expected.actions
    reason = f"{COUNTS}: {common.shrink_problem(0, full[COUNTS])}"
    assert notes(env.counts_prov) == (
        f"{vecra.COUNTS_NOTES} Fetched pages refused and not archived: {AUGUST} fetched at "
        f"{NEW_FETCHED_AT} ({reason}), last good snapshot {pinned_newest()[AUGUST].name} used."
    )

    fresh_process()
    assert vecra.main(["--accept-shrink"]) == 0
    assert _sidecar(env.src / f"{NEW_STAMP}-{AUGUST}.html")["shrink_accepted"] is True
    label = vecra.slug_to_label(AUGUST)
    assert [r for r in csv_rows(env.counts) if r["page_period_label"] == label] == []
    assert len([r for r in csv_rows(env.actions) if r["period_label"] == label]) == full[DETAIL]


def test_a_new_month_published_with_no_detail_rows_is_archived_and_its_counts_kept(
    env, monkeypatch, expected
):
    # A new page with the detail table's header but no row yet, and its own count table: a
    # register page, archived on its first fetch, and its count rows are published.
    copy_pinned(env.src)
    counts = vecra.judge_page(AUGUST, genuine(AUGUST))[1][COUNTS]
    new_page = renamed_as(NEW_MONTH, keep_rows(AUGUST, 0))
    assert vecra.judge_page(NEW_MONTH, new_page) == (None, {DETAIL: 0, COUNTS: counts})
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, edited(INDEX, add_link(NEW_MONTH)))
    pages[NEW_MONTH] = page(NEW_MONTH, new_page)
    serve(monkeypatch, pages)

    assert vecra.main([]) == 0

    assert (env.src / f"{NEW_STAMP}-{NEW_MONTH}.html").read_bytes() == pages[NEW_MONTH].content
    label = vecra.slug_to_label(NEW_MONTH)
    assert len([r for r in csv_rows(env.counts) if r["page_period_label"] == label]) == counts
    assert env.actions.read_bytes() == expected.actions  # no action row added, none lost
    assert notes(env.prov) == vecra.ACTIONS_NOTES


def test_accept_shrink_never_admits_a_page_that_is_not_readable(env, monkeypatch):
    copy_pinned(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[AUGUST] = page(AUGUST, cut_short(AUGUST))
    pages[SUMMARY] = page(SUMMARY, BOT_PAGE)
    serve(monkeypatch, pages)

    assert vecra.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before


def test_the_shrink_guard_compares_with_the_last_good_copy_not_a_bad_newer_file(
    env, monkeypatch, expected
):
    # A bad August file is already on disk (written before this check existed). A fetched page
    # with just under half the rows is compared with the rows of the last good copy, not with
    # the bad file, so it is refused.
    full = vecra.judge_page(AUGUST, genuine(AUGUST))[1][DETAIL]
    keep = (full - 1) // 2
    copy_pinned(env.src)
    put(env.src, AUGUST, BOT_PAGE, stamp="2099-01-01T0200Z", fetched_at="2099-01-01T02:00:00Z")
    before = listing(env.src)
    pages = genuine_pages()
    pages[AUGUST] = page(AUGUST, keep_rows(AUGUST, keep))
    serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert f"({DETAIL}: {common.shrink_problem(keep, full)})" in notes(env.prov)


# --- fetch mode: a page that cannot be fetched ----------------------------------------------


def test_a_refused_index_and_a_page_gone_from_the_register_keep_their_last_good_snapshots(
    env, monkeypatch, caplog, expected
):
    # The index answers a bot check, and a page its last good snapshot lists now answers 404 (for
    # example once VECRA moves a year into its PDF archive): every other page is still fetched,
    # the outputs are written from the last good snapshots, and the run exits 4.
    copy_pinned(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, BOT_PAGE)
    asked = serve(monkeypatch, pages, errors={"june-2026": http_error("june-2026", 404)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert asked == [vecra.INDEX_URL, *(url_of(slug) for slug in listed())]
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    newest = pinned_newest()
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Fetched pages refused and not archived: index fetched at "
        f"{NEW_FETCHED_AT} ({vecra.NOT_REGISTER_PAGE}), last good snapshot {newest[INDEX].name} "
        f"used. Pages not fetched: june-2026 at {NEW_FETCHED_AT} (HTTP 404), last good snapshot "
        f"{newest['june-2026'].name} used."
    )
    errors = errors_logged(caplog)
    assert len(errors) == 2
    assert f"{vecra.SOURCE} june-2026: page not fetched: HTTP 404" in errors[1]
    assert f"last good snapshot {newest['june-2026'].name} kept" in errors[1]


@pytest.mark.parametrize(
    "error, reason",
    [
        (lambda: http_error(AUGUST, 503), "HTTP 503"),
        (
            lambda: common.RobotsDisallowed(f"robots.txt disallows {url_of(AUGUST)}"),
            vecra.ROBOTS_DISALLOWED,
        ),
        (
            lambda: httpx.TooManyRedirects(
                "redirects", request=httpx.Request("GET", url_of(AUGUST))
            ),
            "request failed (TooManyRedirects)",
        ),
    ],
)
def test_a_page_that_cannot_be_fetched_keeps_its_last_good_snapshot_and_the_rest_are_fetched(
    env, monkeypatch, expected, error, reason
):
    copy_pinned(env.src)
    before = listing(env.src)
    asked = serve(monkeypatch, genuine_pages(), errors={AUGUST: error()})

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert asked == [vecra.INDEX_URL, *(url_of(slug) for slug in listed())]
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Pages not fetched: {AUGUST} at {NEW_FETCHED_AT} ({reason}), "
        f"last good snapshot {pinned_newest()[AUGUST].name} used."
    )


def test_a_new_page_that_cannot_be_fetched_is_left_out_and_reported(env, monkeypatch, expected):
    copy_pinned(env.src)
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, edited(INDEX, add_link(NEW_MONTH)))
    serve(monkeypatch, pages, errors={NEW_MONTH: http_error(NEW_MONTH, 404)})

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert env.actions.read_bytes() == expected.actions
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Pages not fetched: {NEW_MONTH} at {NEW_FETCHED_AT} (HTTP 404), "
        "no usable earlier snapshot, left out."
    )


@pytest.mark.parametrize("failing", [INDEX, "july-2026"])
def test_a_request_with_no_answer_stops_fetching_and_every_page_keeps_its_last_good_snapshot(
    env, monkeypatch, caplog, expected, failing
):
    # fetch has already retried; each further page would wait as long again, so none is tried.
    copy_pinned(env.src)
    before = listing(env.src)
    asked = serve(monkeypatch, genuine_pages(), errors={failing: no_answer(failing)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD

    order = [INDEX, *listed()]
    stop = order.index(failing)
    assert asked == [url_of(slug) for slug in order[: stop + 1]]
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    newest = pinned_newest()
    not_fetched = [
        f"{failing} at {NEW_FETCHED_AT} (no answer (ConnectTimeout)), "
        f"last good snapshot {newest[failing].name} used"
    ] + [
        f"{slug} at {NEW_FETCHED_AT} ({vecra.NOT_TRIED}), "
        f"last good snapshot {newest[slug].name} used"
        for slug in order[stop + 1 :]
    ]
    assert notes(env.prov) == f"{vecra.ACTIONS_NOTES} Pages not fetched: {'; '.join(not_fetched)}."
    errors = errors_logged(caplog)
    assert len(errors) == 1
    assert f"{vecra.SOURCE} {failing}: page not fetched: no answer (ConnectTimeout)" in errors[0]


# --- --skip-fetch: a bad file already on disk is skipped ------------------------------------


@pytest.mark.parametrize(
    "slug, make, meta, reason",
    [
        (AUGUST, lambda: BOT_PAGE, {}, vecra.NOT_REGISTER_PAGE),
        (AUGUST, lambda: cut_short(AUGUST), {}, vecra.CUT_SHORT),
        (AUGUST, lambda: genuine("july-2026"), {}, vecra.NOT_REGISTER_PAGE),
        (AUGUST, lambda: genuine(AUGUST), {"final_url": url_of(INDEX)}, vecra.REDIRECTED),
        (AUGUST, lambda: genuine(AUGUST), {"url": None}, vecra.SIDECAR_INCOMPLETE),
        (SUMMARY, lambda: BOT_PAGE, {}, vecra.NOT_REGISTER_PAGE),
        (INDEX, lambda: BOT_PAGE, {}, vecra.NOT_REGISTER_PAGE),
    ],
)
def test_a_bad_file_on_disk_is_skipped_by_skip_fetch_with_a_provenance_note(
    env, caplog, expected, slug, make, meta, reason
):
    copy_pinned(env.src)
    bad = put(env.src, slug, make(), **meta)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert vecra.main(["--skip-fetch"]) == 0

    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert common.skipped_snapshots() == [
        {"source": vecra.SOURCE, "unit": slug, "file": bad.name, "reason": reason}
    ]
    extra = f"Snapshots skipped as unusable: {bad.name} ({reason})."
    assert notes(env.prov) == f"{vecra.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{vecra.COUNTS_NOTES} {extra}"
    raw_inputs = json.loads(env.prov.read_text())["raw_inputs"]
    assert f"data/raw/{vecra.SOURCE}/{bad.name}" not in raw_inputs
    assert f"data/raw/{vecra.SOURCE}/{pinned_newest()[slug].name}" in raw_inputs
    assert any(r.levelno == logging.WARNING and bad.name in r.getMessage() for r in caplog.records)
    assert not any(word in caplog.text for word in BOT_WORDS)


@pytest.mark.parametrize(
    "make, table",
    [(lambda: keep_rows(AUGUST, 3), DETAIL), (lambda: edited(AUGUST, drop_count_table), COUNTS)],
)
def test_a_shrunk_file_on_disk_is_skipped_unless_its_shrink_was_accepted(
    env, expected, make, table
):
    full = vecra.judge_page(AUGUST, genuine(AUGUST))[1][table]
    short_rows = vecra.judge_page(AUGUST, make())[1]
    copy_pinned(env.src)
    shrunk = put(env.src, AUGUST, make())
    assert vecra.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert common.skipped_snapshots() == [
        {
            "source": vecra.SOURCE,
            "unit": AUGUST,
            "file": shrunk.name,
            "reason": f"{table}: {common.shrink_problem(short_rows[table], full)}",
        }
    ]

    fresh_process()
    accepted = put(
        env.src,
        AUGUST,
        make(),
        stamp="2099-01-01T0400Z",
        fetched_at="2099-01-01T04:00:00+00:00",
        shrink_accepted=True,
    )
    assert vecra.main(["--skip-fetch"]) == 0
    assert common.skipped_snapshots() == []
    label = vecra.slug_to_label(AUGUST)
    august = [r for r in csv_rows(env.actions) if r["period_label"] == label]
    august_counts = [r for r in csv_rows(env.counts) if r["page_period_label"] == label]
    assert {DETAIL: len(august), COUNTS: len(august_counts)} == short_rows
    assert {r["source_snapshot"] for r in august} == {f"data/raw/{vecra.SOURCE}/{accepted.name}"}


def test_reparse_offline_keeps_going_past_a_bad_file_on_disk(env, expected):
    # reparse_offline runs `main(["--skip-fetch"])` with the writers held back and stops on any
    # non-zero exit (ParserFailed). Only this parser runs here, and nothing is written.
    from scrapers import reparse_offline

    copy_pinned(env.src)
    bad = put(env.src, AUGUST, BOT_PAGE)
    held = reparse_offline._held_writes(vecra)
    assert [fn.__name__ for fn, _, _ in held] == ["write_processed", "write_counts"]
    assert not env.processed.exists()
    (_, actions_args, actions_kwargs), (_, _, counts_kwargs) = held
    assert len(actions_args[1]) == len(rows_of(expected.actions))
    extra = f"Snapshots skipped as unusable: {bad.name} ({vecra.NOT_REGISTER_PAGE})."
    assert actions_kwargs["notes"] == f"{vecra.ACTIONS_NOTES} {extra}"
    assert counts_kwargs["extra_notes"] == extra


# --- failing closed -------------------------------------------------------------------------


def seed_previous(env) -> dict[str, bytes]:
    """Earlier outputs in the fake processed directory, to show a run left them untouched."""
    env.processed.mkdir(parents=True)
    previous = {
        f"{vecra.ACTIONS_NAME}.csv": b"previous\n",
        f"{vecra.ACTIONS_NAME}.provenance.json": b"{}\n",
        f"{vecra.COUNTS_NAME}.csv": b"previous\n",
        f"{vecra.COUNTS_NAME}.provenance.json": b"{}\n",
    }
    for name, data in previous.items():
        (env.processed / name).write_bytes(data)
    return previous


def only_page(slug: str):
    """A copy_pinned filter that leaves out every pinned snapshot of the page `slug`."""
    return lambda name: f"-{slug}.html" not in name


def test_with_only_bad_snapshots_the_collector_fails_closed(env):
    for slug in (INDEX, SUMMARY, AUGUST, "july-2026"):
        put(env.src, slug, BOT_PAGE)
    assert vecra.main(["--skip-fetch"]) == 1
    assert not env.processed.exists()


@pytest.mark.parametrize("slug", [SUMMARY, INDEX, AUGUST, NEW_MONTH])
def test_skip_fetch_writes_nothing_when_a_page_has_snapshots_but_none_is_usable(env, caplog, slug):
    # Before round two the page was left out and the rest written with exit 0: for the summary
    # table that rewrote the counts file without the register's own totals.
    from scrapers import reparse_offline

    copy_pinned(env.src, keep=only_page(slug))
    put(env.src, slug, BOT_PAGE)
    previous = seed_previous(env)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert vecra.main(["--skip-fetch"]) == 2
    assert listing(env.processed) == previous
    errors = errors_logged(caplog)
    assert len(errors) == 1 and f"no usable snapshot of {slug}" in errors[0]

    # reparse_offline stops on it, as on any other parser that cannot build its outputs.
    fresh_process()
    with pytest.raises(reparse_offline.ParserFailed):
        reparse_offline._held_writes(vecra)
    assert listing(env.processed) == previous


@pytest.mark.parametrize("failure", ["refused", "not fetched"])
def test_fetch_writes_nothing_when_a_page_fails_and_its_held_snapshots_are_all_bad(
    env, monkeypatch, failure
):
    # The summary table's only held copy is bad and the fetch does not give a good one: before
    # round two the counts file was rewritten without it and the run exited 4.
    copy_pinned(env.src, keep=only_page(SUMMARY))
    put(env.src, SUMMARY, BOT_PAGE)
    before = listing(env.src)
    previous = seed_previous(env)
    pages = genuine_pages()
    if failure == "refused":
        pages[SUMMARY] = page(SUMMARY, BOT_PAGE)
        serve(monkeypatch, pages)
    else:
        serve(monkeypatch, pages, errors={SUMMARY: http_error(SUMMARY, 503)})

    assert vecra.main([]) == 1
    assert listing(env.src) == before
    assert listing(env.processed) == previous


def test_with_no_monthly_snapshot_at_all_nothing_is_written(env, monkeypatch):
    # A first fetch where every monthly page was refused archives the index and the summary page
    # only. Before round two the --skip-fetch run after it (reparse_offline) wrote an actions file
    # with no row and a counts file, and exited 0.
    pages = genuine_pages()
    for slug in pages:
        if vecra.is_monthly(slug):
            pages[slug] = page(slug, BOT_PAGE)
    serve(monkeypatch, pages)
    assert vecra.main([]) == 1
    assert not env.processed.exists()

    fresh_process()
    assert vecra.main(["--skip-fetch"]) == 1
    assert not env.processed.exists()


# --- the pages the index lists --------------------------------------------------------------

JULY = "july-2026"


def drop_links(match):
    """An edit that removes from an index every link whose href `match` accepts."""

    def edit(soup):
        for a in soup.find_all("a", href=True):
            if match(str(a["href"])):
                a.decompose()

    return edit


def test_a_held_page_the_index_no_longer_lists_is_kept_and_noted(env, monkeypatch, expected):
    # Before round two the page was kept from its last snapshot with no note at all.
    copy_pinned(env.src)
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, edited(INDEX, drop_links(lambda h: JULY in h)))
    del pages[JULY]
    asked = serve(monkeypatch, pages)

    assert vecra.main([]) == 0

    assert url_of(JULY) not in asked
    assert (env.src / f"{NEW_STAMP}-index.html").exists()
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    extra = (
        "Pages the index no longer lists, kept from their last good snapshot: "
        f"{JULY} ({pinned_newest()[JULY].name})."
    )
    assert notes(env.prov) == f"{vecra.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{vecra.COUNTS_NOTES} {extra}"

    # The note survives the --skip-fetch rebuild (reparse_offline rewrites every output).
    fresh_process()
    assert vecra.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == expected.actions
    assert notes(env.prov) == f"{vecra.ACTIONS_NOTES} {extra}"


def test_an_index_listing_far_fewer_pages_is_refused_unless_accept_shrink(
    env, monkeypatch, expected
):
    # Before round two an index that still named itself and closed its html was archived however
    # few pages it listed, and the next runs fetched only those.
    copy_pinned(env.src)
    before = listing(env.src)
    full = len(listed())
    short = edited(INDEX, drop_links(lambda h: "/enforcement-actions-" in h))
    assert vecra.judge_page(INDEX, short) == (None, {vecra.PAGES_LISTED: 1})
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, short)
    asked = serve(monkeypatch, pages)

    assert vecra.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert asked == [vecra.INDEX_URL, *(url_of(slug) for slug in listed())]
    assert listing(env.src) == before
    assert env.actions.read_bytes() == expected.actions
    assert f"({vecra.PAGES_LISTED}: {common.shrink_problem(1, full)})" in notes(env.prov)

    fresh_process()
    assert vecra.main(["--accept-shrink"]) == 0
    assert _sidecar(env.src / f"{NEW_STAMP}-index.html")["shrink_accepted"] is True
    assert env.actions.read_bytes() == expected.actions
    newest = pinned_newest()
    kept = "; ".join(f"{s} ({newest[s].name})" for s in sorted(listed()) if vecra.is_monthly(s))
    assert notes(env.prov) == (
        f"{vecra.ACTIONS_NOTES} Pages the index no longer lists, kept from their last good "
        f"snapshot: {kept}."
    )


def test_a_page_that_went_back_to_an_earlier_copy_is_archived_and_parsed(env, monkeypatch):
    # August is served as it was in October. Before round two its hash was already on disk, so
    # it was not archived and the different December copy went on being published, with exit 0.
    october = REAL_RAW / "2026-10-29T0720Z-august-2026.html"
    assert october.read_bytes() != pinned_newest()[AUGUST].read_bytes()
    copy_pinned(env.src)
    pages = genuine_pages()
    pages[AUGUST] = page(AUGUST, october.read_bytes())
    serve(monkeypatch, pages)

    assert vecra.main([]) == 0

    new = env.src / f"{NEW_STAMP}-{AUGUST}.html"
    assert new.read_bytes() == october.read_bytes()
    label = vecra.slug_to_label(AUGUST)
    august = [r for r in csv_rows(env.actions) if r["period_label"] == label]
    assert august and {r["source_snapshot"] for r in august} == {
        f"data/raw/{vecra.SOURCE}/{new.name}"
    }


def test_a_first_fetch_with_no_usable_page_writes_nothing(env, monkeypatch):
    pages = genuine_pages()
    pages[INDEX] = page(INDEX, BOT_PAGE)
    asked = serve(monkeypatch, pages)
    assert vecra.main([]) == 1
    assert asked == [vecra.INDEX_URL]  # nothing else to fetch: no index lists the pages
    assert listing(env.src) == {}
    assert not env.processed.exists()


def test_a_first_fetch_where_every_monthly_page_is_bad_writes_no_output(env, monkeypatch):
    # Fetch mode fails (exit 1), so the weekly job reports the register as not refreshed.
    pages = genuine_pages()
    for slug in pages:
        if vecra.is_monthly(slug):
            pages[slug] = page(slug, BOT_PAGE)
    serve(monkeypatch, pages)
    assert vecra.main([]) == 1
    # The good index and summary pages are archived; no monthly page is; no output is written.
    assert sorted(listing(env.src)) == sorted(
        f"{NEW_STAMP}-{slug}.html{ext}" for slug in (INDEX, SUMMARY) for ext in ("", ".meta.json")
    )
    assert not env.processed.exists()


# --- unchanged output when every snapshot is good -------------------------------------------


def test_fetching_the_genuine_pages_archives_them_and_gives_the_same_csv(
    env, monkeypatch, expected
):
    # Fetch mode's checks (the shrink comparison with the October copies included) change
    # nothing: served the December pages as if fetched now, with only the October copies on
    # disk, the collector archives the same files and writes the outputs of the pinned build.
    copy_pinned(env.src, keep=lambda name: name in OCTOBER)
    pages, stamps = {}, {}
    for slug, path in pinned_newest().items():
        meta = _sidecar(path)
        pages[slug] = common.Fetched(
            url=meta["url"],
            final_url=meta["final_url"],
            status=meta["status"],
            content=path.read_bytes(),
            content_type=meta["content_type"],
            last_modified=meta["last_modified"],
            etag=meta["etag"],
            fetched_at=meta["fetched_at"],
        )
        stamps[meta["url"]] = path.name.removesuffix(f"-{slug}.html")
    asked = serve(monkeypatch, pages)
    # Each page is archived (just after it is fetched) under the stamp of its committed copy.
    monkeypatch.setattr(vecra, "utc_stamp", lambda dt=None: stamps[asked[-1]])

    assert vecra.main([]) == 0

    for path in pinned_newest().values():
        assert (env.src / path.name).read_bytes() == path.read_bytes()
    assert env.actions.read_bytes() == expected.actions
    assert env.counts.read_bytes() == expected.counts
    assert notes(env.prov) == vecra.ACTIONS_NOTES
