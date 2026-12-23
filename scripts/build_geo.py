"""Rebuild the boundary files in data/geo/ from the geoBoundaries release.

    .venv/bin/python -m scripts.build_geo [--out data/geo]

Downloads geoBoundaries IND ADM1 and ADM2 (release 9469f09, about 95 MB in all,
cached in .assets/), then writes:
  india_states_2011.geojson   all states, simplified to 0.02 degrees (locator maps)
  cg_districts_2021.geojson   the districts whose interior point lies inside
                              Chhattisgarh, simplified to 0.003 degrees, with the
                              project's district_code (src/normalisation/districts)
Licences: ADM2 ODbL 1.0, ADM1 CC BY 2.5 IN (see data/geo/README.md).
"""

from __future__ import annotations

import argparse
import json
import pathlib

import requests
from shapely.geometry import mapping, shape

from src import settings
from src.normalisation.districts import default as districts

BASE = "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/IND/{lvl}/geoBoundaries-IND-{lvl}.geojson"
CACHE = settings.ROOT / ".assets"


def fetch(lvl: str) -> dict:
    CACHE.mkdir(exist_ok=True)
    p = CACHE / f"geoBoundaries-IND-{lvl}.geojson"
    if not p.exists():
        r = requests.get(BASE.format(lvl=lvl), timeout=300)
        r.raise_for_status()
        p.write_bytes(r.content)
    return json.loads(p.read_text(encoding="utf-8"))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(settings.DATA_DIR / "geo"))
    args = ap.parse_args(argv)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    adm1 = fetch("ADM1")
    states = []
    cg = None
    for f in adm1["features"]:
        g = shape(f["geometry"])
        name = f["properties"].get("shapeName")
        if (name or "").lower().startswith("chhatt"):
            cg = g
        states.append({"type": "Feature", "properties": {"shapeName": name},
                       "geometry": mapping(g.simplify(0.02, preserve_topology=True))})
    (out / "india_states_2011.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": states}))

    D = districts()
    feats, unmatched = [], []
    for f in fetch("ADM2")["features"]:
        g = shape(f["geometry"])
        if not cg.contains(g.representative_point()):
            continue
        name = f["properties"].get("shapeName")
        d = D.resolve(name) or D.resolve_fuzzy(name)[0]
        if d is None:
            unmatched.append(name)
            continue
        feats.append({"type": "Feature",
                      "properties": {"district_code": d.code, "name_geoboundaries": name,
                                     "shapeID": f["properties"].get("shapeID")},
                      "geometry": mapping(g.simplify(0.003, preserve_topology=True))})
    (out / "cg_districts_2021.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    print(f"{len(states)} states; {len(feats)} Chhattisgarh districts written to {settings.rel(out)}"
          + (f"; unmatched: {unmatched}" if unmatched else ""))


if __name__ == "__main__":
    main()
