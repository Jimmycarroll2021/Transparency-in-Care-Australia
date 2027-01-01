"""Snapshot safety for the NSW collector: check before writing, newest usable copy of each document.

Every test runs in tmp_path: snapshots, sidecars and processed outputs are written there only.
Pinned real snapshots in data/raw/nsw-enforcement/ are read by name (and copied into tmp_path),
never written; the folder is never listed and nothing under data/processed/ is read.
The genuine snapshots are pinned by file name and sha256 (GENUINE_INDEX_PAGES, GENUINE_PDFS), never
found by listing the folder: the weekly job archives what it fetched before it runs these tests, and
an archived file is never deleted, so a re-issued copy, a copy taken with --force, or a bad file
archived before these checks existed can join them at any time.
A failure never prints page text: a check of a real page or file is put in a variable first, so
only its fixed reason is shown.
The real PDF parser is used throughout, memoised by file content, so each distinct file is read
once in the session (reading all 21 genuine files takes about 30 seconds).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from scrapers import common
from scrapers import parse_nsw_enforcement as nsw
from scrapers import profile_providers as pp
from scrapers.common import Fetched

ROOT = Path(__file__).resolve().parent.parent
REAL_RAW = ROOT / "data" / "raw" / nsw.SOURCE
NOW = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
STAMP = "2026-12-10T0500Z"  # the stamp of a page fetched at NOW
LATER = "2026-12-10T0300Z"  # a capture after every genuine snapshot (and before NOW)

# The genuine snapshots on disk on 10 Dec 2026: file name and sha256.
GENUINE_INDEX_PAGES = {
    "2026-10-29T0717Z.html": "e32823fcf15b05969d96fd5b19b11b6b9a958e051fee0070ba279fccf3a1f515",
    "2026-12-09T1808Z.html": "7ec267ddc1f38742e2f10080e8b9264cd159955d62cc5d9108fea8ffdedccc49",
}
GENUINE_PDFS = {
    "2026-10-29T0718Z-q1-cancellations-providers-2025-2026.pdf": "2d1cf4c7880bdd30e5112642732f1f96e1036fef5e983790b95263757f609240",
    "2026-10-29T0718Z-q1-cancellations-services-2025-2026.pdf": "86192257d1ed50d230da6f08eb0194e2ed011aad4931b1d7c208fae48c02fd7d",
    "2026-10-29T0718Z-q1-service-enforcement-action-information-2025-2026.pdf": "23f3385e13a2cae390249b6856c6e83eea75d4695fbc3303f5b817684bd42fa1",
    "2026-10-29T0718Z-q2-cancellations-providers-2025-2026.pdf": "83f148a51ce74f836bb989ef71086f1c9f4c09a7a1a0cc1ef903e24ad28b8e26",
    "2026-10-29T0718Z-q2-cancellations-services-2025-2026.pdf": "17a3e7c6a1d67560fe9e8a57c85d201ebff5542189fbfeaff291d78b4b2c29b0",
    "2026-10-29T0718Z-q2-involuntary-suspensions-2025-2026.pdf": "db89d6b8624de0368cab758fe45051a57ddf66bda80f4f9e5e66e5d48ada8d01",
    "2026-10-29T0718Z-q2-service-enforcement-action-information-2025-2026.pdf": "40de4350ecb70b726f1fca4f84916459f9f1502a0b46f1ac43291a394de51f03",
    "2026-10-29T0718Z-q3-cancellations-providers-2025-2026.pdf": "e03ee283704a5882ce720caa8baeeffa0be4188ed41a0d11663f3c8bfc4f7726",
    "2026-10-29T0718Z-q3-cancellations-services-2025-2026.pdf": "e7dce631d363ef9741d776806075b592709a18a009eb6724d9b8cc9e4e95d6c6",
    "2026-10-29T0718Z-q3-involuntary-suspensions-2025-2026.pdf": "78bed220bd24cb51b528fdd0c383ab6e311af71b32529acf511c8aa419e77378",
    "2026-10-29T0718Z-q3-service-enforcement-action-information-2024-2025.pdf": "67c480055c4089d42c34e0e5ebe6613f12b6d6c1a368920a01c099eb6e7c42bd",
    "2026-10-29T0718Z-q3-service-enforcement-action-information-2025-2026.pdf": "287f36bb5b19380ce043707310777bdf97c39a7fc3ae76299991fdf76373dbda",
    "2026-10-29T0718Z-q4-cancellations-providers-2024-2025.pdf": "f712a94feaeb33e0752bad776daa226cda1e6337f34f7d21b8e12f1ecddd687b",
    "2026-10-29T0718Z-q4-cancellations-providers-2025-2026.pdf": "64932ee4107806a05c3f915f64f278040338d14bf9b9aa2c93a8343c3420d06c",
    "2026-10-29T0718Z-q4-cancellations-services-2024-2025.pdf": "43571891d2f6142409e4c567f42ba80a261b66e3a7313d7173d034f4cb318dba",
    "2026-10-29T0718Z-q4-cancellations-services-2025-2026.pdf": "4f2fce446e4c6ecbec4a9850525d42e80a91bbf80b99f72f6180823962ba8bce",
    "2026-10-29T0718Z-q4-involuntary-suspensions-2024-2025.pdf": "929e4a27de9654809786a674b6c985b67c6b4a24f803668ab4ddd85b4a9877f9",
    "2026-10-29T0718Z-q4-involuntary-suspensions-2025-2026.pdf": "b8ef477356f132425a776c731fe1ca08d0c5515459bc243f1f69c65fd25b933c",
    "2026-10-29T0718Z-q4-service-enforcement-action-information-2024-2025.pdf": "56153224b4ddc885dee70e1ce7470a56391a0d875fa46b2c5cb8d5c3d333e56c",
    "2026-10-29T0718Z-q4-services-enforcement-action-information-2025-2026.pdf": "5470982673b5f1dde9c4581b75deb6065a6e458631c0ad14413659cc8eedb741",
    "2026-10-29T0719Z-q3-provider-enforcement-action-information-2024-2025.pdf": "f2f6a990134d075d7789a6d248a2ab6618f2c56b7f19d7dd2a9450eb4d1c040a",
}
GENUINE_INDEX = (
    "2026-12-09T1808Z.html"  # the newest genuine index page (the page on www.nsw.gov.au)
)

# Genuine register PDFs, read by the real parser.
ONE_ROW = "2026-10-29T0718Z-q4-cancellations-services-2025-2026.pdf"
SIX_ROWS = "2026-10-29T0718Z-q4-cancellations-services-2024-2025.pdf"
NINE_ROWS = "2026-10-29T0718Z-q1-cancellations-services-2025-2026.pdf"
THIRTEEN_ROWS = "2026-10-29T0718Z-q1-cancellations-providers-2025-2026.pdf"
Q2_SERVICES = "2026-10-29T0718Z-q2-cancellations-services-2025-2026.pdf"

BASE = "https://www.nsw.gov.au/sites/default/files/2026-11/"
PROVIDERS_URL = BASE + "Q1_Cancellations_Providers_2025_2026.pdf"
SERVICES_URL = BASE + "Q1_Cancellations_Services_2025_2026.pdf"
NEW_URL = BASE + "Q2_Cancellations_Services_2025_2026.pdf"
INDEX_FINAL = (
    "https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/"
    "how-we-monitor-sector/compliance-oversight/enforcement-actions-register"
)
HELD_INDEX = "2026-11-02T0700Z.html"
HELD_PROVIDERS = "2026-11-02T0700Z-q1-cancellations-providers-2025-2026.pdf"  # 13 rows
HELD_SERVICES = "2026-11-02T0700Z-q1-cancellations-services-2025-2026.pdf"  # 9 rows
HELD = sorted([HELD_INDEX, HELD_PROVIDERS, HELD_SERVICES])

# Text that appears only in the bodies of the fake bad pages: it must never reach a log or a note.
PAGE_TEXT = "Incident reference QX7 for this request"


# ---- the real parser, memoised ----------------------------------------------------------------

_REAL_READ = nsw.read_pdf_records
_REAL_PARSE_ALL = nsw.parse_all
_READS: dict[str, object] = {}


def cached_reader(source):
    """read_pdf_records, memoised by the bytes read (a path or a stream of fetched bytes)."""
    data = source.getvalue() if isinstance(source, io.BytesIO) else Path(source).read_bytes()
    key = hashlib.sha256(data).hexdigest()
    if key not in _READS:
        try:
            _READS[key] = _REAL_READ(io.BytesIO(data))
        except Exception as exc:  # remembered and raised again, as the parser would
            _READS[key] = exc
    hit = _READS[key]
    if isinstance(hit, Exception):
        raise hit
    return hit


# ---- pages and files --------------------------------------------------------------------------


def genuine(name: str) -> bytes:
    return (REAL_RAW / name).read_bytes()


def genuine_url(name: str) -> str:
    """The document URL recorded in a genuine snapshot's sidecar."""
    return json.loads((REAL_RAW / f"{name}.meta.json").read_text(encoding="utf-8"))["url"]


def later_copy(name: str) -> str:
    """The file name a later capture of the same document gets: LATER, then the same slug."""
    return f"{LATER}-{nsw.slug_of_snapshot(Path(name))}.pdf"


def index_page(*urls: str, title: str = "Published enforcement actions register") -> str:
    """An index page in the shape of the genuine page of 2026-12-09, linking `urls`."""
    links = "\n".join(f'<li><a href="{u}">Register file (PDF 64.1KB)</a></li>' for u in urls)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{title} | NSW Government</title>
<link rel="canonical" href="{INDEX_FINAL}" />
</head><body>
<nav><a href="/">Home</a></nav>
<main><h1>{title}</h1>
<ul>
{links}
</ul></main>
</body>
</html>
"""


def challenge_page() -> bytes:
    """A bot-check page answered with HTTP 200, the size of the QLD page of 10 Dec 2026."""
    head = (
        "<!DOCTYPE html><html><head><title>Request unsuccessful</title></head><body>"
        f"<h1>Please wait</h1><p>{PAGE_TEXT}</p><p>"
    )
    tail = "</p></body></html>"
    return (head + "x" * (10_576 - len(head) - len(tail)) + tail).encode()


def junk_pdf() -> bytes:
    """A page behind a %PDF prefix, ending with the end-of-file marker: the parser cannot read it."""
    return b"%PDF-1.7\n" + challenge_page() + b"\n%%EOF\n"


def notice_pdf() -> bytes:
    """A valid one-page PDF that is not the register (a notice where a register file was)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({PAGE_TEXT}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def page(url: str, content: bytes, *, final_url: str | None = None, ctype: str = "application/pdf"):
    return Fetched(
        url=url,
        final_url=final_url or url,
        status=200,
        content=content,
        content_type=ctype,
        last_modified=None,
        etag=None,
        fetched_at=NOW.isoformat(),
    )


def index(*urls: str) -> Fetched:
    return page(nsw.INDEX_URL, index_page(*urls).encode(), final_url=INDEX_FINAL, ctype="text/html")


def bot_index() -> Fetched:
    return page(nsw.INDEX_URL, challenge_page(), final_url=INDEX_FINAL, ctype="text/html")


def forbidden(url: str) -> httpx.HTTPStatusError:
    """The error common.fetch raises for an HTTP 403."""
    request = httpx.Request("GET", url)
    response = httpx.Response(403, request=request)
    return httpx.HTTPStatusError("Client error '403 Forbidden'", request=request, response=response)


def serve(monkeypatch, pages: dict[str, Fetched | Exception]) -> list[str]:
    """nsw.fetch answers from `pages`, raising an exception given in place of a page (as fetch
    raises an HTTP error or a robots.txt refusal); returns the URLs fetched, in order."""
    asked: list[str] = []

    def fake_fetch(url, **kwargs):
        asked.append(url)
        if url not in pages:
            pytest.fail(f"unexpected fetch of {url}")
        answer = pages[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(nsw, "fetch", fake_fetch)
    return asked


# ---- environment ------------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path, monkeypatch):
    """main() pointed at tmp_path: raw snapshots, processed outputs, reparse marker; no network."""
    raw = tmp_path / "data" / "raw"
    src = raw / nsw.SOURCE
    src.mkdir(parents=True)
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(nsw, "RAW_DIR", raw)
    monkeypatch.setattr(nsw, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(common, "utc_now", lambda: NOW)
    monkeypatch.setattr(nsw, "parse_all", lambda: _REAL_PARSE_ALL(base_dir=raw, root=tmp_path))
    monkeypatch.setattr(nsw, "fetch", lambda *a, **k: pytest.fail("no network in tests"))
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    common.reset_skipped_snapshots()
    yield SimpleNamespace(root=tmp_path, raw=raw, src=src, processed=processed)
    common.reset_skipped_snapshots()


def put(src: Path, name: str, content: bytes, url: str, **meta) -> Path:
    """An archived file and its sidecar, as write_pdf_snapshot and write_snapshot leave them."""
    path = src / name
    path.write_bytes(content)
    sidecar = {
        "source": nsw.SOURCE,
        "url": url,
        "final_url": url,
        "status": 200,
        "fetched_at": f"{name[:10]}T07:00:00+00:00",
        "sha256": hashlib.sha256(content).hexdigest(),
        **meta,
    }
    Path(f"{path}.meta.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return path


def copy_genuine(src: Path) -> None:
    """Copies of the pinned genuine snapshots and their sidecars in `src` (REAL_RAW is only read)."""
    src.mkdir(parents=True, exist_ok=True)
    for name in [*GENUINE_INDEX_PAGES, *GENUINE_PDFS]:
        for suffix in ("", ".meta.json"):
            shutil.copyfile(REAL_RAW / f"{name}{suffix}", src / f"{name}{suffix}")


def hold_register(env) -> None:
    """Archived copies: the index page, 13 rows at PROVIDERS_URL and 9 rows at SERVICES_URL."""
    index_html = index_page(PROVIDERS_URL, SERVICES_URL).encode()
    put(env.src, HELD_INDEX, index_html, nsw.INDEX_URL, final_url=INDEX_FINAL, role="index")
    put(env.src, HELD_PROVIDERS, genuine(THIRTEEN_ROWS), PROVIDERS_URL, role="pdf")
    put(env.src, HELD_SERVICES, genuine(NINE_ROWS), SERVICES_URL, role="pdf")


def held_pages() -> dict[str, Fetched]:
    """The index page and both held documents, served exactly as they are archived."""
    return {
        nsw.INDEX_URL: index(PROVIDERS_URL, SERVICES_URL),
        PROVIDERS_URL: page(PROVIDERS_URL, genuine(THIRTEEN_ROWS)),
        SERVICES_URL: page(SERVICES_URL, genuine(NINE_ROWS)),
    }


def data_files(src: Path) -> list[str]:
    return sorted(p.name for p in src.iterdir() if not p.name.endswith(".meta.json"))


def csv_rows(env) -> list[dict]:
    with (env.processed / f"{nsw.OUTPUT_NAME}.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def provenance(env) -> dict:
    path = env.processed / f"{nsw.OUTPUT_NAME}.provenance.json"
    return json.loads(path.read_text(encoding="utf-8"))


def raw_input_names(env) -> list[str]:
    return sorted(Path(p).name for p in provenance(env)["raw_inputs"])


def seed_outputs(env) -> tuple[Path, Path]:
    env.processed.mkdir(parents=True, exist_ok=True)
    out = env.processed / f"{nsw.OUTPUT_NAME}.csv"
    prov = env.processed / f"{nsw.OUTPUT_NAME}.provenance.json"
    out.write_text("previous good csv\n", encoding="utf-8")
    prov.write_text('{"previous": "good provenance"}\n', encoding="utf-8")
    return out, prov


def refused_lines(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if "fetched page refused" in r.getMessage()]


def skip_fetch_run(root: Path) -> SimpleNamespace:
    """main(["--skip-fetch"]) over root/data/raw, a standalone run (as reparse_offline runs it, one
    register at a time): its exit code, CSV bytes and provenance (None when not written), the
    snapshots it skipped and the names of its raw inputs."""
    raw, processed = root / "data" / "raw", root / "data" / "processed"

    def forget() -> None:
        common.reset_run_names()
        common.set_person_names(None)
        common.reset_withheld_names()
        common.reset_skipped_snapshots()

    forget()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(nsw, "RAW_DIR", raw)
        mp.setattr(nsw, "PROJECT_ROOT", root)
        mp.setattr(common, "PROJECT_ROOT", root)
        mp.setattr(common, "PROCESSED_DIR", processed)
        mp.setattr(common, "REPARSE_MARKER", root / "data" / ".reparse-in-progress")
        mp.setattr(nsw, "parse_all", lambda: _REAL_PARSE_ALL(base_dir=raw, root=root))
        mp.setattr(nsw, "fetch", lambda *a, **k: pytest.fail("no network in tests"))
        mp.setattr(nsw, "read_pdf_records", cached_reader)
        code = nsw.main(["--skip-fetch"])
        skipped = common.skipped_snapshots()
    forget()
    out = processed / f"{nsw.OUTPUT_NAME}.csv"
    prov = processed / f"{nsw.OUTPUT_NAME}.provenance.json"
    prov_json = json.loads(prov.read_text(encoding="utf-8")) if prov.exists() else None
    return SimpleNamespace(
        code=code,
        csv=out.read_bytes() if out.exists() else None,
        provenance=prov_json,
        skipped=skipped,
        inputs=sorted(Path(p).name for p in prov_json["raw_inputs"]) if prov_json else None,
    )


def judge_nothing(candidates, problem, *, source, unit=""):
    """newest_usable as it was before the checks existed: the newest candidate, not judged."""
    return candidates[-1] if candidates else None


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    """The expected value, built inside the session: skip_fetch_run over copies of the pinned
    genuine snapshots with selection reduced to 'the newest file of each document'."""
    root = tmp_path_factory.mktemp("reference")
    copy_genuine(root / "data" / "raw" / nsw.SOURCE)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(common, "newest_usable", judge_nothing)
        if hasattr(nsw, "newest_usable"):
            mp.setattr(nsw, "newest_usable", judge_nothing)
        return skip_fetch_run(root)


@pytest.fixture(scope="module")
def genuine_run(tmp_path_factory):
    """skip_fetch_run over copies of the pinned genuine snapshots alone."""
    root = tmp_path_factory.mktemp("genuine")
    copy_genuine(root / "data" / "raw" / nsw.SOURCE)
    return skip_fetch_run(root)


# ---- the genuine snapshots --------------------------------------------------------------------


def check_genuine_snapshots(src: Path) -> None:
    """Every pinned genuine snapshot in `src` is the genuine file and passes the check: an index
    page with and without its base URL, a PDF from disk and as a download."""
    for name, sha256 in {**GENUINE_INDEX_PAGES, **GENUINE_PDFS}.items():
        digest = hashlib.sha256((src / name).read_bytes()).hexdigest()
        assert digest == sha256, name
    for name in GENUINE_INDEX_PAGES:
        path = src / name
        base = json.loads(Path(f"{path}.meta.json").read_text(encoding="utf-8"))["final_url"]
        text = path.read_text(encoding="utf-8", errors="replace")
        problems = [nsw.index_page_problem(text, base), nsw.index_page_problem(text)]
        assert problems == [None, None], name
    for name in GENUINE_PDFS:
        path = src / name
        problems = [nsw.pdf_problem(path), nsw.pdf_problem(path.read_bytes(), download=True)]
        assert problems == [None, None], name


def check_the_genuine_index_page_cut_short(src: Path) -> None:
    """The newest genuine index page in `src`, cut short, is a register page cut short."""
    text = (src / GENUINE_INDEX).read_text(encoding="utf-8")
    for cut in (len(text) // 3, len(text) // 2, len(text) - 20):
        problem = nsw.index_page_problem(text[:cut])
        assert problem == nsw.INDEX_CUT_SHORT, cut


def test_the_checks_change_nothing_for_the_genuine_snapshots(genuine_run, reference_run):
    # The run with every check against the rule that applied before the checks existed, both over
    # the pinned genuine snapshots: same CSV bytes, same raw inputs, same notes, nothing skipped.
    assert reference_run.code == 0 and reference_run.skipped == []
    assert genuine_run.code == 0 and genuine_run.skipped == []
    assert genuine_run.csv is not None
    assert genuine_run.csv == reference_run.csv
    assert genuine_run.inputs == reference_run.inputs
    assert genuine_run.provenance["notes"] == reference_run.provenance["notes"]
    assert not {s["file"] for s in genuine_run.skipped} & set(GENUINE_PDFS)


def test_every_genuine_snapshot_passes_the_check(monkeypatch):
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    check_genuine_snapshots(REAL_RAW)


def test_every_genuine_snapshot_is_parsed(genuine_run):
    # Each genuine PDF is the only copy of its document: each one is parsed and none is skipped.
    assert genuine_run.code == 0 and genuine_run.skipped == []
    assert genuine_run.inputs == sorted(GENUINE_PDFS)


def test_a_reissued_or_forced_copy_on_disk_is_parsed_and_the_genuine_checks_still_pass(
    tmp_path, genuine_run, monkeypatch
):
    # A genuine re-issue at a URL already held (new bytes: a trailing newline here) and a copy taken
    # with --force (the same bytes) become the newest copies of their documents. Each is parsed in
    # place of the genuine copy, which is superseded, not skipped; the genuine checks still pass.
    src = tmp_path / "data" / "raw" / nsw.SOURCE
    copy_genuine(src)
    reissued, forced = later_copy(SIX_ROWS), later_copy(ONE_ROW)
    put(src, reissued, genuine(SIX_ROWS) + b"\n", genuine_url(SIX_ROWS), role="pdf")
    put(src, forced, genuine(ONE_ROW), genuine_url(ONE_ROW), role="pdf")

    run = skip_fetch_run(tmp_path)

    assert run.code == 0 and run.skipped == []
    assert run.inputs == sorted(set(GENUINE_PDFS) - {SIX_ROWS, ONE_ROW} | {reissued, forced})
    assert run.provenance["rows"] == genuine_run.provenance["rows"]
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    check_genuine_snapshots(src)
    check_the_genuine_index_page_cut_short(src)


def test_bad_files_archived_before_these_checks_change_nothing(tmp_path, genuine_run, monkeypatch):
    # The collector before these checks archived whatever it was served. Here, newer than every
    # genuine copy: a bot check as the index page, and four documents whose newest copy is not
    # usable. Each bad PDF is skipped with its own reason and the CSV is unchanged (exit 0, so
    # reparse_offline keeps going); the genuine checks still pass.
    src = tmp_path / "data" / "raw" / nsw.SOURCE
    copy_genuine(src)
    put(src, f"{LATER}.html", challenge_page(), nsw.INDEX_URL, final_url=INDEX_FINAL, role="index")
    bad = [
        (NINE_ROWS, challenge_page(), nsw.NOT_A_PDF),
        (SIX_ROWS, junk_pdf(), f"{nsw.PDF_UNREADABLE} ("),
        (Q2_SERVICES, notice_pdf(), nsw.NOT_REGISTER_PDF),
        (THIRTEEN_ROWS, genuine(ONE_ROW), "1 rows against 13 in the last good copy"),
    ]
    for name, content, _ in bad:
        put(src, later_copy(name), content, genuine_url(name), role="pdf")

    run = skip_fetch_run(tmp_path)

    assert run.code == 0
    assert run.csv == genuine_run.csv
    assert run.inputs == sorted(GENUINE_PDFS)
    reasons = {s["file"]: s["reason"] for s in run.skipped}
    assert sorted(reasons) == sorted(later_copy(name) for name, _, _ in bad)
    notes = run.provenance["notes"]
    for name, _, reason in bad:
        assert reasons[later_copy(name)].startswith(reason)
        assert (
            f"Fallback: {genuine_url(name)} parsed from {name}; skipped as unusable: "
            f"{later_copy(name)} ({reasons[later_copy(name)]})." in notes
        )
    assert PAGE_TEXT not in json.dumps(run.provenance)
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    newest_page = max(p.name for p in src.iterdir() if p.suffix == ".html")
    assert newest_page == f"{LATER}.html"  # the bot check, not a genuine page
    check_genuine_snapshots(src)
    check_the_genuine_index_page_cut_short(src)


def test_the_check_reads_the_same_rows_from_a_file_and_from_fetched_bytes():
    # The real parser, not memoised: fetched bytes are judged in memory before anything is written.
    path = REAL_RAW / NINE_ROWS
    on_disk, in_memory = nsw._judge_pdf(path), nsw._judge_pdf(path.read_bytes())
    assert on_disk[0] is None and in_memory[0] is None
    assert len(on_disk[1][0]) == len(in_memory[1][0]) == 9
    problem = nsw.pdf_problem(path.read_bytes(), download=True)
    assert problem is None


# ---- the validity checks ----------------------------------------------------------------------


def test_the_index_check_tells_not_the_register_from_a_page_the_parser_cannot_read():
    # Not the register page at all.
    assert nsw.index_page_problem(challenge_page().decode()) == nsw.NOT_REGISTER_PAGE
    assert nsw.index_page_problem("") == nsw.NOT_REGISTER_PAGE
    assert nsw.index_page_problem(index_page(PROVIDERS_URL, title="Page not found")) == (
        nsw.NOT_REGISTER_PAGE
    )
    # The register's page, cut short (the genuine page of 2026-12-09).
    check_the_genuine_index_page_cut_short(REAL_RAW)
    # The register's page with no linked quarterly PDF: no document can be found from it.
    assert nsw.index_page_problem(index_page()) == nsw.NO_QUARTERLY_PDF
    assert nsw.index_page_problem(index_page(BASE + "Guide_to_the_register.pdf")) == (
        nsw.NO_QUARTERLY_PDF
    )
    assert nsw.index_page_problem(index_page(PROVIDERS_URL)) is None
    assert (
        nsw.index_page_problem(
            index_page(PROVIDERS_URL, title="Register of published enforcement actions")
        )
        is None
    )


def test_the_pdf_check_tells_not_the_register_from_a_file_the_parser_cannot_read(monkeypatch):
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    data = genuine(THIRTEEN_ROWS)

    # Not a register PDF at all.
    assert nsw.pdf_problem(challenge_page()) == nsw.NOT_A_PDF
    assert nsw.pdf_problem(b"") == nsw.NOT_A_PDF
    assert nsw.pdf_problem(notice_pdf()) == nsw.NOT_REGISTER_PDF
    assert nsw.pdf_problem(notice_pdf(), download=True) == nsw.NOT_REGISTER_PDF
    # A page behind a %PDF prefix, or a download cut short, is never accepted.
    assert nsw.pdf_problem(junk_pdf(), download=True) is not None
    for cut in (len(data) // 3, len(data) // 2, len(data) - 100):
        problem = nsw.pdf_problem(data[:cut], download=True)
        assert problem == nsw.PDF_CUT_SHORT, cut

    # The register's column heading is there, but the parser reads no row.
    monkeypatch.setattr(nsw, "read_pdf_records", lambda source: ([], {"pages": 1}))
    problem = nsw.pdf_problem(data)
    assert problem == nsw.PDF_NO_ROWS
    assert nsw.pdf_problem(notice_pdf()) == nsw.NOT_REGISTER_PDF

    # A file the parser cannot read: the exception's type name only, never its message.
    def unreadable(source):
        raise ValueError(PAGE_TEXT)

    monkeypatch.setattr(nsw, "read_pdf_records", unreadable)
    problem = nsw.pdf_problem(data)
    assert problem == f"{nsw.PDF_UNREADABLE} (ValueError)"
    # A download cut short is refused even where the parser would still read rows from it.
    monkeypatch.setattr(nsw, "read_pdf_records", lambda source: ([nsw.RawRecord(1)], {}))
    cut = data[: len(data) - 100]
    problems = [nsw.pdf_problem(cut), nsw.pdf_problem(cut, download=True)]
    assert problems == [None, nsw.PDF_CUT_SHORT]


def test_reasons_never_carry_page_text(monkeypatch):
    monkeypatch.setattr(nsw, "read_pdf_records", cached_reader)
    reasons = [
        nsw.index_page_problem(challenge_page().decode()),
        nsw.pdf_problem(challenge_page()),
        nsw.pdf_problem(notice_pdf()),
        nsw.pdf_problem(junk_pdf(), download=True),
    ]
    assert all(reasons) and not any(PAGE_TEXT in r or "Please wait" in r for r in reasons)


def test_the_check_is_pure(env):
    hold_register(env)
    put(env.src, "2026-12-10T0300Z-q1-x.pdf", challenge_page(), SERVICES_URL, role="pdf")
    before = {p.name: p.stat().st_mtime_ns for p in env.src.iterdir()}
    for path in env.src.iterdir():
        if path.suffix == ".pdf":
            nsw.pdf_problem(path)
            nsw.pdf_problem(path.read_bytes(), download=True)
        elif path.suffix == ".html":
            nsw.index_page_problem(path.read_text(encoding="utf-8"))
    assert {p.name: p.stat().st_mtime_ns for p in env.src.iterdir()} == before
    assert common.run_person_names() is None  # no name noted: judging a file parses no row
    assert common.skipped_snapshots() == []  # only choosing a copy records a skip


# ---- fetch mode -------------------------------------------------------------------------------


def test_a_non_register_index_page_is_not_written_and_the_held_copies_are_used(
    env, monkeypatch, caplog, capsys
):
    hold_register(env)
    before = sorted(p.name for p in env.src.iterdir())
    bot = bot_index()
    asked = serve(monkeypatch, {nsw.INDEX_URL: bot})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = nsw.main([])

    assert code == common.EXIT_KEPT_LAST_GOOD == 4
    assert asked == [nsw.INDEX_URL]  # its links are not followed
    assert sorted(p.name for p in env.src.iterdir()) == before  # nothing written to data/raw
    assert len(csv_rows(env)) == 13 + 9
    assert raw_input_names(env) == [HELD_PROVIDERS, HELD_SERVICES]
    prov = provenance(env)
    assert (
        f"Refused at fetch, not archived: {nsw.INDEX_UNIT} ({nsw.NOT_REGISTER_PAGE}); "
        "no linked PDF was fetched" in prov["notes"]
    )
    refused = refused_lines(caplog)
    assert len(refused) == 1 and refused[0].levelno == logging.ERROR
    line = refused[0].getMessage()
    for part in (
        nsw.SOURCE,
        nsw.INDEX_UNIT,
        nsw.NOT_REGISTER_PAGE,
        "HTTP 200",
        f"{len(bot.content)} bytes",
        f"final_url {INDEX_FINAL}",
        bot.sha256[:12],
    ):
        assert part in line
    assert PAGE_TEXT not in caplog.text + json.dumps(prov) + capsys.readouterr().out


def test_a_pdf_that_is_not_the_register_is_not_written_and_the_last_good_copy_is_used(
    env, monkeypatch, caplog, capsys
):
    hold_register(env)
    before = sorted(p.name for p in env.src.iterdir())
    bot = page(PROVIDERS_URL, challenge_page(), ctype="text/html")
    notice = page(SERVICES_URL, notice_pdf())
    serve(monkeypatch, {**held_pages(), PROVIDERS_URL: bot, SERVICES_URL: notice})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        code = nsw.main([])

    assert code == 4
    assert sorted(p.name for p in env.src.iterdir()) == before  # the index page is unchanged too
    assert len(csv_rows(env)) == 13 + 9
    assert raw_input_names(env) == [HELD_PROVIDERS, HELD_SERVICES]
    notes = provenance(env)["notes"]
    assert f"{PROVIDERS_URL} ({nsw.NOT_A_PDF}); its last good copy was parsed." in notes
    assert f"{SERVICES_URL} ({nsw.NOT_REGISTER_PDF}); its last good copy was parsed." in notes
    refused = refused_lines(caplog)
    assert [r.levelno for r in refused] == [logging.ERROR, logging.ERROR]
    for record, fetched, reason in zip(
        refused, (bot, notice), (nsw.NOT_A_PDF, nsw.NOT_REGISTER_PDF), strict=True
    ):
        line = record.getMessage()
        assert fetched.url in line and reason in line and fetched.sha256[:12] in line
        assert f"HTTP 200, {len(fetched.content)} bytes, final_url {fetched.final_url}" in line
    assert PAGE_TEXT not in caplog.text + json.dumps(provenance(env)) + capsys.readouterr().out


def test_a_new_document_that_is_not_the_register_is_refused_not_archived(env, monkeypatch):
    # Before this check such a file was archived, the document then had no parsable copy, and every
    # later run (reparse_offline included) failed on it.
    hold_register(env)
    pages = {**held_pages(), nsw.INDEX_URL: index(PROVIDERS_URL, SERVICES_URL, NEW_URL)}
    serve(monkeypatch, {**pages, NEW_URL: page(NEW_URL, notice_pdf())})

    assert nsw.main([]) == 4
    # The index page changed (a third link) and passes, so it is archived; the notice is not.
    assert data_files(env.src) == sorted(
        [HELD_INDEX, HELD_PROVIDERS, HELD_SERVICES, f"{STAMP}.html"]
    )
    assert len(csv_rows(env)) == 13 + 9
    assert (
        f"{NEW_URL} ({nsw.NOT_REGISTER_PDF}); no copy of it is held, so its actions are not in "
        "this output." in provenance(env)["notes"]
    )
    common.reset_skipped_snapshots()
    assert nsw.main(["--skip-fetch"]) == 0  # nothing bad was archived for later runs to trip on


def test_a_download_cut_short_is_refused(env, monkeypatch):
    hold_register(env)
    data = genuine(NINE_ROWS)
    serve(
        monkeypatch, {**held_pages(), SERVICES_URL: page(SERVICES_URL, data[: len(data) * 9 // 10])}
    )

    assert nsw.main([]) == 4
    assert data_files(env.src) == HELD
    assert f"{SERVICES_URL} ({nsw.PDF_CUT_SHORT})" in provenance(env)["notes"]
    assert len(csv_rows(env)) == 13 + 9


def test_a_copy_cut_to_fewer_rows_is_refused_unless_accept_shrink(env, monkeypatch, caplog):
    # A complete register file that holds 1 row where the last good copy of the same document held
    # 13: the shrink guard refuses it, and --accept-shrink archives it with the fact recorded.
    hold_register(env)
    serve(monkeypatch, {**held_pages(), PROVIDERS_URL: page(PROVIDERS_URL, genuine(ONE_ROW))})

    assert nsw.main([]) == 4
    assert data_files(env.src) == HELD
    assert len(csv_rows(env)) == 13 + 9
    assert f"{PROVIDERS_URL} (1 rows against 13 in the last good copy" in provenance(env)["notes"]

    with caplog.at_level(logging.WARNING, logger="scrapers"):
        assert nsw.main(["--accept-shrink"]) == 0
    written = f"{STAMP}-q1-cancellations-providers-2025-2026.pdf"
    assert data_files(env.src) == sorted([HELD_INDEX, HELD_PROVIDERS, HELD_SERVICES, written])
    sidecar = json.loads((env.src / f"{written}.meta.json").read_text())
    assert sidecar["shrink_accepted"] is True and sidecar["url"] == PROVIDERS_URL
    assert "1 rows against 13 in the last good copy; archived (--accept-shrink)" in caplog.text
    assert len(csv_rows(env)) == 1 + 9
    assert raw_input_names(env) == sorted([HELD_SERVICES, written])
    notes = provenance(env)["notes"]
    assert "Refused" not in notes and "Fallback" not in notes

    # The accepted copy stays the usable one when parsed again.
    common.reset_skipped_snapshots()
    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 1 + 9 and common.skipped_snapshots() == []


def test_a_reissued_copy_within_the_floor_is_written_without_a_flag(env, monkeypatch):
    hold_register(env)
    serve(monkeypatch, {**held_pages(), SERVICES_URL: page(SERVICES_URL, genuine(SIX_ROWS))})

    assert nsw.main(["--accept-shrink"]) == 0  # 6 rows against 9: not a shrink, nothing to accept
    written = f"{STAMP}-q1-cancellations-services-2025-2026.pdf"
    assert data_files(env.src) == sorted([*HELD, written])
    assert "shrink_accepted" not in json.loads((env.src / f"{written}.meta.json").read_text())
    assert len(csv_rows(env)) == 13 + 6
    assert raw_input_names(env) == sorted([HELD_PROVIDERS, written])
    assert provenance(env)["notes"] == nsw.provenance_notes(
        {"failed_documents": [], "unidentified_snapshots": []}
    )


def test_a_good_new_document_is_written_and_parsed(env, monkeypatch):
    hold_register(env)
    pages = {**held_pages(), nsw.INDEX_URL: index(PROVIDERS_URL, SERVICES_URL, NEW_URL)}
    serve(monkeypatch, {**pages, NEW_URL: page(NEW_URL, genuine(ONE_ROW))})

    assert nsw.main([]) == 0
    written = f"{STAMP}-q2-cancellations-services-2025-2026.pdf"
    assert data_files(env.src) == sorted(
        [HELD_INDEX, HELD_PROVIDERS, HELD_SERVICES, f"{STAMP}.html", written]
    )
    pdf_sidecar = json.loads((env.src / f"{written}.meta.json").read_text())
    index_sidecar = json.loads((env.src / f"{STAMP}.html.meta.json").read_text())
    assert pdf_sidecar["role"] == "pdf" and "shrink_accepted" not in pdf_sidecar
    assert index_sidecar["role"] == "index" and "shrink_accepted" not in index_sidecar
    assert len(csv_rows(env)) == 13 + 9 + 1
    assert raw_input_names(env) == sorted([HELD_PROVIDERS, HELD_SERVICES, written])
    notes = provenance(env)["notes"]
    assert "Refused" not in notes and "Fallback" not in notes


def test_an_unchanged_register_is_counted_as_held_and_nothing_is_written(env, monkeypatch, capsys):
    # Bytes already archived are judged too (as the archived file); good ones are still held.
    hold_register(env)
    serve(monkeypatch, held_pages())

    assert nsw.main([]) == 0
    assert data_files(env.src) == HELD
    fetched = json.loads(capsys.readouterr().out)["fetch"]
    assert fetched["pdfs_skipped"] == 2 and fetched["pdfs_fetched"] == 0
    assert fetched["refused"] == [] and fetched["errors"] == []
    notes = provenance(env)["notes"]
    assert "Refused" not in notes and "Not fetched" not in notes


def test_a_bad_copy_already_archived_is_refused_when_it_is_served_again(
    env, monkeypatch, caplog, capsys
):
    # The collector before these checks archived whatever it was served. When the register serves
    # the same bytes again they are already held, but they are judged, not counted as held: one
    # ERROR line and exit 4, and the last good copy is still parsed.
    hold_register(env)
    bad = "2026-12-01T0700Z-q1-cancellations-services-2025-2026.pdf"
    put(env.src, bad, junk_pdf(), SERVICES_URL, role="pdf")
    reason = nsw.pdf_problem(env.src / bad)
    assert reason is not None and reason.startswith(nsw.PDF_UNREADABLE)
    before = data_files(env.src)
    served = page(SERVICES_URL, junk_pdf())
    serve(monkeypatch, {**held_pages(), SERVICES_URL: served})

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert nsw.main([]) == 4

    assert data_files(env.src) == before
    refused = refused_lines(caplog)
    assert len(refused) == 1 and refused[0].levelno == logging.ERROR
    line = refused[0].getMessage()
    assert SERVICES_URL in line and reason in line and served.sha256[:12] in line
    assert f"already held (sha256 {served.sha256[:12]})" not in caplog.text
    assert len(csv_rows(env)) == 13 + 9
    notes = provenance(env)["notes"]
    assert (
        f"Refused at fetch, not archived: {SERVICES_URL} ({reason}); its last good copy was parsed."
        in notes
    )
    assert (
        f"Fallback: {SERVICES_URL} parsed from {HELD_SERVICES}; skipped as unusable: {bad} "
        f"({reason})." in notes
    )
    assert PAGE_TEXT not in caplog.text + json.dumps(provenance(env)) + capsys.readouterr().out


def test_a_shrunk_copy_already_archived_is_refused_when_served_again_unless_accept_shrink(
    env, monkeypatch
):
    hold_register(env)
    shrunk = "2026-12-01T0700Z-q1-cancellations-providers-2025-2026.pdf"
    put(env.src, shrunk, genuine(ONE_ROW), PROVIDERS_URL, role="pdf")
    serve(monkeypatch, {**held_pages(), PROVIDERS_URL: page(PROVIDERS_URL, genuine(ONE_ROW))})

    assert nsw.main([]) == 4
    assert data_files(env.src) == sorted([*HELD, shrunk])
    assert len(csv_rows(env)) == 13 + 9
    assert f"{PROVIDERS_URL} (1 rows against 13 in the last good copy" in provenance(env)["notes"]

    # Accepted: the same bytes are archived again, as a copy whose sidecar records it.
    common.reset_skipped_snapshots()
    assert nsw.main(["--accept-shrink"]) == 0
    written = f"{STAMP}-q1-cancellations-providers-2025-2026.pdf"
    assert data_files(env.src) == sorted([*HELD, shrunk, written])
    sidecar = json.loads((env.src / f"{written}.meta.json").read_text())
    assert sidecar["shrink_accepted"] is True
    assert sidecar["sha256"] == hashlib.sha256(genuine(ONE_ROW)).hexdigest()
    assert len(csv_rows(env)) == 1 + 9
    assert raw_input_names(env) == sorted([HELD_SERVICES, written])


def test_an_index_page_linking_far_fewer_quarterly_pdfs_is_refused_unless_accept_shrink(
    env, monkeypatch
):
    urls = [
        f"{BASE}Q{q}_Cancellations_Services_{years}.pdf"
        for q in (1, 2, 3, 4)
        for years in ("2024_2025", "2025_2026")
    ]
    put(env.src, HELD_INDEX, index_page(*urls).encode(), nsw.INDEX_URL, role="index")
    put(env.src, HELD_PROVIDERS, genuine(THIRTEEN_ROWS), PROVIDERS_URL, role="pdf")
    asked = serve(
        monkeypatch,
        {
            nsw.INDEX_URL: index(PROVIDERS_URL),
            PROVIDERS_URL: page(PROVIDERS_URL, genuine(THIRTEEN_ROWS)),
        },
    )

    assert nsw.main([]) == 4
    assert asked == [nsw.INDEX_URL]
    assert data_files(env.src) == sorted([HELD_INDEX, HELD_PROVIDERS])
    assert "1 rows against 8 in the last good copy" in provenance(env)["notes"]

    asked.clear()
    assert nsw.main(["--accept-shrink"]) == 0
    assert asked == [nsw.INDEX_URL, PROVIDERS_URL]
    sidecar = json.loads((env.src / f"{STAMP}.html.meta.json").read_text())
    assert sidecar["shrink_accepted"] is True and sidecar["role"] == "index"


# ---- a register that cannot be fetched --------------------------------------------------------


def test_an_index_page_that_cannot_be_fetched_keeps_the_held_copies_and_exits_4(
    env, monkeypatch, caplog
):
    # An HTTP 403 (or a robots.txt refusal) on the index page: nothing is fetched, the outputs are
    # written from the copies held, and the run exits 4, so the weekly job reports the register.
    hold_register(env)
    asked = serve(monkeypatch, {nsw.INDEX_URL: forbidden(nsw.INDEX_URL)})

    with caplog.at_level(logging.WARNING, logger="scrapers"):
        assert nsw.main([]) == common.EXIT_KEPT_LAST_GOOD

    assert asked == [nsw.INDEX_URL]
    assert data_files(env.src) == HELD
    assert len(csv_rows(env)) == 13 + 9
    assert raw_input_names(env) == [HELD_PROVIDERS, HELD_SERVICES]
    assert (
        "Not fetched in this run: fetching stopped on an error; the copies already held were "
        "parsed." in provenance(env)["notes"]
    )
    assert "fetching stopped on an error; outputs written from the copies held" in caplog.text


def test_a_register_whose_linked_pdfs_cannot_be_fetched_exits_4(env, monkeypatch):
    # The index page is read, but robots.txt refuses every linked PDF: nothing new can be read.
    hold_register(env)
    refusal = common.RobotsDisallowed("robots.txt disallows this URL")
    serve(monkeypatch, {**held_pages(), PROVIDERS_URL: refusal, SERVICES_URL: refusal})

    assert nsw.main([]) == 4
    assert data_files(env.src) == HELD
    assert len(csv_rows(env)) == 13 + 9
    assert (
        "Not fetched in this run: none of the 2 linked PDFs could be fetched; the copies already "
        "held were parsed." in provenance(env)["notes"]
    )

    # One linked PDF that cannot be fetched while the other is read: in the fetch summary and the
    # log only, not a register that could not be fetched.
    serve(monkeypatch, {**held_pages(), SERVICES_URL: refusal})
    assert nsw.main([]) == 0
    assert "Not fetched" not in provenance(env)["notes"]


def test_a_register_that_cannot_be_fetched_with_nothing_held_still_fails_closed(env, monkeypatch):
    out, prov = seed_outputs(env)
    serve(monkeypatch, {nsw.INDEX_URL: forbidden(nsw.INDEX_URL)})

    assert nsw.main([]) == 1
    assert data_files(env.src) == []
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


# ---- --skip-fetch -----------------------------------------------------------------------------


def test_a_bad_file_on_disk_is_skipped_by_skip_fetch(env, caplog):
    hold_register(env)
    bad = "2026-12-10T0300Z-q1-cancellations-services-2025-2026.pdf"
    put(env.src, bad, challenge_page(), SERVICES_URL, role="pdf")

    with caplog.at_level(logging.WARNING, logger="scrapers"):
        assert nsw.main(["--skip-fetch"]) == 0  # reparse_offline keeps going

    assert raw_input_names(env) == [HELD_PROVIDERS, HELD_SERVICES]
    assert len(csv_rows(env)) == 13 + 9
    prov = provenance(env)
    assert (
        f"Fallback: {SERVICES_URL} parsed from {HELD_SERVICES}; skipped as unusable: "
        f"{bad} ({nsw.NOT_A_PDF})." in prov["notes"]
    )
    assert common.skipped_snapshots() == [
        {"source": nsw.SOURCE, "unit": SERVICES_URL, "file": bad, "reason": nsw.NOT_A_PDF}
    ]
    assert f"skipping unusable snapshot {bad}: {nsw.NOT_A_PDF}" in caplog.text
    assert PAGE_TEXT not in caplog.text + json.dumps(prov)


def test_each_skipped_file_keeps_its_own_reason(env, monkeypatch):
    hold_register(env)
    not_pdf = "2026-12-01T0300Z-q1-cancellations-services-2025-2026.pdf"
    notice = "2026-12-10T0300Z-q1-cancellations-services-2025-2026.pdf"
    put(env.src, not_pdf, challenge_page(), SERVICES_URL, role="pdf")
    put(env.src, notice, notice_pdf(), SERVICES_URL, role="pdf")

    assert nsw.main(["--skip-fetch"]) == 0
    assert (
        f"skipped as unusable: {notice} ({nsw.NOT_REGISTER_PDF}), {not_pdf} ({nsw.NOT_A_PDF})."
        in provenance(env)["notes"]
    )
    assert nsw.main(["--skip-fetch", "--accept-shrink"]) == 0  # ignored without a fetch


def test_a_shrunk_copy_on_disk_is_skipped_unless_its_sidecar_accepts_it(env):
    hold_register(env)
    newer = "2026-12-01T0700Z-q1-cancellations-providers-2025-2026.pdf"
    put(env.src, newer, genuine(ONE_ROW), PROVIDERS_URL, role="pdf")

    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 13 + 9
    assert f"{newer} (1 rows against 13 in the last good copy" in provenance(env)["notes"]

    put(env.src, newer, genuine(ONE_ROW), PROVIDERS_URL, role="pdf", shrink_accepted=True)
    common.reset_skipped_snapshots()
    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 1 + 9
    assert "Fallback" not in provenance(env)["notes"] and common.skipped_snapshots() == []


def test_the_shrink_check_compares_with_the_next_older_readable_copy(env):
    # Copies oldest first: 13 rows, then a file that is not a PDF, then 1 row. The 1-row copy is
    # compared with the 13-row copy, so both newer copies are skipped and the 13-row copy is used.
    hold_register(env)
    not_pdf = "2026-11-20T0700Z-q1-cancellations-providers-2025-2026.pdf"
    one_row = "2026-12-01T0700Z-q1-cancellations-providers-2025-2026.pdf"
    put(env.src, not_pdf, challenge_page(), PROVIDERS_URL, role="pdf")
    put(env.src, one_row, genuine(ONE_ROW), PROVIDERS_URL, role="pdf")

    assert nsw.main(["--skip-fetch"]) == 0
    assert raw_input_names(env) == [HELD_PROVIDERS, HELD_SERVICES]
    assert [s["file"] for s in common.skipped_snapshots()] == [one_row, not_pdf]


# ---- failing closed ---------------------------------------------------------------------------


def test_with_only_bad_copies_skip_fetch_still_fails_closed(env):
    out, prov = seed_outputs(env)
    put(env.src, HELD_PROVIDERS, genuine(THIRTEEN_ROWS), PROVIDERS_URL, role="pdf")
    put(env.src, HELD_SERVICES, challenge_page(), SERVICES_URL, role="pdf")

    # A document whose only copy is bad: the run is incomplete and writes nothing.
    assert nsw.main(["--skip-fetch"]) == 2
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'

    # No PDF at all, only a bad index page: nothing to parse, nothing written.
    for path in env.src.iterdir():
        path.unlink()
    put(env.src, HELD_INDEX, challenge_page(), nsw.INDEX_URL, role="index")
    assert nsw.main(["--skip-fetch"]) == 1
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


def test_a_refused_page_with_nothing_held_writes_nothing_and_fails_closed(env, monkeypatch):
    out, prov = seed_outputs(env)

    serve(monkeypatch, {nsw.INDEX_URL: bot_index()})
    assert nsw.main([]) == 1
    assert data_files(env.src) == []

    bot = page(NEW_URL, challenge_page(), ctype="text/html")
    serve(monkeypatch, {nsw.INDEX_URL: index(NEW_URL), NEW_URL: bot})
    assert nsw.main([]) == 1
    assert data_files(env.src) == [f"{STAMP}.html"]  # the index page passed; the PDF did not
    assert out.read_text() == "previous good csv\n"
    assert prov.read_text() == '{"previous": "good provenance"}\n'


# ---- the URL rule -----------------------------------------------------------------------------


def test_notes_and_logs_withhold_a_document_url_that_may_name_a_person(env, caplog, capsys):
    # Synthetic name. The fallback note now names each skipped file and its reason: the URL rule
    # must still withhold a URL or file name that may name a person, in the notes and the logs.
    names = pp.PersonNames()
    names.add_subject("Jane Example")
    common.set_person_names(names)
    url = "https://education.nsw.gov.au/x/Notice_to_Jane_Example.pdf"
    put(env.src, "2026-10-29T0718Z-notice-to-jane-example.pdf", genuine(NINE_ROWS), url)
    put(env.src, "2026-11-02T0718Z-notice-to-jane-example.pdf", challenge_page(), url)
    put(env.src, "2026-11-09T0718Z-notice-to-jane-example.pdf", notice_pdf(), url)

    with caplog.at_level(logging.INFO, logger="scrapers"):
        assert nsw.main(["--skip-fetch"]) == 0

    notes = provenance(env)["notes"]
    assert "jane" not in (notes + caplog.text + capsys.readouterr().out).lower()
    assert common.URL_TEXT_WITHHELD in notes
    # Each skipped copy keeps its own reason, though their withheld names read the same.
    assert (
        f"skipped as unusable: {common.SNAPSHOT_TEXT_WITHHELD} ({nsw.NOT_REGISTER_PDF}), "
        f"{common.SNAPSHOT_TEXT_WITHHELD} ({nsw.NOT_A_PDF})." in notes
    )


# ---- import from a folder of saved files, and the documents the register page links -----------

OLD = "https://education.nsw.gov.au/content/dam/register/"
OLD_PROVIDERS = OLD + "Q1_Cancellations_Providers_2025_2026.pdf"
OLD_SERVICES = OLD + "Q1_Cancellations_Services_2025_2026.pdf"
OLD_GONE = OLD + "Q4_Cancellations_Services_2025_2026.pdf"
OLD_NAMES = [
    "2026-10-29T0718Z-q1-cancellations-providers-2025-2026.pdf",
    "2026-10-29T0718Z-q1-cancellations-services-2025-2026.pdf",
    "2026-10-29T0718Z-q4-cancellations-services-2025-2026.pdf",
]


def hold_old_address(env) -> None:
    """Copies taken at the register's old address (13, 9 and 1 rows); no page held links them."""
    for name, rows, url in zip(
        OLD_NAMES,
        (THIRTEEN_ROWS, NINE_ROWS, ONE_ROW),
        (OLD_PROVIDERS, OLD_SERVICES, OLD_GONE),
        strict=True,
    ):
        put(env.src, name, genuine(rows), url, role="pdf")


def saved_folder(tmp_path, files: dict[str, bytes]) -> Path:
    """A folder as saved from the website: the register page linking PROVIDERS_URL and
    SERVICES_URL, and `files` by name."""
    folder = tmp_path / "2026-12-09"
    folder.mkdir()
    (folder / "register.html").write_bytes(index_page(PROVIDERS_URL, SERVICES_URL).encode())
    for name, content in files.items():
        (folder / name).write_bytes(content)
    return folder


def test_an_import_archives_the_saved_files_and_reads_only_what_the_page_links(env, tmp_path):
    hold_old_address(env)
    folder = saved_folder(
        tmp_path,
        {
            "Q1_Cancellations_Providers_2025_2026.pdf": genuine(
                THIRTEEN_ROWS
            ),  # bytes held, old URL
            "q1_cancellations_services_2025_2026.pdf": genuine(
                SIX_ROWS
            ),  # reissued; name in lower case
        },
    )

    assert nsw.main(["--import-dir", str(folder)]) == 0  # env fails the test on any fetch
    new = [
        f"{STAMP}-q1-cancellations-providers-2025-2026.pdf",
        f"{STAMP}-q1-cancellations-services-2025-2026.pdf",
    ]
    assert data_files(env.src) == sorted([*OLD_NAMES, f"{STAMP}.html", *new])
    for name, url in zip(new, (PROVIDERS_URL, SERVICES_URL), strict=True):
        sidecar = json.loads((env.src / f"{name}.meta.json").read_text())
        assert sidecar["url"] == url and sidecar["imported"] is True
        assert sidecar["import_folder"] == "2026-12-09" and sidecar["status"] == 0
        assert sidecar["user_agent"] == nsw.IMPORT_READER
    page_sidecar = json.loads((env.src / f"{STAMP}.html.meta.json").read_text())
    assert page_sidecar["final_url"] == INDEX_FINAL and page_sidecar["imported"] is True
    rows = csv_rows(env)
    assert len(rows) == 13 + 6  # the three documents at the old address are not read
    assert {r["source_document"] for r in rows} == {PROVIDERS_URL, SERVICES_URL}
    assert raw_input_names(env) == sorted(new)
    assert "3 held document(s) it does not link were not parsed" in provenance(env)["notes"]
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [
            "register.html",
            "Q1_Cancellations_Providers_2025_2026.pdf",
            "q1_cancellations_services_2025_2026.pdf",
        ]
    )


def test_only_a_save_read_in_full_moves_the_day_the_register_was_last_read(env, tmp_path):
    # The day came from the newest register page archived, which is written before the documents
    # are checked: a save with a broken document still read as a fresh read (2027-01-01).
    day = env.root / "data" / nsw.LAST_READ
    good = {
        "Q1_Cancellations_Providers_2025_2026.pdf": genuine(THIRTEEN_ROWS),
        "Q1_Cancellations_Services_2025_2026.pdf": genuine(NINE_ROWS),
    }
    hold_register(env)
    assert nsw.main(["--skip-fetch"]) == 0
    assert not day.exists(), "parsing the copies held is not a read of the register"

    folder = saved_folder(tmp_path, good)
    broken = folder / "Q1_Cancellations_Services_2025_2026.pdf"
    broken.write_bytes(good[broken.name][:2000])
    assert nsw.main(["--import-dir", str(folder)]) == common.EXIT_KEPT_LAST_GOOD
    assert not day.exists(), "a save with a refused document was counted as a read"

    broken.write_bytes(good[broken.name])
    assert nsw.main(["--import-dir", str(folder)]) == 0
    assert day.read_text() == "2026-12-09\n"  # the day the files were saved, not the day of the run


def test_importing_an_older_save_again_does_not_move_the_day_last_read(env, tmp_path):
    # The day came from the run, so a folder read again months later counted as a fresh read
    # (independent review, 2027-01-01).
    day = env.root / "data" / nsw.LAST_READ
    folder = saved_folder(
        tmp_path,
        {
            "Q1_Cancellations_Providers_2025_2026.pdf": genuine(THIRTEEN_ROWS),
            "Q1_Cancellations_Services_2025_2026.pdf": genuine(NINE_ROWS),
        },
    )
    day.write_text("2027-01-01\n")
    assert nsw.main(["--import-dir", str(folder)]) == 0
    assert day.read_text() == "2027-01-01\n"


@pytest.mark.parametrize("name", ["nsw", "2026-12-18"])  # no day, and a day still to come
def test_an_import_folder_not_named_for_the_day_it_was_saved_archives_nothing(env, tmp_path, name):
    hold_old_address(env)
    folder = saved_folder(
        tmp_path,
        {
            "Q1_Cancellations_Providers_2025_2026.pdf": genuine(THIRTEEN_ROWS),
            "Q1_Cancellations_Services_2025_2026.pdf": genuine(NINE_ROWS),
        },
    )
    assert nsw.main(["--import-dir", str(folder.rename(tmp_path / name))]) == 1
    assert data_files(env.src) == sorted(OLD_NAMES)


def test_an_import_folder_named_for_tomorrow_is_read(env, tmp_path):
    # Australia is ahead of UTC, so a folder saved this morning can carry tomorrow's date here.
    folder = saved_folder(
        tmp_path,
        {
            "Q1_Cancellations_Providers_2025_2026.pdf": genuine(THIRTEEN_ROWS),
            "Q1_Cancellations_Services_2025_2026.pdf": genuine(NINE_ROWS),
        },
    )
    assert nsw.main(["--import-dir", str(folder.rename(tmp_path / "2026-12-11"))]) == 0
    assert (env.root / "data" / nsw.LAST_READ).read_text() == "2026-12-11\n"


def test_an_import_folder_missing_a_linked_file_archives_nothing(env, tmp_path, caplog):
    hold_old_address(env)
    out, prov = seed_outputs(env)
    before = (out.read_bytes(), prov.read_bytes())
    folder = saved_folder(
        tmp_path, {"Q1_Cancellations_Providers_2025_2026.pdf": genuine(THIRTEEN_ROWS)}
    )

    with caplog.at_level(logging.ERROR):
        assert nsw.main(["--import-dir", str(folder)]) == 1
    assert data_files(env.src) == sorted(OLD_NAMES)
    assert (out.read_bytes(), prov.read_bytes()) == before
    assert "Q1_Cancellations_Services_2025_2026.pdf" in caplog.text


def test_a_newer_page_with_a_link_not_held_does_not_change_what_is_read(env):
    hold_register(env)  # a complete capture: the page of 2 November and both files it links
    put(env.src, OLD_NAMES[2], genuine(ONE_ROW), OLD_GONE, role="pdf")  # linked by no page
    newer = index_page(PROVIDERS_URL, SERVICES_URL, NEW_URL).encode()  # NEW_URL is not held
    put(env.src, f"{LATER}.html", newer, nsw.INDEX_URL, final_url=INDEX_FINAL, role="index")

    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 13 + 9
    assert raw_input_names(env) == sorted([HELD_PROVIDERS, HELD_SERVICES])
    assert "1 held document(s) it does not link were not parsed" in provenance(env)["notes"]


def test_with_no_complete_capture_every_held_document_is_read(env):
    hold_old_address(env)  # no register page is held at all

    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 13 + 9 + 1
    assert "held document(s) it does not link" not in provenance(env)["notes"]


def test_the_newest_complete_page_decides_what_is_read(env):
    hold_register(env)  # the page of 2 November links two files, both held
    put(env.src, OLD_NAMES[2], genuine(ONE_ROW), NEW_URL, role="pdf")
    newer = index_page(PROVIDERS_URL, NEW_URL).encode()  # complete too, and no longer links one
    put(env.src, f"{LATER}.html", newer, nsw.INDEX_URL, final_url=INDEX_FINAL, role="index")

    assert nsw.main(["--skip-fetch"]) == 0
    assert len(csv_rows(env)) == 13 + 1
    assert raw_input_names(env) == sorted([HELD_PROVIDERS, OLD_NAMES[2]])
