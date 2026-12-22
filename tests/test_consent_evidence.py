"""scrapers/save_consent_evidence.py: what the committed record of an email holds.

The privacy page promises that a person who writes about a record is not put in the public
repository. The record of a correction is committed, so it carries the date, the role and a
checksum of the private copy, and nothing the person wrote.
"""

import json

import pytest
from scrapers import save_consent_evidence as sce

EMAIL = """From: Sender Example <sender@example.org>
To: hello@example.org
Date: Tue, 22 Dec 2026 09:00:00 +1100
Subject: Our service SE-00000000 is shown wrongly

Hello,

The action dated 1 March is not ours. Call me on 0400 000 000.

Regards,
Sender Example
"""


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    evidence = tmp_path / "data" / "evidence"
    monkeypatch.setattr(sce, "EVIDENCE_DIR", evidence)
    monkeypatch.setattr(sce, "PRIVATE_DIR", evidence / "private")
    source = tmp_path / "email.txt"
    source.write_text(EMAIL, encoding="utf-8")
    return evidence, source


def test_the_committed_record_of_a_correction_carries_nothing_the_sender_wrote(dirs):
    evidence, source = dirs
    assert (
        sce.main(
            [
                "--source",
                "correction-SE-00000000",
                "--input",
                str(source),
                "--sender-role",
                "approved provider",
            ]
        )
        == 0
    )
    (committed,) = evidence.glob("*.json")
    text = committed.read_text(encoding="utf-8")
    for private in ("Sender", "example.org", "0400", "not ours", "shown wrongly"):
        assert private not in text
    record = json.loads(text)
    assert record["sender_role"] == "approved provider"
    assert record["received_at"] == "Tue, 22 Dec 2026 09:00:00 +1100"
    assert len(record["full_copy_sha256"]) == 64
    # The whole email is kept, in the folder git ignores.
    (full,) = (evidence / "private").glob("*.txt")
    assert full.read_text(encoding="utf-8") == EMAIL


def test_a_permission_reply_still_keeps_its_wording(dirs):
    evidence, source = dirs
    assert sce.main(["--source", "regulator", "--input", str(source), "--sender-role", "x"]) == 0
    (committed,) = evidence.glob("*.json")
    record = json.loads(committed.read_text(encoding="utf-8"))
    assert record["body_paragraphs_verbatim"] == [
        "The action dated 1 March is not ours. Call me on 0400 000 000."
    ]
