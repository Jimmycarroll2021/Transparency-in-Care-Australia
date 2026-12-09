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
