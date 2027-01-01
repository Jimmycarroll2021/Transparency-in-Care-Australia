"""What a register entry says about why the regulator acted, for the site's service panel.

Two kinds of entry. Some list the laws cited (NSW "Law 167 Offence relating to ..." and the
Victorian and South Australian lists): each law becomes a line with its number as printed and a
plain-English label from data/law-topics.csv. Others describe what happened: the register's own
words are kept whole. Nothing is summarised or inferred.

South Australia reserves its rights, so its sentences are never published: only the laws an entry
cites, and the two outcomes it prints, in this site's words.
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
    rf"(?<![A-Za-z(])(Sections?|ss?|Regulations?|[Rr]egs?|r)\.?\s?(\d+[A-Z]{{0,4}})({_SUBSECTIONS})"
)
_SA_DONE = re.compile(r"carried out the actions outlined in the", re.IGNORECASE)
_SA_EVIDENCE = re.compile(r"provided evidence that they have complied with", re.IGNORECASE)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.replace("[NSW]", "").lower())


def read_topics(path: Path) -> dict[str, tuple[str, str]]:
    """{"Reg 97": (heading in the law, plain-English label)}"""
    with path.open(newline="", encoding="utf-8") as fh:
        return {r["law"]: (r["heading"], r["plain"]) for r in csv.DictReader(fh)}


def label_for(law: str, printed: str, topics: dict, *, quote: bool = True) -> str:
    """The plain label when the printed heading is the law's own, else the heading as printed.

    Registers sometimes print a number beside another law's heading, so the number alone never
    picks the label. A shortened heading, or none, still has it. With quote=False (South
    Australia) other words are never returned: the label when they only add to the law's own
    heading, else ""."""
    printed = re.sub(r",? \(?in conjunction with$", "", printed.strip(" ;,.–—-"), flags=re.I)
    heading, plain = topics.get(law, ("", ""))
    a, b = _plain(printed), _plain(heading)
    if plain and (a in b or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9):
        return plain
    if quote:
        return printed
    return plain if plain and b in a else ""


_KEY = {"Section": "Law", "Regulation": "Reg"}  # how data/law-topics.csv names each


def _kind(word: str) -> str:
    return "Regulation" if word[0] in "Rr" else "Section"


def split_citations(text: str) -> list[tuple[str, str, str, str]]:
    """(kind, number, subsections, printed heading) for each law in a printed list.

    Empty when the text does not start with a law, so that no words are dropped."""
    found = list(_CITATION.finditer(text))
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


def action_detail(row: dict, topics: dict) -> dict | None:
    """The detail object for one action, or None when the entry prints no reason.

    l: laws cited; t: the register's own words; q: the register says more, which this site may not
    repeat; o: a printed outcome ("done" or "evidence"); w: text withheld because it may identify
    a person."""
    reason, notes, where = row["reason"] or "", row["notes"] or "", row["jurisdiction"]
    start = _LIST.search(reason)
    cited = split_citations(reason[start.end() :]) if start else []
    detail: dict = {}
    if where == "SA":
        if cited:
            laws = [(f"{_KEY[kind]} {number}", printed) for kind, number, _, printed in cited]
            own = any(label_for(k, p, topics) != topics.get(k, ("", ""))[1] for k, p in laws)
        else:
            own = bool(reason)
            cited = [
                (_kind(m[1]), m[2], re.sub(r"\s+", "", m[3]), "")
                for m in _SA_CITATION.finditer(reason)
                if f"{_KEY[_kind(m[1])]} {m[2]}" in topics
            ]
        detail = {"l": group_laws(cited, topics, quote=False), "q": 1 if own else 0}
        if _SA_DONE.search(notes):
            detail["o"] = "done"
        elif _SA_EVIDENCE.search(notes):
            detail["o"] = "evidence"
    elif cited:
        detail = {"l": group_laws(cited, topics), "t": reason[: start.start()].strip()}
    else:
        detail["t"] = reason
    if where in ("QLD", "ACT"):
        listed = [c for ref in json.loads(row["legal_references"] or "[]") for c in _listed(ref)]
        detail["l"] = group_laws(listed, topics)
    if not reason and where != "WA" and "free text withheld" in notes:
        detail["w"] = 1
    return {k: v for k, v in detail.items() if v} or None


def _listed(ref: str) -> list[tuple[str, str, str, str]]:
    """Queensland "NL s.165—Offence ..." and "NR r.99—..."; ACT "S 167(1) — ..." and "51 ..."."""
    m = re.match(rf"(?:NL |NR )?([SsRr]?)\.?\s?(\d+[A-Z]{{0,4}})({_SUBSECTIONS})\s*(.*)$", ref)
    return [(_kind(m[1] or "s"), m[2], m[3], m[4])] if m else []
