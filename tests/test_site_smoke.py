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
import html
import http.server
import json
import os
import re
import threading
from collections import Counter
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
    rows, off_map = (
        [dict(zip(services["fields"], r, strict=True)) for r in services[k]]
        for k in ("rows", "off_map")
    )
    return {
        "rows": rows,
        "off_map": off_map,
        "actions": _load("actions.json"),
        "meta": _load("meta.json"),
    }


def _stale(meta: dict) -> set[str]:
    ref = date.fromisoformat(meta["captured"]["ratings"] or meta["built_at"][:10])
    return {
        j
        for j, day in meta["captured"]["read"].items()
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
    box = page.get_by_placeholder("Service, suburb, postcode or provider")
    box.wait_for(timeout=30_000)
    box.fill(row["se"])
    page.get_by_role("list", name="Search results").get_by_role("button").first.click()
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


WARNING = "has not been refreshed since"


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
    issued, kind, register, _, url = data["actions"][row["se"]][0][:5]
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


@pytest.mark.parametrize("state", ["NSW", "VIC", "QLD", "SA", "WA", "TAS", "ACT", "NT"])
def test_a_service_with_no_action_says_how_far_the_records_run(site, browser, data, state):
    row = _pick(data, lambda r, acts: r["st"] == state and r["at"] == 0 and not acts)
    meta = data["meta"]
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = " ".join(_open_service(page, site, row).inner_text().split())
        assert (
            "We found no enforcement action matched to this service in the records we hold." in text
        )
        assert "None published" not in text
        if state == "NT":
            assert (
                "The NT regulator's actions are not collected yet, so they do not appear here."
                in text
            )
        else:
            to = _shown_date(page, meta["records"][state][1])
            read = _shown_date(page, meta["captured"]["read"][state])
            assert (
                f"The {state} regulator's records run to {to} and were last read on {read}; newer "
                "actions may not appear." in text
            )
        assert "not evidence of safety" in text
        assert "National Registers" in text
    finally:
        page.close()


def test_a_territory_service_with_a_federal_action_does_not_say_none_can_appear(
    site, browser, data
):
    # It said none could appear, above the Australian Government action it listed (2027-01-01).
    row = _pick(data, lambda r, acts: r["st"] == "NT" and acts)
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        detail = _open_service(page, site, row)
        text = " ".join(detail.inner_text().split())
        assert "The NT regulator's actions are not collected yet, so they do not appear" in text
        assert "none can appear" not in text
        assert "reflects only what that register publishes" not in text
        assert "Australian Government Department of Education · matched by" in text
    finally:
        page.close()


def test_a_service_with_only_older_actions_does_not_say_none_was_found(site, browser, data):
    row = _pick(data, lambda r, acts: r["a"] == 0 and r["at"] > 0)
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = " ".join(_open_service(page, site, row).inner_text().split())
        window = [_shown_date(page, data["meta"]["window"][k]) for k in ("start", "end")]
        assert (
            f"We found no enforcement action issued {window[0]} to {window[1]} that is matched to "
            "this service in the records we hold." in text
        )
        assert "We found no enforcement action matched" not in text
        assert "listed below for completeness" in text
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_number_matches_and_name_matches_are_counted_apart(site, browser, data, view):
    number = sum(1 for r in data["rows"] if r["ak"] > 0)
    name = sum(1 for r in data["rows"] if r["a"] > 0 and r["ak"] == 0)
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        page.goto(site)
        page.get_by_placeholder("Service, suburb, postcode or provider").wait_for(timeout=30_000)
        if view == "phone":
            page.get_by_role("button", name=re.compile("Key and numbers")).click()
        panel = page.locator(
            "section", has=page.get_by_role("heading", name="Australia", exact=True)
        )
        text = " ".join(panel.inner_text().split())
        assert f"{number:,} of {len(data['rows']):,} services on the map" in text
        apart = "Possible matches by name only, not confirmed and not included above"
        assert f"{apart}: {name:,}." in text
        assert "Queensland's register prints no approval numbers" in text
        assert f"{number + name:,}" not in text
        assert "%" not in text, "a share of services compares registers that cover different years"
        for st in _load("states.json"):
            cells = panel.get_by_role("row", name=re.compile(rf"^{st['code']}\b")).inner_text()
            cells = " ".join(cells.split())
            assert f"{st['services']:,} {st['byNumber']:,}" in cells, cells
            if st["code"] == "NT":
                assert "not collected" in cells
            else:
                first, last = data["meta"]["records"][st["code"]]
                # The date as the page prints it, without the day.
                months = [_shown_date(page, d).split(" ", 1)[1] for d in (first, last)]
                assert " to ".join(months) in cells, cells
                read = _shown_date(page, data["meta"]["captured"]["read"][st["code"]])
                assert read in cells, cells
        assert panel.evaluate("e => e.scrollWidth <= e.clientWidth")
    finally:
        page.close()


def test_about_shows_capture_dates_gaps_and_the_corrections_address(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        page.goto(site)
        page.get_by_placeholder("Service, suburb, postcode or provider").wait_for(timeout=30_000)
        page.get_by_role("button", name=re.compile("About this site")).first.click()
        text = page.get_by_role("dialog").inner_text()
        assert "not evidence that a service is safe" in text
        assert CORRECTIONS in text
        assert "Enforcement actions for the Northern Territory are not collected yet" in text
        assert "ACT entries: \u00a9 Australian Capital Territory, used under CC BY 4.0" in text
        # One line per register; exactly the stale ones carry the marker.
        lines = [ln for ln in text.splitlines() if "enforcement register:" in ln]
        assert len(lines) == len(data["meta"]["captured"]["registers"])
        marked = [ln for ln in lines if ln.rstrip().endswith("not refreshed since")]
        assert len(marked) == len(_stale(data["meta"]))
        # The withheld line appears only when a record is withheld, and then with the count.
        withheld = data["meta"].get("actions_withheld", 0)
        said = re.search(r"withheld from this site while a record is checked: (\d+)", text)
        assert (int(said.group(1)) if said else 0) == withheld
        lowered = text.lower()
        assert "risk score" not in lowered and "ranking" not in lowered
    finally:
        page.close()


@pytest.mark.parametrize("checked", ["2099-01-02", None])
def test_about_and_method_say_when_the_national_registers_were_last_checked(
    site, browser, data, checked
):
    captured = data["meta"]["captured"]
    meta = {**data["meta"], "captured": {**captured, "ratings_checked": checked}}
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        page.route(
            "**/data/meta.json*",
            lambda route: route.fulfill(content_type="application/json", body=json.dumps(meta)),
        )
        page.goto(site)
        page.get_by_placeholder("Service, suburb, postcode or provider").wait_for(timeout=30_000)
        page.get_by_role("button", name=re.compile("About this site")).first.click()
        text = " ".join(page.get_by_role("dialog").inner_text().split())
        saved = _shown_date(page, captured["ratings"])
        line = "NQS ratings and approved services (National Registers): "
        if checked:
            assert (
                f"{line}last checked {_shown_date(page, checked)}; the copy shown was saved {saved} "
                "(a check that finds no new version saves no new copy)" in text
            )
        else:  # no check on record: the snapshot date alone, as before
            assert f"{line}{saved}" in text
            assert "last checked" not in text
        # The method page is built from the committed meta.json.
        page.goto(site + "method.html")
        text = " ".join(page.locator("main").inner_text().split())
        assert f"The copy used here was saved on {saved}." in text
        built = captured["ratings_checked"]
        assert ("last checked on" in text) == bool(built)
        assert ("A check that finds no new version saves no new copy." in text) == bool(built)
        if built:
            assert f"National Registers were last checked on {_shown_date(page, built)}." in text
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
        page.get_by_placeholder("Service, suburb, postcode or provider").wait_for(timeout=30_000)
        page.get_by_role("button", name=re.compile("About this site")).first.click()
        text = page.get_by_role("dialog").inner_text()
        assert "withheld from this site while a record is checked: 3." in text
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
        act = " ".join(page.locator('li[data-register="ACT"]').inner_text().split())
        assert "\u00a9 Australian Capital Territory, used under CC BY 4.0" in act
        assert "sorts each entry into its own categories and withholds some text" in act
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert wide <= 0, "the page scrolls sideways"
    finally:
        page.close()


NO_END_READ = "This site has read no end date for this suspension. It may have ended"


def _suspended(data: dict, want) -> tuple[dict, list]:
    """The first service on the map with a suspension that satisfies `want`, and that action."""
    for row in data["rows"]:
        if row["x"] is not None:
            for a in data["actions"].get(row["se"], []):
                if a[1] == "approval_suspended" and want(a):
                    return row, a
    pytest.fail("no suspension in the site data fits this check")


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_a_suspension_shows_the_period_its_register_prints_or_says_none_was_read(
    site, browser, data, view
):
    # An ended suspension must not read as open-ended (owner, 2026-12-22).
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        row, a = _suspended(data, lambda a: a[5] and a[5][0] and a[5][1])
        text = " ".join(_open_service(page, site, row).inner_text().split())
        start, end = (_shown_date(page, day) for day in a[5][:2])
        assert f"Period of suspension printed by the register: {start} to {end}." in text
        if all(b[5] for b in data["actions"][row["se"]] if b[1] == "approval_suspended"):
            assert NO_END_READ not in text
        row, _ = _suspended(data, lambda a: not a[5])
        assert NO_END_READ in " ".join(_open_service(page, site, row).inner_text().split())
    finally:
        page.close()


@pytest.mark.parametrize(
    ("period", "said"),
    [
        # The ACT register prints "suspended for three months commencing <date>" and no end date.
        (
            ["2098-09-03", None, "three months"],
            "Suspended for three months commencing {start}, as the register prints it. "
            "This site does not work out the end date.",
        ),
        # South Australia prints the end of a date range and this site reads no start.
        ([None, "2098-12-02", None], "End of suspension printed by the register: {end}."),
    ],
)
def test_a_suspension_shows_a_printed_length_or_a_lone_end_date_as_printed(
    site, browser, data, period, said
):
    # No such action is on a mapped service in every build, so one is put in the page's data.
    row = _pick(data, lambda r, acts: r["at"] == 1 and len(acts) == 1 and acts[0][0])
    actions = json.loads(json.dumps(data["actions"]))
    first = actions[row["se"]][0]
    actions[row["se"]][0] = [first[0], "approval_suspended", "ACT", *first[3:5], period]
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        page.route("**/data/actions.json", lambda route: route.fulfill(json=actions))
        text = " ".join(_open_service(page, site, row).inner_text().split())
        start, end = (day and _shown_date(page, day) for day in period[:2])
        assert said.format(start=start, end=end) in text
        assert "ACT regulatory authority" in text
        assert NO_END_READ not in text and "Period of suspension printed" not in text
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_each_action_says_why_the_regulator_acted(site, browser, data, view):
    """Every kind of entry in the published data, and each sentence only where it is true."""
    asks_for_a_fix = {"compliance_notice", "compliance_direction", "emergency_action_notice"}
    kinds = {}
    for row in data["rows"]:
        for i, a in enumerate(data["actions"].get(row["se"], [])):
            kind = (a[2], a[1] in asks_for_a_fix, *sorted(a[6] or {}))
            kinds.setdefault(kind, (row, i, a))
    assert len(kinds) >= 25, sorted(kinds)
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        for kind, (row, i, action) in kinds.items():
            where, asks, r = action[2], action[1] in asks_for_a_fix, action[6] or {}
            detail = _open_service(page, site, row)
            card = detail.locator("ul > li", has=page.get_by_role("link", name="Primary record"))
            card = card.nth(i)
            for more in card.locator("summary").all():
                more.click()
            text = " ".join(card.inner_text().split())
            # Text this site leaves out is not text the register does not print.
            said = {
                "Laws the register says were not followed": "l" in r and "q" not in r,
                "Laws cited": "l" in r and "q" in r,
                "The register lists the laws, not what happened.": "l" in r
                and not {"t", "w"} & set(r)
                and where != "SA",
                "The register says more in its own words.": "q" in r and "l" not in r,
                "South Australia's copyright terms": where == "SA" and "w" not in r,
                "because it may identify a person": "w" in r,
                "The register entry gives no reason.": where != "WA" and not set(r) - {"o"},
                "Western Australia's register does not print reasons.": where == "WA",
                "Its page does not name them": "b" in r,
                "This register entry does not say.": asks and not {"o", "w"} & set(r),
                "HAS IT BEEN FIXED?": "o" in r or (asks and "w" not in r),
            }
            for words, expected in said.items():
                assert (words in text) == expected, (kind, row["se"], words)
            assert " ".join(r.get("t", "").split()) in text, row["se"]
            assert r.get("o", "") in text and r.get("b", "") in text, row["se"]
            for label, refs in r.get("l", []):
                assert f"{label} {', '.join(refs)}".strip() in text, (row["se"], label)
            assert detail.evaluate("e => e.scrollWidth <= e.clientWidth"), row["se"]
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
        for href in ("/method#accounting", "/corrections", "/about", "/privacy"):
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


NOT_COLLECTED = {"NT": "Northern Territory"}


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_state_table_says_which_state_registers_are_not_collected(site, browser, data, view):
    # A state with no register collected still has a row and a share in the national table.
    states = {s["code"] for s in _load("states.json")}
    missing = states - set(data["meta"]["captured"]["registers"])
    assert missing == set(NOT_COLLECTED), "the site's not-collected wording names other states"
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        page.goto(site)
        page.get_by_placeholder("Service, suburb, postcode or provider").wait_for(timeout=30_000)
        if view == "phone":
            page.get_by_role("button", name=re.compile("Key and numbers")).click()
        text = " ".join(page.locator("section", has=page.locator("table")).inner_text().split())
        for code in sorted(missing):
            assert re.search(rf"\b{code}\b", text), code
        names = " and the ".join(NOT_COLLECTED[c] for c in sorted(missing))
        assert f"Enforcement actions for the {names} are not collected yet" in text
        assert "not evidence of safety" in text
    finally:
        page.close()


# ---- Accessibility: the WCAG 2.1 AA rules a machine can check, in the states walked below.

AXE = ROOT / "site" / "node_modules" / "axe-core" / "axe.min.js"
WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]
SEARCH = "Service, suburb, postcode or provider"

# Text with too little contrast against what is painted behind it, taking the map as the page
# colour. axe cannot judge text on the see-through panels, so it is measured here: 4.5 to 1, or
# 3 to 1 for large text. Colours are read through a canvas, whatever notation the browser reports.
# Because the map is not really one colour, text on the map page must also sit on a backing that
# hides at least three quarters of what is under it, and a text box needs an edge at 3 to 1.
LOW_CONTRAST = r"""
() => {
  const pen = Object.assign(document.createElement('canvas'), {width: 1, height: 1}).getContext('2d', {willReadFrequently: true});
  const rgba = c => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = c; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const mix = (under, top, a) => [0, 1, 2].map(i => under[i] * (1 - a) + top[i] * a);
  const light = c => c.map(v => v / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const page = rgba(getComputedStyle(document.body).backgroundColor);
  const map = document.querySelector('canvas');
  const ratio = (el, colour) => {
    const chain = []; for (let n = el; n; n = n.parentElement) chain.unshift(n);
    let under = page; const faded = []; let shows = 1;
    for (const n of chain) {
      const cs = getComputedStyle(n); if (Number(cs.opacity) < 1) faded.push([under, Number(cs.opacity)]);
      const bg = rgba(cs.backgroundColor); under = mix(under, bg, bg[3]);
      if (map && !n.contains(map)) shows *= 1 - bg[3];  // only what is painted over the map hides it
    }
    if (map && shows > 0.25) return 0;
    const ink = rgba(colour); let text = mix(under, ink, ink[3]);
    for (const [base, a] of faded.reverse()) { under = mix(base, under, a); text = mix(base, text, a); }
    const [hi, lo] = [light(text), light(under)].sort((a, b) => b - a);
    return (hi + 0.05) / (lo + 0.05);
  };
  const scope = document.querySelector('dialog[open]') || document.body;
  const low = []; const seen = new Set();
  const walk = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  for (let t; (t = walk.nextNode()); ) {
    const el = t.parentElement;
    if (!t.nodeValue.trim() || seen.has(el) || !el.getClientRects().length || el.closest('.sr-only, script, style')) continue;
    seen.add(el);
    const cs = getComputedStyle(el); const px = parseFloat(cs.fontSize);
    const need = px >= 24 || (px >= 18.66 && Number(cs.fontWeight) >= 700) ? 3 : 4.5;
    const got = ratio(el, cs.color);
    if (got < need) low.push(`${got ? `contrast ${got.toFixed(2)} of ${need}` : 'no backing over the map'}: ${t.nodeValue.trim().slice(0, 40)}`);
  }
  for (const el of scope.querySelectorAll('input[placeholder]')) {
    const got = ratio(el, getComputedStyle(el, '::placeholder').color);
    if (got < 4.5) low.push(`contrast ${got.toFixed(2)} of 4.5: placeholder ${el.placeholder}`);
    const edge = ratio(el, getComputedStyle(el).borderTopColor);
    if (edge < 3) low.push(`contrast ${edge.toFixed(2)} of 3: edge of the box ${el.placeholder}`);
  }
  return low;
}
"""

# Buttons, labelled controls and links that stand on their own line, smaller than 24 px either way.
# (A link inside a sentence is exempt, and a checkbox is pressed through its label.)
SMALL_TARGETS = r"""
() => [...(document.querySelector('dialog[open]') || document.body).querySelectorAll('button, label, a')]
  .filter(e => e.getClientRects().length && !e.closest('.sr-only') && !(e.tagName === 'A' && getComputedStyle(e).display === 'inline'))
  .map(e => [e, e.getBoundingClientRect()])
  .filter(([, r]) => r.width < 24 || r.height < 24)
  .map(([e, r]) => `target ${Math.round(r.width)}x${Math.round(r.height)}: ${(e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 40)}`)
"""


def _search(page, base: str, text: str):
    page.goto(base)
    box = page.get_by_placeholder(SEARCH)
    box.wait_for(timeout=30_000)
    box.fill(text)
    return page.get_by_role("list", name="Search results")


def _numbers(results) -> list[str]:
    return re.findall(r"SE-\d{8}", results.inner_text())


def _everyone(data: dict) -> dict[str, dict]:
    return {r["se"]: r for r in data["rows"] + data["off_map"]}


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_four_digits_find_the_postcode_first_and_show_more_reaches_every_match(
    site, browser, data, view
):
    # "2340" gave approval numbers that hold those digits, and nothing in Tamworth (2027-01-01).
    here = {se for se, r in _everyone(data).items() if r["pc"] == "2340"}
    assert len(here) > 8
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        results = _search(page, site, "2340")
        first = _numbers(results)
        assert len(first) == 8 and set(first) <= here
        more = page.get_by_role("button", name=re.compile("^Show more"))
        for _ in range(40):
            if not more.count():
                break
            before = len(_numbers(results))
            more.press("Enter")
            # The button moves or goes, so the keyboard goes to the first result it brought.
            on = page.evaluate("document.activeElement.innerText")
            assert _numbers(results)[before] in on, on
        assert not more.count()
        listed = _numbers(results)
        assert set(listed[: len(here)]) == here
        # Equal matches are in order of name, whatever their ratings or actions.
        names = [_everyone(data)[se]["n"] or "\uffff" for se in listed[: len(here)]]
        assert names == page.evaluate("n => [...n].sort(new Intl.Collator('en-AU').compare)", names)
        assert len(listed) == len(set(listed))
        everyone = _everyone(data)
        for se in set(listed) - here:
            assert "2340" in " ".join(str(v) for v in everyone[se].values()), se
        assert results.evaluate("e => e.scrollWidth <= e.clientWidth")
        bottom = results.evaluate("e => e.parentElement.getBoundingClientRect().bottom")
        assert bottom <= VIEWPORTS[view]["height"], "the end of the list is off the screen"
    finally:
        page.close()


def test_an_approval_number_is_found_however_it_is_typed(site, browser, data):
    row = _pick(data, lambda r, acts: True)
    digits = row["se"][3:]
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        for typed in (row["se"], f"SE{digits}", f"se {digits}", f" se-{digits} "):
            assert _numbers(_search(page, site, typed)) == [row["se"]], typed
        mine = {se for se, r in _everyone(data).items() if r["pr"] == row["pr"]}
        found = _numbers(_search(page, site, row["pr"].replace("-", "")))
        assert found and set(found) <= mine
    finally:
        page.close()


def test_the_best_matches_come_first_and_words_need_not_be_side_by_side(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    everyone = _everyone(data)
    try:
        starts = [r for r in everyone.values() if (r["n"] or "").lower().startswith("sunshine")]
        assert len(starts) >= 8
        for se in _numbers(_search(page, site, "sunshine")):
            assert everyone[se]["n"].lower().startswith("sunshine"), se
        row = _pick(
            data,
            lambda r, acts: (
                r["n"].startswith("Goodstart") and r["sub"].lower() not in r["n"].lower()
            ),
        )
        found = _numbers(_search(page, site, f"{row['sub']} goodstart"))
        assert found
        for se in found:
            assert "goodstart" in f"{everyone[se]['n']} {everyone[se]['pn']}".lower(), se
    finally:
        page.close()


def test_marks_in_a_name_do_not_lose_a_match(site, browser, data):
    # A phone types a curly apostrophe: "o’connor" found nothing (independent review, 2027-01-01).
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        found = {}
        for typed in ("st mary's", "st mary’s", "ST MARYS"):
            _search(page, site, typed)
            status = page.get_by_role("status").filter(has_text="match")
            found[typed] = status.inner_text()
        assert len(set(found.values())) == 1, found
        for mark in ("'", "’"):
            row = _pick(data, lambda r, acts, mark=mark: mark in r["n"] and len(r["n"]) > 20)
            for typed in (row["n"], row["n"].replace(mark, ""), row["n"].replace(mark, "`")):
                assert row["se"] in _numbers(_search(page, site, typed)), typed
        plain = _numbers(_search(page, site, "tamworth nsw"))
        assert plain and _numbers(_search(page, site, "Tamworth, NSW")) == plain
    finally:
        page.close()


def test_a_name_with_marks_in_it_finds_only_that_name(site, browser, data):
    # "C&K" was read as a "c" and a "k" anywhere, so it listed 7,280 services, 476 of them with
    # actions and not one of those C&K's (independent review, 2027-01-02).
    everyone = _everyone(data)
    page = browser.new_page(viewport=VIEWPORTS["desktop"])

    def found(typed: str) -> set[str]:
        results = _search(page, site, typed)
        page.get_by_role("status").filter(has_text=re.compile("match|No service")).wait_for()
        more = page.get_by_role("button", name=re.compile("^Show more"))
        for _ in range(40):
            if not more.count():
                break
            more.click()
        return set(_numbers(results)) if results.count() else set()

    try:
        for typed, printed in (
            ("C&K", r"\bC\s*(&|and)\s*K\b"),
            ("P&C", r"\bP\s*(&|and)\s*C\b"),
            ("24/7", r"\b24\W*7\b"),
            ("Kids & Co", r"\bKids\s*(&|and)\s*Co\b"),
        ):
            want = {
                se
                for se, r in everyone.items()
                if re.search(printed, f"{r['n'] or ''} | {r['pn'] or ''} | {r['sub']}", re.I)
            }
            got = found(typed)
            assert got == want, (typed, len(got), len(got - want), len(want - got))
            for same in (typed.replace("&", " & "), re.sub(r"\s*&\s*", " and ", typed)):
                assert found(same) == got, same
        # Either way of writing "and" finds a name that prints the other.
        for mark, other in ((" and ", " & "), (" & ", " and ")):
            for row in [r for r in data["rows"] if r["n"] and mark in r["n"]][::150]:
                assert row["se"] in found(row["n"].replace(mark, other)), row["n"]
        flagged = [se for se in found("C&K") if everyone[se]["a"] > 0]
        page.goto(site)
        page.get_by_label("Only services with actions").check()
        for typed in ("C&K", "C and K"):
            page.get_by_placeholder(SEARCH).fill(typed)
            listed = page.get_by_role("list", name="Search results")
            assert (set(_numbers(listed)) if listed.count() else set()) <= set(flagged), typed
        for typed in ("\u6771\u4eac", "a+"):
            _search(page, site, typed)
            assert page.get_by_text("No service found.").first.is_visible(), typed
    finally:
        page.close()


def test_results_follow_the_filters_and_say_what_they_hide(site, browser, data):
    everyone = _everyone(data)
    read = ("n", "sub", "st", "pc", "se", "pr", "pn")
    here = [r for r in everyone.values() if "2340" in " ".join(r[k] or "" for k in read)]
    flagged = {r["se"] for r in here if r["a"] > 0}
    clear = _pick(data, lambda r, acts: not acts)
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        page.goto(site)
        page.get_by_label("Only services with actions").check()
        page.get_by_placeholder(SEARCH).fill("2340")
        results = page.get_by_role("list", name="Search results")
        assert set(_numbers(results)) <= flagged
        note = page.locator("p:not([role])", has_text="hidden by the filters")
        assert f"{len(here) - len(flagged):,} more" in note.inner_text()
        # Nothing left to list: the reader is told why, not left with an empty space.
        page.get_by_placeholder(SEARCH).fill(clear["se"])
        assert "1 match is hidden by the filters" in note.inner_text()
        assert page.get_by_text("No service found").count() == 0
        said = page.get_by_role("status").filter(has_text="No service shown")
        assert "1 match is hidden by the filters" in said.inner_text()
        page.get_by_role("button", name="Clear the filters").press("Enter")
        assert page.evaluate("document.activeElement.id") == "search"
        assert _numbers(results) == [clear["se"]]
        assert not page.get_by_label("Only services with actions").is_checked()
        page.get_by_placeholder(SEARCH).fill("zzzz no such service")
        assert page.get_by_text("No service found.").first.is_visible()
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_a_rated_service_shows_its_seven_quality_areas(site, browser, data, view):
    names = data["meta"]["ratings"]
    mixed = _pick(data, lambda r, acts: len(set(r["q"])) > 1)
    early = _pick(data, lambda r, acts: int(r["ri"][-4:]) < 2018)
    last = next(
        r for r in data["rows"] if r["ri"] == "Jan 2018"
    )  # the last month before it changed
    after = next(r for r in data["rows"] if r["ri"] == "Feb 2018")
    excellent = _pick(data, lambda r, acts: r["r"] == 5)
    unrated = next(r for r in data["rows"] if r["n"] and r["live"] and r["r"] == 0)
    page = browser.new_page(viewport=VIEWPORTS[view])
    try:
        for row in (mixed, early, last, after, excellent):
            detail = _open_service(page, site, row)
            areas = detail.get_by_role("list", name="Ratings of the seven quality areas")
            lines = [" ".join(t.split()) for t in areas.get_by_role("listitem").all_inner_texts()]
            assert len(lines) == 7
            for number, (line, code) in enumerate(zip(lines, row["q"], strict=True), start=1):
                assert line.startswith(f"{number} ") and line.endswith(names[code]), line
            assert "Governance and leadership" in lines[6]
            assert areas.evaluate("e => e.scrollWidth <= e.clientWidth")
            old = detail.get_by_text("before the standard changed on 1 February 2018").count()
            assert old == (row in (early, last)), row["ri"]
            said = " ".join(detail.inner_text().split())
            assert f"{names[str(row['r'])]} overall, issued {row['ri']}" in said
            regulator = f"by the {row['st']} regulatory authority."
            if row is excellent:
                assert (
                    f"The Excellent rating is awarded by ACECQA, the area ratings {regulator}"
                    in said
                )
            else:
                assert f"Rated {regulator}" in said and "awarded by ACECQA" not in said
        detail = _open_service(page, site, unrated)
        assert "Not yet rated" in detail.inner_text()
        assert detail.get_by_role("list", name="Ratings of the seven quality areas").count() == 0
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_a_service_with_no_map_point_opens_and_says_so(site, browser, data, view):
    kinds = {
        "with an action": lambda r: r["at"] > 0,
        "with none": lambda r: r["at"] == 0 and r["sub"],
        "with no suburb": lambda r: not r["sub"],
    }
    page = browser.new_page(viewport=VIEWPORTS[view])
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        for kind, want in kinds.items():
            row = next(r for r in data["off_map"] if r["n"] and want(r))
            results = _search(page, site, row["se"])
            assert "not on the map" in results.inner_text(), kind
            results.get_by_role("button").first.click()
            detail = page.get_by_label("Service detail")
            detail.wait_for()
            page.wait_for_timeout(1200)  # the map moves and draws with this service open
            text = " ".join(detail.inner_text().split())
            assert row["se"] in text and "Not on the map" in text, kind
            assert "not evidence of safety" in text
            assert "null" not in text and "undefined" not in text and " , " not in text, text
            shown = detail.get_by_role("listitem").filter(has_text="captured").count()
            assert shown == row["at"], kind
            if not row["sub"]:
                assert "give no address for it" in text
                assert "are not collected yet" not in text
        assert not errors, errors
    finally:
        page.close()


def test_a_providers_services_are_counted_on_the_map_and_off_it(site, browser, data):
    on = Counter(r["pr"] for r in data["rows"])
    off = Counter(r["pr"] for r in data["off_map"])
    kinds = {
        ", not on this map.": lambda r: not on[r["pr"]] and off[r["pr"]] == 1,
        ", none of them on this map.": lambda r: not on[r["pr"]] and off[r["pr"]] > 1,
        " not on it.": lambda r: on[r["pr"]],
    }
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        for end, want in kinds.items():
            row = next(r for r in data["off_map"] if r["pr"] and want(r))
            page.goto(f"{site}?service={row['se']}")
            detail = page.get_by_label("Service detail")
            detail.wait_for(timeout=30_000)
            said = " ".join(detail.get_by_text(re.compile("^Holds ")).inner_text().split())
            total = on[row["pr"]] + off[row["pr"]]
            assert said.startswith(f"Holds {total:,} service") and end in said, said
    finally:
        page.close()


def test_a_service_opened_here_is_not_passed_on_with_later_requests(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    try:
        _open_service(page, site, _pick(data, lambda r, acts: acts))
        asked = []
        page.on("request", asked.append)
        page.goto("about:blank")
        page.go_back()
        page.get_by_label("Service detail").wait_for(timeout=30_000)
        page.get_by_role("link", name="Method").first.click()
        page.wait_for_url(re.compile("/method"))
        assert "service=" not in page.evaluate("document.referrer")
        # Loading the address sends it in any case; the data files asked for after that do not.
        sent = [r.all_headers().get("referer", "") for r in asked if r.url.endswith(".json")]
        assert any(sent) and not [r for r in sent if "service=" in r]
    finally:
        page.close()


def test_a_link_that_cannot_be_copied_says_so(site, browser, data):
    page = browser.new_page(viewport=VIEWPORTS["desktop"])
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        _open_service(page, site, _pick(data, lambda r, acts: acts))
        page.evaluate(
            "() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no')); }"
        )
        page.get_by_role("button", name="Copy link").click()
        page.get_by_role("button", name="Not copied").wait_for()
        assert not errors, errors
    finally:
        page.close()


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_each_service_has_a_link_and_back_works(site, browser, data, view):
    one, two = _pick(data, lambda r, acts: acts), _pick(data, lambda r, acts: not acts)
    far = data["off_map"][0]
    context = browser.new_context(
        viewport=VIEWPORTS[view], permissions=["clipboard-read", "clipboard-write"]
    )
    page = context.new_page()
    detail = page.get_by_label("Service detail")
    try:
        # Opened in search: the address names it, and Back returns step by step.
        _open_service(page, site, one)
        assert page.url == f"{site}?service={one['se']}"
        page.get_by_role("button", name="Copy link").click()
        page.get_by_role("button", name="Link copied").wait_for()
        assert page.evaluate("navigator.clipboard.readText()") == page.url
        # With a record open on a phone, the results lie over it and can be pressed.
        page.get_by_placeholder(SEARCH).fill("2340")
        page.get_by_role("button", name=re.compile("^Show more")).click()
        page.get_by_placeholder(SEARCH).fill(two["se"])
        results = page.get_by_role("list", name="Search results")
        results.get_by_role("button").first.click()
        detail.get_by_text(two["se"]).first.wait_for()
        page.go_back()
        detail.get_by_text(one["se"]).first.wait_for()
        page.go_back()
        detail.wait_for(state="detached")
        assert page.url == site
        page.go_forward()
        detail.get_by_text(one["se"]).first.wait_for()
        page.get_by_role("button", name="Close detail").click()
        assert page.url == site

        # Opened from a link, in any case, whether or not it is on the map.
        for row in (two, far):
            page.goto(f"{site}?service={row['se'].lower()}")
            detail.get_by_text(row["se"]).first.wait_for(timeout=30_000)
        # A number this site does not hold is not met with silence.
        page.goto(f"{site}?service=SE-99999999")
        page.get_by_text("No service found.").first.wait_for(timeout=30_000)
        assert detail.count() == 0
        assert page.url == site
        # Words in the address are not typed into the search box.
        page.goto(f"{site}?service=call this number")
        _map_loaded_here(page)
        assert page.get_by_placeholder(SEARCH).input_value() == ""
    finally:
        context.close()


def _luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def test_every_rating_colour_stands_out_from_the_page():
    # The map draws each rating in its colour on the page colour, and the key shows the same
    # colour: a mark a reader must tell from the page needs 3 to 1 against it.
    src = (ROOT / "site" / "src" / "lib" / "data.ts").read_text()
    block = src[src.index("export const RATING_COLOUR") :]
    colours = dict(
        re.findall(r'^\s*(\d):\s*"(#[0-9a-f]{6})"', block[: block.index("};")], flags=re.M)
    )
    css = (ROOT / "site" / "src" / "app" / "globals.css").read_text()
    page = _luminance(re.search(r"--night:\s*(#[0-9a-f]{6})", css).group(1))
    assert sorted(colours) == ["0", "1", "2", "3", "4", "5"]
    low = {r: c for r, c in colours.items() if (_luminance(c) + 0.05) / (page + 0.05) < 3}
    assert not low, low


def _record_with_actions(data: dict) -> dict:
    """A named service with actions; one with an action outside the window if there is one."""
    rows = [
        r
        for r in data["rows"]
        if r["n"] and r["x"] is not None and r["live"] and data["actions"].get(r["se"])
    ]
    if not rows:
        pytest.fail("no service in the site data has an action")
    return max(rows, key=lambda r: r["at"] > r["a"])


def _map_loaded(page, base: str):
    page.goto(base)
    _map_loaded_here(page)


def _map_loaded_here(page):
    page.get_by_placeholder(SEARCH).wait_for(timeout=30_000)
    page.get_by_text("Loading the register").wait_for(state="detached", timeout=30_000)


def _reader_states(page, base: str, data: dict, view: str):
    """Walk the pages through thirteen states a reader reaches, naming each as it is reached.

    Not walked: the card that follows the mouse over the map.
    """
    _map_loaded(page, base)
    yield "map"
    page.get_by_role("button", name=re.compile("About this site")).first.click()
    page.get_by_role("dialog").wait_for()
    yield "about"
    page.keyboard.press("Escape")
    if view == "phone":
        page.get_by_role("button", name=re.compile("Key and numbers")).click()
    yield "key and numbers"
    page.get_by_role("button", name="NQS rating").click()
    yield "ratings"
    page.get_by_role("button", name=re.compile("on the map$")).first.click()
    yield "one state"
    if view == "phone":
        page.get_by_role("button", name=re.compile("Show map")).click()
    page.get_by_placeholder(SEARCH).fill("no such service qqq")
    page.get_by_role("status").filter(has_text="No service found").wait_for()
    yield "search with no match"
    with_actions = _record_with_actions(data)
    page.get_by_placeholder(SEARCH).fill(with_actions["sub"])
    page.get_by_role("list", name="Search results").wait_for()
    yield "search results"
    _open_service(page, base, with_actions)
    yield "record with actions"
    _open_service(page, base, _pick(data, lambda r, acts: r["at"] == 0 and not acts))
    yield "record without actions"
    page.goto(base + "method.html")
    yield "method"
    page.goto(base + "corrections.html")
    yield "corrections"
    page.goto(base + "about.html")
    yield "about page"
    page.goto(base + "privacy.html")
    yield "privacy page"


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_pages_pass_the_accessibility_rules_in_each_state_walked(site, browser, data, view):
    if not AXE.exists():
        _missing("axe-core is not installed (run `npm ci` in site/)")
    # Reduced motion, so nothing is measured half way through fading in.
    page = browser.new_page(viewport=VIEWPORTS[view], reduced_motion="reduce")
    problems = {}
    try:
        for state in _reader_states(page, site, data, view):
            page.add_script_tag(path=str(AXE))
            broken = page.evaluate(
                "tags => axe.run(document, {runOnly: {type: 'tag', values: tags},"
                " resultTypes: ['violations']}).then(r => r.violations)",
                WCAG,
            )
            found = [f"{rule['id']}: {node['target']}" for rule in broken for node in rule["nodes"]]
            found += page.evaluate(LOW_CONTRAST) + page.evaluate(SMALL_TARGETS)
            if found:
                problems[state] = found
    finally:
        page.close()
    assert not problems, problems


def _focus() -> str:
    """Where the keyboard is: the element's tag and name, and its focus ring."""
    return (
        "(() => { const e = document.activeElement; if (e === document.body) return null;"
        " const cs = getComputedStyle(e);"
        " return [e.tagName, (e.getAttribute('aria-label') || e.innerText || e.id).trim(),"
        " cs.outlineStyle, parseFloat(cs.outlineWidth)]; })()"
    )


def test_the_map_page_works_from_the_keyboard_alone(site, browser, data):
    state = _load("states.json")[0]
    row = _pick(data, lambda r, acts: True)
    page = browser.new_page(viewport=VIEWPORTS["desktop"], reduced_motion="reduce")
    try:
        _map_loaded(page, site)
        # Tab reaches the map, the search box and every state, and each stop shows a focus ring.
        stops = []
        for _ in range(80):
            page.keyboard.press("Tab")
            stop = page.evaluate(_focus())
            if stop is None:
                break
            stops.append(stop)
        assert not [s for s in stops if s[2] == "none" or s[3] < 2], "a stop has no focus ring"
        tags = [s[0] for s in stops]
        assert "CANVAS" in tags and "INPUT" in tags
        assert sum("on the map" in s[1] for s in stops) == len(_load("states.json"))

        # About: the keyboard goes into the dialog, stays there, and Escape hands it back.
        opener = page.get_by_role("button", name=re.compile("About this site")).first
        opener.focus()
        page.keyboard.press("Enter")
        page.get_by_role("dialog").wait_for()
        inside = (
            "document.activeElement === document.body || !!document.activeElement.closest('dialog')"
        )
        assert page.evaluate("!!document.activeElement.closest('dialog')")
        for _ in range(8):
            page.keyboard.press("Tab")
            assert page.evaluate(inside), "the keyboard left the open dialog"
        page.keyboard.press("Escape")
        assert page.get_by_role("dialog").count() == 0
        assert opener.evaluate("e => e === document.activeElement")

        # A state from the table, then back: the keyboard is never dropped.
        page.get_by_role("button", name=re.compile(f"^{state['code']}: show")).focus()
        page.keyboard.press("Enter")
        assert page.evaluate(_focus())[:2] == ["H2", state["name"].upper()]
        page.get_by_role("button", name="← Australia").focus()
        page.keyboard.press("Enter")
        assert page.evaluate(_focus())[0] == "CANVAS"
        page.get_by_role("heading", name="Australia").wait_for()

        # The map itself: a key moves it, and Enter at the national view opens the state under the mark.
        canvas = page.locator("canvas")
        page.wait_for_timeout(300)  # the flight back to Australia ends first: a key would stop it
        page.keyboard.press("+")
        page.wait_for_timeout(300)
        before = canvas.screenshot()
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(300)
        assert canvas.screenshot() != before, "an arrow key did not move the map"
        # The browser's own keys (page zoom, back) are not taken by the map.
        page.evaluate(
            "window.taken = []; addEventListener('keydown', e => window.taken.push([e.key, e.defaultPrevented]))"
        )
        for own in ("Control+=", "Control+-", "Meta+=", "Alt+ArrowLeft"):
            page.keyboard.press(own)
        page.keyboard.press("ArrowRight")
        taken = [key for key, prevented in page.evaluate("window.taken") if prevented]
        assert taken == ["ArrowRight"], f"the map took a key that is the browser's: {taken}"
        page.keyboard.press("-")
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        assert page.get_by_role("heading", name="Australia", exact=True).count() == 0

        # Search: results are announced, a record takes the keyboard, and Escape gives it back to the map.
        box = page.get_by_placeholder(SEARCH)
        box.focus()
        page.keyboard.type(row["se"])
        page.get_by_role("list", name="Search results").wait_for()
        assert "1 match shown" in page.get_by_role("status").inner_text()
        page.keyboard.press("Tab")
        result = page.evaluate(_focus())
        assert result[0] == "BUTTON" and result[2] != "none" and result[3] >= 2, (
            "no ring on a result"
        )
        page.keyboard.press("Enter")
        page.get_by_label("Service detail").wait_for()
        assert page.evaluate(_focus())[:2] == ["ASIDE", "Service detail"]
        page.keyboard.press("Escape")
        assert page.get_by_label("Service detail").count() == 0
        assert page.evaluate(_focus())[0] == "CANVAS"

        # Enter on the map opens the service under the mark. Search left this one in the middle of
        # the space beside the open record; with the record closed the mark is 200 px to its right,
        # four presses of an arrow. (A key pressed while the map is still flying stops the flight.)
        page.wait_for_timeout(300)
        for _ in range(4):
            page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        page.get_by_label("Service detail").wait_for()
        assert row["se"] in page.get_by_label("Service detail").inner_text()
    finally:
        page.close()


@pytest.mark.parametrize(
    "name", ["", "method.html", "corrections.html", "about.html", "privacy.html"]
)
def test_nothing_is_out_of_reach_on_a_very_small_screen(site, browser, name):
    # 320 by 256 px is a 1280 by 1024 screen zoomed to 400%, the size the reflow rule is judged at.
    page = browser.new_page(viewport={"width": 320, "height": 256}, reduced_motion="reduce")
    try:
        if name:
            page.goto(site + name)
        else:
            _map_loaded(page, site)
            # Scroll as a reader does, with the wheel over the title; a script could scroll
            # a box the reader cannot.
            page.mouse.move(160, 60)
            page.mouse.wheel(0, 2000)
            page.wait_for_timeout(300)
            for control in (
                page.get_by_placeholder(SEARCH),
                page.get_by_role("button", name="About this site"),
                page.get_by_role("button", name=re.compile("Key and numbers")),
            ):
                box = control.bounding_box()
                assert box["y"] >= 0 and box["y"] + box["height"] <= 256, (
                    "a control cannot be reached"
                )
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert wide <= 0, "the page scrolls sideways"
    finally:
        page.close()


# ---- Icons, and what a shared link shows.

SHARED = {
    "index.html": "https://transparencyincare.org",
    "method.html": "https://transparencyincare.org/method",
    "corrections.html": "https://transparencyincare.org/corrections",
    "about.html": "https://transparencyincare.org/about",
    "privacy.html": "https://transparencyincare.org/privacy",
}


def _png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


@pytest.mark.parametrize("name", sorted(SHARED))
def test_each_page_has_its_icons_and_a_share_card_under_its_own_address(name):
    if not (OUT / name).exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    text = (OUT / name).read_text(encoding="utf-8")
    head = text[: text.index("</head>")]

    def meta(key: str) -> str:
        found = re.search(rf'<meta (?:property|name)="{re.escape(key)}" content="([^"]*)"', head)
        assert found, f"{key} is missing"
        return html.unescape(found.group(1))

    def link(rel: str, kind: str) -> Path:
        found = re.search(rf'<link rel="{rel}" href="/([^"?]+)[^>]*type="{re.escape(kind)}"', head)
        assert found, f"{rel} {kind} is missing"
        return OUT / found.group(1)

    # The card names this page, not the home page.
    canonical = re.search(r'<link rel="canonical" href="([^"]*)"', head).group(1)
    assert meta("og:url") == canonical == SHARED[name]
    title = html.unescape(re.search(r"<title>([^<]*)</title>", head).group(1))
    assert meta("og:title") == meta("twitter:title") == title
    assert meta("og:description") == meta("twitter:description") == meta("description")
    assert meta("twitter:card") == "summary_large_image"

    # One picture, 1200 by 630, with words for readers who cannot see it.
    image = urlparse(meta("og:image"))
    assert meta("twitter:image") == meta("og:image")
    assert (image.scheme, image.hostname) == ("https", "transparencyincare.org")
    size = _png_size(OUT / image.path.lstrip("/"))
    assert size == (1200, 630) == (int(meta("og:image:width")), int(meta("og:image:height")))
    assert meta("og:image:alt") == meta("twitter:image:alt")

    # Icons: the file browsers ask for by name, a drawing, and one for a phone's home screen.
    assert (OUT / "favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
    assert link("icon", "image/x-icon") == OUT / "favicon.ico"
    assert link("icon", "image/svg+xml").read_text(encoding="utf-8").startswith("<svg")
    assert _png_size(link("apple-touch-icon", "image/png")) == (180, 180)

    # The words describe a public record; none of them scores or ranks a service.
    words = " ".join([title, meta("description"), meta("og:image:alt")]).lower()
    assert not [w for w in ("risk", "score", "rank", "unsafe", "danger") if w in words]


# ---- The About and Privacy pages.

NAV = {
    "/": "Map",
    "/method": "Method",
    "/corrections": "Corrections",
    "/about": "About",
    "/privacy": "Privacy",
}


def _page_text(page, base: str, name: str) -> str:
    page.goto(base + name)
    assert page.locator("h1").count() == 1
    return " ".join(page.locator("main").inner_text().split())


def test_the_about_page_says_what_the_project_is_and_is_not(site, browser):
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = _page_text(page, site, "about.html")
        for said in (
            "independent, non-commercial, public-interest website",
            "not run by a government agency or a regulator",
            "State and territory regulatory authorities approve services and rate them",
            "not evidence that a service is safe",
            "no scores and no rankings",
            "Name withheld",
            "We aim to answer within 48 hours",
        ):
            assert said in text, said
        assert page.locator('main a[href="/corrections"]').count() >= 1
        assert page.locator('main a[href="/privacy"]').count() >= 1
    finally:
        page.close()


def test_the_privacy_page_says_what_is_and_is_not_received(site, browser):
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        text = _page_text(page, site, "privacy.html")
        for said in (
            "sets no cookies",
            "no accounts and no forms",
            # Cloudflare adds these to the live pages, so they are not in the build.
            "Cloudflare Web Analytics",
            "static.cloudflareinsights.com",
            "a.nel.cloudflare.com",
            "gives the project your address and whatever you write",
            "Name withheld",
            "We aim to answer within 48 hours",
        ):
            assert said in text, said
        assert page.locator(f'main a[href^="mailto:{CORRECTIONS}"]').count() == 1
        assert page.locator('main a[href="/corrections"]').count() >= 1
        # The target is the corrections page's own words.
        assert "We aim to answer within 48 hours" in _page_text(page, site, "corrections.html")
    finally:
        page.close()


@pytest.mark.parametrize("name", sorted(set(SHARED) - {"index.html"}))
def test_each_written_page_links_to_the_others_and_marks_itself(site, browser, name):
    page = browser.new_page(viewport=VIEWPORTS["phone"])
    try:
        page.goto(site + name)
        links = page.get_by_role("navigation", name="Site").get_by_role("link")
        shown = {a.get_attribute("href"): a.inner_text() for a in links.all()}
        assert shown == NAV
        current = [
            a.get_attribute("href")
            for a in links.all()
            if a.get_attribute("aria-current") == "page"
        ]
        assert current == ["/" + name.removesuffix(".html")]
        assert all((OUT / f"{href.strip('/') or 'index'}.html").exists() for href in NAV)
    finally:
        page.close()


@pytest.mark.parametrize("name", ["sitemap.xml", "llms.txt"])
def test_every_page_is_in_the_lists_given_to_search_engines(name):
    text = (ROOT / "site" / "public" / name).read_text(encoding="utf-8")
    missing = [url for url in SHARED.values() if not re.search(rf"{re.escape(url)}/?[<)]", text)]
    assert not missing, missing


# ---- What search engines are told (audit of 2026-12-31).


def _head(name: str) -> str:
    if not (OUT / name).exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    text = (OUT / name).read_text(encoding="utf-8")
    return text[: text.index("</head>")]


def test_the_home_title_says_what_the_site_shows():
    # A search result leads with the title, so it names the subject and not only the project.
    # At 65 characters or fewer a search result shows it whole, the project's name included.
    title = html.unescape(re.search(r"<title>([^<]*)</title>", _head("index.html")).group(1))
    for said in ("childcare", "ratings", "regulators' enforcement"):
        assert said in title.lower(), said
    assert title.endswith(" | Transparency in Care") and len(title) <= 65, title


@pytest.mark.parametrize("name", ["about.html", "method.html"])
def test_the_about_and_method_descriptions_say_childcare(name):
    found = re.search(r'<meta name="description" content="([^"]*)"', _head(name))
    assert "childcare" in html.unescape(found.group(1)).lower()


def test_the_method_description_says_records_go_to_services_or_providers():
    # Release review of 3faeae2: "matched to an approved childcare service" overstated it, because
    # the method page counts actions tied only to a provider and actions tied to neither.
    found = re.search(r'<meta name="description" content="([^"]*)"', _head("method.html"))
    said = html.unescape(found.group(1))
    assert "services or providers" in said and "each is matched" not in said, said


@pytest.mark.parametrize("name", ["404.html", "_not-found.html"])
def test_the_missing_page_asks_only_not_to_be_indexed_and_names_no_canonical(name):
    head = _head(name)
    assert re.findall(r'<meta name="robots" content="([^"]*)"', head) == ["noindex"]
    assert '<link rel="canonical"' not in head
    for page in SHARED:
        robots = re.findall(r'<meta name="robots" content="([^"]*)"', _head(page))
        assert not [r for r in robots if "noindex" in r], page


def test_the_sitemap_lists_only_pages():
    if not (OUT / "index.html").exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    text = (OUT / "sitemap.xml").read_text(encoding="utf-8")
    listed = [loc.rstrip("/") for loc in re.findall(r"<loc>([^<]+)</loc>", text)]
    assert sorted(listed) == sorted(SHARED.values())


def test_the_organisation_gives_its_address_its_logo_and_only_links_the_site_names():
    if not (OUT / "index.html").exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    text = (OUT / "index.html").read_text(encoding="utf-8")
    ld = json.loads(re.search(r'application/ld\+json">([^<]*)<', text).group(1))
    org = ld["publisher"]
    assert org["@type"] == "Organization"
    assert org["url"] == "https://transparencyincare.org/"
    logo = urlparse(org["logo"])
    assert (logo.scheme, logo.hostname) == ("https", "transparencyincare.org")
    # Search engines take a logo of at least 112 by 112 px.
    assert min(_png_size(OUT / logo.path.lstrip("/"))) >= 112
    named = (OUT / "llms.txt").read_text(encoding="utf-8")
    assert org["sameAs"] == ["https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia"]
    assert all(f"({url})" in named for url in org["sameAs"])


def test_the_pages_dev_copy_is_not_indexed_and_the_real_site_is():
    # Cloudflare Pages `_headers`: an address pattern, then its headers indented under it.
    if not (OUT / "index.html").exists():
        _missing("site/out is not built (run `npm run build` in site/)")
    rules: dict[str, dict[str, str]] = {}
    for line in (OUT / "_headers").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            pattern = rules.setdefault(line.strip(), {})
        elif ":" in line:
            key, value = line.split(":", 1)
            pattern[key.strip().lower()] = value.strip()
    assert rules["https://transparencyincare.pages.dev/*"]["x-robots-tag"] == "noindex"
    for pattern, headers in rules.items():
        if "noindex" in headers.get("x-robots-tag", ""):
            assert (urlparse(pattern).hostname or "").endswith(".pages.dev"), pattern


@pytest.mark.parametrize("view", sorted(VIEWPORTS))
def test_the_site_contacts_only_the_hosts_the_privacy_page_names_and_stores_nothing(
    site, browser, data, view
):
    # This reads the build. What Cloudflare adds to the live pages has to be checked there.
    typed = "no such service qqq"
    context = browser.new_context(viewport=VIEWPORTS[view])
    page = context.new_page()
    sent = []
    context.on("request", lambda req: sent.append((req.url, req.post_data or "")))
    try:
        named = _page_text(page, site, "privacy.html")
        for name in sorted(set(SHARED) - {"index.html"}):
            page.goto(site + name, wait_until="networkidle")
        _open_service(page, site, _record_with_actions(data))
        page.keyboard.press("Escape")
        page.get_by_placeholder(SEARCH).fill(typed)
        page.get_by_role("status").filter(has_text="No service found").wait_for()
        page.wait_for_load_state("networkidle")
        hosts = {urlparse(url).hostname for url, _ in sent if url.startswith("http")}
        assert urlparse(site).hostname in hosts
        assert not {h for h in hosts - {urlparse(site).hostname} if h not in named}, hosts
        assert not [url for url, body in sent if "qqq" in url + body], "a search was sent"
        assert context.cookies() == []
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert page.evaluate("indexedDB.databases().then(d => d.length)") == 0
    finally:
        context.close()
