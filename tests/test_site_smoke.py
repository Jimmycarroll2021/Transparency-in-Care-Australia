"""Browser check of the built site (`site/out`): the flows that must never break.

Search for a service, open its record, and see each action's type, date and link to the
regulator's record; the rating with its attribution; the not-evidence-of-safety and capture-date
wording; the warning on a register that is not refreshed; and the corrections address.

Needs `npm run build` in `site/` and Playwright with Chromium. Without them the test skips,
unless SITE_SMOKE_REQUIRED=1 (set in CI), where a missing piece is a failure.

Samples are picked from the data files at run time, so new data cannot break the test.
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import threading
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "out"
DATA = OUT / "data"
REQUIRED = os.environ.get("SITE_SMOKE_REQUIRED") == "1"
STALE_AFTER_DAYS = 14  # site/src/lib/data.ts
CORRECTIONS = "hello@transparencyincare.org"
VIEWPORTS = {"desktop": {"width": 1366, "height": 900}, "phone": {"width": 390, "height": 844}}


def _missing(reason: str):
    if REQUIRED:
        pytest.fail(f"SITE_SMOKE_REQUIRED=1 but {reason}")
    pytest.skip(reason)


def _load(name: str):
    return json.loads((DATA / name).read_text())


@pytest.fixture(scope="module")
def site():
    if not (OUT / "index.html").exists() or not (DATA / "services.json").exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        _missing("playwright is not installed")
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None)
        except Exception as exc:  # no browser binary
            _missing(f"Chromium could not start: {str(exc).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture(scope="module")
def data():
    if not (DATA / "services.json").exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    services = _load("services.json")
    rows = [dict(zip(services["fields"], r, strict=True)) for r in services["rows"]]
    return {"rows": rows, "actions": _load("actions.json"), "meta": _load("meta.json")}


def _stale(meta: dict) -> set[str]:
    ref = date.fromisoformat(meta["captured"]["ratings"] or meta["built_at"][:10])
    return {
        j
        for j, day in meta["captured"]["registers"].items()
        if (ref - date.fromisoformat(day)).days > STALE_AFTER_DAYS
    }


def _pick(data: dict, want) -> dict:
    """The first named, rated, placed service whose actions satisfy `want`."""
    for row in data["rows"]:
        if row["n"] and row["x"] is not None and row["live"] and row["r"] >= 2:
            if want(row, data["actions"].get(row["se"], [])):
                return row
    pytest.fail("no service in the site data fits this check")


def _open_service(page, base: str, row: dict):
    page.goto(base)
    box = page.get_by_placeholder("Search a service, suburb or provider")
    box.wait_for(timeout=30_000)
    box.fill(row["se"])
    page.get_by_role("listbox").get_by_role("button").first.click()
    detail = page.get_by_label("Service detail")
    detail.wait_for(timeout=10_000)
    return detail


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_a_service_with_an_action_shows_type_date_link_rating_and_caveat(site, browser, data, view):
    fresh = set(data["meta"]["captured"]["registers"]) - _stale(data["meta"])
    row = _pick(
        data,
        lambda r, acts: (
            r["ak"] > 0 and any(a[0] and a[3] == 1 and a[4] and a[2] in fresh for a in acts)
        ),
    )
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        detail = _open_service(page, site, row)
        text = detail.inner_text()
        assert row["se"] in text
        assert row["n"] in text
        assert "matched by approval number" in text
        assert re.search(r"captured\s+\d{1,2} \w{3} \d{4}", text), "capture date missing"
        assert "National Registers" in text, "rating attribution missing"
        assert "not evidence of safety" in text
        links = detail.get_by_role("link", name=re.compile("Primary record"))
        assert links.count() >= 1
        href = links.first.get_attribute("href")
        assert urlparse(href).scheme == "https" and urlparse(href).hostname.endswith(".gov.au")
    finally:
        page.close()


def test_an_action_from_a_register_not_refreshed_carries_the_warning(site, browser, data):
    stale = _stale(data["meta"])
    if not stale:
        pytest.skip("every register in this build is fresh, so no warning is due")
    row = _pick(data, lambda r, acts: any(a[2] in stale for a in acts))
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = _open_service(page, site, row).inner_text()
        assert "has not been refreshed since that date" in text
        assert "check the primary record" in text
    finally:
        page.close()


def test_a_service_with_no_action_says_that_is_not_evidence_of_safety(site, browser, data):
    row = _pick(data, lambda r, acts: r["at"] == 0 and not acts)
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = _open_service(page, site, row).inner_text()
        assert "None published" in text
        assert "not evidence of safety" in text
        assert "National Registers" in text
    finally:
        page.close()


def test_about_shows_capture_dates_gaps_and_the_corrections_address(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        page.goto(site)
        page.get_by_placeholder("Search a service, suburb or provider").wait_for(timeout=30_000)
        page.get_by_role("button", name=re.compile("About this site")).first.click()
        text = page.get_by_role("dialog").inner_text()
        assert "not evidence that a service is safe" in text
        assert CORRECTIONS in text
        assert "Australian Capital Territory and the Northern Territory are not collected" in text
        assert text.count("not refreshed since") >= len(_stale(data["meta"]))
        lowered = text.lower()
        assert "risk score" not in lowered and "ranking" not in lowered
    finally:
        page.close()


def test_every_action_link_is_an_https_government_address(data):
    bad = [
        (se, a[4])
        for se, acts in data["actions"].items()
        for a in acts
        if a[4]
        and not (
            urlparse(a[4]).scheme == "https" and (urlparse(a[4]).hostname or "").endswith(".gov.au")
        )
    ]
    assert not bad, bad[:5]
