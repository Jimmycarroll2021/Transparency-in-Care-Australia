"""Snapshot safety for the Tasmania (ECU) collector: check before writing, newest usable snapshot.

Every test runs in tmp_path: snapshots, sidecars and processed outputs are written there only.
Real snapshots in data/raw/tas-enforcement/ are read (and copied into tmp_path), never written.

These tests must keep passing after the weekly job archives a newer genuine snapshot. So a test
that names the snapshot it expects copies only the pinned names (a committed raw file, and raw
files are immutable), and every planted file, like the name write_snapshot gives a fetched page, is
dated 2099, after any real snapshot. No test globs data/raw/tas-enforcement/ and no test reads
data/processed/: the byte-identical test builds its reference in the test session, and the tables
the collector's name rule reads from data/processed/ are pointed at the test's own folder, which
holds none (no_name_tables).
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from scrapers import common, profile_providers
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
# A second genuine capture, later than the pinned one (put_later_genuine): the pinned bytes with
# the comment a page cache adds after the document, so the two files differ.
LATER_AT = datetime(2099, 1, 1, 4, 0, 21, tzinfo=timezone.utc)
LATER = f"{common.utc_stamp(LATER_AT)}.html"  # 2099-01-01T0400Z.html
LATER_COMMENT = b"<!-- Cached page generated 2099-01-01 04:00:21 UTC -->\n"

# What the pinned genuine page publishes.
GENUINE_ROW = {
    "source_snapshot": f"data/raw/{tas.SOURCE}/{GENUINE}",
    "service_approval_number": "SE-00009943",
    "provider_approval_number": "PR-00005936",
    "action_type": "emergency_action_notice",
    "action_type_raw": "Emergency Action Notice",
    "notes": "",
}

# Text that appears only in the body of the fake bad pages: it must never reach a log or a note.
PAGE_TEXT = "Incident reference QX7 for this request"
# Text that only a fetch error carries (in the URL it quotes): it must never reach them either.
ERROR_TEXT = "request-ref-QX9"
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


def no_name_tables(mp, root: Path) -> None:
    """Point the tables the name rule reads (scrapers.profile_providers reads the National
    Registers and ABN tables from data/processed) at `root`, which holds none. No test then reads
    data/processed, and no result depends on whether those tables have been built or on what
    they hold today. The loaded copy common keeps is put back when `mp` is undone."""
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


def put_later_genuine(src: Path) -> str:
    """A later genuine capture beside the pinned one, as a later weekly run would leave it: the
    pinned bytes with a cache comment after </html>, and a sidecar whose capture time, size and
    sha256 are those of this file."""
    content = (REAL_RAW / GENUINE).read_bytes() + LATER_COMMENT
    (src / LATER).write_bytes(content)
    sidecar = {
        **json.loads((REAL_RAW / f"{GENUINE}.meta.json").read_text()),
        "fetched_at": LATER_AT.isoformat(),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    (src / f"{LATER}.meta.json").write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return LATER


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


def http_403(url: str) -> Exception:
    request = httpx.Request("GET", url)
    return httpx.HTTPStatusError(
        f"Client error '403 Forbidden' for url '{url}?{ERROR_TEXT}'",
        request=request,
        response=httpx.Response(403, request=request),
    )


def robots_refusal(url: str) -> Exception:
    return common.RobotsDisallowed(f"robots.txt disallows {url}?{ERROR_TEXT} for the agent")


def connection_error(url: str) -> Exception:
    return httpx.ConnectError(f"no route to {url}?{ERROR_TEXT}", request=httpx.Request("GET", url))


def read_timeout(url: str) -> Exception:
    return httpx.ReadTimeout(f"timed out on {url}?{ERROR_TEXT}", request=httpx.Request("GET", url))


# What fetch raises when the page cannot be fetched, by the class name the collector reports.
FETCH_ERRORS = {
    "HTTPStatusError": http_403,
    "RobotsDisallowed": robots_refusal,
    "ConnectError": connection_error,
    "ReadTimeout": read_timeout,
}
NOTHING_USABLE_LINE = f"no usable {tas.SOURCE} snapshot to fall back on; outputs unchanged"


def fail_fetch(monkeypatch, error: str) -> None:
    def failing(url, **kwargs):
        raise FETCH_ERRORS[error](url)

    monkeypatch.setattr(tas, "fetch", failing)


def not_fetched_line(error: str) -> str:
    """The whole ERROR line for a page that could not be fetched."""
    return (
        f"{tas.SOURCE} {tas.UNIT}: register page could not be fetched ({error}); "
        "nothing written to data/raw"
    )


def not_fetched_note(error: str) -> str:
    """The whole provenance note for it."""
    return (
        f"The register page could not be fetched in this run ({error}); "
        "the last good snapshot was used."
    )


def watch_checks(mp) -> SimpleNamespace:
    """Record, without changing them, what the selection checks do from here on: `judged` maps
    each snapshot the validity check read to its (problem, rows), and `compared` lists every
    shrink comparison as (rows, rows of the last good copy)."""
    seen = SimpleNamespace(judged={}, compared=[])
    judge, shrink = tas._Snapshots.judge, tas.shrink_problem

    def watched_judge(self, path):
        seen.judged[path.name] = judge(self, path)
        return seen.judged[path.name]

    def watched_shrink(rows, previous_rows, **kwargs):
        seen.compared.append((rows, previous_rows))
        return shrink(rows, previous_rows, **kwargs)

    mp.setattr(tas._Snapshots, "judge", watched_judge)
    mp.setattr(tas, "shrink_problem", watched_shrink)
    return seen


def data_files(src: Path) -> list[str]:
    return sorted(p.name for p in src.iterdir() if not p.name.endswith(".meta.json"))


def raw_state(src: Path) -> dict[str, tuple[bytes, int]]:
    """Every file in the raw folder, sidecars included, with its bytes and the time it was last
    written: equal before and after a run means nothing was added, changed or rewritten."""
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in src.iterdir()}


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


@pytest.mark.parametrize("error", FETCH_ERRORS)
def test_a_page_that_cannot_be_fetched_keeps_the_last_good_snapshot(
    env, monkeypatch, caplog, reference_run, error
):
    # As the live host answers at present (HTTP 403). The same snapshots as the reference run,
    # and the same fresh in-memory name sets (conftest starts every test with them).
    copy_genuine(env.src)
    put_later_genuine(env.src)
    out, _ = seed_outputs(env)
    before = raw_state(env.src)
    seen = watch_checks(monkeypatch)
    fail_fetch(monkeypatch, error)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = tas.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert raw_state(env.src) == before  # nothing written to data/raw
    # The outputs are rebuilt from the newest usable snapshot, chosen with every check: the
    # reference run's bytes replace the seeded ones.
    assert out.read_bytes() == reference_run.csv
    assert_published_from(env, LATER)
    assert seen.judged == {LATER: (None, 1), GENUINE: (None, 1)} and seen.compared == [(1, 1)]
    prov = provenance(env)
    assert prov["raw_inputs"] == reference_run.provenance["raw_inputs"]
    assert prov["notes"] == f"{tas.PROVENANCE_NOTES} {not_fetched_note(error)}"

    # One ERROR line: a fixed phrase and the class of the error. Never its text, which holds a URL.
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors == [not_fetched_line(error)]
    assert ERROR_TEXT not in caplog.text and ERROR_TEXT not in json.dumps(prov)

    # The note does not outlive the run: the next offline run (reparse_offline) is a plain one.
    common.reset_skipped_snapshots()
    assert tas.main(["--skip-fetch"]) == 0
    assert out.read_bytes() == reference_run.csv
    assert provenance(env)["notes"] == tas.PROVENANCE_NOTES
    assert raw_state(env.src) == before and common.skipped_snapshots() == []


def test_a_page_that_cannot_be_fetched_falls_back_past_a_bad_file_on_disk(env, monkeypatch):
    copy_genuine(env.src)
    put(env.src, PLANTED, challenge_page())
    fail_fetch(monkeypatch, "ConnectError")

    assert tas.main([]) == 4
    assert data_files(env.src) == [GENUINE, PLANTED]
    assert_published_from(env, GENUINE)
    prov = provenance(env)
    assert prov["notes"] == (
        f"{tas.PROVENANCE_NOTES} {not_fetched_note('ConnectError')} "
        f"Snapshot fallback: parsed {GENUINE}; newer unusable snapshots skipped: "
        f"{PLANTED} (not the register page: no register title)."
    )
    assert PAGE_TEXT not in json.dumps(prov)


@pytest.mark.parametrize("error", FETCH_ERRORS)
def test_a_page_that_cannot_be_fetched_with_no_snapshot_at_all_fails_closed(
    env, monkeypatch, caplog, error
):
    fail_fetch(monkeypatch, error)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert tas.main([]) == 2  # the code an unreachable register has always had

    assert raw_state(env.src) == {} and not env.processed.exists()  # nothing written anywhere
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors == [not_fetched_line(error), NOTHING_USABLE_LINE]
    assert ERROR_TEXT not in caplog.text


def test_a_page_that_cannot_be_fetched_with_only_bad_snapshots_fails_closed(env, monkeypatch):
    put(env.src, OLDER_PLANTED, no_entry_page())
    put(env.src, PLANTED, challenge_page())
    out, prov = seed_outputs(env)
    before = raw_state(env.src)
    fail_fetch(monkeypatch, "HTTPStatusError")

    assert tas.main([]) == 2
    assert raw_state(env.src) == before
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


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
    assert f"{PLANTED} (could not be parsed (JSONDecodeError))" in provenance(env)["notes"]
    assert_published_from(env, GENUINE)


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


# The other exit statuses the collector's docstring gives. Each leaves the outputs as they were.


def test_a_chosen_page_that_gives_no_row_exits_1(env, monkeypatch):
    # A backstop: the checks pass over a page with no entry, so the parser is made to give none.
    copy_genuine(env.src)
    out, prov = seed_outputs(env)
    monkeypatch.setattr(tas, "parse_page", lambda *args, **kwargs: [])

    assert tas.main(["--skip-fetch"]) == 1
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


def test_a_wrong_command_line_exits_2(env):
    copy_genuine(env.src)
    before = raw_state(env.src)

    with pytest.raises(SystemExit) as stopped:
        tas.main(["--no-such-option"])  # fetch is never reached: env fails the test if it is

    assert stopped.value.code == 2
    assert raw_state(env.src) == before and not env.processed.exists()


@pytest.mark.parametrize("argv", [[], ["--skip-fetch"]], ids=["fetch", "skip-fetch"])
def test_an_interrupted_reparse_exits_3_before_anything_is_fetched(env, argv):
    copy_genuine(env.src)
    out, prov = seed_outputs(env)
    before = raw_state(env.src)
    (env.root / "data" / ".reparse-in-progress").write_text("started\n", encoding="utf-8")

    assert tas.main(argv) == 3  # fetch is never reached: env fails the test if it is
    assert raw_state(env.src) == before
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


# ---- unchanged output -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    """A standalone run over copies of the pinned snapshot and a later genuine copy of it, selected
    by the rule that applied before the checks existed (the newest candidate, without judging).
    Two candidates give that rule and the checked selection a real choice. Built once, in its
    own tmp root."""
    root = tmp_path_factory.mktemp("tas-reference")
    src = root / "data" / "raw" / tas.SOURCE
    src.mkdir(parents=True)
    for name in PINNED:
        (src / name).write_bytes((REAL_RAW / name).read_bytes())
    put_later_genuine(src)
    processed = root / "data" / "processed"
    offered: list[list[str]] = []  # the candidates the old rule chose from, each time it ran

    def newest_without_judging(candidates, problem=None, **kwargs):
        offered.append([path.name for path in candidates])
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
        no_name_tables(mp, root)
        seen = watch_checks(mp)
        reset()
        try:
            assert tas.main(["--skip-fetch"]) == 0
            result = SimpleNamespace(
                csv=(processed / f"{tas.OUTPUT_NAME}.csv").read_bytes(),
                provenance=json.loads(
                    (processed / f"{tas.OUTPUT_NAME}.provenance.json").read_text()
                ),
                skipped=common.skipped_snapshots(),
                offered=offered,
                judged=seen.judged,
                compared=seen.compared,
            )
        finally:
            reset()
    return result


def test_the_later_genuine_copy_is_a_whole_snapshot_with_a_consistent_sidecar(tmp_path):
    # What the reference run and its test place beside the pinned snapshot.
    assert put_later_genuine(tmp_path) == LATER == "2099-01-01T0400Z.html"
    assert LATER > GENUINE  # list_snapshots sorts by name: the later copy is the newest
    content = (tmp_path / LATER).read_bytes()
    pinned = (REAL_RAW / GENUINE).read_bytes()
    assert content == pinned + LATER_COMMENT and pinned.rstrip().endswith(b"</html>")
    sidecar = json.loads((tmp_path / f"{LATER}.meta.json").read_text())
    assert sidecar["bytes"] == len(content)
    assert sidecar["sha256"] == hashlib.sha256(content).hexdigest()
    captured = datetime.fromisoformat(sidecar["fetched_at"])
    assert captured == LATER_AT and f"{common.utc_stamp(captured)}.html" == LATER
    assert (sidecar["status"], sidecar["final_url"]) == (200, tas.INDEX_URL)
    # It passes every check, with the pinned snapshot's one row: a usable, newer snapshot.
    snapshots = tas._Snapshots([REAL_RAW / GENUINE, tmp_path / LATER])
    assert snapshots.judge(tmp_path / LATER) == snapshots.judge(REAL_RAW / GENUINE) == (None, 1)
    assert snapshots.problem(tmp_path / LATER) is None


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
    put_later_genuine(env.src)  # as in the reference: two genuine snapshots to choose from
    seen = watch_checks(monkeypatch)

    assert tas.main(["--skip-fetch"]) == 0
    built = (env.processed / f"{tas.OUTPUT_NAME}.csv").read_bytes()
    assert built == reference_run.csv
    prov = provenance(env)
    assert prov["raw_inputs"] == reference_run.provenance["raw_inputs"]
    assert prov["notes"] == tas.PROVENANCE_NOTES
    assert reference_run.provenance["notes"] == tas.PROVENANCE_NOTES
    assert common.skipped_snapshots() == [] and reference_run.skipped == []

    # Both rules had the same two candidates and both chose the later copy.
    assert reference_run.offered == [[GENUINE, LATER]]
    assert prov["raw_inputs"] == [f"data/raw/{tas.SOURCE}/{LATER}"]
    assert_published_from(env, LATER)
    # The old rule chose without reading either file. The checked selection judged both, and
    # compared the later copy's row count with the pinned copy's (the shrink check).
    assert reference_run.judged == {} and reference_run.compared == []
    assert seen.judged == {LATER: (None, 1), GENUINE: (None, 1)}
    assert seen.compared == [(1, 1)]
