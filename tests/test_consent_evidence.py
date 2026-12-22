"""scrapers/save_consent_evidence.py: what the committed record of an email holds.

The privacy page promises that a person who writes about a record is not put in the public
repository. The record of a correction is committed, so it carries the date, the role and a
checksum of the private copy: nothing the person wrote, and not which record it was about.
"""

import json

import pytest
from scrapers import save_consent_evidence as sce

EMAIL = """From: Sender Example <sender@example.org>
To: hello@example.org
Date: Tue, 22 Dec 2026 09:00:00 +1100
Gmail-Message-Id: 1a2b3c4d5e6f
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


def run(source, kind, path):
    return sce.main(
        ["--source", source, "--kind", kind, "--input", str(path), "--sender-role", "x"]
    )


def test_the_committed_record_of_a_correction_carries_nothing_the_sender_wrote(dirs):
    evidence, source = dirs
    assert run("correction", "correction", source) == 0
    (committed,) = evidence.glob("*.json")
    text = committed.read_text(encoding="utf-8")
    for private in ("Sender", "example.org", "0400", "not ours", "shown wrongly", "SE-", "1a2b3c"):
        assert private not in text
    record = json.loads(text)
    assert record["sender_role"] == "x"
    assert record["received_at"] == "Tue, 22 Dec 2026 09:00:00 +1100"
    assert len(record["full_copy_sha256"]) == 64
    # The whole email is kept, in the folder git ignores.
    (full,) = (evidence / "private").glob("*.txt")
    assert full.read_text(encoding="utf-8") == EMAIL


@pytest.mark.parametrize(
    "args",
    [
        ["--source", "correction-SE-00000000", "--kind", "correction"],  # would name the service
        ["--source", "SE-00000000"],  # no kind: wording is never kept by default
        ["--source", "correction", "--kind", "consent"],  # a slip that would keep the wording
    ],
)
def test_a_correction_cannot_be_saved_under_a_service_number_or_without_a_kind(dirs, args):
    evidence, source = dirs
    with pytest.raises(SystemExit):
        sce.main([*args, "--input", str(source), "--sender-role", "x"])
    assert not evidence.exists()


def test_a_permission_reply_still_keeps_its_wording(dirs):
    evidence, source = dirs
    assert run("regulator", "consent", source) == 0
    (committed,) = evidence.glob("*.json")
    record = json.loads(committed.read_text(encoding="utf-8"))
    assert record["body_paragraphs_verbatim"] == [
        "The action dated 1 March is not ours. Call me on 0400 000 000."
    ]
