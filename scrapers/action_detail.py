"""What a register entry says about why the regulator acted, for the site's service panel.

Two kinds of entry. Some list the laws cited (NSW "Law 167 Offence relating to ..." and the
Victorian and South Australian lists): each law becomes a line with its number as printed and a
plain-English label from data/law-topics.csv. Others describe what happened: the register's own
words are kept whole. Nothing is summarised or inferred.

South Australia reserves its rights, so its sentences are never published: only the laws an entry
cites. A printed outcome (South Australia and Tasmania) is given in this site's words.
"""

from __future__ import annotations

import csv
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

# A list of laws under the National Law starts after one of these. One Victorian entry is under
# the Children's Services Act, whose numbers mean other things: it is kept as printed.
_LIST = re.compile(
    r"(?:Due to non-compliance with (?:the )?National Law[^:]*|contravened|breached)\s*:[\s;]*"
)
_SUBSECTIONS = r"(?:(?:\s?(?:,|&|and)\s?)?\s?\([0-9A-Za-z]{1,4}\))*"
# "Law 167(1)", "Regulation 97", and slips such as "Regulation77(1)", "Regulation; 84C(1)" and
# "disciplineLaw 166(3)", where a line break was lost.
_CITATION = re.compile(
    rf"(?<!\()(Law|Section|Regulations?|Reg)(?: on)?[\s;–-]*(\d+[A-Z]{{0,4}})({_SUBSECTIONS})"
)
# South Australia's older sentences: "pursuant to s 167", "r. 77", "reg 90".
_SA_CITATION = re.compile(
    r"(?<![A-Za-z(])(Sections?|ss?|Regulations?|[Rr]egs?|r)\.?\s?"
    rf"(\d{{1,3}}(?!\d)[A-Z]{{0,4}})({_SUBSECTIONS})"
)
# A law after one of these is mentioned by the heading before it, not listed.
_MENTIONED = re.compile(
    r"(?:event under|complying with|matters set out in|requirements of)\s$", re.IGNORECASE
)
# How a printed outcome reads in notes, and how this site says it.
_OUTCOMES = [
    (
        re.compile(r"carried out the actions outlined in the", re.IGNORECASE),
        "The register says the provider did what {} required.",
    ),
    (
        re.compile(r"has provided evidence that they have complied with", re.IGNORECASE),
        "The register says the provider gave evidence that it has complied, in relation to {}.",
    ),
    (
        re.compile(r"requirements of the .* satisfied"),
        "The register says the provider sent the evidence required in time and has satisfied the "
        "requirements of {}.",
    ),
]
_NOTICE = re.compile(
    r"(?P<compliance_notice>compliance(?: action)? notice)"
    r"|(?P<emergency_action_notice>emergency(?: action)? notice)"
    r"|(?P<enforceable_undertaking>enforceable undertaking)",
    re.IGNORECASE,
)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.replace("[NSW]", "").lower())


def read_topics(path: Path) -> dict[str, tuple[str, str]]:
    """{"Reg 97": (heading in the law, plain-English label)}"""
    with path.open(newline="", encoding="utf-8") as fh:
        return {r["law"]: (r["heading"], r["plain"]) for r in csv.DictReader(fh)}


def label_for(law: str, printed: str, topics: dict, *, quote: bool = True) -> str:
    """The plain label when the printed heading is the law's own, else the printed one, quoted.

    Registers sometimes print a number beside another law's heading, so the number alone never
    picks the label. A shortened heading, or none, still has it. With quote=False (South
    Australia) other words are never returned: the label when they only add to the law's own
    heading, else ""."""
    joined = r",? \(?(?:in conjunction with|as prescribed by|as set out in)$"
    printed = re.sub(joined, "", printed.strip(" ;,.–—-"), flags=re.I)
    heading, plain = topics.get(law, ("", ""))
    a, b = _plain(printed), _plain(heading)
    if plain and (a in b or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9):
        return plain
    if quote:
        return f"“{printed}”" if printed else ""
    return plain if plain and b in a else ""


_KEY = {"Section": "Law", "Regulation": "Reg"}  # how data/law-topics.csv names each


def _kind(word: str) -> str:
    return "Regulation" if word[0] in "Rr" else "Section"


def split_citations(text: str) -> list[tuple[str, str, str, str]]:
    """(kind, number, subsections, printed heading) for each law in a printed list.

    Empty when the text does not start with a law, so that no words are dropped."""
    found = [m for m in _CITATION.finditer(text) if not _MENTIONED.search(text[: m.start()])]
    if not found or found[0].start():
        return []
    ends = [m.start() for m in found[1:]] + [len(text)]
    return [
        (_kind(m[1]), m[2], re.sub(r"\s+", " ", m[3]).strip(" ,&"), text[m.end() : end].strip())
        for m, end in zip(found, ends, strict=True)
    ]


def group_laws(citations: list[tuple], topics: dict, *, quote: bool = True) -> list[list]:
    """[[label, [references]]], in printed order; the same law cited twice is one line."""
    laws: dict[tuple[str, str], dict[str, None]] = {}
    for kind, number, subsections, printed in citations:
        label = label_for(f"{_KEY[kind]} {number}", printed, topics, quote=quote)
        laws.setdefault((kind, label), {})[f"{kind} {number}{subsections}"] = None
    return [[label, list(refs)] for (_, label), refs in laws.items()]


def outcome(notes: str, action_type: str) -> str | None:
    """The printed outcome in this site's words. It names the notice the register names, and says
    so when that is not the action it is printed beside."""
    printed = notes.partition("outcome printed:")[2].split(" | ")[0]
    for pattern, sentence in _OUTCOMES:
        if pattern.search(printed):
            kind = _NOTICE.search(printed).lastgroup
            named = kind.replace("_", " ")
            if kind == action_type:
                return sentence.format(f"the {named}")
            article = "an" if named[0] == "e" else "a"
            other = f" That is about the {named}, not this action."
            return sentence.format(f"{article} {named}") + other
    return None


def action_detail(row: dict, topics: dict) -> dict | None:
    """The detail object for one action, or None when the entry prints no reason.

    l: laws cited; t: the register's own words; q: the laws come from South Australian sentences,
    not from a list of laws not followed; b: a printed count of breaches that are not named; o: a
    printed outcome; w: text withheld because it may identify a person."""
    reason, notes, where = row["reason"] or "", row["notes"] or "", row["jurisdiction"]
    start = _LIST.search(reason)
    cited = split_citations(reason[start.end() :]) if start else []
    detail: dict = {}
    if where == "SA":
        if not cited:
            detail["q"] = 1 if reason else 0
            cited = [
                (_kind(m[1]), m[2], re.sub(r"\s+", "", m[3]), "")
                for m in _SA_CITATION.finditer(reason)
            ]
        detail["l"] = group_laws(cited, topics, quote=False)
    elif cited:
        detail = {"l": group_laws(cited, topics), "t": reason[: start.start()].strip()}
    else:
        detail["t"] = reason
    if where in ("QLD", "ACT"):
        listed = [c for ref in json.loads(row["legal_references"] or "[]") for c in _listed(ref)]
        detail["l"] = group_laws(listed, topics)
    if m := re.search(r"breaches column printed: (\d+ breaches)", notes):
        detail["b"] = m[1]
    detail["o"] = outcome(notes, row["action_type"])
    if not reason and where != "WA" and "free text withheld" in notes:
        detail["w"] = 1
    return {k: v for k, v in detail.items() if v} or None


def _listed(ref: str) -> list[tuple[str, str, str, str]]:
    """Queensland "NL s.165—Offence ..." and "NR r.99—..."; ACT "S 167(1) — ..." and "51 ..."."""
    m = re.match(rf"(?:NL |NR )?([SsRr]?)\.?\s?(\d+[A-Z]{{0,4}})({_SUBSECTIONS})\s*(.*)$", ref)
    return [(_kind(m[1] or "s"), m[2], m[3], m[4])] if m else []
