"""The shell scripts the scheduled jobs run (.github/scripts/).

No network and no GitHub: `gh` is replaced by a stub that records each call and answers the list
of open issues from a file, and pushes go to a throwaway bare repository under tmp_path."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / ".github" / "scripts"
REPO = "example/register-site"
RUN_URL = "https://github.example/example/register-site/actions/runs/42"
ALL_OK = "NSW=success VIC=success QLD=success SA=success WA=success TAS=success"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash and git"
)

GH_STUB = f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
listing = any("issues?state=open" in a for a in args)
if listing:
    if os.environ.get("GH_FAIL_LIST"):
        sys.stderr.write("HTTP 502\\n")
        sys.exit(1)
    sys.stdout.write(open(os.environ["GH_ISSUES"], encoding="utf-8").read())
else:
    sys.stdout.write("{{}}\\n")
"""


class Hub:
    """A stub GitHub: the open issues the list call returns, and every call the script made."""

    def __init__(self, tmp_path: Path) -> None:
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        stub = self.bin / "gh"
        stub.write_text(GH_STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.log = tmp_path / "gh.log"
        self.issues = tmp_path / "issues.tsv"
        self.issues.write_text("", encoding="utf-8")
        self.cwd = tmp_path / "checkout"
        self.cwd.mkdir()

    def open_issues(self, *issues: tuple[int, str]) -> None:
        """What `--jq` would print for the open issues: number, tab, title."""
        self.issues.write_text("".join(f"{n}\t{t}\n" for n, t in issues), encoding="utf-8")

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
        full = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "GH_LOG": str(self.log),
            "GH_ISSUES": str(self.issues),
            "GH_TOKEN": "not-a-real-token",
            "REPO": REPO,
            "RUN_URL": RUN_URL,
            **env,
        }
        return subprocess.run(
            ["bash", str(SCRIPTS / script), *args],
            cwd=self.cwd,
            env=full,
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def writes(self) -> list[list[str]]:
        """Every call that changes something: all but the list of open issues."""
        return [c for c in self.calls() if not any("issues?state=open" in a for a in c)]


@pytest.fixture
def hub(tmp_path):
    return Hub(tmp_path)


def field(call: list[str], name: str) -> str:
    """The value of `-f name=value` in a recorded call."""
    for flag, value in zip(call, call[1:], strict=False):
        if flag == "-f" and value.startswith(f"{name}="):
            return value[len(name) + 1 :]
    raise AssertionError(f"no -f {name}= in {call}")


def cth_copy(hub: Hub, days_old: int) -> None:
    """A saved Commonwealth page whose stamp is `days_old` days before today (UTC)."""
    stamp = (datetime.now(UTC) - timedelta(days=days_old)).strftime("%Y-%m-%dT0749Z")
    folder = hub.cwd / "data" / "raw" / "cth-ccs-enforcement"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stamp}-current.html").write_text("x", encoding="utf-8")
    (folder / f"{stamp}-current.html.meta.json").write_text("{}", encoding="utf-8")


# --- register-health.sh ------------------------------------------------------------------------


def test_every_register_refreshed_posts_nothing(hub):
    cth_copy(hub, 3)
    done = hub.run("register-health.sh", OUTCOMES=ALL_OK)
    assert done.returncode == 0, done.stderr
    assert "All registers refreshed." in done.stdout
    assert hub.writes() == []


def test_a_failed_and_a_cancelled_register_open_one_issue_naming_both(hub):
    cth_copy(hub, 3)
    hub.open_issues((7, "An unrelated issue"))
    outcomes = "NSW=success VIC=success QLD=success SA=success WA=cancelled TAS=failure"

    done = hub.run("register-health.sh", OUTCOMES=outcomes)

    assert done.returncode == 0, done.stderr
    (call,) = hub.writes()
    assert call[:2] == ["api", f"repos/{REPO}/issues"]
    assert field(call, "title") == "Registers not refreshed: WA, TAS"
    body = field(call, "body")
    assert "- WA: not attempted in this run (step cancelled)." in body
    assert "- TAS: the collector could not refresh it." in body
    assert RUN_URL in body


def test_the_same_set_of_registers_is_reported_once(hub):
    cth_copy(hub, 3)
    hub.open_issues((12, "Registers not refreshed: NSW, TAS"))
    outcomes = "NSW=failure VIC=success QLD=success SA=success WA=success TAS=failure"

    done = hub.run("register-health.sh", OUTCOMES=outcomes)

    assert done.returncode == 0, done.stderr
    assert "already reports this set" in done.stdout
    assert hub.writes() == []


def test_a_changed_set_opens_a_new_issue_and_closes_the_old_one(hub):
    cth_copy(hub, 3)
    hub.open_issues((12, "Registers not refreshed: TAS"), (13, "Weekly job is failing (x)"))
    outcomes = "NSW=failure VIC=success QLD=success SA=success WA=success TAS=failure"

    done = hub.run("register-health.sh", OUTCOMES=outcomes)

    assert done.returncode == 0, done.stderr
    comment, close, new = hub.writes()
    assert comment[:2] == ["api", f"repos/{REPO}/issues/12/comments"]
    assert "now NSW, TAS" in field(comment, "body")
    assert close == ["api", "-X", "PATCH", f"repos/{REPO}/issues/12", "-f", "state=closed"]
    assert field(new, "title") == "Registers not refreshed: NSW, TAS"


def test_a_full_refresh_closes_the_open_register_issue_and_nothing_else(hub):
    cth_copy(hub, 3)
    hub.open_issues(
        (12, "Registers not refreshed: NSW, TAS"),
        (13, "Weekly job is failing (refresh-site)"),
        (14, "Question about Registers not refreshed: wording"),
    )

    done = hub.run("register-health.sh", OUTCOMES=ALL_OK)

    assert done.returncode == 0, done.stderr
    comment, close = hub.writes()
    assert comment[:2] == ["api", f"repos/{REPO}/issues/12/comments"]
    assert close == ["api", "-X", "PATCH", f"repos/{REPO}/issues/12", "-f", "state=closed"]


@pytest.mark.parametrize(("days", "listed"), [(35, False), (36, True), (90, True)])
def test_the_commonwealth_register_is_listed_once_its_saved_copy_is_over_35_days_old(
    hub, days, listed
):
    cth_copy(hub, days + 20)  # an older copy never hides a newer one
    cth_copy(hub, days)

    done = hub.run("register-health.sh", OUTCOMES=ALL_OK)

    assert done.returncode == 0, done.stderr
    if not listed:
        assert hub.writes() == []
        return
    (call,) = hub.writes()
    assert field(call, "title") == "Registers not refreshed: CTH"
    assert f"- CTH: the newest saved copy is {days} days old." in field(call, "body")


def test_a_register_step_that_never_ran_is_not_counted_as_refreshed(hub):
    cth_copy(hub, 3)
    outcomes = "NSW= VIC=skipped QLD=success SA=success WA=success TAS=success"

    done = hub.run("register-health.sh", OUTCOMES=outcomes)

    assert done.returncode == 0, done.stderr
    (call,) = hub.writes()
    assert field(call, "title") == "Registers not refreshed: NSW, VIC"
    assert "- NSW: not attempted in this run (step not run)." in field(call, "body")
    assert "- VIC: not attempted in this run (step skipped)." in field(call, "body")


def test_when_the_open_issues_cannot_be_read_nothing_is_posted_and_the_step_fails(hub):
    cth_copy(hub, 3)
    outcomes = "NSW=success VIC=success QLD=success SA=success WA=success TAS=failure"

    done = hub.run("register-health.sh", OUTCOMES=outcomes, GH_FAIL_LIST="1")

    assert done.returncode != 0
    assert hub.writes() == []


# --- report-run.sh -----------------------------------------------------------------------------

TITLE = "Daily job is failing (snapshot-acecqa)"


def test_a_first_failure_opens_the_issue(hub):
    hub.open_issues((3, "Something else"))
    done = hub.run("report-run.sh", "failed", TITLE=TITLE)
    assert done.returncode == 0, done.stderr
    (call,) = hub.writes()
    assert call[:2] == ["api", f"repos/{REPO}/issues"]
    assert field(call, "title") == TITLE
    assert RUN_URL in field(call, "body")


def test_a_later_failure_adds_a_comment_to_the_open_issue(hub):
    hub.open_issues((3, "Something else"), (9, TITLE))
    done = hub.run("report-run.sh", "failed", TITLE=TITLE)
    assert done.returncode == 0, done.stderr
    (call,) = hub.writes()
    assert call[:2] == ["api", f"repos/{REPO}/issues/9/comments"]
    assert RUN_URL in field(call, "body")


def test_a_good_run_closes_the_open_issue(hub):
    hub.open_issues((9, TITLE), (10, "Weekly job is failing (refresh-site)"))
    done = hub.run("report-run.sh", "ok", TITLE=TITLE)
    assert done.returncode == 0, done.stderr
    comment, close = hub.writes()
    assert comment[:2] == ["api", f"repos/{REPO}/issues/9/comments"]
    assert close == ["api", "-X", "PATCH", f"repos/{REPO}/issues/9", "-f", "state=closed"]


def test_a_good_run_with_no_open_issue_posts_nothing(hub):
    hub.open_issues((10, "Weekly job is failing (refresh-site)"))
    done = hub.run("report-run.sh", "ok", TITLE=TITLE)
    assert done.returncode == 0, done.stderr
    assert hub.writes() == []


def test_status_says_whether_the_issue_is_open(hub):
    assert hub.run("report-run.sh", "status", TITLE=TITLE).stdout.strip() == "none"
    hub.open_issues((9, TITLE))
    assert hub.run("report-run.sh", "status", TITLE=TITLE).stdout.strip() == "open"
    assert hub.writes() == []


@pytest.mark.parametrize("mode", ["failed", "ok", "status"])
def test_report_run_fails_when_the_open_issues_cannot_be_read(hub, mode):
    done = hub.run("report-run.sh", mode, TITLE=TITLE, GH_FAIL_LIST="1")
    assert done.returncode != 0
    assert done.stdout.strip() == ""
    assert hub.writes() == []


def test_report_run_rejects_an_unknown_mode(hub):
    assert hub.run("report-run.sh", "maybe", TITLE=TITLE).returncode == 2
    assert hub.writes() == []


# --- push-to-main.sh ---------------------------------------------------------------------------

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout.strip()


def commit(repo: Path, path: str, text: str, message: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def repos(tmp_path):
    """A bare `origin`, the job's checkout (`runner`) and someone else's checkout (`other`)."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", "-b", "main", str(seed))
    commit(seed, "data/processed/table.json", '{"written_at": "monday"}\n', "start")
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "push", "-q", "-u", "origin", "main")
    runner, other = tmp_path / "runner", tmp_path / "other"
    git(tmp_path, "clone", "-q", str(origin), str(runner))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    return origin, runner, other


def push_to_main(runner: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPTS / "push-to-main.sh")],
        cwd=runner,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_commit_is_pushed_when_main_has_not_moved(repos):
    origin, runner, _ = repos
    commit(runner, "data/raw/snapshot.html", "page", "snapshot")
    done = push_to_main(runner)
    assert done.returncode == 0, done.stderr
    assert git(origin, "rev-parse", "main") == git(runner, "rev-parse", "HEAD")


def test_with_nothing_to_push_main_is_still_brought_in(repos):
    origin, runner, other = repos
    commit(other, "notes.txt", "hello", "someone else")
    git(other, "push", "-q")
    done = push_to_main(runner)
    assert done.returncode == 0, done.stderr
    assert git(runner, "rev-parse", "HEAD") == git(origin, "rev-parse", "main")
    assert (runner / "notes.txt").exists()


def test_a_commit_is_replayed_on_a_main_that_moved_and_unrelated_edits_are_kept(repos):
    origin, runner, other = repos
    commit(other, "notes.txt", "hello", "someone else")
    git(other, "push", "-q")
    commit(runner, "data/raw/snapshot.html", "page", "snapshot")
    (runner / "data/processed/table.json").write_text('{"written_at": "tuesday"}\n')  # not staged

    done = push_to_main(runner)

    assert done.returncode == 0, done.stderr
    assert git(origin, "rev-parse", "main") == git(runner, "rev-parse", "HEAD")
    assert git(origin, "show", "main:data/raw/snapshot.html") == "page"
    assert git(origin, "show", "main:notes.txt") == "hello"
    assert "tuesday" in (runner / "data/processed/table.json").read_text()


def test_nothing_is_pushed_when_main_changed_a_file_this_run_rewrote_without_committing(repos):
    origin, runner, other = repos
    commit(other, "data/processed/table.json", '{"written_at": "sunday"}\n', "someone else")
    git(other, "push", "-q")
    moved = git(origin, "rev-parse", "main")
    commit(runner, "data/raw/snapshot.html", "page", "snapshot")
    (runner / "data/processed/table.json").write_text('{"written_at": "tuesday"}\n')  # not staged

    done = push_to_main(runner)

    assert done.returncode == 1
    assert "Nothing was pushed" in done.stdout
    assert git(origin, "rev-parse", "main") == moved


def test_nothing_is_pushed_when_main_changed_a_file_this_run_committed(repos):
    origin, runner, other = repos
    commit(other, "data/processed/table.json", '{"written_at": "sunday"}\n', "someone else")
    git(other, "push", "-q")
    moved = git(origin, "rev-parse", "main")
    commit(runner, "data/processed/table.json", '{"written_at": "tuesday"}\n', "rebuilt")

    done = push_to_main(runner)

    assert done.returncode != 0
    assert git(origin, "rev-parse", "main") == moved


def test_nothing_is_pushed_when_main_changed_other_lines_of_a_file_this_run_changed(repos):
    # Git would merge these without a conflict, giving a file that neither side built.
    origin, runner, other = repos
    lines = "".join(f"row {i}\n" for i in range(40))
    commit(other, "data/processed/rows.csv", lines, "a table")
    git(other, "push", "-q")
    git(runner, "pull", "-q", "--rebase", "origin", "main")
    commit(other, "data/processed/rows.csv", lines.replace("row 2\n", "row 2 corrected\n"), "fix")
    git(other, "push", "-q")
    moved = git(origin, "rev-parse", "main")
    commit(
        runner, "data/processed/rows.csv", lines.replace("row 37\n", "row 37 rebuilt\n"), "rebuilt"
    )

    done = push_to_main(runner)

    assert done.returncode == 1
    assert "Nothing was pushed" in done.stdout
    assert "data/processed/rows.csv" in done.stdout
    assert git(origin, "rev-parse", "main") == moved


def test_with_no_commit_of_its_own_a_conflicting_uncommitted_change_is_refused(repos):
    # The fast-forward path: the run committed nothing, but rewrote a file main also changed.
    origin, runner, other = repos
    commit(other, "data/processed/table.json", '{"written_at": "sunday"}\n', "someone else")
    git(other, "push", "-q")
    moved = git(origin, "rev-parse", "main")
    (runner / "data/processed/table.json").write_text('{"written_at": "tuesday"}\n')

    done = push_to_main(runner)

    assert done.returncode == 1
    assert git(origin, "rev-parse", "main") == moved
    assert "tuesday" in (runner / "data/processed/table.json").read_text()  # nothing lost


# The site gate in the scheduled jobs: both publish by pushing to main, so both build the site and
# run the browser check on the rebuilt data before the step that commits it.

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


@pytest.mark.parametrize("name", ["snapshot-acecqa.yml", "refresh-site.yml"])
def test_a_scheduled_job_builds_and_checks_the_site_before_it_commits(name):
    text = (WORKFLOWS / name).read_text()
    build = text.index("npm run build")
    tests = text.index("\n      - name: Tests\n")
    commit = text.index("git commit -m", tests)
    assert text.index("npm run typecheck") < build < tests < commit
    assert 'SITE_SMOKE_REQUIRED: "1"' in text[tests:commit]
    assert "pytest -q\n" in text[tests:commit]


# The date the National Registers were last checked. The daily job records it when the download was
# accepted, changed or not, and publishes it through the same site gate.

CHECKED = "data/national-registers-checked.txt"


def daily_step(name: str) -> str:
    """One step of the daily job, as written in the workflow."""
    text = (WORKFLOWS / "snapshot-acecqa.yml").read_text(encoding="utf-8")
    return text.split(f"\n      - name: {name}\n", 1)[1].split("\n      - ", 1)[0]


def run_daily_step(hub: Hub, name: str, collector_exit: int = 0, **env: str):
    """Run a step's own script as the runner does (bash -e), with a stand-in for python3."""
    fake = hub.bin / "python3"
    fake.write_text(f"#!/bin/sh\nexit {collector_exit}\n", encoding="utf-8")
    fake.chmod(0o755)
    script = daily_step(name).split("        run: |\n", 1)[1]
    return subprocess.run(
        ["bash", "-e", "-c", textwrap.dedent(script)],
        cwd=hub.cwd,
        env={
            **os.environ,
            **GIT_ENV,
            "PATH": f"{hub.bin}{os.pathsep}{os.environ['PATH']}",
            "GH_LOG": str(hub.log),
            "GH_ISSUES": str(hub.issues),
            "REPO": REPO,
            "RUN_URL": RUN_URL,
            "TITLE": TITLE,
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def daily(hub):
    """The daily job's checkout, with an earlier check on record."""
    git(hub.cwd, "init", "-q", "-b", "main")
    shutil.copytree(SCRIPTS, hub.cwd / ".github" / "scripts")
    commit(hub.cwd, CHECKED, "2026-12-16\n", "start")
    return hub


@pytest.mark.parametrize("collector_exit", [0, 1, 2])
def test_the_check_date_moves_only_when_the_download_was_accepted(daily, collector_exit):
    before = datetime.now(UTC).date().isoformat()
    done = run_daily_step(daily, "Snapshot ACECQA registers", collector_exit)
    after = datetime.now(UTC).date().isoformat()

    assert done.returncode == collector_exit
    recorded = (daily.cwd / CHECKED).read_text().strip()
    assert recorded in ({before, after} if collector_exit == 0 else {"2026-12-16"})


@pytest.mark.parametrize(
    ("new", "recorded", "expected"),
    [
        ("false", "2026-12-17", {"rebuild": "false", "publish": "true"}),  # checked, no change
        ("false", "2026-12-16", {"rebuild": "false", "publish": "false"}),  # nothing new to say
        ("true", "2026-12-17", {"rebuild": "true", "publish": "true"}),
    ],
)
def test_a_day_with_no_change_publishes_the_check_date_without_a_rebuild(
    daily, tmp_path, new, recorded, expected
):
    (daily.cwd / CHECKED).write_text(f"{recorded}\n", encoding="utf-8")
    output = tmp_path / "output"

    done = run_daily_step(
        daily, "Decide what to publish", NEW=new, ASKED="false", GITHUB_OUTPUT=str(output)
    )

    assert done.returncode == 0, done.stderr
    assert dict(ln.split("=") for ln in output.read_text().splitlines()) == expected


def test_the_check_date_is_published_only_through_the_site_gate():
    text = (WORKFLOWS / "snapshot-acecqa.yml").read_text(encoding="utf-8")
    publish = "if: steps.plan.outputs.publish == 'true'\n"
    for name in (
        "Build the site from the rebuilt data",
        "Install the browser for the site check",
        "Tests",
        "Commit the rebuilt site data",
    ):
        assert publish in daily_step(name), name
    node = text.split("- uses: actions/setup-node@v4\n", 1)[1]
    assert node.lstrip().startswith(publish)
    assert "build_site_data.py --check-date-only" in daily_step("Record the check date alone")
    assert CHECKED in daily_step("Commit the rebuilt site data")
    # Not with the snapshot, which is pushed before the gate has run.
    assert CHECKED not in daily_step("Archive the snapshot")


def test_the_browser_tool_version_is_pinned_in_one_place():
    root = WORKFLOWS.parent.parent
    pin = [
        ln
        for ln in (root / "requirements-browser.txt").read_text().splitlines()
        if ln and not ln.startswith("#")
    ]
    assert len(pin) == 1 and pin[0].startswith("playwright==")
    for wf in WORKFLOWS.glob("*.yml"):
        for line in wf.read_text().splitlines():
            if "pip install" in line and "playwright" in line:
                raise AssertionError(f"{wf.name} installs an unpinned browser tool: {line.strip()}")
