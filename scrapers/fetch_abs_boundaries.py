"""Snapshot ABS ASGS 2021 boundaries for the site map: states, suburbs and suburb centre points.

Source: the ABS ASGS 2021 ArcGIS REST services at geo.abs.gov.au, licensed CC BY 4.0
("Unless otherwise noted, content is licensed under a Creative Commons Attribution 4.0
International (CC BY 4.0)", copyrightText of each MapServer, read 2026-12-08). Attribution on the
site: "Boundaries: Australian Bureau of Statistics, ASGS Edition 3, CC BY 4.0".

Layers:
- STE_GEN (states and territories, generalised), one request.
- SAL_PT (suburbs and localities, one point per locality), paged 2,000 at a time.
- SAL_GEN (suburbs and localities, generalised polygons), paged 2,000 at a time.

Each page is written as data/raw/abs-boundaries/<layer>/<stamp>.geojson plus a sidecar. These
files are large and reproducible, so data/raw/abs-boundaries/ is gitignored; the site build
records the sha256 of every page it read.

Usage: python3 scrapers/fetch_abs_boundaries.py [--layers STE_GEN SAL_PT SAL_GEN]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from urllib.parse import urlencode

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scrapers.common import fetch, write_snapshot

log = logging.getLogger(__name__)

BASE = "https://geo.abs.gov.au/arcgis/rest/services/ASGS2021"
PAGE = 2000
LAYERS = {
    # name: (service, layer id, fields, maxAllowableOffset in degrees or None, return geometry)
    "STE_GEN": ("STE", 1, "state_code_2021,state_name_2021", 0.01),
    "SAL_PT": ("SAL", 2, "sal_code_2021,sal_name_2021,state_code_2021", None),
    "SAL_GEN": ("SAL", 1, "sal_code_2021,sal_name_2021,state_code_2021", 0.0015),
}


def query_url(layer: str, offset: int) -> str:
    service, layer_id, fields, max_offset = LAYERS[layer]
    params = {
        "where": "1=1",
        "outFields": fields,
        "returnGeometry": "true",
        "outSR": "4326",
        "geometryPrecision": "4",
        "orderByFields": "objectid",
        "resultOffset": str(offset),
        "resultRecordCount": str(PAGE),
        "f": "geojson",
    }
    if max_offset is not None:
        params["maxAllowableOffset"] = str(max_offset)
    return f"{BASE}/{service}/MapServer/{layer_id}/query?{urlencode(params)}"


def fetch_layer(layer: str) -> int:
    offset = 0
    total = 0
    while True:
        url = query_url(layer, offset)
        fetched = fetch(url)
        data = json.loads(fetched.content)
        if "error" in data:
            raise RuntimeError(f"{layer} offset {offset}: {data['error']}")
        features = data.get("features", [])
        if not features:
            break
        write_snapshot(
            f"abs-boundaries/{layer}",
            fetched,
            "geojson",
            extra_meta={"layer": layer, "offset": offset, "features": len(features)},
        )
        total += len(features)
        log.info("%s: %d features so far", layer, total)
        if len(features) < PAGE and not data.get("exceededTransferLimit"):
            break
        offset += PAGE
    return total


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--layers", nargs="+", default=list(LAYERS), choices=list(LAYERS))
    args = ap.parse_args(argv)
    for layer in args.layers:
        n = fetch_layer(layer)
        print(f"{layer}: {n} features")
    return 0


if __name__ == "__main__":
    sys.exit(main())
