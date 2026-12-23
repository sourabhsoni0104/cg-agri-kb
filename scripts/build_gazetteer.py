"""Build src/normalisation/places.csv: place (mandi town) -> district.

Source: the Agmarknet 2.0 public filter endpoint, which lists every
Chhattisgarh market with its district. That endpoint needs no CAPTCHA (the
price report does). This is reference data built once, not per run; the
resulting CSV is version controlled so the pipeline never depends on it
being reachable.

    python -m scripts.build_gazetteer
"""

from __future__ import annotations

import csv
import re
from datetime import date

import requests

from src import settings
from src.normalisation.districts import default as districts

URL = "https://api.agmarknet.gov.in/v1/daily-price-arrival/filters"
OUT = settings.ROOT / "src" / "normalisation" / "places.csv"
CHHATTISGARH_STATE_ID = 7


def clean(name: str) -> str:
    n = re.sub(r"\(.*?\)", " ", name)
    n = re.sub(r"\b(APMC|SUB-?YARD|Sub Yard|Mandi|Krishi Upaj)\b", " ", n, flags=re.I)
    return " ".join(n.split()).strip(" -")


def main() -> None:
    r = requests.get(URL, timeout=60, headers={"User-Agent": settings.USER_AGENT,
                                                "Origin": "https://agmarknet.gov.in"})
    r.raise_for_status()
    data = r.json()["data"]
    dist = {d["id"]: d["district_name"] for d in data["district_data"]
            if d.get("state_id") == CHHATTISGARH_STATE_ID}
    rows, unresolved = {}, []
    for m in data["market_data"]:
        if m.get("state_id") != CHHATTISGARH_STATE_ID:
            continue
        place = clean(m["mkt_name"])
        d = districts().resolve(dist.get(m["district_id"], ""))
        if not place:
            continue
        if d is None:
            unresolved.append((place, dist.get(m["district_id"])))
            continue
        rows[place.casefold()] = {"place": place, "district_code": d.code,
                                  "source": "agmarknet_market_list",
                                  "retrieved_on": date.today().isoformat()}
    # Keep hand curated rows (Hindi forest division / union names) across rebuilds.
    if OUT.exists():
        with open(OUT, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["source"] == "manual_reference":
                    rows.setdefault(row["place"].casefold(), row)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["place", "district_code", "source", "retrieved_on"])
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    print(f"wrote {len(rows)} places to {OUT}")
    if unresolved:
        print("unresolved district names:", sorted(set(u[1] for u in unresolved)))


if __name__ == "__main__":
    main()
