"""Save a licence or consent reply to data/evidence/ as an immutable, timestamped record.

The full text goes to data/evidence/private/ (gitignored): correspondence can carry staff names,
contact addresses and confidentiality notices that do not belong in a public repository. The
committed record holds the sha256 of that full copy, the message metadata, and the body
paragraphs verbatim, without the salutation, sign-off, signature or footer.

A correction (--kind correction) comes from a person writing about a record. Its committed
record carries the date, the role and the sha256: no sender, subject, message id or wording, and
not which record it was about, so its source is always "correction".

Input is a plain-text file: header lines (From, To, Date, Subject, ...), a blank line, then the
body. Lines in square brackets are annotations added at capture (for example a description of an
embedded image) and are kept out of the verbatim paragraphs.

Usage:
  python3 scrapers/save_consent_evidence.py --source acecqa --kind consent --input reply.txt \
      --sender-role "ACECQA Board and Company Secretary"
  python3 scrapers/save_consent_evidence.py --source correction --kind correction \
      --input email.txt --sender-role "approved provider"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers.common import EVIDENCE_DIR, utc_now, utc_stamp

PRIVATE_DIR = EVIDENCE_DIR / "private"
_SALUTATION = re.compile(r"^(dear|hi|hello)\b", re.IGNORECASE)
_SIGN_OFF = re.compile(
    r"^(regards|kind regards|best regards|yours sincerely|thanks|sincerely)\b", re.IGNORECASE
)


def parse(text: str) -> tuple[dict[str, str], list[str], list[str]]:
    """Return (headers, verbatim body paragraphs, capture annotations)."""
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    headers = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            headers[key.strip()] = value.strip()
    paragraphs, annotations = [], []
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if not block:
            continue
        if _SIGN_OFF.match(block):
            break
        if block.startswith("[") and block.endswith("]"):
            annotations.append(block[1:-1].strip())
            continue
        if _SALUTATION.match(block):
            continue
        paragraphs.append(" ".join(block.split()))
    return headers, paragraphs, annotations


def write_exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as fh:  # never overwrite evidence
        fh.write(data)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", required=True, help="short source name, e.g. acecqa")
    ap.add_argument("--input", required=True, type=Path, help="plain-text copy of the reply")
    ap.add_argument("--sender-role", required=True, help="sender's role, not their name")
    ap.add_argument(
        "--kind",
        required=True,
        choices=("consent", "correction"),
        help="consent: a permission reply, kept with its wording; correction: kept without it",
    )
    args = ap.parse_args(argv)
    if args.kind == "correction" and args.source != "correction":
        ap.error("save a correction with --source correction: its record does not name the record")

    raw = args.input.read_bytes()
    text = raw.decode("utf-8")
    headers, paragraphs, annotations = parse(text)
    if not paragraphs:
        print("No body paragraphs found; nothing written.", file=sys.stderr)
        return 1

    captured = utc_now()
    stem = f"{utc_stamp(captured)}-{args.source}-{args.kind}"
    full_path = PRIVATE_DIR / f"{stem}.txt"
    record_path = EVIDENCE_DIR / f"{stem}.json"

    record = {
        "source": args.source,
        "kind": args.kind,
        "captured_at": captured.isoformat(),
        "received_at": headers.get("Date"),
        "from": headers.get("From"),
        "sender_role": args.sender_role,
        "subject": headers.get("Subject"),
        "message_id": headers.get("Gmail-Message-Id"),
        "full_copy": str(full_path.relative_to(EVIDENCE_DIR.parent.parent)),
        "full_copy_sha256": hashlib.sha256(raw).hexdigest(),
        "full_copy_note": (
            "Kept locally (gitignored): it carries staff names, contact addresses and a "
            "confidentiality notice. The original remains in the project owner's mailbox."
        ),
        "body_paragraphs_verbatim": paragraphs,
        "capture_annotations": annotations,
    }

    if args.kind == "correction":
        for key in (
            "from",
            "subject",
            "message_id",
            "body_paragraphs_verbatim",
            "capture_annotations",
        ):
            del record[key]
        record["full_copy_note"] = (
            "Kept locally (gitignored). The committed record of a correction carries nothing "
            "the sender wrote."
        )

    write_exclusive(full_path, raw)
    write_exclusive(
        record_path, (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    print(f"Wrote {record_path}")
    print(f"Wrote {full_path} (gitignored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
