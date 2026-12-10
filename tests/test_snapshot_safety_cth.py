"""Snapshot safety for the Commonwealth CCS collector (scrapers/parse_cth_ccs_enforcement.py).

Two pages, one per role: the current register and the past registers page, saved from a browser
and given with --current-file / --past-file (or fetched). A page that is not the register page of
its role, a page cut short, a partial or filtered view, or one the parser cannot read is never
written to data/raw; a page with fewer than half the rows of the last good copy of its role is
refused unless --accept-shrink is given; and each role is parsed from its newest usable snapshot.
No network: fetch is replaced, and every path the collector writes points under tmp_path. The
committed snapshots in data/raw/cth-ccs-enforcement/ are only read, and nothing under
data/processed/ is read: the tables the collector's name rule reads there are pointed at the
test's own folder, which holds none. Every name below is synthetic.
"""

import csv
import hashlib
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bs4 import BeautifulSoup
from scrapers import common, profile_providers
from scrapers import parse_cth_ccs_enforcement as cth

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / cth.SOURCE
# The genuine snapshots these tests read. Raw files are immutable, so these names stay valid when
# newer snapshots are archived beside them; no test globs the folder or assumes which file is newest.
PINNED_PAGES = {
    "current": "2026-10-29T0749Z-current.html",
    "past": "2026-10-29T0749Z-past.html",
}
PINNED_FILES = tuple(name for page in PINNED_PAGES.values() for name in (page, f"{page}.meta.json"))
OLD = "2026-10-29T0749Z"  # the synthetic last good snapshots
BAD = "2026-12-09T0300Z"  # a newer snapshot already on disk
NEW_STAMP = "2026-12-10T0300Z"  # the stamp a page archived in these tests gets
# A later copy placed beside a copy of a pinned page (only ever under a tmp root), so that
# selection has two snapshots of each role to choose between. A genuine later copy is the pinned
# page byte for byte, then a comment after the closing html tag: another file with another sha256
# that is still the whole register page. The collector's own writer archives it, as the page of
# its role saved from a browser at LATER_AT, so its name and sidecar are the collector's own.
LATER = "2026-12-03T0412Z"
LATER_AT = "2026-12-03T04:12:00+00:00"
LATER_PAGES = {role: f"{LATER}-{role}.html" for role in PINNED_PAGES}
LATER_COMMENT = b"<!-- saved again later: the same page -->\n"
HEADINGS = {"current": "Enforcement action register", "past": "Past enforcement action register"}
REFUSED = "fetched page refused, not archived"

# A page like the 10,576-byte one that became the newest Queensland snapshot on 10 Dec 2026. The
# synthetic person's name in it must never reach a log line or a provenance note.
BOT_CHECK = (
    "<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>"
    "<h1>Checking your browser</h1><p>Pat Sampleton, please enable cookies.</p>"
    "<script>" + "x" * 10_000 + "</script></body></html>"
)


def entry(i: int, role: str) -> str:
    """One register entry in the genuine markup (div.views-row, an h2, dt/dd pairs)."""
    return (
        '<div class="views-row"><div class="views-field views-field-title">'
        f'<h2 class="field-content">Riverbend Early Learning Centre {role} {i:03d}</h2></div>'
        '<div class="views-field views-field-nothing"><span class="field-content"><dl>'
        f"<dt>Provider:</dt><dd>Riverbend Kids {i:03d} Pty Ltd</dd>"
        "<dt>Location:</dt><dd>Gayndah, queensland</dd>"
        "<dt>Service type:</dt><dd>Centre Based Day Care</dd>"
        "<dt>Type of sanction:</dt><dd>Conditions on approval under section 195F</dd>"
        "</dl></span></div>"
        '<div class="views-field views-field-body"><div class="field-content">'
        "<dt>Conditions of approval or grounds for sanction:</dt><dd><p>Must report monthly.</p>"
        "</dd></div></div>"
        '<div class="foot-meta"><dt>Date of effect:</dt><dd><time>1 July 2026</time></dd></div>'
        "</div>"
    )


def register_page(
    role: str,
    n: int,
    *,
    total: int | None = None,
    last: int | None = None,
    canonical: str | None = None,
    heading: str | None = None,
    state: str = "All",
    close: bool = True,
) -> str:
    """A register page of `role` in the genuine layout (canonical link, h1, filter form, count
    header, entries) holding n synthetic entries."""
    total = n if total is None else total
    last = total if last is None else last
    canonical = cth.PAGES[role] if canonical is None else canonical
    heading = HEADINGS[role] if heading is None else heading
    options = "".join(
        f'<option value="{value}"{" selected" if value == state else ""}>{text}</option>'
        for value, text in (("All", "- Any -"), ("nsw", "NSW"), ("qld", "QLD"))
    )
    page = (
        '<!DOCTYPE html>\n<html lang="en"><head>'
        f"<title>{heading} - Department of Education, Australian Government</title>"
        f'<link rel="canonical" href="{canonical}" /></head><body>'
        "<header><h2>Site menu</h2></header><main>"
        f'<h1>{heading}</h1><h2>On this page:</h2><ul><li><a href="#a">Entries</a></li></ul>'
        '<div class="view"><div class="view-filters"><form method="get">'
        f'<select name="field_eccc_state_or_territory_value">{options}</select>'
        '<button type="submit">Apply</button></form></div>'
        f'<div class="view-header">Now showing 1 - {last} of {total} services.</div>'
        f'<div class="view-content">{"".join(entry(i, role) for i in range(n))}</div></div>'
        "</main><footer>Footer</footer></body>"
    )
    return page + ("</html>\n" if close else "")


def put_snapshot(src: Path, name: str, html: str, **meta) -> Path:
    """A snapshot and sidecar as write_page_snapshot leaves them (only ever under tmp_path)."""
    path = src / name
    data = html.encode("utf-8")
    path.write_bytes(data)
    stamp, role = name[:16], cth._SNAPSHOT_NAME.match(name)["role"]
    sidecar = {
        "source": cth.SOURCE,
        "role": role,
        "url": cth.PAGES[role],
        "final_url": cth.PAGES[role],
        "status": 0,
        "fetched_at": f"{stamp[:10]}T{stamp[11:13]}:{stamp[13:15]}:00+00:00",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar))
    return path


def network_page(role: str, html: str, *, final_url: str | None = None) -> common.Fetched:
    return common.Fetched(
        url=cth.PAGES[role],
        final_url=final_url or cth.PAGES[role],
        status=200,
        content=html.encode("utf-8"),
        content_type="text/html; charset=utf-8",
        last_modified=None,
        etag=None,
        fetched_at="2026-12-10T03:00:00+00:00",
    )


def _no_network(*args, **kwargs):
    raise AssertionError("a test reached fetch")


def no_name_tables(mp, root: Path) -> None:
    """Point the tables the name rule reads (scrapers.profile_providers reads the National
    Registers and ABN tables from data/processed) at `root`, which holds none. No test then reads
    data/processed, and no result depends on whether those tables have been built or on what they
    hold today. The loaded copy common keeps is put back when `mp` is undone."""
    for name in ("PROVIDERS_CSV", "SERVICES_CSV", "PROVIDER_ABN_CSV"):
        table = getattr(profile_providers, name).name
        mp.setattr(profile_providers, name, root / "data" / "processed" / table)
    mp.setattr(common, "_LOADED_CONTEXT", None)


@pytest.fixture(autouse=True)
def _name_tables_out_of_reach(tmp_path, monkeypatch):
    """Every test in this file, with or without env: parse_page applies the name rule too."""
    no_name_tables(monkeypatch, tmp_path)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point the collector at tmp_path for raw snapshots, processed outputs and the marker, with
    the in-memory name state of this process kept apart from other tests."""
    raw = tmp_path / "data" / "raw"
    src = raw / cth.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    saves = tmp_path / "saves"  # browser-saved pages, outside data/raw
    saves.mkdir()
    monkeypatch.setattr(cth, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(cth, "RAW_DIR", raw)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_stamp", lambda dt=None: NEW_STAMP)
    monkeypatch.setattr(common, "_RUN_NAMES", None)
    monkeypatch.setattr(common, "_WITHHELD_NAME_STRINGS", set())
    monkeypatch.setattr(common, "_WITHHELD_NAME_VALUES", common._InMemory())
    monkeypatch.setattr(cth, "fetch", _no_network)
    common.reset_skipped_snapshots()

    def save(name: str, html: str) -> Path:
        path = saves / name
        path.write_text(html, encoding="utf-8")
        return path

    yield SimpleNamespace(
        src=src,
        processed=processed,
        csv=processed / f"{cth.OUTPUT_NAME}.csv",
        prov=processed / f"{cth.OUTPUT_NAME}.provenance.json",
        save=save,
    )
    common.reset_skipped_snapshots()


@pytest.fixture
def last_good(env):
    """The last good snapshots on disk: 10 current entries and 6 past entries."""
    env.current = put_snapshot(env.src, f"{OLD}-current.html", register_page("current", 10))
    env.past = put_snapshot(env.src, f"{OLD}-past.html", register_page("past", 6))
    return env


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def per_role(path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in csv_rows(path):
        counts[row["period_label"]] = counts.get(row["period_label"], 0) + 1
    return counts


def snapshots_of(path: Path, role: str) -> set[str]:
    return {r["source_snapshot"] for r in csv_rows(path) if r["period_label"] == role}


def listing(src: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(src.iterdir())}


def rel(path: Path) -> str:
    return f"data/raw/{cth.SOURCE}/{path.name}"


def refused_lines(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if REFUSED in r.getMessage()]


def previous_output(env) -> tuple[bytes, bytes]:
    """A previous good output that a run which fails closed must leave as it was."""
    env.processed.mkdir(parents=True)
    env.csv.write_bytes(b"previous good csv\n")
    env.prov.write_bytes(b'{"previous": "good provenance"}\n')
    return env.csv.read_bytes(), env.prov.read_bytes()


# --- the genuine snapshots ---------------------------------------------------------------------


def genuine_snapshots() -> dict[str, list[Path]]:
    """The pinned genuine snapshot of each role, read in place (never written)."""
    by_role: dict[str, list[Path]] = {}
    for role, name in PINNED_PAGES.items():
        m = cth._SNAPSHOT_NAME.match(name)
        assert m is not None and m["role"] == role, f"{name} is not named like a {role} snapshot"
        assert (REAL_RAW / name).is_file(), f"pinned snapshot {name} is missing"
        by_role[role] = [REAL_RAW / name]
    return by_role


def copy_pinned(raw: Path) -> Path:
    """Copy the pinned snapshots and their sidecars to raw/<source>/ (a tmp root); return that."""
    dest = raw / cth.SOURCE
    dest.mkdir(parents=True)
    for name in PINNED_FILES:
        assert (REAL_RAW / name).is_file(), f"pinned file {name} is missing"
        shutil.copyfile(REAL_RAW / name, dest / name)
    return dest


@pytest.fixture(scope="module")
def genuine() -> dict[str, str]:
    """The text of the newest committed snapshot of each role."""
    return {
        role: paths[-1].read_text(encoding="utf-8", errors="replace")
        for role, paths in genuine_snapshots().items()
    }


def test_every_genuine_snapshot_on_disk_passes_the_validity_check(monkeypatch):
    monkeypatch.setattr(common, "_RUN_NAMES", None)  # parse_page below notes names in memory
    for role, paths in genuine_snapshots().items():
        for path in paths:
            for html in (
                path.read_text(encoding="utf-8", errors="replace"),  # as --skip-fetch reads it
                path.read_bytes().decode("utf-8", errors="replace"),  # as Fetched.text gives it
            ):
                reason, rows = cth._judge_page(html, role)
                assert reason is None, path.name
                assert cth.page_problem(html, role) is None, path.name
                # The count the shrink guard compares is the count of rows parse_page makes.
                assert rows == len(cth.parse_page(html, role=role, page_url=cth.PAGES[role]))


def test_the_genuine_snapshots_are_selected_with_nothing_skipped(tmp_path, monkeypatch):
    raw = tmp_path / "data" / "raw"
    src = copy_pinned(raw)
    monkeypatch.setattr(cth, "RAW_DIR", raw)
    common.reset_skipped_snapshots()
    by_role = cth._snapshots_by_role()  # a copy of the pinned files only
    assert by_role == {role: [src / PINNED_PAGES[role]] for role in cth.PAGES}
    for role, paths in by_role.items():
        chosen, rows, skipped = cth.select_snapshot(role, paths)
        assert chosen == paths[-1] and rows > 0 and skipped == []
    assert common.skipped_snapshots() == []


def test_judging_a_page_is_pure(genuine, env, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG, logger="scrapers")
    put_snapshot(env.src, f"{BAD}-current.html", BOT_CHECK)
    before = listing(env.src)
    for role, html in genuine.items():
        assert cth.page_problem(html, role) is None
        assert cth.page_problem(BOT_CHECK, role) is not None
    assert common.run_person_names() is None  # judging builds no row, so it notes no name
    assert listing(env.src) == before
    assert caplog.records == []


# --- the validity check on pages that are not usable ------------------------------------------


GOOD = register_page("current", 10)


@pytest.mark.parametrize(
    ("html", "role", "reason"),
    [
        pytest.param(BOT_CHECK, "current", cth.WRONG_PAGE.format(role="current"), id="bot-check"),
        pytest.param("", "past", cth.WRONG_PAGE.format(role="past"), id="empty"),
        pytest.param(
            register_page("current", 10, canonical="https://www.education.gov.au/page-not-found"),
            "current",
            cth.WRONG_PAGE.format(role="current"),
            id="another-page-of-the-site",
        ),
        pytest.param(
            register_page("past", 6),
            "current",
            cth.OTHER_ROLE_PAGE.format(role="current", other="past"),
            id="past-page-given-as-current",
        ),
        pytest.param(
            GOOD,
            "past",
            cth.OTHER_ROLE_PAGE.format(role="past", other="current"),
            id="current-page-given-as-past",
        ),
        pytest.param(
            register_page(
                "current",
                10,
                canonical=cth.CURRENT_URL + "?field_eccc_state_or_territory_value=nsw",
            ),
            "current",
            cth.WRONG_PAGE.format(role="current"),
            id="canonical-with-a-query",
        ),
        pytest.param(register_page("current", 10, close=False), "current", cth.CUT_SHORT, id="cut"),
        pytest.param(
            register_page("current", 10, heading="Access denied"),
            "current",
            cth.NO_HEADING.format(role="current", heading="enforcement action register"),
            id="wrong-heading",
        ),
        pytest.param(
            GOOD.replace("<main>", "<div>").replace("</main>", "</div>"),
            "current",
            cth.NO_MAIN,
            id="no-main",
        ),
        pytest.param(
            GOOD.replace("Now showing", "Showing"), "current", cth.NO_COUNT, id="no-count"
        ),
        pytest.param(
            register_page("current", 5, total=10, last=5),
            "current",
            cth.PART_SHOWN.format(first=1, last=5, total=10),
            id="paged-view",
        ),
        pytest.param(
            register_page("current", 4, state="nsw"), "current", cth.FILTERED, id="filtered-view"
        ),
        pytest.param(
            GOOD.replace("</select>", '</select><input type="text" name="keys" value="sunny">'),
            "current",
            cth.FILTERED,
            id="search-box-filled",
        ),
        pytest.param(register_page("current", 0), "current", cth.NO_ENTRIES, id="no-entries"),
        pytest.param(
            register_page("current", 8, total=10),
            "current",
            cth.COUNT_MISMATCH.format(found=8, total=10),
            id="entries-missing",
        ),
        pytest.param(
            GOOD.replace("<dt>Provider:", "<dt>Approved provider:")
            .replace("<dt>Type of sanction:", "<dt>Sanction kind:")
            .replace("<dt>Conditions of approval or grounds for sanction:", "<dt>Grounds text:"),
            "current",
            cth.ROWS_MISSING.format(missing=10, total=10),
            id="labels-renamed",
        ),
    ],
)
def test_page_problem_reasons(html, role, reason):
    assert cth.page_problem(html, role) == reason


def test_the_reasons_tell_a_page_that_is_not_the_register_from_one_cut_short_or_unreadable():
    not_register = [cth.WRONG_PAGE, cth.OTHER_ROLE_PAGE, cth.NO_HEADING]
    register = [
        cth.CUT_SHORT,
        cth.NO_MAIN,
        cth.NO_COUNT,
        cth.PART_SHOWN,
        cth.FILTERED,
        cth.COUNT_MISMATCH,
        cth.ROWS_MISSING,
    ]
    assert all(r.startswith("not the {role} register page") for r in not_register)
    assert all(r.startswith("register page ") for r in register)


def _view(html: str, *, keep: int, header: str | None = None, state: str | None = None) -> str:
    """The genuine page with only its first `keep` entries, as a paged, cut or filtered view."""
    soup = BeautifulSoup(html, "lxml")
    main = soup.find("main")
    for i, row in enumerate(main.select(".view-content .views-row")):
        if i >= keep:
            row.decompose()
    if header is not None:
        main.select_one(".view-header").string = header.format(kept=keep)
    if state is not None:
        select = main.find("select", attrs={"name": "field_eccc_state_or_territory_value"})
        for option in select.find_all("option"):
            if option.has_attr("selected"):
                del option["selected"]
        select.find("option", attrs={"value": state})["selected"] = "selected"
    return str(soup)


def test_bad_variants_of_the_genuine_page_are_refused(genuine):
    current, past = genuine["current"], genuine["past"]
    total = cth._judge_page(current, "current")[1]
    assert cth.page_problem(past, "current").startswith("not the current register page")
    assert cth.page_problem(current[: int(len(current) * 0.8)], "current") == cth.CUT_SHORT
    paged = _view(current, keep=50, header=f"Now showing 1 - {{kept}} of {total} services.")
    assert cth.page_problem(paged, "current") == cth.PART_SHOWN.format(
        first=1, last=50, total=total
    )
    filtered = _view(
        current, keep=50, header="Now showing 1 - {kept} of {kept} services.", state="nsw"
    )
    assert cth.page_problem(filtered, "current") == cth.FILTERED
    header_left = _view(current, keep=50)
    assert cth.page_problem(header_left, "current") == cth.COUNT_MISMATCH.format(
        found=50, total=total
    )


def test_a_smaller_view_that_looks_whole_is_left_to_the_shrink_guard(genuine):
    current = genuine["current"]
    total = cth._judge_page(current, "current")[1]
    # A view whose filter the saved markup does not show prints a smaller total of its own.
    smaller = _view(current, keep=50, header="Now showing 1 - {kept} of {kept} services.")
    reason, rows = cth._judge_page(smaller, "current")
    assert reason is None and rows == 50
    assert common.shrink_problem(rows, total) is not None


# --- snapshot names and order -------------------------------------------------------------------


def test_files_are_matched_to_a_role_by_an_anchored_name_and_ordered_by_write_time(env, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    names = [
        f"{NEW_STAMP}-current.html",
        f"{NEW_STAMP}-current07.html",
        f"{NEW_STAMP}-current07-1.html",
        f"{NEW_STAMP}-current08.html",
        f"{OLD}-past.html",
        f"{NEW_STAMP}-current-rejected.html",
        f"{NEW_STAMP}-Pat-Sampleton-current.html",
        f"{NEW_STAMP}-currently.html",
        f"{NEW_STAMP}-current.htm",
        "notes-current.html",
    ]
    for name in names:
        (env.src / name).write_text("x")
    by_role = cth._snapshots_by_role()
    assert [p.name for p in by_role["current"]] == names[:4]
    assert [p.name for p in by_role["past"]] == [f"{OLD}-past.html"]
    assert "4 html files" in caplog.text and "ignored" in caplog.text
    assert "sampleton" not in caplog.text.lower()  # a file name may name a person: never logged


def test_files_not_named_like_a_snapshot_are_never_parsed(last_good, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    for name in (f"{BAD}-current-rejected.html", f"{BAD}-Pat-Sampleton-current.html"):
        (last_good.src / name).write_text(register_page("current", 12), encoding="utf-8")
    assert cth.main(["--skip-fetch"]) == 0
    assert per_role(last_good.csv) == {"current": 10, "past": 6}
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}
    assert "sampleton" not in caplog.text.lower()
    assert "sampleton" not in last_good.prov.read_text().lower()


# --- fetch mode: a page with a problem is never written ----------------------------------------


def test_a_non_register_page_is_not_written_and_the_last_good_snapshot_is_used(last_good, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    before = listing(last_good.src)
    bad = last_good.save("current.html", BOT_CHECK)
    assert cth.main(["--current-file", str(bad)]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(last_good.src) == before  # nothing archived
    assert per_role(last_good.csv) == {"current": 10, "past": 6}
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}
    reason = cth.WRONG_PAGE.format(role="current")
    prov = json.loads(last_good.prov.read_text())
    assert prov["raw_inputs"] == [rel(last_good.current), rel(last_good.past)]
    assert "The current page given at " in prov["notes"]
    assert f"was refused and not archived ({reason}); the last good snapshot " in prov["notes"]
    assert f"{last_good.current.name} was used." in prov["notes"]
    lines = refused_lines(caplog)
    assert len(lines) == 1 and lines[0].levelno == logging.ERROR
    data = BOT_CHECK.encode("utf-8")
    message = lines[0].getMessage()
    for part in (
        f"{cth.SOURCE} current page",
        reason,
        "HTTP none, saved from a browser",
        f"{len(data)} bytes",
        f"final_url {cth.CURRENT_URL}",
        f"sha256 {hashlib.sha256(data).hexdigest()[:12]}",
    ):
        assert part in message, part
    assert "sampleton" not in caplog.text.lower()  # no page text in any log line
    assert "sampleton" not in last_good.prov.read_text().lower()


def test_the_past_page_given_as_the_current_page_is_refused(last_good):
    swapped = last_good.save("past-as-current.html", register_page("past", 7))
    good_past = last_good.save("past.html", register_page("past", 7))
    before = set(listing(last_good.src))
    code = cth.main(["--current-file", str(swapped), "--past-file", str(good_past)])
    assert code == common.EXIT_KEPT_LAST_GOOD
    assert set(listing(last_good.src)) - before == {
        f"{NEW_STAMP}-past.html",
        f"{NEW_STAMP}-past.html.meta.json",
    }
    assert per_role(last_good.csv) == {"current": 10, "past": 7}
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}


def test_a_good_page_is_archived_and_a_role_not_given_keeps_its_last_snapshot(last_good):
    page = register_page("current", 12)
    given = last_good.save("current.html", page)
    assert cth.main(["--current-file", str(given)]) == 0
    new = last_good.src / f"{NEW_STAMP}-current.html"
    assert new.read_bytes() == page.encode("utf-8")
    meta = json.loads(Path(f"{new}.meta.json").read_text())
    assert meta["role"] == "current" and meta["status"] == 0
    assert meta["bytes"] == len(page.encode("utf-8"))
    assert meta["sha256"] == hashlib.sha256(page.encode("utf-8")).hexdigest()
    assert "shrink_accepted" not in meta
    # Before this change the past rows left the output when only the current page was given.
    assert per_role(last_good.csv) == {"current": 12, "past": 6}
    assert snapshots_of(last_good.csv, "past") == {rel(last_good.past)}
    prov = json.loads(last_good.prov.read_text())
    assert prov["raw_inputs"] == [rel(new), rel(last_good.past)]
    assert (
        f"The past page was not given in this run; its newest usable snapshot "
        f"{last_good.past.name} was used." in prov["notes"]
    )


# A withheld individual on the past page whose surname is repeated in a current page's prose.
INDIVIDUAL = (
    '<div class="views-row"><h2>Zanzibar Family Day Care</h2><dl>'
    "<dt>Provider:</dt><dd>Ms Quinn Sampleby</dd><dt>Location:</dt><dd>Perth, WA</dd>"
    "<dt>Type of sanction:</dt><dd>Sanction under section 197L - Cancellation of Provider "
    "Approval</dd><dt>Date of effect:</dt><dd>1 May 2025</dd></dl></div>"
)


def test_the_check_before_archiving_notes_no_name(env):
    page = register_page("past", 2).replace(entry(0, "past"), INDIVIDUAL)
    assert cth._check_page(network_page("past", page), "past", None, 0, False) == (None, False)
    assert common.run_person_names() is None
    assert len(cth.parse_page(page, role="past", page_url=cth.PAST_URL)) == 2
    assert common.run_person_names() is not None  # the output parse does note the subject


def test_a_run_with_page_files_writes_what_a_later_skip_fetch_run_writes(env, monkeypatch):
    # The check of the past page runs before the current page's output parse. If it noted the
    # past subject, the current page's prose would be judged against a name it was not judged
    # against before this change, or in a later --skip-fetch run.
    current = env.save(
        "current.html",
        register_page("current", 3).replace(
            "Must report monthly.", "Ownership passed to Sampleby.", 1
        ),
    )
    past = env.save("past.html", register_page("past", 2).replace(entry(0, "past"), INDIVIDUAL))
    assert cth.main(["--current-file", str(current), "--past-file", str(past)]) == 0
    with_files = env.csv.read_bytes()
    monkeypatch.setattr(common, "_RUN_NAMES", None)
    monkeypatch.setattr(common, "_WITHHELD_NAME_STRINGS", set())
    monkeypatch.setattr(common, "_WITHHELD_NAME_VALUES", common._InMemory())
    assert cth.main(["--skip-fetch"]) == 0
    assert env.csv.read_bytes() == with_files
    assert "quinn" not in with_files.decode("utf-8").lower()  # the individual stays withheld


def test_a_missing_file_writes_nothing(last_good):
    before = listing(last_good.src)
    good = last_good.save("current.html", register_page("current", 12))
    missing = last_good.src.parent / "not-saved.html"
    assert cth.main(["--current-file", str(good), "--past-file", str(missing)]) == 2
    assert listing(last_good.src) == before  # the good current page is not archived either
    assert not last_good.processed.exists()


def test_skip_fetch_ignores_the_page_files(last_good, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    before = listing(last_good.src)
    bad = last_good.save("current.html", BOT_CHECK)
    assert cth.main(["--skip-fetch", "--current-file", str(bad), "--accept-shrink"]) == 0
    assert listing(last_good.src) == before
    assert "ignored with --skip-fetch" in caplog.text


# --- the shrink guard --------------------------------------------------------------------------


def test_a_page_cut_short_is_refused_by_the_shrink_guard(last_good, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    before = listing(last_good.src)
    # Cut short, but its own count agrees with what it holds: only the shrink guard sees it.
    short = register_page("current", 4)
    assert cth.page_problem(short, "current") is None
    given = last_good.save("current.html", short)
    assert cth.main(["--current-file", str(given)]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(last_good.src) == before
    assert per_role(last_good.csv) == {"current": 10, "past": 6}
    lines = refused_lines(caplog)
    assert len(lines) == 1 and "4 rows against 10 in the last good copy" in lines[0].getMessage()
    assert "4 rows against 10" in json.loads(last_good.prov.read_text())["notes"]


def test_accept_shrink_archives_the_page_and_marks_its_sidecar(last_good):
    short = register_page("current", 4)
    given = last_good.save("current.html", short)
    assert cth.main(["--current-file", str(given), "--accept-shrink"]) == 0
    new = last_good.src / f"{NEW_STAMP}-current.html"
    assert new.read_bytes() == short.encode("utf-8")
    assert json.loads(Path(f"{new}.meta.json").read_text())["shrink_accepted"] is True
    assert per_role(last_good.csv) == {"current": 4, "past": 6}
    # A later --skip-fetch run keeps the accepted page: the mark lifts the shrink check.
    common.reset_skipped_snapshots()
    assert cth.main(["--skip-fetch"]) == 0
    assert common.skipped_snapshots() == []
    assert snapshots_of(last_good.csv, "current") == {rel(new)}


def test_the_shrink_guard_on_the_genuine_page(genuine, env):
    current = put_snapshot(env.src, f"{OLD}-current.html", genuine["current"])
    put_snapshot(env.src, f"{OLD}-past.html", genuine["past"])
    total = cth._judge_page(genuine["current"], "current")[1]
    smaller = _view(
        genuine["current"], keep=50, header="Now showing 1 - {kept} of {kept} services."
    )
    given = env.save("current.html", smaller)
    before = listing(env.src)
    assert cth.main(["--current-file", str(given)]) == common.EXIT_KEPT_LAST_GOOD
    assert listing(env.src) == before
    assert snapshots_of(env.csv, "current") == {rel(current)}
    assert per_role(env.csv)["current"] == total


def test_a_shrunk_snapshot_on_disk_is_skipped_unless_it_was_accepted(last_good):
    shrunk = put_snapshot(last_good.src, f"{BAD}-current.html", register_page("current", 4))
    assert cth.main(["--skip-fetch"]) == 0
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}
    prov = json.loads(last_good.prov.read_text())
    assert (
        f"Newer current snapshots skipped as unusable: {shrunk.name} (4 rows against 10"
        in (prov["notes"])
    )
    # The same file archived with --accept-shrink is used.
    meta_path = Path(f"{shrunk}.meta.json")
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**meta, "shrink_accepted": True}))
    assert cth.main(["--skip-fetch"]) == 0
    assert snapshots_of(last_good.csv, "current") == {rel(shrunk)}
    assert per_role(last_good.csv) == {"current": 4, "past": 6}


# --- --skip-fetch: a bad file already on disk is skipped ---------------------------------------


def test_a_bad_file_on_disk_is_skipped_by_skip_fetch(last_good, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    bad = put_snapshot(last_good.src, f"{BAD}-current.html", BOT_CHECK)
    common.reset_skipped_snapshots()
    assert cth.main(["--skip-fetch"]) == 0  # reparse_offline treats non-zero as a failure
    reason = cth.WRONG_PAGE.format(role="current")
    assert common.skipped_snapshots() == [
        {"source": cth.SOURCE, "unit": "current", "file": bad.name, "reason": reason}
    ]
    assert per_role(last_good.csv) == {"current": 10, "past": 6}
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}
    prov = json.loads(last_good.prov.read_text())
    assert prov["raw_inputs"] == [rel(last_good.current), rel(last_good.past)]
    assert prov["notes"].endswith(
        f"Newer current snapshots skipped as unusable: {bad.name} ({reason})."
    )
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any(bad.name in r.getMessage() for r in warnings)
    assert "sampleton" not in caplog.text.lower()
    assert "sampleton" not in last_good.prov.read_text().lower()


def test_a_snapshot_with_an_unreadable_sidecar_is_skipped(last_good):
    newer = put_snapshot(last_good.src, f"{BAD}-current.html", register_page("current", 11))
    Path(f"{newer}.meta.json").write_text("{not json")
    common.reset_skipped_snapshots()
    assert cth.main(["--skip-fetch"]) == 0
    assert common.skipped_snapshots()[0]["reason"] == cth.SIDECAR_UNREADABLE
    assert snapshots_of(last_good.csv, "current") == {rel(last_good.current)}


def test_a_newer_good_snapshot_is_used(last_good):
    newer = put_snapshot(last_good.src, f"{BAD}-past.html", register_page("past", 9))
    assert cth.main(["--skip-fetch"]) == 0
    assert per_role(last_good.csv) == {"current": 10, "past": 9}
    assert json.loads(last_good.prov.read_text())["notes"] == cth.BASE_NOTES
    assert snapshots_of(last_good.csv, "past") == {rel(newer)}


# --- fail closed --------------------------------------------------------------------------------


def test_with_only_bad_snapshots_the_collector_fails_closed(env):
    put_snapshot(env.src, f"{OLD}-current.html", BOT_CHECK)
    put_snapshot(env.src, f"{OLD}-past.html", register_page("past", 6, close=False))
    before = previous_output(env)
    assert cth.main(["--skip-fetch"]) == 1
    assert (env.csv.read_bytes(), env.prov.read_bytes()) == before


def test_a_role_with_only_bad_snapshots_fails_closed_even_when_the_other_is_good(env):
    put_snapshot(env.src, f"{OLD}-current.html", BOT_CHECK)
    put_snapshot(env.src, f"{OLD}-past.html", register_page("past", 6))
    before = previous_output(env)
    assert cth.main(["--skip-fetch"]) == 1
    assert (env.csv.read_bytes(), env.prov.read_bytes()) == before


def test_a_refused_page_with_no_good_snapshot_fails_closed(env):
    bad = env.save("current.html", BOT_CHECK)
    past = env.save("past.html", register_page("past", 6))
    assert cth.main(["--current-file", str(bad), "--past-file", str(past)]) == 1
    # The good past page passed its checks and is archived; the bad one is not.
    assert sorted(p.name for p in env.src.iterdir()) == [
        f"{NEW_STAMP}-past.html",
        f"{NEW_STAMP}-past.html.meta.json",
    ]
    assert not env.processed.exists()


def test_a_role_never_captured_is_reported_as_before(env):
    put_snapshot(env.src, f"{OLD}-current.html", register_page("current", 10))
    assert cth.main(["--skip-fetch"]) == 0
    assert per_role(env.csv) == {"current": 10}
    assert (
        json.loads(env.prov.read_text())["notes"] == f"{cth.BASE_NOTES} Pages not captured: past."
    )


# --- network mode -------------------------------------------------------------------------------


def test_network_mode_a_bad_page_is_not_written(last_good, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="scrapers")
    pages = {
        cth.CURRENT_URL: network_page(
            "current", BOT_CHECK, final_url="https://www.education.gov.au/challenge"
        ),
        cth.PAST_URL: network_page("past", register_page("past", 7)),
    }
    monkeypatch.setattr(cth, "fetch", lambda url, **kwargs: pages[url])
    assert cth.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert not (last_good.src / f"{NEW_STAMP}-current.html").exists()
    past_meta = json.loads(
        Path(f"{last_good.src / f'{NEW_STAMP}-past.html'}.meta.json").read_text()
    )
    assert past_meta["status"] == 200
    assert per_role(last_good.csv) == {"current": 10, "past": 7}
    message = refused_lines(caplog)[0].getMessage()
    assert "HTTP 200" in message and "final_url https://www.education.gov.au/challenge" in message


def test_network_mode_a_page_that_cannot_be_fetched_keeps_its_last_snapshot(last_good, monkeypatch):
    def serve(url, **kwargs):
        if url == cth.CURRENT_URL:
            raise httpx.ConnectError("unreachable")
        return network_page("past", register_page("past", 7))

    monkeypatch.setattr(cth, "fetch", serve)
    assert cth.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert per_role(last_good.csv) == {"current": 10, "past": 7}
    assert (
        f"The current page could not be fetched; the last good snapshot {last_good.current.name} "
        "was used." in json.loads(last_good.prov.read_text())["notes"]
    )


# --- the output from the genuine snapshots ---------------------------------------------------


def _reset_names() -> None:
    common.reset_run_names()
    common.set_person_names(None)
    common.reset_withheld_names()
    common.reset_skipped_snapshots()


def _newest_without_judging(candidates, *args, **kwargs):
    """The selection rule from before the checks existed: the newest candidate, unjudged."""
    return candidates[-1] if candidates else None


def put_later_copy(root: Path, role: str) -> Path:
    """Beside the copy of the pinned page of `role` under root/data/raw, a later genuine copy of
    it: the pinned bytes, then a comment after the closing html tag. The collector archives it as
    it archives a page given with --current-file / --past-file (_fetched_from_file, then
    write_page_snapshot) with the clock at LATER_AT, so the file is named as the collector names a
    snapshot of the role and its sidecar's fetched_at, bytes and sha256 are the collector's own."""
    src = root / "data" / "raw" / cth.SOURCE
    pinned = (src / PINNED_PAGES[role]).read_bytes()
    assert pinned.rstrip().endswith(b"</html>"), "the comment must follow the closing html tag"
    saved = root / "saves" / f"{role}.html"  # a browser save, outside data/raw
    saved.parent.mkdir(exist_ok=True)
    saved.write_bytes(pinned + LATER_COMMENT)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(common, "utc_now", lambda: datetime.fromisoformat(LATER_AT))
        mp.setattr(cth, "RAW_DIR", src.parent)
        mp.setattr(cth, "PROJECT_ROOT", root)
        fetched = cth._fetched_from_file(saved, cth.PAGES[role])
        path = cth.write_page_snapshot(fetched, common.utc_stamp(), role)
    assert path == src / LATER_PAGES[role], path.name
    return path


def skip_fetch_run(root: Path, *, checked: bool = True) -> SimpleNamespace:
    """main(["--skip-fetch"]) over the snapshots under root/data/raw, writing under root: with the
    full checks, or (checked=False) with selection reduced to the newest file. Also returned: each
    choice selection made for a role, as (the candidates, the file chosen); what the collector
    judged for each role, in order, as (file, reason, rows); and every shrink comparison it made,
    as (rows, rows of the older copy, reason)."""
    raw = root / "data" / "raw"
    src = raw / cth.SOURCE
    processed = root / "data" / "processed"
    pages = sorted(src.glob("*.html"))
    files = {p.read_text(encoding="utf-8", errors="replace"): p.name for p in pages}
    assert len(files) == len(pages)  # no two files hold the same text, so a text names its file
    choices: dict[str, list[tuple[list[str], str | None]]] = {role: [] for role in cth.PAGES}
    judged: dict[str, list[tuple[str, str | None, int]]] = {role: [] for role in cth.PAGES}
    shrink_checks: list[tuple[int, int | None, str | None]] = []
    select_snapshot, judge_page, shrink_problem = (
        cth.select_snapshot,
        cth._judge_page,
        cth.shrink_problem,
    )

    def recording_select(role, candidates):
        chosen, rows, skipped = select_snapshot(role, candidates)
        choices[role].append(([p.name for p in candidates], chosen.name if chosen else None))
        return chosen, rows, skipped

    def recording_judge(html, role):
        reason, rows = judge_page(html, role)
        judged[role].append((files.get(html, "(not a file on disk)"), reason, rows))
        return reason, rows

    def recording_shrink(new_rows, previous_rows, **kwargs):
        reason = shrink_problem(new_rows, previous_rows, **kwargs)
        shrink_checks.append((new_rows, previous_rows, reason))
        return reason

    _reset_names()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(cth, "RAW_DIR", raw)
        mp.setattr(cth, "PROJECT_ROOT", root)
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
        mp.setattr(cth, "fetch", _no_network)
        mp.setattr(cth, "select_snapshot", recording_select)
        mp.setattr(cth, "_judge_page", recording_judge)
        mp.setattr(cth, "shrink_problem", recording_shrink)
        no_name_tables(mp, root)
        if not checked:
            mp.setattr(common, "newest_usable", _newest_without_judging)
            if hasattr(cth, "newest_usable"):
                mp.setattr(cth, "newest_usable", _newest_without_judging)
        code = cth.main(["--skip-fetch"])
        skipped = common.skipped_snapshots()
    _reset_names()
    csv_path = processed / f"{cth.OUTPUT_NAME}.csv"
    return SimpleNamespace(
        code=code,
        skipped=skipped,
        src=src,
        csv_path=csv_path,
        csv=csv_path.read_bytes(),
        provenance=json.loads((processed / f"{cth.OUTPUT_NAME}.provenance.json").read_text()),
        choices=choices,
        judged=judged,
        shrink_checks=shrink_checks,
    )


@pytest.fixture(scope="module")
def genuine_run(tmp_path_factory):
    """main(["--skip-fetch"]) twice in separate tmp roots, each over copies of the pinned snapshots
    with a later genuine copy of each page beside it, so selection has a choice to make: "normal"
    with the full checks, and "reference" with selection reduced to the newest file."""
    out = {}
    for label in ("normal", "reference"):
        root = tmp_path_factory.mktemp(label)
        copy_pinned(root / "data" / "raw")
        for role in cth.PAGES:
            put_later_copy(root, role)
        out[label] = skip_fetch_run(root, checked=label == "normal")
    return SimpleNamespace(**out)


def origin(snapshot: Path) -> tuple[str, str]:
    """What a row read from `snapshot` says of where it came from: its source_snapshot and the
    captured_at in the snapshot's own sidecar."""
    sidecar = json.loads(Path(f"{snapshot}.meta.json").read_text())
    return rel(snapshot), sidecar["fetched_at"]


def origins(path: Path, role: str) -> set[tuple[str, str]]:
    """The (source_snapshot, captured_at) pairs on the rows of `role` in an output."""
    return {
        (r["source_snapshot"], r["captured_at"])
        for r in csv_rows(path)
        if r["period_label"] == role
    }


def test_the_output_from_the_genuine_snapshots_is_byte_identical_to_the_unchecked_selection(
    genuine_run,
):
    run, reference = genuine_run.normal, genuine_run.reference
    assert run.code == 0 and run.skipped == []
    assert reference.code == 0 and reference.skipped == []
    assert run.csv == reference.csv
    # Two snapshots of each role were on disk, and both runs chose the later one.
    assert run.provenance["raw_inputs"] == [
        f"data/raw/{cth.SOURCE}/{LATER_PAGES[role]}" for role in cth.PAGES
    ]
    for key in ("raw_inputs", "notes", "names_withheld"):
        assert run.provenance[key] == reference.provenance[key], key
    assert run.provenance["notes"] == cth.BASE_NOTES  # nothing skipped, nothing refused
    choice = {
        role: [([PINNED_PAGES[role], LATER_PAGES[role]], LATER_PAGES[role])] for role in cth.PAGES
    }
    assert run.choices == choice
    assert reference.choices == choice
    count = per_role(run.csv_path)
    assert set(count) == set(cth.PAGES)
    for role in cth.PAGES:
        # The later copy is the pinned page and a trailing comment, with a sidecar that agrees.
        later = run.src / LATER_PAGES[role]
        data = later.read_bytes()
        sidecar = json.loads(Path(f"{later}.meta.json").read_text())
        assert data == (run.src / PINNED_PAGES[role]).read_bytes() + LATER_COMMENT
        assert sidecar["bytes"] == len(data)
        assert sidecar["sha256"] == hashlib.sha256(data).hexdigest()
        assert sidecar["fetched_at"] == LATER_AT
        assert common.utc_stamp(datetime.fromisoformat(sidecar["fetched_at"])) == LATER
        # Every row of the role was read from it.
        assert origins(run.csv_path, role) == {origin(later)}
        # The checked run chose by its checks: it judged the later copy, then the pinned page
        # below it, and found both whole, with the rows that reached the output.
        assert run.judged[role] == [
            (LATER_PAGES[role], None, count[role]),
            (PINNED_PAGES[role], None, count[role]),
        ]
        # The reference chose without them: it never read the pinned page below the newest file.
        assert PINNED_PAGES[role] not in {name for name, _, _ in reference.judged[role]}
    # One shrink comparison for each role in the checked run, the later copy against the pinned
    # page below it, and none in the reference.
    assert run.shrink_checks == [(count[role], count[role], None) for role in cth.PAGES]
    assert reference.shrink_checks == []


def _facts(path: Path) -> list[dict[str, str]]:
    """The rows of an output without the two columns that say which snapshot a row was read from."""
    return [
        {k: v for k, v in row.items() if k not in ("source_snapshot", "captured_at")}
        for row in csv_rows(path)
    ]


@pytest.mark.parametrize("bad_role", list(cth.PAGES))
def test_a_later_bot_check_page_is_skipped_and_the_other_role_keeps_its_later_copy(
    bad_role, genuine_run, tmp_path, caplog
):
    caplog.set_level(logging.INFO, logger="scrapers")
    (good_role,) = (role for role in cth.PAGES if role != bad_role)
    src = copy_pinned(tmp_path / "data" / "raw")
    bad = put_snapshot(src, LATER_PAGES[bad_role], BOT_CHECK)
    later = put_later_copy(tmp_path, good_role)
    run = skip_fetch_run(tmp_path)
    assert run.code == 0  # reparse_offline treats non-zero as a failure
    reason = cth.WRONG_PAGE.format(role=bad_role)
    assert run.skipped == [
        {"source": cth.SOURCE, "unit": bad_role, "file": bad.name, "reason": reason}
    ]
    # The role with the bad page falls back to its pinned page; the other keeps its later copy.
    used = {bad_role: src / PINNED_PAGES[bad_role], good_role: later}
    assert run.choices == {
        role: [([PINNED_PAGES[role], LATER_PAGES[role]], used[role].name)] for role in cth.PAGES
    }
    assert run.provenance["raw_inputs"] == [rel(used[role]) for role in cth.PAGES]
    assert run.provenance["notes"] == (
        f"{cth.BASE_NOTES} Newer {bad_role} snapshots skipped as unusable: {bad.name} ({reason})."
    )
    for role in cth.PAGES:
        assert origins(run.csv_path, role) == {origin(used[role])}
    # The bot-check page was refused as not the register; the pinned page below it was judged
    # whole and, being the oldest copy, had nothing to be compared with. The other role's later
    # copy was judged whole and compared with the pinned page below it, as in the genuine run.
    count = per_role(run.csv_path)
    assert run.judged[bad_role] == [
        (bad.name, reason, 0),
        (PINNED_PAGES[bad_role], None, count[bad_role]),
    ]
    assert run.judged[good_role] == [
        (LATER_PAGES[good_role], None, count[good_role]),
        (PINNED_PAGES[good_role], None, count[good_role]),
    ]
    assert run.shrink_checks == [(count[good_role], count[good_role], None)]
    # Nothing else differs from the run in which every later copy was genuine.
    assert _facts(run.csv_path) == _facts(genuine_run.normal.csv_path)
    assert run.provenance["names_withheld"] == genuine_run.normal.provenance["names_withheld"]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(bad.name in message and reason in message for message in warnings)
    assert "sampleton" not in caplog.text.lower()  # no text of the bad page in any log line
    assert "sampleton" not in json.dumps(run.provenance).lower()
