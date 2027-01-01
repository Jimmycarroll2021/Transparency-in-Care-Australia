"""Snapshot safety for the Tasmania (ECU) collector: check before writing, newest usable snapshot.

Every test runs in tmp_path: snapshots, sidecars and processed outputs are written there only.
Real snapshots in data/raw/tas-enforcement/ are read (and copied into tmp_path), never written.

These tests must keep passing after the weekly job archives a newer genuine snapshot. So a test
that names the snapshot it expects copies only the pinned names (a committed raw file, and raw
files are immutable), and every planted file, like the name write_snapshot gives a fetched page, is
dated 2099, after any real snapshot. No test globs data/raw/tas-enforcement/ and no test reads
data/processed/: the byte-identical test builds its reference in the test session.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from scrapers import common
from scrapers import parse_tas_enforcement as tas
from scrapers.common import Fetched

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / tas.SOURCE
GENUINE = "2026-10-29T0819Z.html"  # a committed genuine snapshot: raw files are immutable
# Every raw input the tests read, pinned by name. Raw files are immutable, so these names stay
# valid; newer snapshots archived later are never read.
PINNED = (GENUINE, f"{GENUINE}.meta.json")
NOW = datetime(2099, 1, 1, 5, 0, tzinfo=timezone.utc)  # after any real snapshot
WRITTEN = "2099-01-01T0500Z.html"  # the name write_snapshot gives a page fetched at NOW
PLANTED = "2099-01-01T0300Z.html"  # a file already on disk, newer than any real snapshot
OLDER_PLANTED = "2099-01-01T0200Z.html"

# What the pinned genuine page publishes.
GENUINE_ROW = {
    "source_snapshot": f"data/raw/{tas.SOURCE}/{GENUINE}",
    "service_approval_number": "SE-00009943",
    "provider_approval_number": "PR-00005936",
    "action_type": "emergency_action_notice",
    "action_type_raw": "Emergency Action Notice",
    "notes": "outcome printed: requirements of the Emergency Action Notice satisfied",
}

# Text that appears only in the body of the fake bad pages: it must never reach a log or a note.
PAGE_TEXT = "Incident reference QX7 for this request"
# What WordPress sends on a PHP fatal error after the headers have gone: the status stays 200 and
# the partial page is followed by wp_die()'s own complete error document, <html> to </html>.
WP_DIE_TEXT = "There has been a critical error on this website."
WP_DIE = (
    '<!DOCTYPE html>\n<html dir="ltr" lang="en-US">\n<head>\n'
    '<meta http-equiv="Content-Type" content="text/html; charset=utf-8" />\n'
    "<title>WordPress &rsaquo; Error</title>\n</head>\n"
    f'<body id="error-page">\n<div class="wp-die-message"><p>{WP_DIE_TEXT}</p></div></body>\n'
    "</html>\n"
)


# ---- pages ------------------------------------------------------------------------------------


def register_page(entries: int, *, readable: bool = True) -> str:
    """A complete register page in the genuine page's shape (title, h1, canonical link, <main>,
    then the sidebar and the site footer), with `entries` printed entries. readable=False labels
    them as the archived entries are ('Name of the Service'), which the parser does not read."""
    label = "Service name and number" if readable else "Name of the Service"
    blocks = "".join(
        f"""
<h3>Enforcement Action:</h3>
<p>{label}: Example Early Learning Centre {i}, SE-{40000000 + i:08d}</p>
<p>Address of the Service: {i} Example Street, Hobart, Tasmania 7000</p>
<p>Approved Provider name and number: Example Early Learning Pty Ltd, PR-{40000000 + i:08d}</p>
<p>Nature of the enforcement action: Compliance Notice</p>
<p>Reason for taking the enforcement action: Ratios not maintained</p>
<p>Enforcement action taken and date issued: Compliance notice issued - 19 May 2025</p>
"""
        for i in range(entries)
    )
    return f"""<!DOCTYPE html>
<html lang="en-AU"><head><meta charset="UTF-8">
<title>{tas.REGISTER_HEADING} - Education and Care</title>
<link rel="canonical" href="{tas.INDEX_URL}">
</head><body>
<nav><ul><li><a href="{tas.INDEX_URL}">{tas.REGISTER_HEADING}</a></li></ul></nav>
<div class="titleblock"><h1 class="page-title">{tas.REGISTER_HEADING}</h1></div>
<main id="main" class="site-main"><article><div class="entry-content">
<h2>National Quality Framework - Current Enforcement Action</h2>
<p>There are no current Enforcement Actions.</p>
<h2>National Quality Framework - Enforcement Action Requirements Satisfied</h2>
{blocks}
</div></article></main>
<aside><h2 class="widget-title">Families and Communities</h2></aside>
<footer id="colophon" class="site-footer"><p>This page was last updated on 1 January 2099.</p>
</footer>
</body>
</html>
"""


def challenge_page() -> str:
    """A bot-check page answered with HTTP 200, the size of the QLD page of 10 Dec 2026."""
    head = (
        "<!DOCTYPE html><html><head><title>Request unsuccessful</title></head><body>"
        f"<h1>Please wait</h1><p>{PAGE_TEXT}</p><p>"
    )
    tail = "</p></body></html>"
    return head + "x" * (10_576 - len(head) - len(tail)) + tail


def soft_404_page() -> str:
    """A 'not found' page in the site's own theme (no canonical link, as WordPress gives a 404
    page): its menus still carry the register heading."""
    page = (
        register_page(0)
        .replace(f"<title>{tas.REGISTER_HEADING}", "<title>Page not found")
        .replace(f'page-title">{tas.REGISTER_HEADING}', 'page-title">Page not found')
        .replace(f'<link rel="canonical" href="{tas.INDEX_URL}">\n', "")
    )
    assert "canonical" not in page and f">{tas.REGISTER_HEADING}</a>" in page
    return page


def genuine_html() -> str:
    return (REAL_RAW / GENUINE).read_text(encoding="utf-8", errors="replace")


def cut_pages() -> dict[str, str]:
    """The genuine page cut short, then closed again as a server can close it: by WordPress's
    error document (a PHP fatal error after the headers are sent) or by bare closing tags."""
    html = genuine_html()
    readable = html.index("Service name and number")  # the one entry the parser reads
    nature = html.index("Nature of the enforcement action", readable)
    provider = html.index("Approved Provider name and number", readable)
    first_entry = html.index("Nature of the enforcement action") - 400
    archive = html.index("<blockquote", html.index("accordion-menu")) + 200
    return {
        "inside the readable entry + error document": html[:nature] + WP_DIE,
        "before its provider line + error document": html[:provider] + WP_DIE,
        "before the first entry + error document": html[:first_entry] + WP_DIE,
        "before the first entry + bare closing tags": html[:first_entry]
        + "</div></main></body></html>",
        "inside the archive + error document": html[:archive] + WP_DIE,
    }


CUTS = (
    "inside the readable entry + error document",
    "before its provider line + error document",
    "before the first entry + error document",
    "before the first entry + bare closing tags",
    "inside the archive + error document",
)
SECOND_DOCUMENT = "page cut short: another html document follows the page"
NO_FOOTER = "page cut short: no page footer after the main content"
NO_END = "page cut short: the document does not end with </html>"


def no_entry_page() -> str:
    """The genuine page, complete, with every entry taken out: a register page that prints no
    entry (its Current section already says there are none)."""
    html = genuine_html()
    start = html.index("</h2>", html.index("Enforcement Action Requirements Satisfied")) + 5
    end = html.index("</main>")
    return (
        html[:start]
        + "<p>There are no enforcement actions with requirements satisfied.</p></div></article>"
        + html[end:]
    )


# ---- environment ------------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path, monkeypatch):
    """main() pointed at tmp_path: raw snapshots, processed outputs, reparse marker; no network."""
    raw = tmp_path / "data" / "raw"
    src = raw / tas.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(tas, "RAW_DIR", raw)
    monkeypatch.setattr(tas, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_now", lambda: NOW)
    monkeypatch.setattr(tas, "fetch", lambda *a, **k: pytest.fail("no network in tests"))
    common.reset_skipped_snapshots()
    yield SimpleNamespace(root=tmp_path, src=src, processed=processed)
    common.reset_skipped_snapshots()


def put(src: Path, name: str, html: str, **meta) -> Path:
    """A snapshot and its sidecar, as write_snapshot leaves them."""
    path = src / name
    path.write_text(html, encoding="utf-8")
    sidecar = {
        "source": tas.SOURCE,
        "url": tas.INDEX_URL,
        "final_url": tas.INDEX_URL,
        "status": 200,
        "fetched_at": f"{name[:10]}T00:00:00+00:00",
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return path


def copy_genuine(src: Path) -> str:
    """Only the committed genuine snapshot and its sidecar, so that a test naming the snapshot
    it expects does not depend on which newer real snapshots exist."""
    for name in PINNED:
        (src / name).write_bytes((REAL_RAW / name).read_bytes())
    return GENUINE


def serve(monkeypatch, html: str, *, status: int = 200, final_url: str = tas.INDEX_URL):
    fetched = Fetched(
        url=tas.INDEX_URL,
        final_url=final_url,
        status=status,
        content=html.encode("utf-8"),
        content_type="text/html; charset=UTF-8",
        last_modified=None,
        etag=None,
        fetched_at=NOW.isoformat(),
    )
    monkeypatch.setattr(tas, "fetch", lambda url, **kwargs: fetched)
    return fetched


def data_files(src: Path) -> list[str]:
    return sorted(p.name for p in src.iterdir() if not p.name.endswith(".meta.json"))


def published(env) -> list[dict[str, str]]:
    with (env.processed / f"{tas.OUTPUT_NAME}.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def assert_published_from(env, snapshot: str = GENUINE) -> None:
    """The outputs hold the genuine page's one row, read from `snapshot`."""
    rows = published(env)
    assert len(rows) == 1
    expected = {**GENUINE_ROW, "source_snapshot": f"data/raw/{tas.SOURCE}/{snapshot}"}
    assert {key: rows[0][key] for key in expected} == expected
    assert provenance(env)["raw_inputs"] == [expected["source_snapshot"]]


def provenance(env) -> dict:
    return json.loads((env.processed / f"{tas.OUTPUT_NAME}.provenance.json").read_text())


def seed_outputs(env) -> tuple[Path, Path]:
    env.processed.mkdir(parents=True, exist_ok=True)
    out = env.processed / f"{tas.OUTPUT_NAME}.csv"
    prov = env.processed / f"{tas.OUTPUT_NAME}.provenance.json"
    out.write_text("previous good csv\n", encoding="utf-8")
    prov.write_text('{"previous": "good provenance"}\n', encoding="utf-8")
    return out, prov


def refusals(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if "fetched page refused" in r.getMessage()]


# ---- the validity check -----------------------------------------------------------------------


def test_every_pinned_genuine_snapshot_passes_the_check():
    paths = [REAL_RAW / name for name in PINNED if name.endswith(".html")]
    assert paths and all(path.exists() for path in paths)
    for path in paths:
        meta = json.loads(Path(f"{path}.meta.json").read_text())
        html = path.read_text(encoding="utf-8", errors="replace")
        assert tas.page_problem(html) is None, path.name
        assert (
            tas.page_problem(html, status=meta.get("status"), final_url=meta.get("final_url"))
            is None
        ), path.name
    # The selection check too: each one prints entries, and none shrank.
    snapshots = tas._Snapshots(paths)
    assert all(snapshots.problem(p) is None for p in paths)


def test_the_check_tells_not_the_register_from_a_page_the_parser_cannot_read():
    html = genuine_html()
    not_register = [
        challenge_page(),
        soft_404_page(),  # the register heading is still in its menus
        "",
    ]
    for page in not_register:
        assert tas.page_problem(page).startswith("not the register page"), page[:40]
    assert tas.page_problem(html, status=202).startswith("not the register page")
    assert tas.page_problem(
        html, final_url="https://educationandcare.tas.gov.au/?challenge=1"
    ).startswith("not the register page")
    moved = html.replace(
        f'rel="canonical" href="{tas.INDEX_URL}"',
        'rel="canonical" href="https://educationandcare.tas.gov.au/families-and-communities/"',
    )
    assert moved != html
    assert tas.page_problem(moved) == "not the register page: canonical link names another page"
    # The page shell (title, heading, menus) renders but the register content does not.
    shell = (
        register_page(0)
        .replace("Current Enforcement Action", "Current Information")
        .replace("Enforcement Action Requirements Satisfied", "Requirements Satisfied")
    )
    assert tas.page_problem(shell) == "not the register page: no enforcement action sections"

    # Markers present, entries printed, none readable: the parser needs updating, not the page.
    relabelled = html.replace("Service name and number", "Name of the Service")
    assert tas.page_problem(relabelled).startswith("register page the parser cannot read")
    assert tas.page_problem(register_page(3, readable=False)).startswith(
        "register page the parser cannot read"
    )

    # A page cut short is refused even where the parser would still find (invented) values.
    assert tas.parse_page(html[:105_470])  # the checker's example: values not on the page
    for cut in (5_000, 99_000, 105_470, 130_000):
        assert tas.page_problem(html[:cut]) == NO_END


def test_a_page_cut_short_is_refused_even_when_something_closes_it():
    pages = cut_pages()
    # Why it matters. Cut inside the readable entry, the parser publishes its own defaults: the
    # full page says Emergency Action Notice. Cut before its provider line, it says the provider
    # is not printed. Cut before the first entry, the page prints no entry at all.
    assert tas.parse_page(genuine_html())[0]["action_type"] == "emergency_action_notice"
    row = tas.parse_page(pages["inside the readable entry + error document"])[0]
    assert (row["action_type"], row["action_type_raw"]) == ("other", "Compliance action")
    row = tas.parse_page(pages["before its provider line + error document"])[0]
    assert row["provider_approval_number"] is None
    assert row["notes"] == "provider name not printed"
    assert tas.parse_page(pages["before the first entry + bare closing tags"]) == []

    # Each page ends with </html>, yet each is refused as a page cut short.
    expected = {name: SECOND_DOCUMENT for name in CUTS}
    expected["before the first entry + bare closing tags"] = NO_FOOTER
    for name in CUTS:
        assert pages[name].rstrip().endswith("</html>"), name
        assert tas.page_problem(pages[name]) == expected[name], name


def test_comments_after_the_document_are_not_a_second_document():
    html = genuine_html()
    # A cache plugin can sign the page after </html>; an old theme can wrap <html> in a comment.
    cached = html + "<!-- Dynamic page generated in 0.4 seconds. -->\n<!-- Cached page -->\n"
    assert tas.page_problem(cached) is None
    start_tag = '<html lang="en-AU">'
    conditional = html.replace(
        start_tag, f'<!--[if lt IE 9]><html class="ie8"><![endif]-->\n{start_tag}', 1
    )
    assert conditional.count("<html") == 2 and tas.page_problem(conditional) is None
    assert tas.page_problem(html + "<!-- Cached page gen") == NO_END


def test_a_register_page_that_prints_no_entry_passes_the_check_but_is_not_used():
    # Actions are archived and in time removed: zero rows is legitimate for a genuine page, so the
    # validity check does not require rows. The collector still never publishes an empty table.
    for page in (register_page(0), no_entry_page()):
        assert tas.page_problem(page) is None
        reason, rows = tas._check_page(page)
        assert rows == 0 and tas.parse_page(page) == []
        assert tas._usable_problem(reason, rows) == tas.NO_ENTRY
    assert tas.page_problem(register_page(2)) is None
    assert len(tas.parse_page(register_page(2))) == 2
    assert tas._usable_problem(*tas._check_page(register_page(2))) is None


def test_reasons_never_carry_page_text():
    pages = [challenge_page(), soft_404_page(), genuine_html()[:50_000], *cut_pages().values()]
    for page in pages:
        reason = tas.page_problem(page)
        assert reason and PAGE_TEXT not in reason and "Page not found" not in reason
        assert WP_DIE_TEXT not in reason and "WordPress" not in reason


def test_the_check_is_pure(monkeypatch):
    # parse_page notes a withheld subject in the in-memory name set; the check must not.
    monkeypatch.setattr(common, "_RUN_NAMES", None)
    page = register_page(1).replace("Example Early Learning Pty Ltd", "Jane Example")
    assert tas.page_problem(page) is None
    assert common.run_person_names() is None
    tas.parse_page(page)
    assert common.run_person_names() is not None  # the test can see a side effect


def test_row_count_matches_the_parser():
    pages = (
        genuine_html(),
        register_page(0),
        register_page(7),
        register_page(3, readable=False),
        no_entry_page(),
    )
    for page in pages:
        _, rows = tas._check_page(page)
        assert rows == len(tas.parse_page(page))


# ---- fetch mode -------------------------------------------------------------------------------


def test_a_non_register_page_is_not_written_and_the_last_good_snapshot_is_used(
    env, monkeypatch, caplog
):
    copy_genuine(env.src)
    fetched = serve(monkeypatch, challenge_page())
    before = sorted(p.name for p in env.src.iterdir())

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = tas.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert sorted(p.name for p in env.src.iterdir()) == before  # nothing written to data/raw
    assert_published_from(env, GENUINE)
    prov = provenance(env)
    assert "Fetched page refused" in prov["notes"] and GENUINE in prov["notes"]
    assert "not the register page: no register title" in prov["notes"]

    refused = refusals(caplog)
    assert len(refused) == 1 and refused[0].levelno == logging.ERROR
    line = refused[0].getMessage()
    for part in (
        tas.UNIT,
        "not the register page: no register title",
        "HTTP 200",
        f"{len(fetched.content)} bytes",
        tas.INDEX_URL,
        fetched.sha256[:12],
    ):
        assert part in line
    assert PAGE_TEXT not in caplog.text and PAGE_TEXT not in json.dumps(prov)


@pytest.mark.parametrize("cut", CUTS)
def test_a_page_cut_short_and_closed_is_not_written_and_the_last_good_snapshot_is_used(
    env, monkeypatch, caplog, cut
):
    copy_genuine(env.src)
    serve(monkeypatch, cut_pages()[cut])

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert tas.main([]) == 4

    assert data_files(env.src) == [GENUINE]  # never archived
    assert_published_from(env, GENUINE)  # the page's own values, not the parser's defaults
    refused = refusals(caplog)
    assert len(refused) == 1 and refused[0].levelno == logging.ERROR
    assert "page cut short: " in refused[0].getMessage()
    assert "page cut short: " in provenance(env)["notes"]
    assert WP_DIE_TEXT not in caplog.text

    # Every later offline run (reparse_offline) still finds the genuine snapshot and succeeds.
    common.reset_skipped_snapshots()
    assert tas.main(["--skip-fetch"]) == 0
    assert_published_from(env, GENUINE)
    assert common.skipped_snapshots() == []


def test_a_register_page_the_parser_cannot_read_is_refused(env, monkeypatch):
    copy_genuine(env.src)
    serve(monkeypatch, genuine_html().replace("Service name and number", "Name of the Service"))

    assert tas.main([]) == 4
    assert data_files(env.src) == [GENUINE]
    assert "register page the parser cannot read" in provenance(env)["notes"]
    assert_published_from(env, GENUINE)


def test_a_register_page_with_no_entry_is_not_written_and_the_last_good_snapshot_is_used(
    env, monkeypatch, caplog
):
    copy_genuine(env.src)
    serve(monkeypatch, no_entry_page())

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert tas.main([]) == 4

    assert data_files(env.src) == [GENUINE]  # never archived, so never selected later
    assert_published_from(env, GENUINE)
    notes = provenance(env)["notes"]
    assert f"Fetched page refused, not archived ({tas.NO_ENTRY}); " in notes
    refused = refusals(caplog)
    assert len(refused) == 1 and tas.NO_ENTRY in refused[0].getMessage()

    # The next offline run does not fail on it (the 10 Dec 2026 pattern): exit 0.
    common.reset_skipped_snapshots()
    assert tas.main(["--skip-fetch"]) == 0
    assert common.skipped_snapshots() == []


def test_a_refused_page_falls_back_to_the_newest_genuine_snapshot(env, monkeypatch):
    # As once the weekly job has archived a newer genuine copy: that copy is kept, not the first.
    copy_genuine(env.src)
    put(env.src, PLANTED, genuine_html())
    serve(monkeypatch, cut_pages()["inside the readable entry + error document"])

    assert tas.main([]) == 4
    assert data_files(env.src) == [GENUINE, PLANTED]
    assert_published_from(env, PLANTED)


def test_a_shrunk_page_is_refused_unless_accept_shrink(env, monkeypatch):
    # A whole page (every completeness marker there) that lost most of its entries.
    put(env.src, "2026-11-01T0000Z.html", register_page(10))
    serve(monkeypatch, register_page(3))  # complete, but 3 entries against 10

    assert tas.main([]) == 4
    assert data_files(env.src) == ["2026-11-01T0000Z.html"]
    assert len(published(env)) == 10
    assert "3 rows against 10" in provenance(env)["notes"]

    assert tas.main(["--accept-shrink"]) == 0
    assert data_files(env.src) == ["2026-11-01T0000Z.html", WRITTEN]
    sidecar = json.loads((env.src / f"{WRITTEN}.meta.json").read_text())
    assert sidecar["shrink_accepted"] is True
    assert len(published(env)) == 3
    assert provenance(env)["notes"] == tas.PROVENANCE_NOTES

    # The accepted snapshot stays usable when parsed again.
    common.reset_skipped_snapshots()
    assert tas.main(["--skip-fetch"]) == 0
    assert len(published(env)) == 3 and common.skipped_snapshots() == []


def test_accept_shrink_never_lets_a_page_with_no_entry_through(env, monkeypatch):
    put(env.src, "2026-11-01T0000Z.html", register_page(10))
    serve(monkeypatch, register_page(0))

    assert tas.main(["--accept-shrink"]) == 4
    assert data_files(env.src) == ["2026-11-01T0000Z.html"]
    assert len(published(env)) == 10
    assert tas.NO_ENTRY in provenance(env)["notes"]


def test_a_good_page_is_written_and_parsed(env, monkeypatch):
    copy_genuine(env.src)
    serve(monkeypatch, genuine_html())

    assert tas.main([]) == 0
    assert data_files(env.src) == [GENUINE, WRITTEN]
    sidecar = json.loads((env.src / f"{WRITTEN}.meta.json").read_text())
    assert "shrink_accepted" not in sidecar and sidecar["status"] == 200
    assert_published_from(env, WRITTEN)
    assert provenance(env)["notes"] == tas.PROVENANCE_NOTES


def test_accept_shrink_changes_nothing_when_the_page_did_not_shrink(env, monkeypatch):
    copy_genuine(env.src)
    serve(monkeypatch, genuine_html())

    assert tas.main(["--accept-shrink"]) == 0
    assert "shrink_accepted" not in json.loads((env.src / f"{WRITTEN}.meta.json").read_text())


ROBOTS_URL = "https://educationandcare.tas.gov.au/robots.txt"

# How the host can answer: (robots.txt status, robots.txt body, the register page's answer), where
# the page's answer is an HTTP status or an exception the request raises.
FETCH_FAILURES = {
    "HTTP 403": (404, "", 403, f"{tas.FETCH_FAILED}: HTTP 403"),
    "HTTP 503": (404, "", 503, f"{tas.FETCH_FAILED}: HTTP 503"),
    "robots.txt disallows the page": (
        200,
        "User-agent: *\n\nDisallow: /families-and-communities/\n",
        None,
        f"{tas.FETCH_FAILED}: robots.txt disallows it",
    ),
    "robots.txt answers 5xx": (503, "", None, f"{tas.FETCH_FAILED}: robots.txt disallows it"),
    "connection fails": (404, "", httpx.ConnectError, f"{tas.FETCH_FAILED} (ConnectError)"),
    "read times out": (404, "", httpx.ReadTimeout, f"{tas.FETCH_FAILED} (ReadTimeout)"),
}


def host_answers(monkeypatch, robots_status: int, robots_body: str, page) -> list[str]:
    """The real common.fetch, with the host's answers stubbed (no network, no sleeping). Returns
    the list of addresses requested, filled in as the run goes."""
    requested: list[str] = []

    def get(url, **kwargs):
        requested.append(url)
        request = httpx.Request("GET", url)
        if url == ROBOTS_URL:
            return httpx.Response(robots_status, text=robots_body, request=request)
        assert url == tas.INDEX_URL, url
        if isinstance(page, int):
            return httpx.Response(page, text=PAGE_TEXT, request=request)
        raise page("synthetic failure", request=request)

    monkeypatch.setattr(tas, "fetch", common.fetch)
    monkeypatch.setattr(common, "_robots", {})
    monkeypatch.setattr(common, "_crawl_delay", {})
    monkeypatch.setattr(common, "_last_request_at", {})
    monkeypatch.setattr(common.httpx, "get", get)
    monkeypatch.setattr(common.time, "sleep", lambda seconds: None)
    return requested


@pytest.mark.parametrize("kind", FETCH_FAILURES)
def test_a_register_that_cannot_be_fetched_keeps_the_last_good_snapshot(
    env, monkeypatch, caplog, kind
):
    # TAS answered 403 to the collector from 10 Dec 2026: the outputs must still be rebuilt from
    # the last good snapshot, and the run reported with exit 4, like a refused page.
    robots_status, robots_body, page, reason = FETCH_FAILURES[kind]
    copy_genuine(env.src)
    put(env.src, PLANTED, challenge_page())  # a bad newer file is still skipped
    requested = host_answers(monkeypatch, robots_status, robots_body, page)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert tas.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert data_files(env.src) == [GENUINE, PLANTED]  # nothing written to data/raw
    assert_published_from(env, GENUINE)
    notes = provenance(env)["notes"]
    assert f"Register not fetched, nothing archived ({reason}); " in notes
    assert f"last good snapshot {GENUINE} used." in notes
    assert f"newer unusable snapshots skipped: {PLANTED} (" in notes
    assert reason in caplog.text
    assert PAGE_TEXT not in caplog.text and PAGE_TEXT not in notes
    if page is None:  # robots.txt said no: the register page itself is never asked for
        assert requested == [ROBOTS_URL]


@pytest.mark.parametrize("kind", ["HTTP 403", "robots.txt disallows the page"])
def test_a_register_that_cannot_be_fetched_with_no_usable_snapshot_writes_nothing(
    env, monkeypatch, kind
):
    robots_status, robots_body, page, _ = FETCH_FAILURES[kind]
    put(env.src, PLANTED, challenge_page())
    out, prov = seed_outputs(env)
    host_answers(monkeypatch, robots_status, robots_body, page)

    code = tas.main([])
    assert code not in (0, common.EXIT_KEPT_LAST_GOOD)
    assert data_files(env.src) == [PLANTED]
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


def test_a_register_that_cannot_be_fetched_with_no_snapshot_at_all_writes_nothing(env, monkeypatch):
    host_answers(monkeypatch, 404, "", 403)
    code = tas.main([])
    assert code not in (0, common.EXIT_KEPT_LAST_GOOD)
    assert data_files(env.src) == []
    assert not env.processed.exists()


# ---- --skip-fetch -----------------------------------------------------------------------------

BAD_ON_DISK = {
    "challenge page": (challenge_page, "not the register page: no register title"),
    "cut short, closed by an error document": (
        lambda: cut_pages()["inside the readable entry + error document"],
        SECOND_DOCUMENT,
    ),
    "cut before the first entry, closed by bare tags": (
        lambda: cut_pages()["before the first entry + bare closing tags"],
        NO_FOOTER,
    ),
    "register page with no entry": (no_entry_page, tas.NO_ENTRY),
}


@pytest.mark.parametrize("kind", BAD_ON_DISK)
def test_a_bad_file_on_disk_is_skipped_by_skip_fetch(env, kind):
    make_page, reason = BAD_ON_DISK[kind]
    copy_genuine(env.src)
    put(env.src, PLANTED, make_page())

    assert tas.main(["--skip-fetch"]) == 0  # reparse_offline keeps going
    assert_published_from(env, GENUINE)
    prov = provenance(env)
    assert (
        f"Snapshot fallback: parsed {GENUINE}; newer unusable snapshots skipped: "
        f"{PLANTED} ({reason})."
    ) in prov["notes"]
    assert PAGE_TEXT not in json.dumps(prov) and WP_DIE_TEXT not in json.dumps(prov)
    assert common.skipped_snapshots() == [
        {"source": tas.SOURCE, "unit": tas.UNIT, "file": PLANTED, "reason": reason}
    ]


def test_a_shrunk_file_on_disk_is_skipped_unless_its_sidecar_accepts_it(env):
    put(env.src, "2026-11-01T0000Z.html", register_page(10))
    put(env.src, "2026-12-01T0000Z.html", register_page(2))

    assert tas.main(["--skip-fetch"]) == 0
    assert len(published(env)) == 10
    assert "2026-12-01T0000Z.html (2 rows against 10" in provenance(env)["notes"]

    put(env.src, "2026-12-01T0000Z.html", register_page(2), shrink_accepted=True)
    assert tas.main(["--skip-fetch"]) == 0
    assert len(published(env)) == 2
    assert provenance(env)["notes"] == tas.PROVENANCE_NOTES


def test_a_file_with_an_unreadable_sidecar_is_skipped(env):
    copy_genuine(env.src)
    newer = env.src / PLANTED
    newer.write_text(genuine_html(), encoding="utf-8")
    Path(f"{newer}.meta.json").write_text("{not json", encoding="utf-8")

    assert tas.main(["--skip-fetch"]) == 0
    assert f"{PLANTED} ({tas.SIDECAR_UNREADABLE})" in provenance(env)["notes"]
    assert_published_from(env, GENUINE)


# A snapshot's captured_at comes from its sidecar. Without a capture time there, the rows would be
# published with no capture date: such a file is skipped, never parsed.
SIDECARS = {
    "missing": (None, "SIDECAR_MISSING"),
    "not an object": ("[]", "SIDECAR_UNREADABLE"),
    "no fetched_at": ({"status": 200}, "NO_CAPTURE_TIME"),
    "empty fetched_at": ({"status": 200, "fetched_at": ""}, "NO_CAPTURE_TIME"),
    "fetched_at not a time": ({"status": 200, "fetched_at": "last week"}, "NO_CAPTURE_TIME"),
    "fetched_at with no zone": (
        {"status": 200, "fetched_at": "2099-01-01T03:00:00"},
        "NO_CAPTURE_TIME",
    ),
}


def plant_with_sidecar(src: Path, name: str, html: str, sidecar) -> Path:
    path = src / name
    path.write_text(html, encoding="utf-8")
    if sidecar is not None:
        text = sidecar if isinstance(sidecar, str) else json.dumps(sidecar)
        Path(f"{path}.meta.json").write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("kind", SIDECARS)
def test_a_file_whose_sidecar_records_no_capture_time_is_skipped(env, kind):
    sidecar, reason_name = SIDECARS[kind]
    reason = getattr(tas, reason_name)
    copy_genuine(env.src)
    plant_with_sidecar(env.src, PLANTED, genuine_html(), sidecar)

    assert tas.main(["--skip-fetch"]) == 0
    assert_published_from(env, GENUINE)
    assert all(row["captured_at"] for row in published(env))
    assert f"{PLANTED} ({reason})" in provenance(env)["notes"]
    assert common.skipped_snapshots() == [
        {"source": tas.SOURCE, "unit": tas.UNIT, "file": PLANTED, "reason": reason}
    ]


def test_a_file_whose_sidecar_records_no_capture_time_is_not_the_fallback(env, monkeypatch):
    # A fetched page refused: the fallback skips the timeless file for the older genuine one.
    copy_genuine(env.src)
    plant_with_sidecar(env.src, PLANTED, genuine_html(), None)
    serve(monkeypatch, challenge_page())

    assert tas.main([]) == common.EXIT_KEPT_LAST_GOOD
    assert_published_from(env, GENUINE)
    assert f"{PLANTED} ({tas.SIDECAR_MISSING})" in provenance(env)["notes"]


def test_only_files_with_no_capture_time_fail_closed(env):
    plant_with_sidecar(env.src, OLDER_PLANTED, genuine_html(), None)
    plant_with_sidecar(env.src, PLANTED, genuine_html(), {"status": 200})
    out, prov = seed_outputs(env)

    assert tas.main(["--skip-fetch"]) == 1
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


# ---- failing closed ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        (soft_404_page, challenge_page),
        (no_entry_page, lambda: cut_pages()["before the first entry + error document"]),
    ],
    ids=["not the register", "no entry and cut short"],
)
def test_only_bad_snapshots_fail_closed(env, monkeypatch, older, newer):
    put(env.src, OLDER_PLANTED, older())
    put(env.src, PLANTED, newer())
    out, prov = seed_outputs(env)

    assert tas.main(["--skip-fetch"]) == 1
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'

    for page in (challenge_page(), no_entry_page()):
        serve(monkeypatch, page)
        assert tas.main([]) == 1  # refused, and nothing usable to fall back on
        assert data_files(env.src) == [OLDER_PLANTED, PLANTED]
        assert out.read_text() == "previous good csv\n"
        assert prov.read_text() == '{"previous": "good provenance"}\n'


@pytest.mark.parametrize("page", [challenge_page, no_entry_page], ids=["challenge", "no entry"])
def test_a_refused_page_with_no_snapshot_at_all_fails_closed(env, monkeypatch, page):
    serve(monkeypatch, page())
    assert tas.main([]) == 1
    assert data_files(env.src) == []
    assert not env.processed.exists()


def test_no_snapshot_at_all_with_skip_fetch_still_exits_2(env):
    assert tas.main(["--skip-fetch"]) == 2


# ---- unchanged output -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    """A standalone run over copies of the pinned snapshot, selected by the rule that applied before
    the checks existed (the newest candidate, without judging). Built once, in its own tmp root."""
    root = tmp_path_factory.mktemp("tas-reference")
    src = root / "data" / "raw" / tas.SOURCE
    src.mkdir(parents=True)
    for name in PINNED:
        (src / name).write_bytes((REAL_RAW / name).read_bytes())
    processed = root / "data" / "processed"

    def newest_without_judging(candidates, problem=None, **kwargs):
        return candidates[-1] if candidates else None

    def reset():
        common.reset_run_names()
        common.set_person_names(None)
        common.reset_withheld_names()
        common.reset_skipped_snapshots()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(tas, "RAW_DIR", root / "data" / "raw")
        mp.setattr(tas, "PROJECT_ROOT", root)
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
        mp.setattr(tas, "fetch", lambda *a, **k: pytest.fail("no network in tests"))
        mp.setattr(common, "newest_usable", newest_without_judging)
        if hasattr(tas, "newest_usable"):
            mp.setattr(tas, "newest_usable", newest_without_judging)
        reset()
        try:
            assert tas.main(["--skip-fetch"]) == 0
            result = SimpleNamespace(
                csv=(processed / f"{tas.OUTPUT_NAME}.csv").read_bytes(),
                provenance=json.loads(
                    (processed / f"{tas.OUTPUT_NAME}.provenance.json").read_text()
                ),
                skipped=common.skipped_snapshots(),
            )
        finally:
            reset()
    return result


def test_normal_run_matches_the_reference_built_from_the_pinned_snapshot(
    env, monkeypatch, reference_run
):
    # The reference used the rule from before the checks existed; the normal run, with every
    # check, must publish the same bytes. Fresh in-memory name sets, as in a standalone run.
    monkeypatch.setattr(common, "_PERSON_NAMES", None)
    monkeypatch.setattr(common, "_RUN_NAMES", None)
    monkeypatch.setattr(common, "_NAME_CONTEXT", None)
    monkeypatch.setattr(common, "_WITHHELD_NAME_STRINGS", set())
    monkeypatch.setattr(common, "_WITHHELD_NAME_VALUES", common._InMemory())
    copy_genuine(env.src)

    assert tas.main(["--skip-fetch"]) == 0
    built = (env.processed / f"{tas.OUTPUT_NAME}.csv").read_bytes()
    assert built == reference_run.csv
    prov = provenance(env)
    assert prov["raw_inputs"] == reference_run.provenance["raw_inputs"]
    assert prov["notes"] == tas.PROVENANCE_NOTES
    assert reference_run.provenance["notes"] == tas.PROVENANCE_NOTES
    assert common.skipped_snapshots() == [] and reference_run.skipped == []
