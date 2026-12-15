"""The site's counts must agree with the actions its detail panels list (PR #15 review)."""

import json
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "site" / "public" / "data"


@pytest.fixture(scope="module")
def built():
    if not (DATA / "services.json").exists():
        pytest.skip("site data not built")
    raw = json.loads((DATA / "services.json").read_text())
    services = [dict(zip(raw["fields"], row, strict=True)) for row in raw["rows"]]
    actions = json.loads((DATA / "actions.json").read_text())
    meta = json.loads((DATA / "meta.json").read_text())
    return services, actions, meta


def test_every_counted_action_is_listed(built):
    services, actions, _ = built
    for s in services:
        assert s["at"] == len(actions.get(s["se"], [])), s["se"]


def test_window_count_uses_issue_dates(built):
    services, actions, meta = built
    start, end = meta["window"]["start"], meta["window"]["end"]
    for s in services:
        listed = actions.get(s["se"], [])
        in_window = [a for a in listed if a[0] and start <= a[0] <= end]
        assert s["a"] == len(in_window), s["se"]
        assert s["ak"] == sum(a[3] for a in in_window), s["se"]


def test_state_totals_match_services(built):
    services, _, _ = built
    states = json.loads((DATA / "states.json").read_text())
    for st in states:
        mine = [s for s in services if s["st"] == st["code"]]
        assert st["services"] == len(mine)
        assert st["withActionsWindow"] == sum(1 for s in mine if s["a"] > 0)


def test_published_actions_are_the_counted_rows_minus_the_withheld_ones(built):
    # Ties the published lists to the consolidated table and the withheld list: a withheld
    # record that still reached the site, or a count that disagrees, fails here.
    import csv

    from scrapers.build_site_data import WITHHELD, read_withheld
    from scrapers.common import PROCESSED_DIR

    _, actions, meta = built
    providers = json.loads((DATA / "providers.json").read_text())
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted_in_totals"] == "True"]
    held = read_withheld(WITHHELD)

    def placed(r):
        unlisted = r["join_key_kind"] == "service_key_unlisted" and r["service_approval_number"]
        if r["acecqa_service_approval_number"] or unlisted:
            return True
        # A provider-level action is published only for a provider with a service on the map.
        return r["acecqa_provider_approval_number"] in providers

    expected = sum(1 for r in rows if placed(r) and r["record_id"] not in held)
    published = sum(len(v) for v in actions.values()) + sum(
        len(p["pa"]) for p in providers.values()
    )
    assert published == expected
    assert meta["actions_withheld"] == sum(1 for r in rows if r["record_id"] in held)


def _spine():
    import csv

    from scrapers.common import PROCESSED_DIR

    with (PROCESSED_DIR / "enforcement-by-service.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_the_register_total_counts_only_services_on_the_current_register(built):
    # The site once gave 18,327 as the number of services on the National Registers. 109 of those
    # were approval numbers printed only on an enforcement register (2026-12-15).
    services, _, meta = built
    current = [r for r in _spine() if r["spine_status"] == "current"]
    assert meta["services_in_register"] == len(current)
    assert meta["services_placed_in_register"] == sum(1 for s in services if s["live"])
    assert meta["services_placed"] == len(services)
    assert "services_total" not in meta, "this name hid the mixed count"


def test_every_published_action_read_is_accounted_for_once(built):
    import csv

    from scrapers.common import PROCESSED_DIR

    services, actions, meta = built
    with (PROCESSED_DIR / "enforcement-actions-all.csv").open(newline="", encoding="utf-8") as fh:
        counted = sum(1 for r in csv.DictReader(fh) if r["counted_in_totals"] == "True")
    acc = meta["actions_accounting"]
    assert meta["actions_read"] == counted == sum(acc.values())
    assert acc["on_mapped_services"] == sum(s["at"] for s in services)
    assert acc["on_services_not_drawn"] == meta["actions_on_services_not_placed"]
    providers = json.loads((DATA / "providers.json").read_text())
    assert acc["provider_only_mapped"] == sum(len(p["pa"]) for p in providers.values())
    assert acc["withheld"] == meta["actions_withheld"]
