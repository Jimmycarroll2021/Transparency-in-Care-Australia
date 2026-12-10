"""robots.txt is read the way the site means it, on every Python version.

urllib.robotparser before Python 3.13 treats a blank line as the end of a group of rules and drops
the rules after it. The jobs run on Python 3.12, where www.nsw.gov.au's robots.txt therefore read
as allowing a folder it disallows. No network: the robots.txt request is replaced."""

from types import SimpleNamespace
from urllib import robotparser

import pytest
from scrapers import common

# The layout of https://www.nsw.gov.au/robots.txt on 2026-12-10: one group for every agent, with
# blank lines and comments between its sections.
NSW_LAYOUT = """\
# robots.txt
#
# This file is to prevent the crawling and indexing of certain parts
# of your site by web crawlers and spiders.

User-agent: *
# CSS, JS, Images
Allow: /core/*.css$
Allow: /core/*.js$

Sitemap: https://www.example.gov.au/sitemap.xml

# Directories
Disallow: /archive/
Disallow: /node/
Disallow: /sites/default/files/noindex/
Disallow: /taxonomy/

# Paths
Disallow: /admin/
"""
HOST = "https://www.example.gov.au"
REFUSED = f"{HOST}/sites/default/files/noindex/2026-11/Q1_Cancellations_Providers_2025_2026.pdf"
ALLOWED = f"{HOST}/departments-and-agencies/early-learning-commission/enforcement-actions-register"


@pytest.fixture
def robots(monkeypatch):
    """Serve `text` (status 200 unless given) as the host's robots.txt, and count the requests."""
    monkeypatch.setattr(common, "_robots", {})
    monkeypatch.setattr(common, "_crawl_delay", {})
    calls = []

    def serve(text: str, status: int = 200) -> list:
        def get(url, **kwargs):
            calls.append(url)
            return SimpleNamespace(status_code=status, text=text)

        monkeypatch.setattr(common.httpx, "get", get)
        return calls

    return serve


def test_the_old_parser_drops_the_rules_after_a_blank_line_unless_they_are_removed():
    # What goes wrong without the fix, shown on the parser a Python 3.12 runner has. On 3.13 the
    # raw file already reads correctly; with the blank lines removed every version agrees.
    fixed = robotparser.RobotFileParser()
    fixed.parse(common._robots_lines(NSW_LAYOUT))
    assert not fixed.can_fetch("*", REFUSED)
    assert fixed.can_fetch("*", ALLOWED)
    assert all(line.strip() for line in common._robots_lines(NSW_LAYOUT))
    assert "Disallow: /sites/default/files/noindex/" in common._robots_lines(NSW_LAYOUT)


def test_a_folder_disallowed_after_a_blank_line_is_refused(robots):
    calls = robots(NSW_LAYOUT)
    assert common.robots_allows(REFUSED) is False
    assert common.robots_allows(f"{HOST}/admin/config") is False
    assert common.robots_allows(ALLOWED) is True
    assert calls == [f"{HOST}/robots.txt"]  # read once for the host


def test_fetch_refuses_a_disallowed_address_before_requesting_it(robots):
    calls = robots(NSW_LAYOUT)
    with pytest.raises(common.RobotsDisallowed):
        common.fetch(REFUSED)
    assert calls == [f"{HOST}/robots.txt"]  # the file itself was never requested


def test_a_host_that_disallows_everything_is_refused(robots):
    # The layout of the WA register's data host on 2026-12-10.
    robots("User-agent: *\nDisallow: /\n")
    assert common.robots_allows("https://data.example.com/dp/abc123") is False


def test_rules_for_another_agent_do_not_apply_but_rules_for_ours_do(robots):
    robots(
        "User-agent: SomeOtherBot\nDisallow: /\n\n"
        f"User-agent: {common.AGENT_TOKEN}\nDisallow: /private/\n\n"
        "User-agent: *\nDisallow: /search/\n"
    )
    assert common.robots_allows(f"{HOST}/register") is True
    assert common.robots_allows(f"{HOST}/private/page") is False
    # Our own group applies to us in place of the general one, and both must allow an address.
    assert common.robots_allows(f"{HOST}/search/results") is False


@pytest.mark.parametrize("status", [403, 404, 500])
def test_a_host_with_no_readable_robots_file_has_nothing_to_honour(robots, status):
    robots("", status=status)
    assert common.robots_allows(f"{HOST}/register") is True


def test_a_blank_line_between_the_agent_line_and_its_rules_does_not_lose_them(robots):
    robots("User-agent: *\n\nDisallow: /private/\n")
    assert common.robots_allows(f"{HOST}/private/page") is False
    assert common.robots_allows(f"{HOST}/public/page") is True
