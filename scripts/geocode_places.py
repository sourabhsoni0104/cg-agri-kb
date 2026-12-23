"""Resolve unknown place names to districts with OpenStreetMap Nominatim.

    python -m scripts.geocode_places                 # CGSWC branch towns not yet resolvable
    python -m scripts.geocode_places --names Geedam Bhopalpatnam

Replaces hand curation for town -> district: each name is geocoded inside
Chhattisgarh, the OSM district (state_district / county) is resolved with the
project's own district normaliser, and the row is added to
src/normalisation/places.csv with source `osm_nominatim` and coordinates.
A result is accepted only when OSM places it in Chhattisgarh and its
district resolves exactly; anything else is reported, not guessed.

Nominatim usage policy: at most 1 request per second, identifying user
agent, results cached (data/processed/geocode_cache.json). OSM data is ODbL.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import date

import requests

from src import settings
from src.normalisation.districts import _PLACES, default as districts

URL = "https://nominatim.openstreetmap.org/search"
CACHE = settings.PROCESSED_DIR / "geocode_cache.json"


def cgswc_branch_names() -> list[str]:
    from src.agents.collector import read_manifest
    from src.agents.webtable import read_tables
    rows = [r for r in read_manifest().values() if r["source_id"] == "cgswc"]
    if not rows:
        return []
    tables = read_tables(settings.ROOT / sorted(rows, key=lambda r: r["collected_on"])[-1]["file"])
    names = []
    for t in tables:
        hdr = [h.lower() for h in t[0]]
        if "branch name" in hdr:
            i = hdr.index("branch name")
            names += [r[i] for r in t[1:] if len(r) > i and r[i]]
    return names


def geocode(name: str, cache: dict) -> dict | None:
    if name in cache:
        return cache[name]
    time.sleep(1.1)
    r = requests.get(URL, params={"q": f"{name}, Chhattisgarh, India", "format": "jsonv2",
                                  "addressdetails": 1, "limit": 1, "countrycodes": "in"},
                     headers={"User-Agent": settings.USER_AGENT}, timeout=30)
    r.raise_for_status()
    js = r.json()
    cache[name] = js[0] if js else None
    return cache[name]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", nargs="*")
    ap.add_argument("--offline", action="store_true",
                    help="use only cached geocoder results; make no network request")
    args = ap.parse_args()
    names = args.names or cgswc_branch_names()
    n = districts()
    todo = [x for x in dict.fromkeys(names) if n.resolve_place(x) is None]
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    added, refused = [], []
    for name in todo:
        if args.offline and name not in cache:
            refused.append((name, "not in cache (offline)"))
            continue
        hit = geocode(name, cache)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        if not hit:
            refused.append((name, "no OSM result"))
            continue
        addr = hit.get("address", {})
        if "chhattisgarh" not in (addr.get("state") or "").lower():
            refused.append((name, f"outside Chhattisgarh: {addr.get('state')}"))
            continue
        osm_d = addr.get("state_district") or addr.get("county") or addr.get("district")
        d = n.resolve(osm_d.replace(" District", "")) if osm_d else None
        if d is None:
            refused.append((name, f"OSM district {osm_d!r} does not resolve"))
            continue
        added.append({"place": name, "district_code": d.code, "source": "osm_nominatim",
                      "retrieved_on": date.today().isoformat(),
                      "lat": hit.get("lat"), "lon": hit.get("lon")})
    rows = list(csv.DictReader(open(_PLACES, encoding="utf-8")))
    have = {r["place"].casefold() for r in rows}
    fields = ["place", "district_code", "source", "retrieved_on"]
    for a in added:
        if a["place"].casefold() not in have:
            rows.append({k: a[k] for k in fields})
    with open(_PLACES, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(todo)} unresolved names, {len(added)} added from OSM, {len(refused)} refused")
    for name, why in refused:
        print(f"  refused {name}: {why}")


if __name__ == "__main__":
    main()
