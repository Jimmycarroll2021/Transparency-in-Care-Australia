"""Build the compact data files the site map reads (site/public/data/).

Inputs (all already reproducible from the pipeline):
- data/processed/enforcement-by-service.csv: every approved service on the National Registers,
  with the name rule already applied, ratings, and enforcement counts with their window.
- data/processed/enforcement-actions-all.csv: the published enforcement actions, one per row.
- data/processed/provider-profile.csv: provider legal names (null where withheld).
- data/processed/provider-group-heads-msr.csv and provider-group-edges-msr.csv: corporate groups
  from the Modern Slavery Statements Register (ABN matches only).
- data/national-registers-checked.txt: the UTC date of the newest daily run whose download of the
  National Registers was accepted, changed or not. Only the daily job writes it.
- data/raw/abs-boundaries/: ABS ASGS 2021 states, suburbs and suburb points (CC BY 4.0).

Placement: a service is drawn at the ABS centre point of its suburb, spread in a small sunflower
pattern when a suburb holds several services. The map never shows a street address: family day
care services can operate from homes.

Outputs:
- site/public/data/meta.json      capture dates, window, denominators, attribution, coverage notes
- site/public/data/states.json    state outlines (projected, simplified) and per-state counts
- site/public/data/suburbs-<ST>.json  suburb outlines for one state, loaded on zoom
- site/public/data/services.json  one compact row per service: rows are on the map, off_map are on the
  register but have no suburb this script can place
- site/public/data/actions.json   published enforcement actions per service approval number
- site/public/data/providers.json provider names, service counts and group keys
- data/processed/site-data.provenance.json  every input file with its sha256, but for the check
  date, which the daily job also moves without a rebuild

Coordinates are Albers equal-area (GDA94 Australian Albers parameters) in units of 100 m.

Usage: python3 scrapers/build_site_data.py [--check-date-only]

--check-date-only puts the recorded check date in meta.json and leaves everything else as it is.
"""

from __future__ import annotations

import csv
import gzip
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers.action_detail import action_detail, read_topics
from scrapers.common import PROCESSED_DIR, PROJECT_ROOT, RAW_DIR, file_sha256

SITE_DATA = PROJECT_ROOT / "site" / "public" / "data"
SB_LINKS = PROCESSED_DIR / "startingblocks-links.csv"
# Records taken off the site while a correction is checked: record_id, withheld_on, reason.
# The reason never names a person. See docs/ops/CORRECTIONS-RUNBOOK.md.
WITHHELD = PROJECT_ROOT / "data" / "withheld-records.csv"
# A plain-English label for each law the registers cite, beside the law's own heading.
LAW_TOPICS = PROJECT_ROOT / "data" / "law-topics.csv"
REGISTERS_CHECKED = PROJECT_ROOT / "data" / "national-registers-checked.txt"
NSW_READ = PROJECT_ROOT / "data" / "nsw-register-read.txt"
ABS_DIR = RAW_DIR / "abs-boundaries"

STATE_CODES = {
    "1": "NSW",
    "2": "VIC",
    "3": "QLD",
    "4": "SA",
    "5": "WA",
    "6": "TAS",
    "7": "NT",
    "8": "ACT",
    "9": "OT",
}
STATE_NAMES = {
    "NSW": "New South Wales",
    "VIC": "Victoria",
    "QLD": "Queensland",
    "SA": "South Australia",
    "WA": "Western Australia",
    "TAS": "Tasmania",
    "NT": "Northern Territory",
    "ACT": "Australian Capital Territory",
}
RATING_CODES = {
    "Excellent": 5,
    "Exceeding NQS": 4,
    "Meeting NQS": 3,
    "Working Towards NQS": 2,
    "Significant Improvement Required": 1,
}
ACTION_TYPES = [
    "condition_imposed",
    "approval_amended",
    "approval_suspended",
    "approval_cancelled",
    "compliance_notice",
    "compliance_direction",
    "emergency_action_notice",
    "enforceable_undertaking",
    "prohibition_notice",
    "direction_to_exclude",
    "infringement_notice",
    "show_cause_notice",
    "prosecution",
    "conviction",
    "tribunal_proceedings",
    "ccs_sanction",
    "other",
]
KEY_MATCHES = {"exact_key", "exact_key_unlisted"}

# Albers equal-area, GDA94 / Australian Albers (EPSG:3577) parameters on a sphere: close enough
# for a picture, and the same projection the ABS uses for its area figures.
_R = 6371.0
_LAT1, _LAT2, _LAT0, _LON0 = map(math.radians, (-18.0, -36.0, 0.0, 132.0))
_N = (math.sin(_LAT1) + math.sin(_LAT2)) / 2
_C = math.cos(_LAT1) ** 2 + 2 * _N * math.sin(_LAT1)
_RHO0 = _R * math.sqrt(_C - 2 * _N * math.sin(_LAT0)) / _N
UNIT_KM = 0.1  # one coordinate unit = 100 m


def project(lon: float, lat: float) -> tuple[float, float]:
    lam, phi = math.radians(lon), math.radians(lat)
    rho = _R * math.sqrt(_C - 2 * _N * math.sin(phi)) / _N
    theta = _N * (lam - _LON0)
    x = rho * math.sin(theta)
    y = _RHO0 - rho * math.cos(theta)
    return x / UNIT_KM, -y / UNIT_KM  # screen y grows downward


def simplify(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker, iterative."""
    if len(points) < 4:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = points[a]
        bx, by = points[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = points[i]
            # A closed ring starts and ends on one point: measure from that point instead.
            d = (
                abs(dy * (px - ax) - dx * (py - ay)) / norm
                if norm
                else math.hypot(px - ax, py - ay)
            )
            if d > best:
                best, idx = d, i
        if best > tol and idx > 0:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(points, keep, strict=True) if k]


def rings_of(geometry: dict | None) -> list[list[list[float]]]:
    if not geometry:
        return []  # ABS "no usual address" and "migratory" records carry no geometry
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"][0]]  # outer ring only: holes are not drawn
    if geometry["type"] == "MultiPolygon":
        return [poly[0] for poly in geometry["coordinates"]]
    return []


def projected_rings(geometry: dict, tol: float, min_extent: float) -> list[list[int]]:
    out = []
    for ring in rings_of(geometry):
        pts = [project(lon, lat) for lon, lat in ring]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if max(xs) - min(xs) < min_extent and max(ys) - min(ys) < min_extent:
            continue  # drop specks (small islands) at this level of detail
        pts = simplify(pts, tol)
        if len(pts) < 4:
            continue
        flat: list[int] = []
        for x, y in pts:
            flat.extend((round(x), round(y)))
        out.append(flat)
    return out


def read_layer(layer: str) -> tuple[list[dict], list[Path]]:
    files = sorted((ABS_DIR / layer).glob("*.geojson"))
    if not files:
        raise SystemExit(
            f"No ABS {layer} snapshot. Run python3 scrapers/fetch_abs_boundaries.py first."
        )
    # One run of the fetcher writes one page per file; use the newest run (pages share a minute stamp
    # prefix only loosely), so take every page whose sidecar offset is distinct, newest first.
    by_offset: dict[int, Path] = {}
    for f in sorted(files, reverse=True):
        meta = json.loads(Path(f"{f}.meta.json").read_text())
        by_offset.setdefault(int(meta.get("offset", 0)), f)
    used = [by_offset[k] for k in sorted(by_offset)]
    features: list[dict] = []
    for f in used:
        features.extend(json.loads(f.read_text())["features"])
    return features, used


_PAREN = re.compile(r"\s*\(.*?\)\s*$")
_NONWORD = re.compile(r"[^A-Z0-9]+")


def suburb_key(name: str) -> str:
    name = _PAREN.sub("", name.upper())
    name = re.sub(r"\bSAINT\b", "ST", name)
    name = re.sub(r"\bMOUNT\b", "MT", name)
    return _NONWORD.sub("", name)


_SB_LOC = re.compile(r"<loc>[^<]*/find-child-care/([0-9A-Z]{26})/([^<]+)</loc>")


def startingblocks_pages() -> tuple[dict[str, list[str]], list[Path]]:
    """Normalised service-name slug -> StartingBlocks page paths ('<public id>/<slug>'), from the
    newest sitemap snapshot. Empty when no snapshot exists: the site then links to the search page."""
    files = sorted((RAW_DIR / "startingblocks-sitemap").glob("*.xml"))
    if not files:
        return {}, []
    pages: dict[str, list[str]] = defaultdict(list)
    for public_id, slug in _SB_LOC.findall(files[-1].read_text(encoding="utf-8")):
        pages[_NONWORD.sub("", slug.upper())].append(f"{public_id}/{slug}")
    return pages, [files[-1]]


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def newest_register_copy() -> Path:
    """The saved National Registers services file the current tables were built from."""
    prov = json.loads((PROCESSED_DIR / "acecqa-services-latest.provenance.json").read_text())
    return PROJECT_ROOT / next(p for p in prov["raw_inputs"] if p.endswith(".csv.gz"))


def read_transfers(path: Path) -> dict[str, str]:
    """Service approval number to the ISO date its approval was last transferred, where printed."""
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as fh:
        return {
            r["ServiceApprovalNumber"]: datetime.strptime(day, "%d/%m/%Y").date().isoformat()
            for r in csv.DictReader(fh)
            if (day := (r["Last Service Approval Transfer Date"] or "").strip())
        }


def read_quality_areas(path: Path) -> dict[str, str]:
    """Service approval number to its current ratings in quality areas 1 to 7, one RATING_CODES
    digit each ('3333433'). A service that is not rated has none."""
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as fh:
        return {
            r["ServiceApprovalNumber"]: "".join(
                str(RATING_CODES[r[f"QualityArea{i}Rating"]]) for i in range(1, 8)
            )
            for r in csv.DictReader(fh)
            if r["OverallRating"]
        }


def read_withheld(path: Path) -> dict[str, dict]:
    """The records to keep off the site, by record_id. No file means none. Every line needs a
    date and a reason, so that a withheld record is never an unexplained one."""
    if not path.exists():
        return {}
    held = {}
    for line, r in enumerate(read_csv(path), start=2):
        rid = (r.get("record_id") or "").strip()
        day = (r.get("withheld_on") or "").strip()
        try:
            real_day = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)) and date.fromisoformat(day)
        except ValueError:
            real_day = False
        if not rid or not real_day or not (r.get("reason") or "").strip():
            raise ValueError(f"{path.name} line {line}: needs record_id, withheld_on and reason")
        if rid in held:
            raise ValueError(f"{path.name} line {line}: {rid} is listed twice")
        held[rid] = r
    return held


def drop_withheld(rows: list[dict], held: dict[str, dict]) -> tuple[list[dict], int, list[str]]:
    """Rows without the withheld records, how many published actions that removes, and the
    listed ids that match no row (the source no longer publishes them, or the id was mistyped).
    Only rows the site would have shown (counted_in_totals) are counted."""
    if not held:
        return rows, 0, []
    kept = [r for r in rows if r.get("record_id") not in held]
    present = {r.get("record_id") for r in rows}
    shown = sum(
        1 for r in rows if r.get("record_id") in held and r.get("counted_in_totals") == "True"
    )
    return kept, shown, sorted(rid for rid in held if rid not in present)


def to_int(value: str | None) -> int:
    try:
        return int(value or 0)
    except ValueError:
        return 0


def ratings_checked(path: Path, ratings: str | None) -> str | None:
    """The date the National Registers were last checked, from the committed record. No record means
    null, never a guess. A copy saved after the recorded check (by hand) is itself a check."""
    if ratings is None or not path.exists():
        return None
    return max(date.fromisoformat(path.read_text(encoding="utf-8").strip()).isoformat(), ratings)


def dump(name: str, obj) -> None:
    (SITE_DATA / name).write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


def record_check_date() -> int:
    """For a day when the registers had not changed: move the check date in meta.json only."""
    meta = json.loads((SITE_DATA / "meta.json").read_text())
    captured = meta["captured"]
    captured["ratings_checked"] = ratings_checked(REGISTERS_CHECKED, captured["ratings"])
    dump("meta.json", meta)
    return 0


def main() -> int:
    inputs: list[Path] = []
    SITE_DATA.mkdir(parents=True, exist_ok=True)

    # 1. Boundaries
    ste, files = read_layer("STE_GEN")
    inputs += files
    sal_pt, files = read_layer("SAL_PT")
    inputs += files
    sal_gen, files = read_layer("SAL_GEN")
    inputs += files

    centre: dict[tuple[str, str], tuple[float, float, str, str]] = {}
    duplicates = Counter()
    for f in sal_pt:
        p = f["properties"]
        st = STATE_CODES.get(str(p["state_code_2021"]))
        if not f.get("geometry"):
            continue
        coords = f["geometry"]["coordinates"]
        if f["geometry"]["type"] == "MultiPoint":
            coords = coords[0]
        lon, lat = coords[:2]
        key = (st, suburb_key(p["sal_name_2021"]))
        duplicates[key] += 1
        x, y = project(lon, lat)
        centre.setdefault(key, (x, y, p["sal_code_2021"], _PAREN.sub("", p["sal_name_2021"])))

    # 2. Services
    by_service = read_csv(PROCESSED_DIR / "enforcement-by-service.csv")
    inputs.append(PROCESSED_DIR / "enforcement-by-service.csv")
    profile = {
        r["provider_approval_number"]: r for r in read_csv(PROCESSED_DIR / "provider-profile.csv")
    }
    inputs.append(PROCESSED_DIR / "provider-profile.csv")

    groups: dict[str, dict] = {}
    provider_group: dict[str, str] = {}
    heads = read_csv(PROCESSED_DIR / "provider-group-heads-msr.csv")
    edges = read_csv(PROCESSED_DIR / "provider-group-edges-msr.csv")
    inputs += [
        PROCESSED_DIR / "provider-group-heads-msr.csv",
        PROCESSED_DIR / "provider-group-edges-msr.csv",
    ]
    for h in heads:
        groups[h["group_key"]] = {
            "name": h["provider_legal_name"],
            "abn": h["group_abn"],
            "statement": h["statement_url"],
            "period": h["reporting_period"],
            "members": [h["provider_approval_number"]],
        }
        provider_group[h["provider_approval_number"]] = h["group_key"]
    for e in edges:
        if e["edge_type"] != "controlled_entity_of":
            continue
        g = groups.setdefault(
            e["group_key"],
            {
                "name": None,
                "abn": e["group_abn"],
                "statement": e["statement_url"],
                "period": e["reporting_period"],
                "members": [],
            },
        )
        g["members"].append(e["provider_approval_number"])
        provider_group[e["provider_approval_number"]] = e["group_key"]

    sb_pages, files = startingblocks_pages()
    inputs += files
    sb_linked = 0
    # The sitemap is not committed (large). When a run has none (the fetch failed, or a fresh
    # checkout), the links found by the last run that had one are carried forward, so that the
    # site never publishes without its links to the authoritative record.
    sb_carried: dict[str, str] = {}
    if not sb_pages:
        if not SB_LINKS.exists():
            raise SystemExit(
                "No StartingBlocks sitemap snapshot and no carried-forward links. "
                "Run python3 scrapers/fetch_startingblocks_sitemap.py first."
            )
        sb_carried = {r["service_approval_number"]: r["page"] for r in read_csv(SB_LINKS)}
        inputs.append(SB_LINKS)
    sb_links: dict[str, str] = {}

    register_copy = newest_register_copy()
    inputs.append(register_copy)
    transfers = read_transfers(register_copy)
    quality_areas = read_quality_areas(register_copy)

    def service(r: dict, st: str, sub: str, sal: str | None, x: float | None, y: float | None):
        nonlocal sb_linked
        pr = r["provider_approval_number"] or None
        prof = profile.get(pr or "", {})
        # A StartingBlocks page only when the name matches exactly one page in the sitemap.
        if sb_pages:
            sb_match = sb_pages.get(_NONWORD.sub("", (r["service_name"] or "").upper()), [])
            sb = sb_match[0] if r["service_name"] and len(sb_match) == 1 else None
        else:
            sb = sb_carried.get(r["service_approval_number"])
        if sb:
            sb_links[r["service_approval_number"]] = sb
        sb_linked += sb is not None
        return {
            "se": r["service_approval_number"],
            "n": r["service_name"] or None,
            "pr": pr,
            "t": r["service_type"] or None,
            "sub": sub,
            "sal": sal,
            "st": st,
            "pc": r["postcode"] or None,
            "r": RATING_CODES.get(r["acecqa_overall_rating"], 0),
            "ri": r["acecqa_rating_issued"] or None,
            "q": quality_areas.get(r["service_approval_number"]),
            "x": x,
            "y": y,
            # a, ak, at, an, la are set from the action list below, so that every count
            # matches the actions a service's detail panel shows.
            "g": provider_group.get(pr or ""),
            "live": r["spine_status"] == "current",
            # An action older than this may have been issued to an earlier provider.
            "tr": transfers.get(r["service_approval_number"]),
            "fdc": "family day care" in (r["service_type"] or "").lower(),
            "pn": None if prof.get("name_withheld") == "true" else (prof.get("legal_name") or None),
            "sb": sb,
        }

    placed: list[dict] = []
    # On the register, but with no suburb that can be placed: found by search, not drawn.
    off_map: list[dict] = []
    unplaced = Counter()
    per_suburb: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in by_service:
        st = r["state"]
        key = (st, suburb_key(r["suburb"] or ""))
        if key not in centre:
            unplaced[st or "(none)"] += 1
            if r["spine_status"] == "current":
                off_map.append(service(r, st, (r["suburb"] or "").title(), None, None, None))
            continue
        per_suburb[key].append(r)

    golden = math.pi * (3 - math.sqrt(5))
    spacing = 2.2  # units of 100 m between neighbouring nodes in one suburb
    window = None
    for key, rows in per_suburb.items():
        cx, cy, sal_code, sal_name = centre[key]
        rows.sort(key=lambda r: r["service_approval_number"])
        for i, r in enumerate(rows):
            radius = spacing * math.sqrt(i) if len(rows) > 1 else 0.0
            x = cx + radius * math.cos(i * golden)
            y = cy + radius * math.sin(i * golden)
            window = window or (r["window_start"], r["window_end"])
            placed.append(service(r, key[0], sal_name, sal_code, round(x, 1), round(y, 1)))

    # 3. Actions per service (published records only; name-matched rows are flagged)
    actions_rows = read_csv(PROCESSED_DIR / "enforcement-actions-all.csv")
    inputs.append(PROCESSED_DIR / "enforcement-actions-all.csv")
    # Capture dates are taken from every row further down, so a withheld record does not make
    # its register look older than it is.
    all_action_rows = actions_rows
    actions_rows, withheld_count, withheld_unknown = drop_withheld(
        actions_rows, read_withheld(WITHHELD)
    )
    if WITHHELD.exists():
        inputs.append(WITHHELD)
    topics = read_topics(LAW_TOPICS)
    inputs.append(LAW_TOPICS)
    actions: dict[str, list[list]] = defaultdict(list)
    provider_actions: dict[str, list[list]] = defaultdict(list)
    former_provider = 0  # names a provider no longer on the register, and no service
    not_tied = 0  # no approval number printed, and no single name match
    for a in actions_rows:
        if a.get("counted_in_totals") != "True":
            continue
        link = a["source_document"] or a["source_register"] or None
        if link and a["source_page"]:
            link += f"#page={a['source_page']}"  # a browser opens the PDF at the entry
        period = None
        if a["action_type"] == "approval_suspended" and (a["start_date"] or a["end_date"]):
            # The period as the register prints it, so that a suspension that has ended does
            # not read as open-ended: start, end, and (ACT) a length where no end is printed.
            period = [
                a["start_date"] or None,
                a["end_date"] or None,
                a["suspension_length"] or None,
            ]
        rec = [
            a["date_issued"] or None,
            a["action_type"],
            a["jurisdiction"],
            1 if a["match_confidence"] in KEY_MATCHES else 0,
            link,
            period,
            action_detail(a, topics),
        ]
        se = a["acecqa_service_approval_number"]
        if not se and a["join_key_kind"] == "service_key_unlisted":
            # The printed key names a service no longer in the current register: it joins to
            # that service's stub row (spine_status not_in_current_register) by the same key.
            se = a["service_approval_number"]
        if se:
            actions[se].append(rec)
        elif a["acecqa_provider_approval_number"]:
            # The site only counts these, so their reasons are not published.
            provider_actions[a["acecqa_provider_approval_number"]].append(rec[:-1])
        elif a["join_key_kind"] == "provider_key_unlisted":
            former_provider += 1
        else:
            not_tied += 1
    for lst in list(actions.values()) + list(provider_actions.values()):
        lst.sort(key=lambda rec: rec[0] or "", reverse=True)

    # Counts per service, from the same list the detail panel shows. "In the window" means the
    # action's issue date falls inside the enforcement window (the last 24 months to window end).
    ws, we = window or ("", "")
    unlisted_services = 0
    for svc in placed + off_map:
        lst = actions.get(svc["se"], [])
        in_window = [rec for rec in lst if rec[0] and ws <= rec[0] <= we]
        svc["a"] = len(in_window)
        svc["ak"] = sum(rec[3] for rec in in_window)  # matched by approval number
        svc["at"] = len(lst)  # every published action on file, any date
        svc["an"] = sum(1 for rec in lst if not rec[0])  # no issue date published
        dated = [rec[0] for rec in lst if rec[0]]
        svc["la"] = max(dated) if dated else None
    placed_se = {svc["se"] for svc in placed}
    orphaned = {se: len(lst) for se, lst in actions.items() if se not in placed_se}
    unlisted_services = len(orphaned)

    # 4. Providers
    service_count = Counter(s["pr"] for s in placed if s["pr"])
    for s in off_map:
        service_count.setdefault(s["pr"], 0)
    providers = {}
    for pr, n in service_count.items():
        prof = profile.get(pr, {})
        providers[pr] = {
            "n": None if prof.get("name_withheld") == "true" else (prof.get("legal_name") or None),
            "c": n,
            "states": prof.get("states_operated_in") or None,
            "g": provider_group.get(pr),
            "pa": provider_actions.get(pr, []),
        }

    # 5. States and suburbs
    states_out = []
    for f in ste:
        st = STATE_CODES.get(str(f["properties"]["state_code_2021"]))
        if st not in STATE_NAMES:
            continue
        svc = [s for s in placed if s["st"] == st]
        states_out.append(
            {
                "code": st,
                "name": STATE_NAMES[st],
                "rings": projected_rings(f["geometry"], tol=15, min_extent=40),
                "services": len(svc),
                "byNumber": sum(1 for s in svc if s["ak"] > 0),
                "nameOnly": sum(1 for s in svc if s["a"] > 0 and s["ak"] == 0),
                "withActionsEver": sum(1 for s in svc if s["at"] > 0),
            }
        )
    used_sal = {s["sal"] for s in placed}
    suburbs_by_state: dict[str, list] = defaultdict(list)
    for f in sal_gen:
        p = f["properties"]
        st = STATE_CODES.get(str(p["state_code_2021"]))
        if st not in STATE_NAMES:
            continue
        has = p["sal_code_2021"] in used_sal
        rings = projected_rings(f["geometry"], tol=1.5 if has else 4, min_extent=3)
        if rings:
            suburbs_by_state[st].append(
                {
                    "c": p["sal_code_2021"],
                    "n": _PAREN.sub("", p["sal_name_2021"]),
                    "s": has,
                    "rings": rings,
                }
            )

    # 6. Write
    service_fields = [
        "se",
        "n",
        "pr",
        "t",
        "sub",
        "sal",
        "st",
        "pc",
        "r",
        "ri",
        "q",
        "x",
        "y",
        "a",
        "ak",
        "at",
        "an",
        "la",
        "g",
        "live",
        "tr",
        "fdc",
        "pn",
        "sb",
    ]
    dump(
        "services.json",
        {
            "fields": service_fields,
            "rows": [[s[k] for k in service_fields] for s in placed],
            "off_map": [[s[k] for k in service_fields] for s in off_map],
        },
    )
    dump("actions.json", actions)
    dump("providers.json", providers)
    dump("groups.json", groups)
    dump("states.json", states_out)
    for st, subs in suburbs_by_state.items():
        dump(f"suburbs-{st}.json", subs)

    acecqa_meta = json.loads((PROCESSED_DIR / "enforcement-by-service.provenance.json").read_text())

    # Capture dates: when the copy of each source was saved. Shown on the site beside its values.
    registers: dict[str, str] = {}
    issued: dict[str, list[str]] = defaultdict(list)
    for a in all_action_rows:
        if a.get("captured_at") and a.get("jurisdiction"):
            day = a["captured_at"][:10]
            registers[a["jurisdiction"]] = max(registers.get(a["jurisdiction"], ""), day)
        if a["date_issued"]:
            issued[a["jurisdiction"]].append(a["date_issued"])
    # When each was last read. A read of New South Wales' files that finds them unchanged keeps
    # the older copies, so its importer records the day the last set read without a fault was saved.
    read = {**registers, "NSW": NSW_READ.read_text().strip()}
    services_prov = json.loads(
        (PROCESSED_DIR / "acecqa-services-latest.provenance.json").read_text()
    )
    stamp = re.search(r"(\d{4}-\d{2}-\d{2})T\d{4}Z", " ".join(services_prov.get("raw_inputs", [])))
    ratings = stamp.group(1) if stamp else None
    captured = {
        "ratings": ratings,
        "ratings_checked": ratings_checked(REGISTERS_CHECKED, ratings),
        "registers": registers,
        "read": read,
    }
    coverage = {}
    for r in by_service:
        if r["coverage_note"] and r["state"] and r["state"] not in coverage:
            coverage[r["state"]] = r["coverage_note"]
    # Where every published action read from the registers went, each counted once.
    provider_mapped = sum(len(p["pa"]) for p in providers.values())
    on_off_map = sum(s["at"] for s in off_map)
    accounting = {
        "on_mapped_services": sum(s["at"] for s in placed),
        "on_services_off_map": on_off_map,
        "on_services_not_shown": sum(orphaned.values()) - on_off_map,
        "provider_only_mapped": provider_mapped,
        "provider_only_not_mapped": sum(map(len, provider_actions.values()))
        - provider_mapped
        + former_provider,
        "not_tied": not_tied,
        "withheld": withheld_count,
    }
    in_register = sum(1 for r in by_service if r["spine_status"] == "current")
    placed_in_register = sum(1 for s in placed if s["live"])
    meta = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "window": {"start": window[0], "end": window[1]} if window else None,
        "captured": captured,
        # The first and the newest action date read from each register.
        "records": {j: [min(days), max(days)] for j, days in sorted(issued.items())},
        # by_service also holds services named only by an enforcement register (not current), so
        # its length is not the size of the National Registers.
        "services_in_register": in_register,
        "services_placed_in_register": placed_in_register,
        "services_placed": len(placed),
        "services_unplaced": dict(unplaced),
        "startingblocks_linked": sb_linked,
        "startingblocks_links_from": "sitemap" if sb_pages else "carried forward",
        "services_with_actions_not_placed": unlisted_services,
        "actions_on_services_not_placed": sum(orphaned.values()),
        "actions_withheld": withheld_count,
        "actions_read": sum(accounting.values()),
        "actions_accounting": accounting,
        "enforcement_source": acecqa_meta.get("raw_inputs") or acecqa_meta.get("inputs"),
        "coverage": coverage,
        "ratings": {v: k for k, v in RATING_CODES.items()},
        "action_types": ACTION_TYPES,
        "attribution": [
            "Service and provider approvals, NQS ratings: issued by state and territory regulatory authorities (the Excellent rating is awarded by ACECQA), published in the National Registers. Source: Australian Children's Education and Care Quality Authority (ACECQA), used with permission.",
            "Enforcement actions: published by the regulatory authorities of New South Wales, Victoria, Queensland, South Australia, Western Australia, Tasmania and the Australian Capital Territory, and the Australian Government Department of Education.",
            "Words quoted from the registers: © State of New South Wales (Department of Education), © State Government of Victoria, © The State of Queensland (Department of Education), © Government of Tasmania (Department for Education, Children and Young People) and © Commonwealth of Australia, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This site puts the laws they cite into plain English and withholds some text.",
            "ACT entries: © Australian Capital Territory, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This site sorts each entry into its own categories and withholds some text.",
            "Boundaries: Australian Bureau of Statistics, ASGS Edition 3, CC BY 4.0.",
            "Corporate groups: Modern Slavery Statements Register, matched by ABN only.",
        ],
    }
    dump("meta.json", meta)

    prov = {
        "output": "site/public/data/",
        "written_at": meta["built_at"],
        "inputs": [
            {"path": str(p.relative_to(PROJECT_ROOT)), "sha256": file_sha256(p)} for p in inputs
        ],
        "services_placed": len(placed),
        "services_unplaced": dict(unplaced),
        "duplicate_suburb_names_in_state": sum(1 for v in duplicates.values() if v > 1),
        "startingblocks_linked": sb_linked,
        "startingblocks_links_from": "sitemap" if sb_pages else "carried forward",
        "services_with_actions_not_placed": unlisted_services,
        "actions_on_services_not_placed": sum(orphaned.values()),
        "actions_withheld": withheld_count,
        "withheld_ids_not_in_the_data": withheld_unknown,
    }
    (PROCESSED_DIR / "site-data.provenance.json").write_text(json.dumps(prov, indent=2) + "\n")
    if withheld_count or withheld_unknown:
        print(
            f"withheld {withheld_count} record(s); listed but not in the data: {withheld_unknown}"
        )
    print(
        f"placed {placed_in_register} of {in_register} services on the register, and "
        f"{len(placed) - placed_in_register} no longer on it; unplaced by state: {dict(unplaced)}"
    )
    if sb_pages:
        with SB_LINKS.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["service_approval_number", "page"])
            w.writerows(sorted(sb_links.items()))
    print(
        f"StartingBlocks page linked for {sb_linked} of {len(placed) + len(off_map)} services "
        f"({'sitemap' if sb_pages else 'carried forward'})"
    )
    for p in sorted(SITE_DATA.iterdir()):
        print(f"  {p.name}: {p.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(record_check_date() if sys.argv[1:] == ["--check-date-only"] else main())
