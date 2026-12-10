"""Unit tests for scrapers/snapshot_acecqa_registers.py. No network."""

from __future__ import annotations

import gzip
import json
import logging
from types import SimpleNamespace

import pytest
from scrapers import common
from scrapers import snapshot_acecqa_registers as sar
from scrapers.snapshot_acecqa_registers import (
    PROVIDERS,
    SERVICES,
    ParsedCsv,
    ValidationError,
    build_processed_rows,
    dedupe_names,
    gzip_bytes,
    parse_csv,
    split_columns,
    validate_parsed,
)

SERVICES_CSV = (
    "ServiceApprovalNumber,Provider Approval Number,ServiceName,Phone,Fax,Suburb\n"
    "SE-00001234,PR-00000042,Example Centre,(02) 5550 0000,,Testville\n"
    "se 5,pr-7,Second Centre,,,Otherville\n"
    ",,Third Centre,,,Nowhere\n"
)
PROVIDERS_CSV = (
    "Provider Approval Number,Service Approval Number,Legal Name,State\n"
    "PR-00000042,,Example Pty Ltd,NSW\n"
)


def make(columns: list[str], n_rows: int) -> ParsedCsv:
    return ParsedCsv(columns=columns, rows=[["x"] * len(columns)] * n_rows, encoding="utf-8")


def test_parse_csv_handles_bom_and_counts_rows():
    parsed = parse_csv(b"\xef\xbb\xbf" + SERVICES_CSV.encode())
    assert parsed.columns[0] == "ServiceApprovalNumber"
    assert parsed.row_count == 3


def test_parse_csv_skips_blank_lines():
    parsed = parse_csv(b"A,B\n1,2\n,\n\n3,4\n")
    assert parsed.row_count == 2


def test_parse_csv_empty_file_is_invalid():
    with pytest.raises(ValidationError):
        parse_csv(b"")


def test_validate_services_accepts_good_file():
    validate_parsed(make(["ServiceApprovalNumber", "x"], 10_001), SERVICES)


def test_validate_services_rejects_missing_header():
    with pytest.raises(ValidationError, match="ServiceApprovalNumber"):
        validate_parsed(make(["<html>", "403"], 20_000), SERVICES)


def test_validate_services_rejects_truncated_file():
    with pytest.raises(ValidationError, match="expected more than 10000"):
        validate_parsed(make(["ServiceApprovalNumber"], 10_000), SERVICES)


def test_validate_providers_header_and_threshold():
    validate_parsed(make(["Provider Approval Number"], 5_001), PROVIDERS)
    with pytest.raises(ValidationError):
        validate_parsed(make(["ServiceApprovalNumber"], 6_000), PROVIDERS)
    with pytest.raises(ValidationError):
        validate_parsed(make(["Provider Approval Number"], 5_000), PROVIDERS)


def test_split_columns_drops_contact_fields_only():
    cols = [
        "ServiceApprovalNumber",
        "Phone",
        "Fax",
        "Contact Email",
        "Nominated Supervisor",
        "Conditions on Approval",
        "Suburb",
        "E-mail",
    ]
    kept, dropped = split_columns(cols)
    assert kept == ["ServiceApprovalNumber", "Conditions on Approval", "Suburb"]
    assert dropped == ["Phone", "Fax", "Contact Email", "Nominated Supervisor", "E-mail"]


def test_split_columns_is_case_insensitive():
    kept, dropped = split_columns(["PHONE", "fax", "Name"])
    assert kept == ["Name"]
    assert dropped == ["PHONE", "fax"]


def test_dedupe_names_keeps_every_column():
    assert dedupe_names(["a", "b", "a", "a"]) == ["a", "b", "a__2", "a__3"]


def test_build_processed_rows_services():
    rows, fieldnames, dropped = build_processed_rows(
        parse_csv(SERVICES_CSV.encode()), SERVICES, "Wed, 28 Oct 2026 19:28:15 GMT"
    )
    assert dropped == ["Phone", "Fax"]
    assert "Phone" not in fieldnames and "Fax" not in fieldnames
    assert fieldnames[-3:] == [
        "service_approval_number",
        "provider_approval_number",
        "snapshot_last_modified",
    ]
    assert rows[0]["service_approval_number"] == "SE-00001234"
    assert rows[0]["ServiceApprovalNumber"] == "SE-00001234"  # original kept
    assert rows[1]["service_approval_number"] == "SE-00000005"
    assert rows[1]["provider_approval_number"] == "PR-00000007"
    assert rows[1]["ServiceApprovalNumber"] == "se 5"  # original kept as published
    assert rows[2]["service_approval_number"] is None  # null, not invented
    assert rows[2]["provider_approval_number"] is None
    assert all(r["snapshot_last_modified"] == "Wed, 28 Oct 2026 19:28:15 GMT" for r in rows)
    assert all("(02) 5550 0000" not in r.values() for r in rows)


def test_build_processed_rows_providers_blank_service_number_is_null():
    rows, fieldnames, dropped = build_processed_rows(
        parse_csv(PROVIDERS_CSV.encode()), PROVIDERS, None
    )
    assert dropped == []
    assert rows[0]["provider_approval_number"] == "PR-00000042"
    assert rows[0]["service_approval_number"] is None
    assert rows[0]["snapshot_last_modified"] is None


def test_gzip_bytes_round_trips_and_is_deterministic():
    data = SERVICES_CSV.encode() * 50
    packed = gzip_bytes(data)
    assert gzip.decompress(packed) == data
    assert gzip_bytes(data) == packed


# --- the guard against a cut-short download ----------------------------------------------------


def _services_csv(n: int) -> bytes:
    lines = ["ServiceApprovalNumber,Provider Approval Number,ServiceName,Suburb"]
    lines += [
        f"SE-{i:08d},PR-{i % 900 + 1:08d},Example Centre {i},Testville" for i in range(1, n + 1)
    ]
    return ("\n".join(lines) + "\n").encode()


def _providers_csv(n: int) -> bytes:
    lines = ["Provider Approval Number,Service Approval Number,Legal Name,State"]
    lines += [f"PR-{i:08d},,Example {i} Pty Ltd,NSW" for i in range(1, n + 1)]
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture
def registers(tmp_path, monkeypatch):
    """run() against tmp_path, with the download replaced. serve(stamp, services, providers) sets
    the row counts the next run downloads and the stamp its snapshots are given."""
    raw = tmp_path / "data" / "raw"
    processed = tmp_path / "data" / "processed"
    monkeypatch.setattr(common, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "PROCESSED_DIR", processed)
    monkeypatch.setattr(common, "REPARSE_MARKER", tmp_path / "data" / ".reparse-in-progress")
    monkeypatch.setattr(sar, "PROCESSED_DIR", processed)
    state: dict = {}

    def fake_fetch(url, **kwargs):
        body = state["services"] if "/services/" in url else state["providers"]
        return common.Fetched(
            url=url,
            final_url=url,
            status=200,
            content=body,
            content_type="text/csv",
            last_modified="Wed, 09 Dec 2026 04:00:00 GMT",
            etag=None,
            fetched_at=state["fetched_at"],
        )

    monkeypatch.setattr(sar, "fetch", fake_fetch)

    def serve(stamp: str, services: int, providers: int) -> None:
        state["services"] = _services_csv(services)
        state["providers"] = _providers_csv(providers)
        state["fetched_at"] = f"{stamp[:10]}T{stamp[11:13]}:{stamp[13:15]}:00+00:00"
        monkeypatch.setattr(common, "utc_stamp", lambda dt=None: stamp)

    def run(**kwargs) -> int:
        return sar.run(force=False, no_fetch=False, raw_dir=raw, **kwargs)

    def sidecars(source: str) -> list[dict]:
        folder = raw / source
        if not folder.exists():
            return []
        return [json.loads(p.read_text()) for p in sorted(folder.glob("*.meta.json"))]

    return SimpleNamespace(serve=serve, run=run, sidecars=sidecars, raw=raw, processed=processed)


def _listing(folder) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


def test_a_first_download_and_a_small_fall_in_rows_are_archived(registers):
    registers.serve("2026-12-08T0400Z", 12_000, 6_000)
    assert registers.run() == 0
    registers.serve("2026-12-09T0400Z", 11_950, 5_990)  # 0.4% and 0.2% fewer: an ordinary day
    assert registers.run() == 0

    for source, counts in (
        ("acecqa-services", [12_000, 11_950]),
        ("acecqa-providers", [6_000, 5_990]),
    ):
        metas = registers.sidecars(source)
        assert [m["row_count"] for m in metas] == counts
        assert all("shrink_accepted" not in m for m in metas)


@pytest.mark.parametrize(
    ("services", "providers", "named"),
    [(11_000, 6_000, "acecqa-services"), (12_000, 5_500, "acecqa-providers")],
    ids=["services cut short", "providers cut short"],
)
def test_a_download_with_under_95_percent_of_the_last_rows_is_refused_and_nothing_is_written(
    registers, caplog, services, providers, named
):
    registers.serve("2026-12-08T0400Z", 12_000, 6_000)
    assert registers.run() == 0
    before = _listing(registers.raw.parent)

    registers.serve("2026-12-09T0400Z", services, providers)
    with caplog.at_level(logging.ERROR, logger="scrapers.acecqa"):
        assert registers.run() == 2

    # Neither register is archived, not even the one that was whole, and no output is rebuilt.
    assert _listing(registers.raw.parent) == before
    (line,) = [r.getMessage() for r in caplog.records if "refused" in r.getMessage()]
    assert line.startswith(f"{named}: ") and "below 95%" in line and "nothing written" in line


def test_accept_shrink_archives_the_download_and_records_it(registers):
    registers.serve("2026-12-08T0400Z", 12_000, 6_000)
    assert registers.run() == 0
    registers.serve("2026-12-09T0400Z", 11_000, 6_000)
    assert registers.run() == 2

    assert registers.run(accept_shrink=True) == 0

    services = registers.sidecars("acecqa-services")
    assert [m["row_count"] for m in services] == [12_000, 11_000]
    assert services[-1]["shrink_accepted"] is True
    # The providers file did not shrink: unchanged, so not archived again and not flagged.
    providers = registers.sidecars("acecqa-providers")
    assert [m["row_count"] for m in providers] == [6_000]
    assert "shrink_accepted" not in providers[0]
    # The next ordinary day is judged against the accepted copy.
    registers.serve("2026-12-10T0400Z", 10_990, 6_000)
    assert registers.run() == 0
    assert [m["row_count"] for m in registers.sidecars("acecqa-services")] == [
        12_000,
        11_000,
        10_990,
    ]


def test_last_row_count_reads_the_newest_sidecar_that_records_one(registers, tmp_path):
    assert sar.last_row_count(SERVICES, registers.raw) is None
    registers.serve("2026-12-08T0400Z", 12_000, 6_000)
    assert registers.run() == 0
    assert sar.last_row_count(SERVICES, registers.raw) == 12_000
    assert sar.last_row_count(PROVIDERS, registers.raw) == 6_000
