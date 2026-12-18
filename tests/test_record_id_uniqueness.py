"""Codex round 1, finding 3: no record_id repeats in any committed enforcement output."""

import csv
from pathlib import Path

PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"


def test_no_duplicate_record_id_in_any_committed_output():
    files = sorted(PROCESSED.glob("*-enforcement-actions.csv")) + [
        PROCESSED / "enforcement-actions-all.csv"
    ]
    for path in files:
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as fh:
            ids = [r["record_id"] for r in csv.DictReader(fh)]
        assert len(ids) == len(set(ids)), f"{path.name}: {len(ids) - len(set(ids))} duplicates"


def test_the_nsw_table_is_read_from_one_address_only():
    """The NSW register moved address. Reading the copies taken at both addresses would count
    every action twice under different record ids, which the uniqueness check cannot see."""
    import csv
    from pathlib import Path
    from urllib.parse import urlsplit

    path = (
        Path(__file__).resolve().parent.parent
        / "data"
        / "processed"
        / "nsw-enforcement-actions.csv"
    )
    with path.open(newline="", encoding="utf-8") as fh:
        hosts = {urlsplit(row["source_document"]).netloc for row in csv.DictReader(fh)}
    assert len(hosts) == 1, sorted(hosts)
