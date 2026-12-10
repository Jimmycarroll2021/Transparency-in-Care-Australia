"""robots.txt is read the way the site means it (RFC 9309), on every Python version.

The scheduled jobs run Python 3.12, whose urllib.robotparser predates RFC 9309: it ends a group at
a blank line, keeps only the first "User-agent: *" group, treats "*" and "$" as literal characters
and applies the first matching rule. scrapers/_robotparser.py is CPython 3.13's parser, which
does none of that. No network: every request is answered by a stub."""

import httpx
import pytest
from scrapers import common
from scrapers._robotparser import RobotFileParser

HOST = "https://www.example.gov.au"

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
Disallow: /*?*
"""
REFUSED = f"{HOST}/sites/default/files/noindex/2026-11/Q1_Cancellations_Providers_2025_2026.pdf"
ALLOWED = f"{HOST}/departments-and-agencies/early-learning-commission/enforcement-actions-register"

# The layout of https://www.acecqa.gov.au/robots.txt on 2026-12-10: a block added by the site's
# CDN, then the site's own block for the same agent, which sets the crawl delay.
TWO_GROUPS_FOR_EVERY_AGENT = """\
User-agent: *
Allow: /

User-agent: *
Crawl-delay: 3
Disallow: /admin/
"""


class Stub:
    """Answers httpx.get by URL: a robots.txt body and status, a page, or an exception."""

    def __init__(self) -> None:
        self.answers: dict[str, object] = {}
        self.asked: list[str] = []

    def robots(self, host: str, text: str = "", status: int = 200) -> None:
        self.answers[f"{host}/robots.txt"] = httpx.Response(
            status, text=text, request=httpx.Request("GET", f"{host}/robots.txt")
        )

    def page(self, url: str, *, redirect_to: str | None = None) -> None:
        final = redirect_to or url
        response = httpx.Response(
            200, content=b"<html></html>", request=httpx.Request("GET", final)
        )
        if redirect_to:
            response.history = [httpx.Response(301, request=httpx.Request("GET", url))]
        self.answers[url] = response

    def get(self, url, **kwargs):
        self.asked.append(url)
        answer = self.answers.get(url)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise AssertionError(f"unexpected request: {url}")
        return answer


@pytest.fixture
def stub(monkeypatch):
    s = Stub()
    monkeypatch.setattr(common, "_robots", {})
    monkeypatch.setattr(common, "_crawl_delay", {})
    monkeypatch.setattr(common, "_last_request_at", {})
    monkeypatch.setattr(common.httpx, "get", s.get)
    return s


def test_the_parser_reads_rules_after_a_blank_line_with_or_without_the_blank_lines():
    for lines in (NSW_LAYOUT.splitlines(), common._robots_lines(NSW_LAYOUT)):
        rp = RobotFileParser()
        rp.parse(lines)
        assert not rp.can_fetch("*", REFUSED)
        assert rp.can_fetch("*", ALLOWED)
    assert all(line.strip() for line in common._robots_lines(NSW_LAYOUT))


def test_a_folder_disallowed_after_a_blank_line_is_refused(stub):
    stub.robots(HOST, NSW_LAYOUT)
    assert common.robots_allows(REFUSED) is False
    assert common.robots_allows(f"{HOST}/admin/config") is False
    assert common.robots_allows(ALLOWED) is True
    assert stub.asked == [f"{HOST}/robots.txt"]  # read once for the host


def test_wildcards_and_end_anchors_are_patterns_not_letters(stub):
    stub.robots(HOST, NSW_LAYOUT)
    assert common.robots_allows(f"{HOST}/register?page=2") is False  # Disallow: /*?*
    assert common.robots_allows(f"{HOST}/register") is True


def test_the_longest_matching_rule_wins():
    rp = RobotFileParser()
    rp.parse(["User-agent: *", "Disallow: /files/", "Allow: /files/public/"])
    assert rp.can_fetch("*", f"{HOST}/files/public/register.pdf") is True
    assert rp.can_fetch("*", f"{HOST}/files/private/notes.pdf") is False


def test_every_group_for_every_agent_counts_including_its_crawl_delay(stub):
    stub.robots(HOST, TWO_GROUPS_FOR_EVERY_AGENT)
    assert common.robots_allows(f"{HOST}/admin/page") is False
    assert common.robots_allows(f"{HOST}/national-registers") is True
    assert common._crawl_delay[common._host(HOST)] == 3.0


def test_fetch_refuses_a_disallowed_address_before_requesting_it(stub):
    stub.robots(HOST, NSW_LAYOUT)
    with pytest.raises(common.RobotsDisallowed):
        common.fetch(REFUSED)
    assert stub.asked == [f"{HOST}/robots.txt"]  # the file itself was never requested


def test_a_redirect_to_a_disallowed_address_is_refused(stub):
    other = "https://www.moved.example.gov.au"
    start = f"{HOST}/register"
    target = f"{other}/sites/default/files/noindex/register.html"
    stub.robots(HOST, "User-agent: *\nAllow: /\n")
    stub.robots(other, NSW_LAYOUT.replace(HOST, other))
    stub.page(start, redirect_to=target)

    with pytest.raises(common.RobotsDisallowed, match="a redirect from"):
        common.fetch(start)
    assert stub.asked == [f"{HOST}/robots.txt", start, f"{other}/robots.txt"]


def test_a_redirect_to_an_allowed_address_is_fetched(stub):
    other = "https://www.moved.example.gov.au"
    start = f"{HOST}/register"
    target = f"{other}/departments-and-agencies/enforcement-actions-register"
    stub.robots(HOST, "User-agent: *\nAllow: /\n")
    stub.robots(other, NSW_LAYOUT.replace(HOST, other))
    stub.page(start, redirect_to=target)

    fetched = common.fetch(start)

    assert fetched.final_url == target
    assert fetched.status == 200


def test_a_host_that_disallows_everything_is_refused(stub):
    # The layout of the WA register's data host on 2026-12-10.
    stub.robots("https://data.example.com", "User-agent: *\nDisallow: /\n")
    assert common.robots_allows("https://data.example.com/dp/abc123") is False


def test_rules_for_another_agent_do_not_apply_but_rules_for_ours_do(stub):
    stub.robots(
        HOST,
        "User-agent: SomeOtherBot\nDisallow: /\n\n"
        f"User-agent: {common.AGENT_TOKEN}\nDisallow: /private/\n\n"
        "User-agent: *\nDisallow: /search/\n",
    )
    assert common.robots_allows(f"{HOST}/register") is True
    assert common.robots_allows(f"{HOST}/private/page") is False
    # Both our own group and the general one must allow an address.
    assert common.robots_allows(f"{HOST}/search/results") is False


@pytest.mark.parametrize("status", [401, 403, 404, 410])
def test_a_robots_file_that_is_not_available_leaves_nothing_to_honour(stub, status):
    # RFC 9309 2.3.1.3: a 4xx answer means the crawler may access any resource.
    stub.robots(HOST, "", status=status)
    assert common.robots_allows(f"{HOST}/register") is True


@pytest.mark.parametrize("status", [500, 502, 503])
def test_a_robots_file_that_cannot_be_reached_disallows_everything(stub, caplog, status):
    # RFC 9309 2.3.1.4: a server error means the crawler must assume complete disallow.
    stub.robots(HOST, "", status=status)
    assert common.robots_allows(f"{HOST}/register") is False
    assert any("treated as disallowing everything" in r.getMessage() for r in caplog.records)


def test_a_robots_request_that_fails_disallows_everything(stub):
    stub.answers[f"{HOST}/robots.txt"] = httpx.ConnectError("connection refused")
    assert common.robots_allows(f"{HOST}/register") is False
    with pytest.raises(common.RobotsDisallowed):
        common.fetch(f"{HOST}/register")


def test_a_blank_line_between_the_agent_line_and_its_rules_does_not_lose_them(stub):
    stub.robots(HOST, "User-agent: *\n\nDisallow: /private/\n")
    assert common.robots_allows(f"{HOST}/private/page") is False
    assert common.robots_allows(f"{HOST}/public/page") is True
