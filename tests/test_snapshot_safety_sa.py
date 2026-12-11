"""Snapshot safety for the South Australian (ESB) collector (scrapers/parse_sa_enforcement.py).

A page that is not the page asked for (a bot check, an error page, a year address serving another
page), a page cut short, or a page the parser cannot read is never archived and never parsed: the
last good snapshot of that page is used instead. No network access: pages are served by a fake
fetch, and every file is written under pytest's tmp_path. The committed snapshots are only read
(copied into tmp_path).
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
from scrapers import common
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


def _newest_without_judging(candidates, problem=None, **kwargs):
    """The selection rule from before the checks existed: the newest candidate, unjudged."""
    return candidates[-1] if candidates else None


def _reset_names() -> None:
    common.reset_run_names()
    common.set_person_names(None)
    common.reset_withheld_names()
    common.reset_skipped_snapshots()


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
    monkeypatch.setattr(sa, "_pause", lambda seconds: None)  # a retry never really sleeps
    common.reset_skipped_snapshots()
    yield SimpleNamespace(
        src=src,
        processed=processed,
        actions=processed / f"{sa.ACTIONS_NAME}.csv",
        counts=processed / f"{sa.COUNTS_NAME}.csv",
        prov=processed / f"{sa.ACTIONS_NAME}.provenance.json",
        counts_prov=processed / f"{sa.COUNTS_NAME}.provenance.json",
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
    # The committed sidecars record the User-Agent sent when they were fetched, which is not
    # necessarily today's, so the run uses the one they record.
    (agent,) = {sidecar(p)["user_agent"] for p in newest.values()}
    monkeypatch.setattr(sa, "USER_AGENT", agent)
    accepted = any(sidecar(p).get("shrink_accepted") for p in newest.values())

    assert sa.main(["--accept-shrink"] if accepted else []) == 0

    for path in newest.values():
        assert (env.src / path.name).read_bytes() == path.read_bytes(), path.name
        meta = Path(f"{path}.meta.json")
        assert (env.src / meta.name).read_bytes() == meta.read_bytes(), meta.name
    assert env.actions.read_bytes() == reference.actions_bytes
    assert env.counts.read_bytes() == reference.counts_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES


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


# --- failing closed -------------------------------------------------------------------------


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


# --- round two: listings, retries, the breaker and sidecars ---------------------------------

Y2022 = f"{sa.YEAR_PREFIX}2022"  # listed by sitemap.xml only, never by the index's link text


def http_error(url: str, status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url)
    return httpx.HTTPStatusError(
        f"HTTP {status}", request=request, response=httpx.Response(status, request=request)
    )


def serve_with(monkeypatch, pages: dict[str, common.Fetched], errors: dict[str, list]):
    """Like serve, but `errors[url]` is a list of exceptions raised by the first asks of `url`
    (one per ask, in order); later asks are answered from `pages`. Pauses are recorded, never
    slept."""
    asked: list[str] = []
    pauses: list[float] = []

    def fake_fetch(url: str, **kwargs) -> common.Fetched:
        asked.append(url)
        if errors.get(url):
            raise errors[url].pop(0)
        if url in pages:
            return pages[url]
        raise httpx.ConnectError(f"not served in this test: {url}")

    monkeypatch.setattr(sa, "fetch", fake_fetch)
    monkeypatch.setattr(sa, "_pause", pauses.append)
    return asked, pauses


def test_the_2022_page_is_listed_by_the_sitemap_only():
    linked = {sa.slug_for(u) for u in sa.discover_historical(real_html(INDEX))}
    assert Y2022 not in linked and Y2021 in linked


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError("down"), common.RobotsDisallowed("robots.txt disallows")]
)
def test_without_sitemap_xml_the_2022_page_is_kept_from_its_last_good_copy_and_exit_4(
    env, reference, monkeypatch, failure
):
    copy_real(env.src)
    before = listing(env.src)
    pages = genuine_pages()
    del pages[sa.SITEMAP_URL]
    asked, _ = serve_with(monkeypatch, pages, {sa.SITEMAP_URL: [failure] * 5})

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert url_for(Y2022) not in asked
    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    kept = newest_real()[Y2022].name
    text = notes(env.prov)
    assert "Not fetched this run: sitemap.xml (" in text
    assert f"Pages held but not listed this run, last good snapshot used: {Y2022} ({kept})." in text


def test_a_page_the_listings_no_longer_mention_is_kept_with_a_note_and_exit_4(
    env, reference, monkeypatch
):
    copy_real(env.src)
    pages = genuine_pages()
    # The index without its link to 2019, and a sitemap.xml without 2019.
    soup = BeautifulSoup(real_html(INDEX), "lxml")
    for a in soup.find_all("a", href=True):
        if re.search(r"historical compliance action:?\s*2019\s*$", a.get_text(" "), re.I):
            a.decompose()
    index = str(soup)
    assert url_for(Y2019) not in sa.discover_historical(index)
    pages[sa.HISTORICAL_INDEX_URL] = as_fetched(sa.HISTORICAL_INDEX_URL, index)
    sitemap = pages[sa.SITEMAP_URL].text.replace(f"<url><loc>{url_for(Y2019)}</loc></url>", "")
    pages[sa.SITEMAP_URL] = as_fetched(sa.SITEMAP_URL, sitemap)
    asked = serve(monkeypatch, pages)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert url_for(Y2019) not in asked
    assert env.actions.read_bytes() == reference.actions_bytes
    kept = newest_real()[Y2019].name
    assert notes(env.prov) == (
        f"{sa.ACTIONS_NOTES} Pages held but not listed this run, last good snapshot used: "
        f"{Y2019} ({kept})."
    )


def test_a_page_that_fails_once_is_retried_after_a_pause(env, reference, monkeypatch):
    copy_real(env.src)
    url = url_for(Y2021)
    asked, pauses = serve_with(monkeypatch, genuine_pages(), {url: [httpx.ReadTimeout("slow")]})

    assert sa.main([]) == 0

    assert asked.count(url) == 2
    assert pauses == [sa.RETRY_PAUSE_SECONDS]
    assert env.actions.read_bytes() == reference.actions_bytes
    assert notes(env.prov) == sa.ACTIONS_NOTES


def test_a_page_that_keeps_failing_is_kept_from_its_last_good_copy_and_exit_4(
    env, reference, monkeypatch
):
    copy_real(env.src)
    url = url_for(Y2021)
    asked, pauses = serve_with(monkeypatch, genuine_pages(), {url: [http_error(url, 503)] * 5})

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert asked.count(url) == sa.FETCH_ATTEMPTS
    assert env.actions.read_bytes() == reference.actions_bytes
    kept = newest_real()[Y2021].name
    assert notes(env.prov) == (
        f"{sa.ACTIONS_NOTES} Not fetched this run: {Y2021} (could not be fetched (HTTP 503)), "
        f"last good snapshot {kept} used."
    )


def test_a_404_or_a_robots_refusal_is_not_retried(env, monkeypatch):
    copy_real(env.src)
    y2020, y2021 = url_for(Y2020), url_for(Y2021)
    errors = {y2020: [http_error(y2020, 404)], y2021: [common.RobotsDisallowed("no")]}
    asked, pauses = serve_with(monkeypatch, genuine_pages(), errors)

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert asked.count(y2020) == 1 and asked.count(y2021) == 1
    assert pauses == []
    assert f"{Y2020} (could not be fetched (HTTP 404))" in notes(env.prov)
    assert f"{Y2021} ({sa.ROBOTS_REFUSED})" in notes(env.prov)


def test_the_front_pages_that_cannot_be_fetched_keep_their_last_good_copies(
    env, reference, monkeypatch
):
    # The copyright page, the current page and the index: a failure is not a crash.
    copy_real(env.src)
    pages = genuine_pages()
    errors = {u: [httpx.ConnectError("down")] * 2 for u in (sa.COPYRIGHT_URL, sa.CURRENT_URL)}
    errors[sa.HISTORICAL_INDEX_URL] = [http_error(sa.HISTORICAL_INDEX_URL, 500)] * 2
    asked, _ = serve_with(monkeypatch, pages, errors)
    before = listing(env.src)

    monkeypatch.setattr(sa, "BREAKER_LIMIT", 4)  # three failures in a row do not stop this run
    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert listing(env.src) == before
    assert env.actions.read_bytes() == reference.actions_bytes
    assert all(url_for(s) in asked for s in newest_real() if s.startswith(sa.YEAR_PREFIX))
    text = notes(env.prov)
    for slug in (COPYRIGHT, CURRENT, INDEX):
        assert f"{slug} (could not be fetched (" in text, slug


def test_the_breaker_stops_fetching_after_consecutive_failures(env, reference, monkeypatch):
    copy_real(env.src)
    asked, pauses = serve_with(monkeypatch, {}, {})  # the host answers nothing

    assert sa.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert len(asked) == sa.BREAKER_LIMIT * sa.FETCH_ATTEMPTS
    assert len(pauses) == sa.BREAKER_LIMIT * (sa.FETCH_ATTEMPTS - 1)
    assert env.actions.read_bytes() == reference.actions_bytes
    text = notes(env.prov)
    assert f"{Y2021} ({sa.BREAKER_OPEN}), last good snapshot" in text
    assert f"sitemap.xml ({sa.BREAKER_OPEN})" in text


@pytest.mark.parametrize(
    ("sidecar_change", "reason"),
    [
        ({"fetched_at": "unknown"}, sa.NO_CAPTURE_TIME),
        ({"fetched_at": "2026-12-10T09:00:00"}, sa.NO_CAPTURE_TIME),  # no zone
        ({"fetched_at": None}, sa.NO_CAPTURE_TIME),
        ({"url": None}, sa.NO_URL),
        (None, sa.SIDECAR_MISSING),
        ("not json", sa.SIDECAR_UNREADABLE),
    ],
)
def test_a_snapshot_without_a_usable_sidecar_is_skipped_and_named(
    env, reference, sidecar_change, reason
):
    copy_real(env.src)
    changed = real_html(Y2021) + "<!-- a later copy -->\n"
    assert sa.page_problem(Y2021, changed) is None
    bad = put(env.src, Y2021, changed)
    meta_path = Path(f"{bad}.meta.json")
    if sidecar_change is None:
        meta_path.unlink()
    elif isinstance(sidecar_change, str):
        meta_path.write_text(sidecar_change)
    else:
        meta = sidecar(bad)
        meta.update(sidecar_change)
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")

    assert sa.main(["--skip-fetch"]) == 0

    assert env.actions.read_bytes() == reference.actions_bytes
    assert common.skipped_snapshots() == [
        {"source": sa.SOURCE, "unit": Y2021, "file": bad.name, "reason": reason}
    ]
    assert notes(env.prov) == (
        f"{sa.ACTIONS_NOTES} Snapshots skipped as unusable: {bad.name} ({reason})."
    )


def test_a_fetched_page_matching_an_unusable_snapshot_is_archived_and_used(env, monkeypatch):
    # The live page has the bytes of a file on disk whose sidecar records no capture time. That
    # file is not usable, so the page is archived again with a sidecar of its own and parsed.
    copy_real(env.src)
    changed = real_html(Y2021) + "<!-- a later copy -->\n"
    assert sa.page_problem(Y2021, changed) is None
    bad = put(env.src, Y2021, changed, stamp="2026-12-10T0800Z", fetched_at="unknown")
    pages = genuine_pages()
    pages[url_for(Y2021)] = as_fetched(url_for(Y2021), changed)
    serve(monkeypatch, pages)

    assert sa.main([]) == 0

    archived = env.src / f"{NEW_STAMP}-{Y2021}.html"
    assert archived.read_text(encoding="utf-8") == changed
    assert sidecar(archived)["fetched_at"] == NEW_FETCHED_AT
    used = {r["source_snapshot"] for r in csv_rows(env.actions)}
    assert f"data/raw/{sa.SOURCE}/{archived.name}" in used
    assert f"data/raw/{sa.SOURCE}/{bad.name}" not in used


def test_skip_fetch_stops_when_a_page_has_snapshots_but_none_is_usable(env, caplog):
    copy_real(env.src)
    new_year = f"{sa.YEAR_PREFIX}2023-24"
    put(env.src, new_year, BOT_PAGE)
    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = sa.main(["--skip-fetch"])
    assert code not in (0, common.EXIT_KEPT_LAST_GOOD)
    assert not env.processed.exists()
    assert f"{sa.SOURCE} {new_year}: no usable snapshot" in caplog.text


def test_a_fetch_run_stops_when_a_held_page_has_no_usable_snapshot_and_is_not_listed(
    env, monkeypatch
):
    # A bot check saved as a year page no listing names: its actions would be dropped silently.
    copy_real(env.src)
    new_year = f"{sa.YEAR_PREFIX}2023-24"
    put(env.src, new_year, BOT_PAGE)
    before = listing(env.src)
    asked = serve(monkeypatch, genuine_pages())

    assert sa.main([]) == 1

    assert url_for(new_year) not in asked
    assert listing(env.src) == before
    assert not env.processed.exists()


@pytest.mark.parametrize("held", [False, True], ids=["new page", "held, none usable"])
@pytest.mark.parametrize("answer", ["refused", "not fetched"])
def test_a_fetch_run_stops_when_a_listed_page_is_not_usable_and_has_no_last_good_copy(
    env, monkeypatch, answer, held
):
    copy_real(env.src)
    new_year = f"{sa.YEAR_PREFIX}2023-24"
    if held:
        put(env.src, new_year, BOT_PAGE)
    before = listing(env.src)
    pages = genuine_pages()
    sitemap = pages[sa.SITEMAP_URL].text.replace(
        "</urlset>", f"<url><loc>{url_for(new_year)}</loc></url></urlset>"
    )
    pages[sa.SITEMAP_URL] = as_fetched(sa.SITEMAP_URL, sitemap)
    if answer == "refused":
        pages[url_for(new_year)] = as_fetched(url_for(new_year), BOT_PAGE)
    asked = serve(monkeypatch, pages)

    assert sa.main([]) == 1

    assert url_for(new_year) in asked
    assert listing(env.src) == before
    assert not env.processed.exists()


def test_skip_fetch_stops_when_the_only_snapshot_of_a_page_has_no_sidecar(env):
    copy_real(env.src)
    new_year = f"{sa.YEAR_PREFIX}2023-24"
    only = put(env.src, new_year, with_canonical(real_html(Y2021), url_for(new_year)))
    Path(f"{only}.meta.json").unlink()
    assert sa.main(["--skip-fetch"]) not in (0, common.EXIT_KEPT_LAST_GOOD)
    assert not env.processed.exists()
    assert common.skipped_snapshots()[-1]["reason"] == sa.SIDECAR_MISSING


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
