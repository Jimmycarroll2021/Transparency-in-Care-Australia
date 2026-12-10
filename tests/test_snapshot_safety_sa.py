"""Snapshot safety for the South Australian (ESB) collector (scrapers/parse_sa_enforcement.py).

A page that is not the page asked for (a bot check, an error page, a year address serving another
page), a page cut short, or a page the parser cannot read is never archived and never parsed: the
last good snapshot of that page is used instead. A page that cannot be fetched, or is not asked for
because the host does not answer, keeps its last good snapshot too, and the provenance notes name
it; so does sitemap.xml, the only list of some year pages. Nothing is written when a year page has
snapshots on disk but no usable one, or without a usable copy of the current page (or, in a fetch
run, of the index). No network access: pages are served by a fake fetch (or httpx is), and
every file is written under pytest's tmp_path. The committed snapshots are only read (copied into
tmp_path). No test reads data/processed: the tables the collector's name rule reads from there
are pointed at an empty folder (no_name_tables).
"""

from __future__ import annotations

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
from bs4 import BeautifulSoup, Tag
from scrapers import common, profile_providers
from scrapers import parse_sa_enforcement as sa

REPO = Path(__file__).resolve().parent.parent
REAL_RAW = REPO / "data" / "raw" / sa.SOURCE

# Raw files are immutable, so these names stay valid however many snapshots are archived later.
# Every test takes its genuine inputs from this list: none globs the raw directory or assumes
# which file there is newest. Two dated sets of 14 read pages each, plus pages never read.
_PAGE_SLUGS_A = (
    "copyright-disclaimer",
    "current-compliance-action",
    "historical-compliance-action-2021",
    "historical-compliance-action-2022-23",
    "historical-index",
)
_PAGE_SLUGS_B = tuple(f"historical-compliance-action-{y}" for y in (2017, 2018, 2019, 2020))
_PAGE_SLUGS_C = tuple(f"historical-compliance-action-{y}" for y in (2013, 2014, 2015, 2016, 2022))
_PAGE_SLUGS_D = tuple(
    f"historical-compliance-action-{y}" for y in (2013, 2014, 2015, 2016, 2017, 2018, 2022)
)
PINNED_SNAPSHOTS = tuple(
    [f"2026-10-29T0819Z-{s}.html" for s in _PAGE_SLUGS_A]
    + [f"2026-10-29T0821Z-{s}.html" for s in _PAGE_SLUGS_B]
    + [f"2026-10-29T0822Z-{s}.html" for s in _PAGE_SLUGS_C]
    + [
        f"2026-12-09T1809Z-{s}.html"
        for s in (
            "copyright-disclaimer",
            "current-compliance-action",
            "historical-compliance-action-2019",
            "historical-compliance-action-2020",
            "historical-compliance-action-2021",
            "historical-compliance-action-2022-23",
            "historical-index",
        )
    ]
    + [f"2026-12-09T1810Z-{s}.html" for s in _PAGE_SLUGS_D]
    # Saved without a slug, and /node pages for PDF files: never candidates, never read.
    + [
        "2026-10-29T0817Z.html",
        "2026-10-29T0819Z-606.html",
        "2026-10-29T0819Z-607.html",
        "2026-10-29T0819Z-608.html",
        "2026-10-29T0820Z-629.html",
        "2026-10-29T0820Z-682.html",
        "2026-10-29T0820Z-683.html",
    ]
)
PINNED_FILES = frozenset(name for n in PINNED_SNAPSHOTS for name in (n, f"{n}.meta.json"))

CURRENT, INDEX, COPYRIGHT = sa.CURRENT_SLUG, sa.HISTORICAL_INDEX_SLUG, sa.COPYRIGHT_SLUG
Y2019, Y2020, Y2021 = (f"{sa.YEAR_PREFIX}{y}" for y in ("2019", "2020", "2021"))
Y2022_23 = f"{sa.YEAR_PREFIX}2022-23"
NEW_YEAR = f"{sa.YEAR_PREFIX}2023-24"  # a year page of which no copy is committed
NEW_STAMP = "2026-12-10T0900Z"
NEW_FETCHED_AT = "2026-12-10T09:00:00+00:00"

# A typical bot check answered with HTTP 200: no canonical link, no register heading.
BOT_PAGE = (
    '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
    '<title>Just a moment...</title></head>\n<body><div class="challenge">'
    "<h1>Checking your browser before accessing the site</h1>"
    + "<script>/* challenge */</script>" * 300
    + "</div></body></html>\n"
)
BOT_TEXT = ("Just a moment", "Checking your browser")

NOT_THE_REGISTER = {sa.NOT_REGISTER_PAGE, sa.OTHER_PAGE}
CANNOT_READ = {
    sa.CUT_SHORT,
    sa.NO_BODY,
    sa.NO_COUNT_TABLE,
    sa.NO_COUNT_ROWS,
    sa.NO_ACTIONS,
    sa.NO_YEAR_LINKS,
    sa.NO_RIGHTS_WORDING,
}


# --- helpers --------------------------------------------------------------------------------


def is_read(slug: str | None) -> bool:
    return bool(slug) and (slug in {CURRENT, INDEX, COPYRIGHT} or slug.startswith(sa.YEAR_PREFIX))


def sidecar(path: Path) -> dict:
    return json.loads(Path(f"{path}.meta.json").read_text())


def real_snapshots() -> list[tuple[Path, dict]]:
    """Every pinned genuine snapshot with its sidecar, by file name."""
    return [
        (REAL_RAW / name, json.loads((REAL_RAW / f"{name}.meta.json").read_text()))
        for name in sorted(PINNED_SNAPSHOTS)
    ]


def newest_real() -> dict[str, Path]:
    """The newest pinned snapshot of each page the collector reads, by page slug."""
    newest: dict[str, tuple[tuple[str, str], Path]] = {}
    for path, meta in real_snapshots():
        slug = meta.get("page_slug")
        if not is_read(slug):
            continue
        key = (meta["fetched_at"], path.name)
        if slug not in newest or key > newest[slug][0]:
            newest[slug] = (key, path)
    return {slug: path for slug, (_, path) in newest.items()}


def real_html(slug: str) -> str:
    return newest_real()[slug].read_text(encoding="utf-8", errors="replace")


def url_for(slug: str) -> str:
    return {
        CURRENT: sa.CURRENT_URL,
        INDEX: sa.HISTORICAL_INDEX_URL,
        COPYRIGHT: sa.COPYRIGHT_URL,
    }.get(slug, f"https://{sa.HOST}/{slug}")


def as_fetched(
    url: str, content: bytes | str, *, fetched_at: str = NEW_FETCHED_AT, meta: dict | None = None
) -> common.Fetched:
    """A page as fetch() returns it. `meta` (a committed sidecar) supplies the response fields."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    meta = meta or {}
    return common.Fetched(
        url=url,
        final_url=meta.get("final_url") or url,
        status=meta.get("status", 200),
        content=data,
        content_type=meta.get("content_type", "text/html; charset=UTF-8"),
        last_modified=meta.get("last_modified"),
        etag=meta.get("etag"),
        fetched_at=fetched_at,
    )


def genuine_pages(*, committed_fetched_at: bool = False) -> dict[str, common.Fetched]:
    """The newest committed copy of every page, served at its own address, and a sitemap.xml
    that lists every year page (2022 is listed by the sitemap only)."""
    pages: dict[str, common.Fetched] = {}
    for path in newest_real().values():
        meta = sidecar(path)
        when = meta["fetched_at"] if committed_fetched_at else NEW_FETCHED_AT
        pages[meta["url"]] = as_fetched(meta["url"], path.read_bytes(), fetched_at=when, meta=meta)
    locs = "".join(
        f"<url><loc>{url_for(slug)}</loc></url>"
        for slug in sorted(newest_real())
        if slug.startswith(sa.YEAR_PREFIX)
    )
    pages[sa.SITEMAP_URL] = as_fetched(sa.SITEMAP_URL, f"<urlset>{locs}</urlset>")
    return pages


def serve(monkeypatch, pages: dict[str, common.Fetched]) -> list[str]:
    """Answer fetch() from `pages`; any other address fails like a refused connection."""
    asked: list[str] = []

    def fake_fetch(url: str, **kwargs) -> common.Fetched:
        asked.append(url)
        if url in pages:
            return pages[url]
        raise httpx.ConnectError(f"not served in this test: {url}")

    monkeypatch.setattr(sa, "fetch", fake_fetch)
    return asked


def _no_network(url: str, **kwargs):
    raise AssertionError(f"network access in a test: {url}")


def http_error(url: str, status: int) -> httpx.HTTPStatusError:
    """The error fetch() raises for an HTTP status. Its own text holds the address."""
    response = httpx.Response(status, request=httpx.Request("GET", url))
    with pytest.raises(httpx.HTTPStatusError) as raised:
        response.raise_for_status()
    return raised.value


def robots_error(url: str) -> common.RobotsDisallowed:
    """The error fetch() raises when robots.txt disallows the address. Its text holds it too."""
    return common.RobotsDisallowed(f"robots.txt disallows {url} for {common.AGENT_TOKEN}")


# Words from the errors' own text. None may reach a log line or a provenance note: an error's
# text holds the address asked for, and an address can name a person.
ERROR_TEXT = (
    "Client error",
    "Server error",
    "for url",
    "For more information",
    "robots.txt disallows",
    "timed out",
    "connection attempts failed",
)


def serve_failing(
    monkeypatch, pages: dict[str, common.Fetched], errors: dict[str, Exception]
) -> list[tuple[str, dict]]:
    """Answer fetch() from `pages`, and raise `errors[url]` for an address that fails. Returns the
    calls made, in order, as (address, keyword arguments). No other address may be asked for."""
    calls: list[tuple[str, dict]] = []

    def fake_fetch(url: str, **kwargs) -> common.Fetched:
        calls.append((url, kwargs))
        if url in errors:
            raise errors[url]
        return pages[url]

    monkeypatch.setattr(sa, "fetch", fake_fetch)
    return calls


def sitemap_with(*extra_slugs: str) -> common.Fetched:
    """sitemap.xml listing every committed year page and the year pages `extra_slugs`."""
    slugs = {slug for slug in newest_real() if slug.startswith(sa.YEAR_PREFIX)} | set(extra_slugs)
    locs = "".join(f"<url><loc>{url_for(slug)}</loc></url>" for slug in sorted(slugs))
    return as_fetched(sa.SITEMAP_URL, f"<urlset>{locs}</urlset>")


def index_linking(slug: str) -> str:
    """The newest committed index with one more link, to the year page `slug`, written as ESB
    writes them: a /node address with the year in the link text."""
    soup = BeautifulSoup(real_html(INDEX), "lxml")
    first = next(
        a
        for a in sa.largest_body(soup).find_all("a", href=True)
        if "Historical compliance action:" in a.get_text(" ")
    )
    link = soup.new_tag("a", href="/node/999")
    link.string = f"Historical compliance action: {slug.removeprefix(sa.YEAR_PREFIX)}"
    paragraph = soup.new_tag("p")
    paragraph.append(link)
    first.parent.insert_before(paragraph)
    return str(soup)


def error_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def no_error_text(caplog, env) -> bool:
    """True when no word of an error's own text is in a log line or a provenance file."""
    written = "".join(p.read_text() for p in (env.prov, env.counts_prov) if p.exists())
    return not any(word in caplog.text or word in written for word in ERROR_TEXT)


def plant_outputs(env) -> dict[str, bytes]:
    """Outputs of an earlier run. A run that writes nothing must leave them exactly as they are."""
    env.processed.mkdir(parents=True)
    for path in (env.actions, env.counts, env.prov, env.counts_prov):
        path.write_bytes(f"written by an earlier run: {path.name}\n".encode())
    return listing(env.processed)


def put(src: Path, slug: str, content: bytes | str, *, stamp: str = NEW_STAMP, **extra) -> Path:
    """A snapshot already on disk, as the collector names it, with a later fetched_at."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    path = src / f"{stamp}-{slug}.html"
    path.write_bytes(data)
    meta = {
        "source": sa.SOURCE,
        "url": url_for(slug),
        "final_url": url_for(slug),
        "status": 200,
        "fetched_at": NEW_FETCHED_AT,
        "content_type": "text/html; charset=UTF-8",
        "last_modified": None,
        "etag": None,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "user_agent": common.USER_AGENT,
        "page_slug": slug,
        **extra,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return path


def copy_real(src: Path, keep=lambda path: True) -> None:
    for name in sorted(PINNED_FILES):
        path = REAL_RAW / name
        if keep(path):
            shutil.copy2(path, src / path.name)


def listing(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {p.name: p.read_bytes() for p in sorted(directory.iterdir())}


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def notes(path: Path) -> str:
    return json.loads(path.read_text())["notes"]


def keep_sections(html: str, keep: int) -> str:
    """The page with only the first `keep` h2 sections of its body: still a complete page."""
    soup = BeautifulSoup(html, "lxml")
    body = sa.largest_body(soup)
    seen = 0
    for child in list(body.children):
        if isinstance(child, Tag) and child.name == "h2":
            seen += 1
        if seen > keep:
            child.extract()
    return str(soup)


def with_canonical(html: str, href: str | None) -> str:
    """The page with its canonical link pointing at `href`, or without one when `href` is None."""
    soup = BeautifulSoup(html, "lxml")
    link = soup.find("link", rel="canonical")
    if href is None:
        link.decompose()
    else:
        link["href"] = href
    return str(soup)


def with_count_table(html: str, *, header: str | None = None, drop_rows: bool = False) -> str:
    """The current page with its summary table's first header cell renamed, or its rows dropped."""
    soup = BeautifulSoup(html, "lxml")
    table = next(t for t in soup.find_all("table") if sa.count_table_heads(t))
    if header is not None:
        table.find("tr").find(["th", "td"]).string = header
    if drop_rows:
        for tr in table.find_all("tr")[1:]:
            tr.decompose()
    return str(soup)


def judge(slug: str, html: str) -> tuple[str | None, int | None]:
    return sa.judge_page(slug, html)


def shrunk_copy(slug: str) -> tuple[str, int, int]:
    """(a complete copy of the newest page `slug` keeping about a quarter of its sections, its
    action entries, the entries of the full page): below the shrink floor."""
    html = real_html(slug)
    full = judge(slug, html)[1]
    short = keep_sections(html, full // 4)
    reason, rows = judge(slug, short)
    assert reason is None and 0 < rows < full * common.SHRINK_FLOOR
    return short, rows, full


def without_last_entries(slug: str, n: int) -> tuple[str, int]:
    """(a complete copy of the newest page `slug` without its last `n` action entries, the entries
    left): the page after ESB moves those actions to another page. Above the shrink floor."""
    html = real_html(slug)
    full = judge(slug, html)[1]
    body = sa.largest_body(BeautifulSoup(html, "lxml"))
    sections = sum(1 for child in body.children if isinstance(child, Tag) and child.name == "h2")
    shorter = keep_sections(html, sections - n)
    reason, rows = judge(slug, shorter)
    assert reason is None and rows == full - n and common.shrink_problem(rows, full) is None
    return shorter, rows


def _newest_without_judging(candidates, problem=None, **kwargs):
    """The selection rule from before the checks existed: the newest candidate, unjudged."""
    return candidates[-1] if candidates else None


def _reset_names() -> None:
    common.reset_run_names()
    common.set_person_names(None)
    common.reset_withheld_names()
    common.reset_skipped_snapshots()


def no_name_tables(mp, root: Path) -> None:
    """Point the tables the name rule reads (scrapers.profile_providers reads the National
    Registers and ABN tables from data/processed) at `root`, which holds none. No test then reads
    data/processed, and no result depends on whether those tables have been built or on what they
    hold today. The loaded copy common keeps is put back when `mp` is undone."""
    for name in ("PROVIDERS_CSV", "SERVICES_CSV", "PROVIDER_ABN_CSV"):
        table = getattr(profile_providers, name).name
        mp.setattr(profile_providers, name, root / "data" / "processed" / table)
    mp.setattr(common, "_LOADED_CONTEXT", None)


@pytest.fixture(scope="module", autouse=True)
def _name_tables_out_of_reach(tmp_path_factory):
    """Every test in this module, and the reference fixture: main() applies the name rule. An
    autouse fixture is set up before the other fixtures of its scope, so before `reference`."""
    with pytest.MonkeyPatch.context() as mp:
        no_name_tables(mp, tmp_path_factory.mktemp("sa-no-name-tables"))
        yield


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    """Expected outputs, built here and never read from data/processed: a standalone
    sa.main(["--skip-fetch"]) over the pinned snapshots, selecting the newest of each page
    without judging it. Built once per module, before any test sets name state."""
    root = tmp_path_factory.mktemp("sa-reference")
    raw = root / "data" / "raw"
    src = raw / sa.SOURCE
    src.mkdir(parents=True)
    for name in sorted(PINNED_FILES):
        shutil.copy2(REAL_RAW / name, src / name)
    processed = root / "data" / "processed"
    _reset_names()
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(sa, "PROJECT_ROOT", root)
            mp.setattr(sa, "RAW_DIR", raw)
            mp.setattr(sa, "PROCESSED_DIR", processed)
            mp.setattr(common, "PROJECT_ROOT", root)
            mp.setattr(common, "RAW_DIR", raw)
            mp.setattr(common, "PROCESSED_DIR", processed)
            mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
            mp.setattr(sa, "fetch", _no_network)
            mp.setattr(common, "newest_usable", _newest_without_judging)
            if hasattr(sa, "newest_usable"):
                mp.setattr(sa, "newest_usable", _newest_without_judging)
            assert sa.main(["--skip-fetch"]) == 0
            actions = processed / f"{sa.ACTIONS_NAME}.csv"
            counts = processed / f"{sa.COUNTS_NAME}.csv"
            prov = json.loads((processed / f"{sa.ACTIONS_NAME}.provenance.json").read_text())
            rows = csv_rows(actions)
            result = SimpleNamespace(
                actions_bytes=actions.read_bytes(),
                counts_bytes=counts.read_bytes(),
                rows=rows,
                row_count=len(rows),
                per_snapshot={},
                raw_inputs=prov["raw_inputs"],
                notes=prov["notes"],
            )
            for row in rows:
                key = row["source_snapshot"]
                result.per_snapshot[key] = result.per_snapshot.get(key, 0) + 1
    finally:
        _reset_names()
    return result


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point the collector at tmp_path for raw snapshots, processed outputs and the marker."""
    raw = tmp_path / "data" / "raw"
    src = raw / sa.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(sa, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sa, "RAW_DIR", raw)
    monkeypatch.setattr(sa, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "RAW_DIR", raw)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(sa, "utc_stamp", lambda dt=None: NEW_STAMP)
    monkeypatch.setattr(sa, "fetch", _no_network)
    waits: list[float] = []
    monkeypatch.setattr(sa, "_sleep", waits.append)  # the waits before retries, not slept
    common.reset_skipped_snapshots()
    yield SimpleNamespace(
        src=src,
        processed=processed,
        actions=processed / f"{sa.ACTIONS_NAME}.csv",
        counts=processed / f"{sa.COUNTS_NAME}.csv",
        prov=processed / f"{sa.ACTIONS_NAME}.provenance.json",
        counts_prov=processed / f"{sa.COUNTS_NAME}.provenance.json",
        waits=waits,
    )
    common.reset_skipped_snapshots()


# --- the validity check on the genuine pages ------------------------------------------------


def test_every_genuine_snapshot_on_disk_passes_the_validity_check():
    before = {n: (REAL_RAW / n).stat().st_size for n in PINNED_SNAPSHOTS}
    checked = 0
    for path, meta in real_snapshots():
        html = path.read_text(encoding="utf-8", errors="replace")
        slug = meta.get("page_slug")
        if slug is None:
            # 2026-10-29T0817Z.html: a browser fetch of the current page, saved without a slug,
            # so never a candidate. It still passes as the current page.
            assert meta["url"] == sa.CURRENT_URL
            assert sa.page_problem(CURRENT, html) is None, path.name
            continue
        if slug.isdigit():
            # /node/NNN pages saved on 2026-10-29: pages for PDF files, never read.
            assert sa.canonical_slug(html) is None and not sa.is_read_page(slug), path.name
            continue
        assert sa.is_read_page(slug), path.name
        reason, rows = judge(slug, html)
        assert reason is None, (path.name, reason)
        if slug.startswith(sa.YEAR_PREFIX):
            assert rows and rows > 0, path.name
        checked += 1
    assert checked >= 28  # 14 pages on 2026-10-29 and 2026-12-09 each
    # Judging is pure: nothing written, and no withheld name noted in memory.
    assert {n: (REAL_RAW / n).stat().st_size for n in PINNED_SNAPSHOTS} == before
    assert common.run_person_names() is None


def test_the_entries_counted_are_the_rows_the_parser_wrote(reference):
    # The shrink guard compares action entries; they are exactly the rows of the reference CSV.
    written = reference.per_snapshot
    for slug, path in newest_real().items():
        reason, rows = judge(slug, path.read_text(encoding="utf-8", errors="replace"))
        assert reason is None
        if sa.is_register_page(slug):
            assert rows == written.get(f"data/raw/{sa.SOURCE}/{path.name}", 0), slug
        else:
            assert rows is None, slug  # the index and the copyright page have no rows
    assert sum(written.values()) == reference.row_count


def test_reasons_tell_a_page_that_is_not_the_register_from_one_the_parser_cannot_read():
    current, index = real_html(CURRENT), real_html(INDEX)
    copyright_html, y2019, y2022_23 = real_html(COPYRIGHT), real_html(Y2019), real_html(Y2022_23)

    # Not the page asked for.
    assert sa.page_problem(CURRENT, BOT_PAGE) == sa.NOT_REGISTER_PAGE
    assert sa.page_problem(Y2021, BOT_PAGE) == sa.NOT_REGISTER_PAGE
    assert sa.page_problem(Y2020, y2019) == sa.OTHER_PAGE  # 2019 served at the 2020 address
    assert sa.page_problem(Y2021, index) == sa.OTHER_PAGE  # a year address redirected to the index
    assert sa.page_problem(CURRENT, copyright_html) == sa.OTHER_PAGE
    assert sa.page_problem(INDEX, y2022_23) == sa.OTHER_PAGE  # same heading, other canonical link
    # The page asked for, but cut short or not readable.
    assert sa.page_problem(CURRENT, current[: int(len(current) * 0.6)]) == sa.CUT_SHORT
    assert sa.page_problem(Y2022_23, y2022_23[: int(len(y2022_23) * 0.4)]) == sa.CUT_SHORT
    assert sa.page_problem(Y2019, y2019.replace("field--name-body", "field--name-x")) == sa.NO_BODY
    h3 = y2019.replace("<h2", "<h3").replace("</h2>", "</h3>")  # a layout change
    assert sa.page_problem(Y2019, h3) == sa.NO_ACTIONS
    assert sa.page_problem(CURRENT, with_count_table(current, header="Kind")) == sa.NO_COUNT_TABLE
    assert sa.page_problem(CURRENT, with_count_table(current, drop_rows=True)) == sa.NO_COUNT_ROWS
    renamed = re.sub(r"(?i)historical compliance action:\s*(?=\d{4})", "Year ", index)
    assert sa.page_problem(INDEX, renamed) == sa.NO_YEAR_LINKS
    reworded = copyright_html.replace("All rights reserved", "Some rights kept")
    assert sa.page_problem(COPYRIGHT, reworded) == sa.NO_RIGHTS_WORDING
    # Every reason is a fixed phrase: the two kinds are told apart by their start.
    assert all(r.startswith("not the register page") for r in NOT_THE_REGISTER)
    assert all(r.startswith("register page ") for r in CANNOT_READ)


def test_a_genuine_page_varied_in_harmless_ways_still_passes():
    current, y2021, y2022_23 = real_html(CURRENT), real_html(Y2021), real_html(Y2022_23)
    # A trailing slash on the canonical link, a capital letter, or another parent path.
    for href in (
        f"{sa.CURRENT_URL}/",
        sa.CURRENT_URL.replace("current-compliance", "Current-Compliance"),
        f"https://{sa.HOST}/current-compliance-action",
    ):
        assert sa.page_problem(CURRENT, with_canonical(current, href)) is None, href
    # Re-serialised markup, and a comment after the closing tag.
    assert sa.page_problem(Y2021, str(BeautifulSoup(y2021, "lxml"))) is None
    assert sa.page_problem(Y2021, y2021 + "<!-- cache 2026-12-10 -->\n") is None
    # No canonical link at all: the page's own h1 or title names it.
    assert sa.page_problem(CURRENT, with_canonical(current, None)) is None
    assert sa.page_problem(Y2021, with_canonical(y2021, None)) is None
    assert sa.page_problem(Y2020, with_canonical(y2021, None)) == sa.NOT_REGISTER_PAGE
    # The 2022-23 page prints no year in its heading: without its canonical link it is refused.
    assert sa.page_problem(Y2022_23, with_canonical(y2022_23, None)) == sa.NOT_REGISTER_PAGE
    # The current page may list no action in force; its count table is still required.
    assert judge(CURRENT, keep_sections(current, 1)) == (None, 0)


def test_a_page_that_cannot_be_judged_is_refused_not_a_crash(env, monkeypatch):
    copy_real(env.src)

    def boom(slug, html):
        raise ValueError("unreadable")

    monkeypatch.setattr(sa, "judge_page", boom)
    assert sa.select_snapshot(CURRENT, sa.snapshots_by_page()[CURRENT]) is None
    reasons = {s["reason"] for s in common.skipped_snapshots()}
    assert reasons == {"could not be parsed (ValueError)"}


# --- fetch mode: a bad page is never written ------------------------------------------------


def test_a_non_register_page_is_not_written_and_the_last_good_snapshot_is_used(
    reference, env, monkeypatch, caplog
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, BOT_PAGE)
    serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before  # nothing archived: the bad page, nor the unchanged ones
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    kept = newest_real()[CURRENT].name
    extra = (
        f"Fetched pages refused and not archived: {CURRENT} fetched at {NEW_FETCHED_AT} "
        f"({sa.NOT_REGISTER_PAGE}), last good snapshot {kept} used."
    )
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    sha = hashlib.sha256(BOT_PAGE.encode()).hexdigest()[:12]
    assert errors == [
        f"{sa.SOURCE} {CURRENT}: fetched page refused, not archived: {sa.NOT_REGISTER_PAGE} "
        f"(HTTP 200, {len(BOT_PAGE.encode())} bytes, final_url {sa.CURRENT_URL}, sha256 {sha})"
    ]
    assert not any(text in caplog.text for text in BOT_TEXT)  # never page text


def test_a_year_address_serving_another_page_is_refused(env, reference, monkeypatch):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    for slug, served in ((Y2020, Y2019), (Y2021, INDEX)):  # another year; the index
        content = newest_real()[served].read_bytes()
        pages[url_for(slug)] = as_fetched(url_for(slug), content)
    serve(monkeypatch, pages)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    assert f"{Y2020} fetched at {NEW_FETCHED_AT} ({sa.OTHER_PAGE})" in notes(env.prov)
    assert f"{Y2021} fetched at {NEW_FETCHED_AT} ({sa.OTHER_PAGE})" in notes(env.prov)


def test_a_page_cut_short_is_refused_by_the_shrink_guard_and_accept_shrink_accepts_it(
    reference, env, monkeypatch
):
    copy_real(env.src)
    before = listing(env.src)
    # A complete page (closing tag and all) that lost most of its entries: 86 of 344 today.
    short, rows, full = shrunk_copy(Y2022_23)
    pages = genuine_pages()
    pages[url_for(Y2022_23)] = as_fetched(url_for(Y2022_23), short)
    serve(monkeypatch, pages)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    shrink = common.shrink_problem(rows, full)
    assert f"{Y2022_23} fetched at {NEW_FETCHED_AT} ({shrink})" in notes(env.prov)

    # After checking the live register: --accept-shrink archives it and marks the sidecar.
    common.reset_skipped_snapshots()
    assert sa.main(["--accept-shrink"]) == 0
    added = set(listing(env.src)) - set(before)
    accepted = env.src / f"{NEW_STAMP}-{Y2022_23}.html"
    assert added == {accepted.name, f"{accepted.name}.meta.json"}
    assert sidecar(accepted)["shrink_accepted"] is True
    assert accepted.read_text(encoding="utf-8") == short
    label = sa.period_label_for(Y2022_23)
    assert sum(r["period_label"] == label for r in csv_rows(env.actions)) == rows
    assert notes(env.prov) == sa.ACTIONS_NOTES

    # Later runs keep using the accepted copy: it is not skipped as a shrink.
    common.reset_skipped_snapshots()
    assert sa.main(["--skip-fetch"]) == 0
    assert sum(r["period_label"] == label for r in csv_rows(env.actions)) == rows
    assert common.skipped_snapshots() == []


def test_accept_shrink_never_admits_a_page_that_is_not_readable(env, reference, monkeypatch):
    copy_real(env.src)
    before = listing(env.src)
    y2022_23 = real_html(Y2022_23)
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, BOT_PAGE)
    pages[url_for(Y2022_23)] = as_fetched(url_for(Y2022_23), y2022_23[: len(y2022_23) // 3])
    serve(monkeypatch, pages)

    assert sa.main(["--accept-shrink"]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    assert f"({sa.NOT_REGISTER_PAGE})" in notes(env.prov)
    assert f"({sa.CUT_SHORT})" in notes(env.prov)


def test_a_refused_index_lists_the_year_pages_from_its_last_good_snapshot(
    env, reference, monkeypatch
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[sa.HISTORICAL_INDEX_URL] = as_fetched(sa.HISTORICAL_INDEX_URL, BOT_PAGE)
    del pages[sa.SITEMAP_URL]  # sitemap.xml unavailable too
    asked = serve(monkeypatch, pages)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD
    linked = sa.discover_historical(real_html(INDEX))
    assert len(linked) >= 10 and all(url in asked for url in linked)
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes


def test_a_refused_copyright_page_keeps_the_licence_note_of_its_last_good_copy(env, monkeypatch):
    copy_real(env.src)
    pages = genuine_pages()
    pages[sa.COPYRIGHT_URL] = as_fetched(sa.COPYRIGHT_URL, BOT_PAGE)
    changed = real_html(CURRENT) + "<!-- served again -->\n"  # new bytes, so archived
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, changed)
    serve(monkeypatch, pages)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD
    archived = env.src / f"{NEW_STAMP}-{CURRENT}.html"
    assert set(listing(env.src)) - PINNED_FILES == {
        archived.name,
        f"{archived.name}.meta.json",
    }
    note = sidecar(archived)["licence_note"]
    assert note == sa.licence_note_from(real_html(COPYRIGHT)) != sa.DEFAULT_LICENCE_NOTE
    assert "shrink_accepted" not in sidecar(archived)


def test_fetching_the_genuine_pages_gives_the_same_files_and_csv(env, reference, monkeypatch):
    # Fetch mode's checks (including the shrink comparison with the 2026-10-29 copies) change
    # nothing: served the newest committed pages as if fetched now, with only the older
    # snapshots on disk, the collector archives the same files and writes the committed outputs.
    newest = newest_real()
    names = {p.name for p in newest.values()} | {f"{p.name}.meta.json" for p in newest.values()}
    copy_real(env.src, keep=lambda p: p.name not in names)
    stamps = {sidecar(p)["url"]: p.name.removesuffix(f"-{slug}.html") for slug, p in newest.items()}
    asked = serve(monkeypatch, genuine_pages(committed_fetched_at=True))
    # Each page is archived just after it is fetched, under the stamp of its committed copy.
    monkeypatch.setattr(sa, "utc_stamp", lambda dt=None: stamps[asked[-1]])
    accepted = any(sidecar(p).get("shrink_accepted") for p in newest.values())

    assert sa.main(["--accept-shrink"] if accepted else []) == 0

    for path in newest.values():
        assert (env.src / path.name).read_bytes() == path.read_bytes(), path.name
        # Sidecars are compared as data, not bytes, and without the user agent: it holds the
        # project's contact address, which can change while the collector behaves the same.
        written, committed = sidecar(env.src / path.name), sidecar(path)
        assert written.pop("user_agent") and committed.pop("user_agent"), path.name
        assert written == committed, path.name
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES


# --- fetch mode: a page that cannot be fetched keeps its last good snapshot -------------------

PARSED_LAST_GOOD = "its last good copy was parsed"
NO_COPY_HELD = "no copy of it is held, so its actions are not in this output"
DEFAULT_LICENCE_USED = (
    "no usable copy of it is held, so any snapshot archived in this run carries the default "
    "licence note"
)
SITEMAP_LEFT = (
    "the year pages only it lists were not asked for: those held were parsed from their last "
    "good copies, and any other is not in this output"
)
NOT_ASKED = "not asked, the host did not answer"
Y2022 = f"{sa.YEAR_PREFIX}2022"  # listed by sitemap.xml only: the index links ten year pages


def not_fetched_note(slug: str, error: str, outcome: str = PARSED_LAST_GOOD) -> str:
    return f"Not fetched in this run: {slug} ({error}); {outcome}."


def not_fetched_error(slug: str, error: str, *, kept: bool = True) -> str:
    outcome = "its last good snapshot is kept" if kept else "no usable copy of it is held"
    return f"{sa.SOURCE} {slug}: page not fetched ({error}); {outcome}"


def sitemap_note(error: str) -> str:
    return not_fetched_note("sitemap.xml", error, SITEMAP_LEFT)


def sitemap_error(error: str) -> str:
    return (
        f"{sa.SOURCE} sitemap.xml: page not fetched ({error}); the year pages only it lists are "
        "not asked for"
    )


def retry_line(slug: str, error: str, attempt: int, retries: int) -> str:
    wait = 2.0 * 2 ** (attempt - 1)
    return (
        f"{sa.SOURCE} {slug}: fetch failed ({error}), retry {attempt} of {retries} in {wait:.0f}s"
    )


def retry_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "fetch failed" in r.getMessage()]


def is_year_url(url: str) -> bool:
    return sa.slug_for(url).startswith(sa.YEAR_PREFIX)


def test_a_new_year_page_that_cannot_be_fetched_is_named_and_the_run_exits_4(
    reference, env, monkeypatch, caplog
):
    # sitemap.xml lists a year page of which no copy is held, and the page answers 404.
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[sa.SITEMAP_URL] = sitemap_with(NEW_YEAR)
    url = url_for(NEW_YEAR)
    calls = serve_failing(monkeypatch, pages, {url: http_error(url, 404)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before  # nothing archived: no page came back
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    extra = not_fetched_note(NEW_YEAR, "HTTPStatusError", NO_COPY_HELD)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == [not_fetched_error(NEW_YEAR, "HTTPStatusError", kept=False)]
    assert url not in caplog.text and no_error_text(caplog, env)  # the slug and the class only
    # One retry, made by the collector (fetch itself is never asked to retry), after a wait.
    assert calls.count((url, {"retries": 0})) == 2 and env.waits == [sa.RETRY_WAIT_SECONDS]
    assert retry_lines(caplog) == [retry_line(NEW_YEAR, "HTTPStatusError", 1, sa.YEAR_RETRIES)]


def test_actions_moved_to_a_new_year_page_that_cannot_be_fetched_are_reported_missing(
    reference, env, monkeypatch, caplog
):
    # ESB starts a year page: the index links to it and the current page no longer lists five
    # actions. The new page answers 404, so those actions are in no snapshot. The run says so.
    copy_real(env.src)
    before = listing(env.src)
    current, entries = without_last_entries(CURRENT, 5)
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, current)
    pages[sa.HISTORICAL_INDEX_URL] = as_fetched(sa.HISTORICAL_INDEX_URL, index_linking(NEW_YEAR))
    url = url_for(NEW_YEAR)
    serve_failing(monkeypatch, pages, {url: http_error(url, 404)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    archived = {f"{NEW_STAMP}-{slug}.html" for slug in (CURRENT, INDEX)}  # both good pages
    assert set(listing(env.src)) - set(before) == archived | {f"{n}.meta.json" for n in archived}
    written = csv_rows(env.actions)
    assert len(written) == reference.row_count - 5
    assert sum(r["period_label"] == sa.period_label_for(CURRENT) for r in written) == entries
    extra = not_fetched_note(NEW_YEAR, "HTTPStatusError", NO_COPY_HELD)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == [not_fetched_error(NEW_YEAR, "HTTPStatusError", kept=False)]


def test_a_year_page_that_times_out_is_parsed_from_its_last_good_copy(
    reference, env, monkeypatch, caplog
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    url = url_for(Y2021)
    timeout = httpx.ReadTimeout("The read operation timed out")
    calls = serve_failing(monkeypatch, pages, {url: timeout})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes  # 2021 from its last good copy
    assert env.counts.read_bytes() == reference.counts_bytes
    assert json.loads(env.prov.read_text())["raw_inputs"] == reference.raw_inputs
    extra = not_fetched_note(Y2021, "ReadTimeout")
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == [not_fetched_error(Y2021, "ReadTimeout")]
    assert url not in caplog.text and no_error_text(caplog, env)
    # Every page is asked for, the pages after the one that timed out included, and the page that
    # timed out twice: a year page gets one retry. Each attempt is one fetch without retries.
    asked = [u for u, _ in calls]
    assert sorted(asked) == sorted([*pages, url]) and asked.count(url) == 2
    assert all(kwargs == {"retries": 0} for _, kwargs in calls)
    assert env.waits == [sa.RETRY_WAIT_SECONDS]


def test_when_every_year_page_fails_each_is_named_and_the_run_exits_4(
    reference, env, monkeypatch, caplog
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    year_urls = sorted(url for url in pages if is_year_url(url))
    kinds = (
        lambda url: http_error(url, 403),
        lambda url: http_error(url, 404),
        lambda url: http_error(url, 429),
        lambda url: http_error(url, 503),
        lambda url: httpx.ConnectTimeout("timed out"),
        lambda url: httpx.ConnectError("All connection attempts failed"),
        robots_error,
    )
    errors = {url: kinds[i % len(kinds)](url) for i, url in enumerate(year_urls)}
    calls = serve_failing(monkeypatch, pages, errors)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    asked = [url for url, _ in calls if url in errors]
    assert len(year_urls) == 11 and sorted(set(asked)) == year_urls  # each one asked for
    for url in year_urls:  # with one retry, unless robots.txt refused it
        assert asked.count(url) == (1 if isinstance(errors[url], common.RobotsDisallowed) else 2)
    # Two of the failures had no answer at all (a timeout, a lost connection): fewer than
    # NO_ANSWER_LIMIT, so no page was left unasked.
    assert sum(isinstance(e, httpx.TransportError) for e in errors.values()) < sa.NO_ANSWER_LIMIT
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes  # every year from its last copy
    assert env.counts.read_bytes() == reference.counts_bytes
    failures = [(sa.slug_for(url), type(errors[url]).__name__) for url in dict.fromkeys(asked)]
    assert {error for _, error in failures} == {
        "HTTPStatusError",
        "ConnectTimeout",
        "ConnectError",
        "RobotsDisallowed",
    }
    extra = " ".join(not_fetched_note(slug, error) for slug, error in failures)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == [not_fetched_error(slug, error) for slug, error in failures]
    assert no_error_text(caplog, env) and not any(url in caplog.text for url in year_urls)


FETCH_ERRORS = {
    "HTTPStatusError": lambda url: http_error(url, 403),
    "RobotsDisallowed": robots_error,
}


@pytest.mark.parametrize("error", sorted(FETCH_ERRORS))
@pytest.mark.parametrize("slug", [COPYRIGHT, CURRENT, INDEX])
def test_a_main_page_that_cannot_be_fetched_keeps_its_last_good_copy(
    reference, env, monkeypatch, caplog, slug, error
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    url = url_for(slug)
    calls = serve_failing(monkeypatch, pages, {url: FETCH_ERRORS[error](url)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD  # the run goes on: no traceback

    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    assert json.loads(env.prov.read_text())["raw_inputs"] == reference.raw_inputs
    extra = not_fetched_note(slug, error)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == [not_fetched_error(slug, error)]
    assert url not in caplog.text and no_error_text(caplog, env)
    # Every other page is still asked for. Without the index, the year pages are the ones its
    # last good copy links to (and the one only sitemap.xml lists). The page that failed is
    # retried twice after an HTTP error, never after a robots.txt refusal.
    retried = error == "HTTPStatusError"
    assert {u for u, _ in calls} == set(pages)
    assert [u for u, _ in calls].count(url) == (3 if retried else 1)
    assert len(calls) == len(pages) + (2 if retried else 0)
    assert env.waits == ([2.0, 4.0] if retried else [])


def test_an_index_that_cannot_be_fetched_lists_the_year_pages_from_its_last_good_copy(
    reference, env, monkeypatch, caplog
):
    # sitemap.xml is unavailable too, so every year page asked for comes from the index's last
    # good copy. The 2022 page, which only sitemap.xml lists, is parsed from its snapshot, and
    # the notes say why it was not asked for.
    copy_real(env.src)
    before = listing(env.src)
    errors = {
        sa.HISTORICAL_INDEX_URL: http_error(sa.HISTORICAL_INDEX_URL, 403),
        sa.SITEMAP_URL: http_error(sa.SITEMAP_URL, 404),
    }
    calls = serve_failing(monkeypatch, genuine_pages(), errors)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    linked = sa.discover_historical(real_html(INDEX))
    year_calls = [url for url, _ in calls if is_year_url(url)]
    assert len(linked) >= 10 and sorted(year_calls) == sorted(linked)
    assert url_for(Y2022) not in year_calls
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    extra = f"{not_fetched_note(INDEX, 'HTTPStatusError')} {sitemap_note('HTTPStatusError')}"
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert error_lines(caplog) == [
        not_fetched_error(INDEX, "HTTPStatusError"),
        sitemap_error("HTTPStatusError"),
    ]
    assert no_error_text(caplog, env)


@pytest.mark.parametrize("held", [True, False], ids=["copy held", "no copy held"])
def test_the_licence_note_when_the_copyright_page_cannot_be_fetched(env, monkeypatch, held):
    # The note recorded in new sidecars comes from the last good copy of the copyright page, or
    # is the default when none is held. The page holds no actions, so the run goes on either way.
    copy_real(env.src, keep=lambda p: held or f"-{COPYRIGHT}.html" not in p.name)
    pages = genuine_pages()
    changed = real_html(CURRENT) + "<!-- served again -->\n"  # new bytes, so archived
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, changed)
    serve_failing(monkeypatch, pages, {sa.COPYRIGHT_URL: http_error(sa.COPYRIGHT_URL, 403)})

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    note = sidecar(env.src / f"{NEW_STAMP}-{CURRENT}.html")["licence_note"]
    if held:
        assert note == sa.licence_note_from(real_html(COPYRIGHT)) != sa.DEFAULT_LICENCE_NOTE
    else:
        assert note == sa.DEFAULT_LICENCE_NOTE
    outcome = PARSED_LAST_GOOD if held else DEFAULT_LICENCE_USED
    extra = not_fetched_note(COPYRIGHT, "HTTPStatusError", outcome)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"


# --- fetch mode: sitemap.xml, the only list of some year pages ---------------------------------

SITEMAP_FAILURES = {
    "503": lambda url: http_error(url, 503),
    "timeout": lambda url: httpx.ConnectTimeout("timed out"),
    "robots.txt": robots_error,
}


@pytest.mark.parametrize("failure", sorted(SITEMAP_FAILURES))
def test_a_sitemap_that_cannot_be_fetched_is_named_and_the_run_exits_4(
    reference, env, monkeypatch, caplog, failure
):
    # The index links ten year pages; 2022 is listed by sitemap.xml only. Without sitemap.xml
    # the 2022 page is not asked for: its last good copy is parsed, and the run says so.
    copy_real(env.src)
    before = listing(env.src)
    error = SITEMAP_FAILURES[failure](sa.SITEMAP_URL)
    calls = serve_failing(monkeypatch, genuine_pages(), {sa.SITEMAP_URL: error})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    asked = [url for url, _ in calls]
    assert url_for(Y2022) not in asked and url_for(Y2021) in asked
    robots = isinstance(error, common.RobotsDisallowed)
    assert asked.count(sa.SITEMAP_URL) == (1 if robots else 2)  # one retry, as for a year page
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes  # 2022 from its last good copy
    assert env.counts.read_bytes() == reference.counts_bytes
    name = type(error).__name__
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {sitemap_note(name)}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {sitemap_note(name)}"
    assert error_lines(caplog) == [sitemap_error(name)]
    assert sa.SITEMAP_URL not in caplog.text and no_error_text(caplog, env)


def test_actions_moved_to_a_page_only_sitemap_xml_lists_are_reported_when_it_fails(
    reference, env, monkeypatch, caplog
):
    # ESB starts a year page that only sitemap.xml lists, as it did for 2022, and moves five
    # actions there from the current page; that week sitemap.xml times out. Those actions are in
    # no snapshot: the run writes the rows it has, says what it could not ask for, and exits 4.
    copy_real(env.src)
    current, _ = without_last_entries(CURRENT, 5)
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, current)
    serve_failing(monkeypatch, pages, {sa.SITEMAP_URL: httpx.ConnectTimeout("timed out")})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert len(csv_rows(env.actions)) == reference.row_count - 5
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {sitemap_note('ConnectTimeout')}"
    assert error_lines(caplog) == [sitemap_error("ConnectTimeout")]


def test_a_sitemap_that_lists_no_year_page_is_refused_and_the_run_exits_4(
    reference, env, monkeypatch, caplog
):
    # A bot check or an error page served for sitemap.xml with HTTP 200 lists no year page.
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[sa.SITEMAP_URL] = as_fetched(sa.SITEMAP_URL, BOT_PAGE)
    asked = serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert url_for(Y2022) not in asked and asked.count(sa.SITEMAP_URL) == 1
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    extra = (
        f"Fetched pages refused and not archived: sitemap.xml fetched at {NEW_FETCHED_AT} "
        f"(lists no year page), {SITEMAP_LEFT}."
    )
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    sha = hashlib.sha256(BOT_PAGE.encode()).hexdigest()[:12]
    assert error_lines(caplog) == [
        f"{sa.SOURCE} sitemap.xml: fetched page refused, not archived: lists no year page "
        f"(HTTP 200, {len(BOT_PAGE.encode())} bytes, final_url {sa.SITEMAP_URL}, sha256 {sha})"
    ]
    assert not any(text in caplog.text for text in BOT_TEXT)


ODD = f"{sa.YEAR_PREFIX}notice-to-jane-example"  # like a year page, but no year label


def test_an_address_like_a_year_page_but_with_no_year_label_is_not_asked_for(
    reference, env, monkeypatch, caplog
):
    # Text after the year prefix could be anything, a person's name included: such an address
    # is never asked for, archived, or named by its slug in a log line or note. It may still be
    # a year page ESB named some other way, so the run says how many there were and exits 4.
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    pages[sa.SITEMAP_URL] = sitemap_with(ODD)
    asked = serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert url_for(ODD) not in asked
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    extra = (
        "Not asked for in this run: 1 linked address(es) like a year page but with no year label "
        "(named in the run log, through the URL rule); any actions there are not in this output."
    )
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert error_lines(caplog) == []
    # The slug is only ever logged inside its address, which the URL rule checks.
    lines = [r.getMessage() for r in caplog.records]
    assert not any(ODD in line.replace(url_for(ODD), "") for line in lines)


def test_a_snapshot_under_a_slug_with_no_year_label_is_not_read(env, reference):
    copy_real(env.src)
    put(env.src, ODD, real_html(Y2021).replace(Y2021, ODD))
    assert not sa.is_read_page(ODD) and sa.is_read_page(Y2022_23) and sa.is_read_page(NEW_YEAR)
    assert sa.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES


# --- fetch mode: retries, and a host that does not answer -------------------------------------


def real_fetch(monkeypatch, answer) -> list[str]:
    """Let the collector use common.fetch itself, with httpx answering through `answer(url)` and
    robots.txt and the delay between requests out of the way. Returns the addresses httpx was
    asked for, one per attempt."""
    attempts: list[str] = []

    def fake_get(url, **kwargs):
        attempts.append(url)
        return answer(url)

    monkeypatch.setattr(common, "robots_allows", lambda url, user_agent=None: True)
    monkeypatch.setattr(common, "_respect_rate_limit", lambda url: None)
    monkeypatch.setattr(common.httpx, "get", fake_get)
    monkeypatch.setattr(sa, "fetch", common.fetch)
    return attempts


def test_with_the_real_fetch_a_failed_page_is_logged_by_slug_and_class_only(
    reference, env, monkeypatch, caplog
):
    # common.fetch logs its own retries with the error's text, which holds the address asked
    # for. The collector asks fetch for one attempt at a time and retries itself, so no line
    # about a failed page holds more than its slug and the class of the error.
    copy_real(env.src)
    pages = genuine_pages()
    pages[sa.SITEMAP_URL] = sitemap_with(NEW_YEAR)
    missing = url_for(NEW_YEAR)

    def answer(url: str) -> httpx.Response:
        request = httpx.Request("GET", url)
        if url == missing:
            return httpx.Response(404, request=request)
        page = pages[url]
        headers = {"content-type": page.content_type}
        return httpx.Response(200, content=page.content, headers=headers, request=request)

    attempts = real_fetch(monkeypatch, answer)
    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert attempts.count(missing) == 2 and len(attempts) == len(pages) + 2
    assert retry_lines(caplog) == [retry_line(NEW_YEAR, "HTTPStatusError", 1, 1)]
    assert error_lines(caplog) == [not_fetched_error(NEW_YEAR, "HTTPStatusError", kept=False)]
    assert missing not in caplog.text and no_error_text(caplog, env)
    assert env.actions.read_bytes() == reference.actions_bytes
    extra = not_fetched_note(NEW_YEAR, "HTTPStatusError", NO_COPY_HELD)
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"


def test_a_page_that_answers_on_its_retry_is_used_and_the_run_exits_0(
    reference, env, monkeypatch, caplog
):
    copy_real(env.src)
    pages = genuine_pages()
    flaky = {sa.CURRENT_URL: 2, url_for(Y2021): 1}  # attempts that fail before one answers
    calls: list[str] = []

    def fake_fetch(url: str, **kwargs) -> common.Fetched:
        assert kwargs == {"retries": 0}
        calls.append(url)
        if flaky.get(url, 0) >= calls.count(url):
            raise httpx.ReadTimeout("timed out")
        return pages[url]

    monkeypatch.setattr(sa, "fetch", fake_fetch)
    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == 0

    assert calls.count(sa.CURRENT_URL) == 3 and calls.count(url_for(Y2021)) == 2
    assert env.waits == [2.0, 4.0, 2.0]
    assert retry_lines(caplog) == [
        retry_line(CURRENT, "ReadTimeout", 1, 2),
        retry_line(CURRENT, "ReadTimeout", 2, 2),
        retry_line(Y2021, "ReadTimeout", 1, 1),
    ]
    assert error_lines(caplog) == []
    assert env.actions.read_bytes() == reference.actions_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES


def test_once_three_pages_have_had_no_answer_the_pages_left_are_not_asked_for(
    reference, env, monkeypatch, caplog
):
    # robots.txt answers but every page times out. Asking all fifteen (two or three attempts
    # each, each waiting up to a minute) would take about half an hour, past the weekly job's
    # limit for this register. After the copyright page, the current page and the index, nothing
    # more is asked for: nine attempts in all, and every page is named.
    copy_real(env.src)
    before = listing(env.src)
    main_urls = [sa.COPYRIGHT_URL, sa.CURRENT_URL, sa.HISTORICAL_INDEX_URL]
    timeouts = {url: httpx.ConnectTimeout("timed out") for url in main_urls}
    calls = serve_failing(monkeypatch, genuine_pages(), timeouts)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert [url for url, _ in calls] == [url for url in main_urls for _ in range(3)]
    assert env.waits == [2.0, 4.0] * 3
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes  # every page from its last copy
    assert env.counts.read_bytes() == reference.counts_bytes
    linked = [sa.slug_for(url) for url in sa.discover_historical(real_html(INDEX))]
    assert len(linked) == 10 and Y2022 not in linked
    noted = [not_fetched_note(slug, "ConnectTimeout") for slug in (COPYRIGHT, CURRENT, INDEX)]
    noted += [sitemap_note(NOT_ASKED)] + [not_fetched_note(slug, NOT_ASKED) for slug in linked]
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {' '.join(noted)}"
    logged = [not_fetched_error(slug, "ConnectTimeout") for slug in (COPYRIGHT, CURRENT, INDEX)]
    logged += [sitemap_error(NOT_ASKED)] + [not_fetched_error(slug, NOT_ASKED) for slug in linked]
    assert error_lines(caplog) == logged
    assert no_error_text(caplog, env)


def test_year_pages_that_have_no_answer_stop_the_asking_too(reference, env, monkeypatch, caplog):
    copy_real(env.src)
    pages = genuine_pages()
    order = [
        sa.slug_for(url)
        for url in sa.discover_historical(real_html(INDEX), pages[sa.SITEMAP_URL].text)
    ]
    silent, left = order[:3], order[3:]
    timeouts = {url_for(slug): httpx.ReadTimeout("timed out") for slug in silent}
    calls = serve_failing(monkeypatch, pages, timeouts)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    asked = [url for url, _ in calls]
    assert all(asked.count(url_for(slug)) == 2 for slug in silent)
    assert not any(url_for(slug) in asked for slug in left) and len(left) == 8
    assert env.actions.read_bytes() == reference.actions_bytes
    noted = [not_fetched_note(slug, "ReadTimeout") for slug in silent]
    noted += [not_fetched_note(slug, NOT_ASKED) for slug in left]
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {' '.join(noted)}"


# --- fetch mode: what is archived ------------------------------------------------------------


def test_a_page_that_goes_back_to_an_earlier_version_is_archived_and_parsed(
    env, monkeypatch, caplog
):
    # The current page served as its 2026-10-29 copy again: those bytes are held, but they are
    # not those of its last good copy (2026-12-09), so it is archived again and the output shows
    # what the register serves.
    copy_real(env.src)
    before = listing(env.src)
    earlier = REAL_RAW / "2026-10-29T0819Z-current-compliance-action.html"
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, earlier.read_bytes())
    serve(monkeypatch, pages)

    assert sa.main([]) == 0

    archived = env.src / f"{NEW_STAMP}-{CURRENT}.html"
    assert set(listing(env.src)) - set(before) == {archived.name, f"{archived.name}.meta.json"}
    assert archived.read_bytes() == earlier.read_bytes()
    entries = judge(CURRENT, earlier.read_text(encoding="utf-8"))[1]
    assert entries != judge(CURRENT, real_html(CURRENT))[1]
    label = sa.period_label_for(CURRENT)
    assert sum(r["period_label"] == label for r in csv_rows(env.actions)) == entries
    assert notes(env.prov) == sa.ACTIONS_NOTES


def test_a_run_cut_short_while_archiving_leaves_nothing_that_is_read(reference, env, monkeypatch):
    # The sidecar is written first and each file whole. A run that stops between the two leaves
    # a sidecar without its page: not a snapshot, and its name is not used again.
    copy_real(env.src)
    pages = genuine_pages()
    changed = real_html(CURRENT) + "<!-- served again -->\n"
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, changed)
    serve(monkeypatch, pages)

    def disk_full(path, data):
        raise OSError("no space left on device")

    monkeypatch.setattr(sa, "atomic_write_bytes", disk_full)
    with pytest.raises(OSError):
        sa.main([])
    orphan = env.src / f"{NEW_STAMP}-{CURRENT}.html.meta.json"
    assert set(listing(env.src)) - PINNED_FILES == {orphan.name}
    assert sa.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES

    common.reset_skipped_snapshots()
    monkeypatch.setattr(sa, "atomic_write_bytes", common.atomic_write_bytes)
    kept = orphan.read_bytes()
    assert sa.main([]) == 0
    added = sorted(set(listing(env.src)) - PINNED_FILES - {orphan.name})
    assert len(added) == 2 and added[0].endswith(f"-{CURRENT}.html")
    assert (env.src / added[0]).read_text(encoding="utf-8") == changed
    assert orphan.read_bytes() == kept  # never written over


# --- --skip-fetch: a bad file already on disk is skipped --------------------------------------


def test_a_bad_file_on_disk_is_skipped_by_skip_fetch_with_a_provenance_note(env, reference, caplog):
    copy_real(env.src)
    bad = put(env.src, CURRENT, BOT_PAGE)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(["--skip-fetch"]) == 0

    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    extra = f"Snapshots skipped as unusable: {bad.name} ({sa.NOT_REGISTER_PAGE})."
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert notes(env.counts_prov) == f"{sa.COUNTS_NOTES} {extra}"
    assert common.skipped_snapshots() == [
        {"source": sa.SOURCE, "unit": CURRENT, "file": bad.name, "reason": sa.NOT_REGISTER_PAGE}
    ]
    assert f"skipping unusable snapshot {bad.name}" in caplog.text
    assert not any(text in caplog.text for text in BOT_TEXT)
    assert bad.exists()  # raw files are immutable: skipped, never removed


def test_a_cut_short_or_shrunk_file_on_disk_is_skipped_unless_its_shrink_was_accepted(
    env, reference
):
    copy_real(env.src)
    current = real_html(CURRENT)
    cut = put(env.src, CURRENT, current[: int(len(current) * 0.4)])  # no closing html tag
    short, rows, full = shrunk_copy(Y2022_23)
    shrunk = put(env.src, Y2022_23, short)
    assert sa.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions_bytes
    reasons = {s["file"]: s["reason"] for s in common.skipped_snapshots()}
    assert reasons == {cut.name: sa.CUT_SHORT, shrunk.name: common.shrink_problem(rows, full)}

    # The same smaller copy archived with --accept-shrink is used.
    common.reset_skipped_snapshots()
    meta = sidecar(shrunk)
    meta["shrink_accepted"] = True
    Path(f"{shrunk}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    assert sa.main(["--skip-fetch"]) == 0
    label = sa.period_label_for(Y2022_23)
    assert sum(r["period_label"] == label for r in csv_rows(env.actions)) == rows
    assert [s["file"] for s in common.skipped_snapshots()] == [cut.name]


def test_reparse_offline_keeps_going_past_a_bad_file_on_disk(env, reference, monkeypatch):
    # reparse_offline runs main(["--skip-fetch"]) with write_processed and write_counts held back,
    # and stops every register on a non-zero exit (reparse_offline._run_parser). Done the same way
    # here, so that nothing is written.
    copy_real(env.src)
    bad = put(env.src, Y2021, BOT_PAGE)
    held: list[tuple[str, tuple, dict]] = []
    for name in ("write_processed", "write_counts"):
        monkeypatch.setattr(sa, name, lambda *a, _n=name, **k: held.append((_n, a, k)))

    assert sa.main(["--skip-fetch"]) == 0

    assert not env.processed.exists()
    assert [name for name, _, _ in held] == ["write_processed", "write_counts"]
    (_, actions_args, actions_kwargs), (_, _, counts_kwargs) = held
    assert len(actions_args[1]) == reference.row_count
    extra = f"Snapshots skipped as unusable: {bad.name} ({sa.NOT_REGISTER_PAGE})."
    assert actions_kwargs["notes"] == f"{sa.ACTIONS_NOTES} {extra}"
    assert counts_kwargs["extra_notes"] == extra


def damage_sidecar(page: Path, damage: str) -> None:
    """A sidecar cut short (as by a run stopped while writing it) or missing."""
    meta = Path(f"{page}.meta.json")
    if damage == "cut short":
        meta.write_text(meta.read_text()[:40])
    else:
        meta.unlink()


SIDECAR_DAMAGE = pytest.mark.parametrize("damage", ["cut short", "missing"])


@SIDECAR_DAMAGE
def test_a_newer_snapshot_with_a_damaged_sidecar_is_skipped_and_named(
    env, reference, caplog, damage
):
    copy_real(env.src)
    page = put(env.src, Y2021, real_html(Y2021) + "<!-- a later copy -->\n")
    damage_sidecar(page, damage)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(["--skip-fetch"]) == 0

    assert env.actions.read_bytes() == reference.actions_bytes  # 2021 from its last good copy
    extra = f"Snapshots skipped as unusable: {page.name} ({sa.SIDECAR_UNREADABLE})."
    assert notes(env.prov) == f"{sa.ACTIONS_NOTES} {extra}"
    assert f"skipping unusable snapshot {page.name}: {sa.SIDECAR_UNREADABLE}" in caplog.text


@pytest.mark.parametrize("slug", [COPYRIGHT, INDEX])
def test_a_page_without_actions_whose_only_snapshot_is_bad_is_left_out_and_named(
    env, reference, caplog, slug
):
    # The copyright page and the index hold no actions, and --skip-fetch asks for no page, so the
    # run goes on without them. A register page in the same state stops the run (failing closed,
    # below).
    copy_real(env.src, keep=lambda p: f"-{slug}.html" not in p.name)
    bad = put(env.src, slug, BOT_PAGE)
    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions_bytes
    assert notes(env.prov) == (
        f"{sa.ACTIONS_NOTES} Snapshots skipped as unusable: {bad.name} ({sa.NOT_REGISTER_PAGE}). "
        f"Pages with no usable snapshot, left out: {slug}."
    )
    assert error_lines(caplog) == [f"{sa.SOURCE} {slug}: no usable snapshot; page left out"]


# --- failing closed -------------------------------------------------------------------------

MODES = pytest.mark.parametrize("argv", [["--skip-fetch"], []], ids=["skip-fetch", "fetch"])


def no_output_error(slug: str, reason: str) -> str:
    """The ERROR line of a run that stops before parsing and writes no output."""
    return f"{sa.SOURCE} {slug}: {reason}; no output written"


def test_which_pages_stop_the_run():
    held = sa.UsableSnapshot(Path("held.html"), {}, 1)

    def not_fetched(slug: str, kept: str = "") -> dict[str, str]:
        return {"unit": slug, "error": "HTTPStatusError", "kept": kept}

    # With a usable copy of every page nothing stops the run, whatever could not be fetched.
    snaps = {COPYRIGHT: held, CURRENT: held, INDEX: held, Y2021: held}
    assert sa.blocking_pages(snaps, [not_fetched(slug, "held.html") for slug in snaps]) == {}
    assert sa.blocking_pages(snaps, [not_fetched("sitemap.xml")]) == {}
    # Without a usable copy of the current page nothing is written, nor in a fetch run without
    # one of the index, whether the page was refused, not fetched or never held. With
    # --skip-fetch the index is not needed. The copyright page and a year page that was never
    # held do not stop the run.
    required = {CURRENT: held, INDEX: held}
    assert sa.blocking_pages(required, [not_fetched(COPYRIGHT), not_fetched(NEW_YEAR)]) == {}
    assert sa.blocking_pages({}, []) == {CURRENT: sa.NO_USABLE_COPY, INDEX: sa.NO_USABLE_COPY}
    assert sa.blocking_pages({}, [], fetch_run=False) == {CURRENT: sa.NO_USABLE_COPY}
    assert sa.blocking_pages({CURRENT: held}, [], fetch_run=False) == {}
    assert sa.blocking_pages({}, [not_fetched(CURRENT), not_fetched(INDEX)]) == {
        CURRENT: sa.NOT_FETCHED_NO_COPY,
        INDEX: sa.NOT_FETCHED_NO_COPY,
    }
    # Snapshots on disk but no usable one: a page with actions stops the run, fetched or not,
    # and so does the index in a fetch run.
    unusable = {COPYRIGHT: None, CURRENT: None, INDEX: None, Y2021: None}
    stopped = {CURRENT: sa.NONE_USABLE, Y2021: sa.NONE_USABLE}
    assert sa.blocking_pages(unusable, [], fetch_run=False) == stopped
    assert sa.blocking_pages(unusable, []) == {**stopped, INDEX: sa.NONE_USABLE}
    assert sa.blocking_pages(unusable, [not_fetched(COPYRIGHT), not_fetched(Y2021)]) == {
        **stopped,
        INDEX: sa.NONE_USABLE,
    }
    assert sa.blocking_pages(unusable, [not_fetched(INDEX)]) == {
        **stopped,
        INDEX: sa.NOT_FETCHED_NO_COPY,
    }


@MODES
def test_a_year_page_with_snapshots_but_no_usable_one_stops_the_run(env, monkeypatch, caplog, argv):
    # A year page whose only snapshot is not the page. Leaving it out would drop its actions
    # from the output, so nothing is written. Neither the index nor sitemap.xml lists the page,
    # so fetch mode does not ask for it either.
    copy_real(env.src)
    bad = put(env.src, NEW_YEAR, BOT_PAGE)
    before = listing(env.src)
    planted = plant_outputs(env)
    asked = serve(monkeypatch, genuine_pages())

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(argv) == 1

    assert listing(env.processed) == planted  # the earlier outputs, byte for byte
    assert listing(env.src) == before
    assert error_lines(caplog) == [no_output_error(NEW_YEAR, sa.NONE_USABLE)]
    assert f"skipping unusable snapshot {bad.name}" in caplog.text
    assert not any(text in caplog.text for text in BOT_TEXT)
    assert bool(asked) == (argv == []) and url_for(NEW_YEAR) not in asked


@MODES
def test_a_current_page_with_only_bad_snapshots_stops_the_run(env, monkeypatch, caplog, argv):
    copy_real(env.src, keep=lambda p: f"-{CURRENT}.html" not in p.name)
    put(env.src, CURRENT, BOT_PAGE)
    before = listing(env.src)
    planted = plant_outputs(env)
    pages = genuine_pages()
    pages[sa.CURRENT_URL] = as_fetched(sa.CURRENT_URL, BOT_PAGE)  # fetch mode: refused again
    serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(argv) == 1

    assert listing(env.processed) == planted
    assert listing(env.src) == before
    errors = error_lines(caplog)
    assert errors[-1] == no_output_error(CURRENT, sa.NONE_USABLE)
    assert len(errors) == (1 if argv else 2)  # fetch mode logs the refusal first
    assert not any(text in caplog.text for text in BOT_TEXT)


@SIDECAR_DAMAGE
@MODES
def test_a_year_page_whose_only_snapshot_has_a_damaged_sidecar_stops_the_run(
    env, monkeypatch, caplog, argv, damage
):
    # The page file is good, but without a readable sidecar it cannot be used: it still counts
    # as a snapshot of the page its file name names, so the page's actions are not dropped
    # without a word.
    copy_real(env.src)
    page = put(env.src, NEW_YEAR, real_html(Y2021).replace(Y2021, NEW_YEAR))
    assert judge(NEW_YEAR, page.read_text(encoding="utf-8")) == (
        None,
        judge(Y2021, real_html(Y2021))[1],
    )
    damage_sidecar(page, damage)
    before = listing(env.src)
    planted = plant_outputs(env)
    serve(monkeypatch, genuine_pages())

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(argv) == 1

    assert listing(env.processed) == planted
    assert listing(env.src) == before
    assert error_lines(caplog) == [no_output_error(NEW_YEAR, sa.NONE_USABLE)]
    assert f"skipping unusable snapshot {page.name}: {sa.SIDECAR_UNREADABLE}" in caplog.text


def test_a_year_page_with_only_a_bad_snapshot_that_cannot_be_fetched_stops_the_run(
    env, monkeypatch, caplog
):
    # Not the case of a year page with no snapshot at all, which is left out and named (exit 4):
    # this page has a snapshot on disk, so what the register held of it is not known.
    copy_real(env.src)
    put(env.src, NEW_YEAR, BOT_PAGE)
    before = listing(env.src)
    planted = plant_outputs(env)
    pages = genuine_pages()
    pages[sa.SITEMAP_URL] = sitemap_with(NEW_YEAR)
    url = url_for(NEW_YEAR)
    serve_failing(monkeypatch, pages, {url: http_error(url, 404)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == 1

    assert listing(env.processed) == planted
    assert listing(env.src) == before
    assert error_lines(caplog) == [
        not_fetched_error(NEW_YEAR, "HTTPStatusError", kept=False),
        no_output_error(NEW_YEAR, sa.NONE_USABLE),
    ]
    assert url not in caplog.text and no_error_text(caplog, env)


def test_a_page_with_only_bad_snapshots_is_repaired_when_its_fetch_gives_the_page(
    reference, env, monkeypatch
):
    copy_real(env.src, keep=lambda p: f"-{CURRENT}.html" not in p.name)
    put(env.src, CURRENT, BOT_PAGE, stamp="2026-12-10T0800Z")
    serve(monkeypatch, genuine_pages())

    assert sa.main([]) == 0

    archived = env.src / f"{NEW_STAMP}-{CURRENT}.html"
    assert archived.read_bytes() == newest_real()[CURRENT].read_bytes()
    written = csv_rows(env.actions)
    assert len(written) == reference.row_count
    entries = judge(CURRENT, real_html(CURRENT))[1]
    assert sum(r["period_label"] == sa.period_label_for(CURRENT) for r in written) == entries > 0
    assert csv_rows(env.counts)  # the summary count table, which only the current page carries
    assert notes(env.prov) == sa.ACTIONS_NOTES  # the bad file was not passed over: nothing to note


@pytest.mark.parametrize("bad_copy", [False, True], ids=["no snapshot", "only a bad snapshot"])
@pytest.mark.parametrize("slug", [CURRENT, INDEX])
def test_without_a_usable_copy_of_the_current_page_or_the_index_a_failed_fetch_writes_nothing(
    env, monkeypatch, caplog, slug, bad_copy
):
    copy_real(env.src, keep=lambda p: f"-{slug}.html" not in p.name)
    if bad_copy:
        put(env.src, slug, BOT_PAGE)
    before = listing(env.src)
    planted = plant_outputs(env)
    url = url_for(slug)
    calls = serve_failing(monkeypatch, genuine_pages(), {url: http_error(url, 403)})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == 1

    assert listing(env.processed) == planted
    assert listing(env.src) == before
    assert error_lines(caplog) == [
        not_fetched_error(slug, "HTTPStatusError", kept=False),
        no_output_error(slug, sa.NOT_FETCHED_NO_COPY),
    ]
    assert url not in caplog.text and no_error_text(caplog, env)
    # Nothing can be written without the page, so no later page is asked for. The page itself
    # is asked for three times (two retries).
    main_urls = [sa.COPYRIGHT_URL, sa.CURRENT_URL, sa.HISTORICAL_INDEX_URL]
    assert [u for u, _ in calls] == main_urls[: main_urls.index(url)] + [url] * 3


@pytest.mark.parametrize("bad_copy", [False, True], ids=["no snapshot", "only a bad snapshot"])
@pytest.mark.parametrize("slug", [CURRENT, INDEX])
def test_without_a_usable_copy_of_the_current_page_or_the_index_a_refused_page_writes_nothing(
    env, monkeypatch, caplog, slug, bad_copy
):
    # The same rule as for a page that cannot be fetched. The pages after it are still asked
    # for, so that a changed good page is archived for the next run.
    copy_real(env.src, keep=lambda p: f"-{slug}.html" not in p.name)
    if bad_copy:
        put(env.src, slug, BOT_PAGE)
    before = listing(env.src)
    planted = plant_outputs(env)
    pages = genuine_pages()
    pages[url_for(slug)] = as_fetched(url_for(slug), BOT_PAGE)
    asked = serve(monkeypatch, pages)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main([]) == 1

    assert listing(env.processed) == planted
    assert listing(env.src) == before
    errors = error_lines(caplog)
    assert len(errors) == 2 and errors[0].startswith(f"{sa.SOURCE} {slug}: fetched page refused")
    assert errors[1] == no_output_error(slug, sa.NONE_USABLE if bad_copy else sa.NO_USABLE_COPY)
    assert sorted(asked) == sorted(pages)
    assert not any(text in caplog.text for text in BOT_TEXT)


def test_with_skip_fetch_and_no_copy_of_the_current_page_nothing_is_written(env, caplog):
    # The current page carries the actions in force and the summary count table.
    copy_real(env.src, keep=lambda p: f"-{CURRENT}.html" not in p.name)
    planted = plant_outputs(env)
    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert sa.main(["--skip-fetch"]) == 1
    assert listing(env.processed) == planted
    assert error_lines(caplog) == [no_output_error(CURRENT, sa.NO_USABLE_COPY)]


def test_with_only_bad_snapshots_the_collector_fails_closed(env):
    current = real_html(CURRENT)
    put(env.src, CURRENT, BOT_PAGE)
    put(env.src, Y2021, BOT_PAGE)
    put(env.src, INDEX, real_html(INDEX)[:5000])
    put(env.src, Y2019, current, stamp="2026-12-10T0901Z")  # the current page saved as 2019
    assert sa.main(["--skip-fetch"]) == 1
    assert not env.processed.exists()


def test_a_first_fetch_with_only_bad_pages_writes_nothing(env, monkeypatch):
    shutil.rmtree(env.src)
    pages = {url: as_fetched(url, BOT_PAGE) for url in (sa.COPYRIGHT_URL, sa.CURRENT_URL)}
    pages[sa.HISTORICAL_INDEX_URL] = as_fetched(sa.HISTORICAL_INDEX_URL, BOT_PAGE)
    pages[sa.SITEMAP_URL] = as_fetched(
        sa.SITEMAP_URL, f"<urlset><url><loc>{url_for(Y2021)}</loc></url></urlset>"
    )
    pages[url_for(Y2021)] = as_fetched(url_for(Y2021), BOT_PAGE)
    asked = serve(monkeypatch, pages)
    assert sa.main([]) == 1
    assert url_for(Y2021) in asked
    assert listing(env.src) == {}
    assert not env.processed.exists()


# --- unchanged output when every snapshot is good -------------------------------------------


def test_the_processed_csv_from_the_genuine_snapshots_is_byte_identical(env, reference):
    copy_real(env.src)
    assert sa.main(["--skip-fetch"]) == 0
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES == reference.notes
    assert notes(env.counts_prov) == sa.COUNTS_NOTES
    assert json.loads(env.prov.read_text())["raw_inputs"] == reference.raw_inputs
    assert common.skipped_snapshots() == []
