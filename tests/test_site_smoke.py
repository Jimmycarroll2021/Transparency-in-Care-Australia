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


def _action_labels() -> dict[str, str]:
    """ACTION_LABEL as the site's source defines it."""
    src = (ROOT / "site" / "src" / "lib" / "data.ts").read_text()
    block = src[src.index("export const ACTION_LABEL") :]
    block = block[: block.index("};")]
    return dict(re.findall(r'^\s*(\w+):\s*"([^"]+)"', block, flags=re.M))


def _shown_date(page, iso: str) -> str:
    """The date as this browser's fmtDate prints it (site/src/lib/data.ts)."""
    return page.evaluate(
        "iso => new Date(`${iso}T00:00:00`).toLocaleDateString('en-AU',"
        " { day: 'numeric', month: 'short', year: 'numeric' })",
        iso,
    )


WARNING = "has not been refreshed since that date"


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_a_service_with_one_action_shows_its_type_date_link_rating_and_caveat(
    site, browser, data, view
):
    # One action on file, so the single card on the page is that action and nothing else can
    # supply its type, date, capture date or link.
    fresh = set(data["meta"]["captured"]["registers"]) - _stale(data["meta"])
    labels = _action_labels()
    row = _pick(
        data,
        lambda r, acts: (
            r["at"] == 1
            and len(acts) == 1
            and acts[0][0]
            and acts[0][1] in labels
            and acts[0][2] in fresh
            and acts[0][3] == 1
            and acts[0][4]
        ),
    )
    issued, kind, register, _, url = data["actions"][row["se"]][0]
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        detail = _open_service(page, site, row)
        text = detail.inner_text()
        assert row["se"] in text
        assert row["n"] in text
        assert "National Registers" in text, "rating attribution missing"
        assert "not evidence of safety" in text

        cards = detail.locator("ul > li", has=page.get_by_role("link", name="Primary record"))
        assert cards.count() == 1
        card = cards.first.inner_text()
        assert labels[kind] in card, "action type missing or wrong"
        assert _shown_date(page, issued) in card, "issue date missing or wrong"
        assert "matched by approval number" in card
        captured = _shown_date(page, data["meta"]["captured"]["registers"][register])
        assert f"captured {captured}" in " ".join(card.split()), "register capture date missing"
        assert WARNING not in card, "a fresh register must not carry the warning"
        link = cards.first.get_by_role("link", name="Primary record")
        assert link.get_attribute("href") == url, "link is not this action's record"
    finally:
        page.close()


def test_an_action_from_a_register_not_refreshed_carries_the_warning(site, browser, data):
    stale = _stale(data["meta"])
    if not stale:
        # Nothing is stale in this build, so the warning must not appear anywhere on a record.
        row = _pick(data, lambda r, acts: bool(acts))
        page = browser.new_page(viewport=VIEWPORTS["phone"])
        try:
            assert WARNING not in _open_service(page, site, row).inner_text()
        finally:
            page.close()
        return
    row = _pick(data, lambda r, acts: len(acts) == 1 and acts[0][2] in stale)
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = _open_service(page, site, row).inner_text()
        assert WARNING in text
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
        # One line per register; exactly the stale ones carry the marker.
        lines = [ln for ln in text.splitlines() if "enforcement register:" in ln]
        assert len(lines) == len(data["meta"]["captured"]["registers"])
        marked = [ln for ln in lines if ln.rstrip().endswith("not refreshed since")]
        assert len(marked) == len(_stale(data["meta"]))
        # The withheld line appears only when a record is withheld, and then with the count.
        withheld = data["meta"].get("actions_withheld", 0)
        said = re.search(r"withheld from this site while a correction is checked: (\d+)", text)
        assert (int(said.group(1)) if said else 0) == withheld
        lowered = text.lower()
        assert "risk score" not in lowered and "ranking" not in lowered
    finally:
        page.close()


def test_about_states_how_many_actions_are_withheld(site, browser, data):
    # The committed list is usually empty, so serve the real meta.json with a count of 3.
    meta = {**data["meta"], "actions_withheld": 3}
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        page.route(
            "**/data/meta.json*",
            lambda route: route.fulfill(content_type="application/json", body=json.dumps(meta)),
        )
        page.goto(site)
        page.get_by_placeholder("Search a service, suburb or provider").wait_for(timeout=30_000)
        page.get_by_role("button", name=re.compile("About this site")).first.click()
        text = page.get_by_role("dialog").inner_text()
        assert "withheld from this site while a correction is checked: 3." in text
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


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_method_page_accounts_for_every_action_and_dates_every_register(
    site, browser, data, view
):
    meta = data["meta"]
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        page.goto(site + "method.html")
        text = page.locator("main").inner_text()
        assert (
            f"{meta['services_placed_in_register']:,} of the {meta['services_in_register']:,}"
            in text
        )
        shown = [int(t.replace(",", "")) for t in page.locator("dl dt").all_inner_texts()]
        assert sum(shown) == meta["actions_read"], "the accounting does not add up"
        items = page.locator("li[data-register]")
        codes = [items.nth(i).get_attribute("data-register") for i in range(items.count())]
        assert sorted(codes) == sorted(meta["captured"]["registers"])
        placed = {r["se"] for r in data["rows"]}
        for i, code in enumerate(codes):
            card = " ".join(items.nth(i).inner_text().split())
            mine = [a for se in placed for a in data["actions"].get(se, []) if a[2] == code]
            assert re.search(rf"(?<![\d,]){len(mine):,} actions? on ", card), code
            assert f"Copy saved {_shown_date(page, meta['captured']['registers'][code])}" in card
            assert ("not refreshed since" in card) == (code in _stale(meta)), code
        assert "not evidence that a service is safe" in text
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert wide <= 0, "the page scrolls sideways"
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_corrections_page_gives_the_address_the_target_and_the_log(site, browser, data, view):
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        page.goto(site + "corrections.html")
        main = page.locator("main")
        text = main.inner_text()
        assert "within 48 hours" in text
        assert (
            main.get_by_role("link", name=CORRECTIONS)
            .get_attribute("href")
            .startswith(f"mailto:{CORRECTIONS}")
        )
        assert f"withheld at the moment: {data['meta']['actions_withheld']}." in text
        assert page.locator("time").count() >= 1
        assert not re.search(r"\b(SE|PR)-\d", text), "the log must not name a service"
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert wide <= 0, "the page scrolls sideways"
    finally:
        page.close()


def test_the_map_links_to_the_method_and_corrections_pages(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        page.goto(site)
        page.get_by_role("button", name="About this site").first.click()
        dialog = page.get_by_role("dialog")
        for href in ("/method#accounting", "/corrections"):
            assert dialog.locator(f'a[href="{href}"]').count() == 1, href
    finally:
        page.close()


def test_an_action_from_before_a_transfer_says_it_may_be_an_earlier_providers(site, browser, data):
    row = _pick(
        data, lambda r, acts: len(acts) == 1 and r["tr"] and acts[0][0] and acts[0][0] < r["tr"]
    )
    after = _pick(
        data, lambda r, acts: len(acts) == 1 and r["tr"] and acts[0][0] and acts[0][0] >= r["tr"]
    )
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        said = "may have been issued to an earlier provider"
        text = _open_service(page, site, row).inner_text()
        assert said in text and _shown_date(page, row["tr"]) in text
        assert said not in _open_service(page, site, after).inner_text()
    finally:
        page.close()


NOT_COLLECTED = {"ACT": "Australian Capital Territory", "NT": "Northern Territory"}


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_state_table_says_which_state_registers_are_not_collected(site, browser, data, view):
    # A state with no register collected still has a row and a share in the national table.
    states = {s["code"] for s in _load("states.json")}
    missing = states - set(data["meta"]["captured"]["registers"])
    assert missing == set(NOT_COLLECTED), "the site's not-collected wording names other states"
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        page.goto(site)
        page.get_by_placeholder("Search a service, suburb or provider").wait_for(timeout=30_000)
        if view == "phone":
            page.get_by_role("button", name=re.compile("Key and numbers")).click()
        text = " ".join(page.locator("section", has=page.locator("table")).inner_text().split())
        for code in sorted(missing):
            assert re.search(rf"\b{code}\b", text), code
        names = " and the ".join(NOT_COLLECTED[c] for c in sorted(missing))
        assert f"Enforcement registers for the {names} are not collected yet" in text
        assert "not evidence of safety" in text
    finally:
        page.close()
