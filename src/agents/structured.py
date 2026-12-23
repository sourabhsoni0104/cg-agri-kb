"""Structured data agent: CSV / JSON / Excel / API exports -> candidates.

Sources: NASA POWER (weather), data.gov.in mandi prices and procurement
centres, Agmarknet manual exports, ICRISAT, KCC (all api_csv in the registry).

No model in the loop for recognised layouts: columns are matched to fields
by name. When no layout is recognised the agent asks the model to name the
columns (headers plus three sample rows), and then copies values with code;
the model never supplies a value.
"""

from __future__ import annotations

import pathlib
import re

import pandas as pd

from src.agents.base import Trace

AGENT = "structured_data"

# Column name (normalised: lowercase, non alphanumerics removed) -> field.
COLUMN_SYNONYMS: dict[str, dict[str, list[str]]] = {
    "weather": {
        "district": ["district", "districtname"],
        "date": ["date", "obsdate", "observationdate"],
        "latitude": ["latitude", "lat"], "longitude": ["longitude", "lon", "lng"],
        "precipitation_mm": ["prectotcorr", "precipitation", "rainfallmm", "rainfall", "prectot"],
        "temp_max_c": ["t2mmax", "tmax", "maxtemp", "maximumtemperature"],
        "temp_min_c": ["t2mmin", "tmin", "mintemp", "minimumtemperature"],
        "rel_humidity_pct": ["rh2m", "relativehumidity", "humidity", "rh"],
    },
    "prices": {
        "district": ["district", "districtname"],
        "market": ["market", "marketname", "mandi", "apmc"],
        "commodity": ["commodity", "commodityname", "cmdtname"],
        "variety": ["variety", "varietyname"],
        "price_date": ["arrivaldate", "pricedate", "reporteddate", "date"],
        "price_min": ["minprice", "minx0020price", "minimumprice", "minpricersquintal"],
        "price_max": ["maxprice", "maxx0020price", "maximumprice", "maxpricersquintal"],
        "price_modal": ["modalprice", "modalx0020price", "modalpricersquintal"],
        "arrivals": ["arrivals", "arrivalquantity", "arrivalstonnes", "arrival"],
        "state": ["state", "statename"],
    },
}
REQUIRED = {"weather": ["district", "date"], "prices": ["commodity", "price_modal"]}


def _norm(c: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(c).lower())


def read_frame(path: pathlib.Path) -> pd.DataFrame:
    s = path.suffix.lower()
    if s in (".xlsx", ".xls"):
        return pd.read_excel(path)
    if s == ".json":
        return pd.read_json(path)
    return pd.read_csv(path, sep="\t" if s == ".tsv" else ",")


def match_layout(columns: list[str]) -> tuple[str | None, dict[str, str]]:
    normed = {_norm(c): c for c in columns}
    best = (0, None, {})
    for rt, fields in COLUMN_SYNONYMS.items():
        m = {}
        for f, syns in fields.items():
            for s in syns:
                if s in normed:
                    m[f] = normed[s]
                    break
        if all(r in m for r in REQUIRED[rt]) and len(m) > best[0]:
            best = (len(m), rt, m)
    return best[1], best[2]


def _val(x):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    if isinstance(x, str):
        x = x.strip()
        if not x:
            return None
        try:
            return float(x.replace(",", ""))
        except ValueError:
            return x
    if hasattr(x, "item"):
        return x.item()
    return x


def run(path: str, trace: Trace, model=None, hints: dict | None = None) -> dict:
    p = pathlib.Path(path)
    with trace.tool(AGENT, "pandas.read_table", file=p.name) as res:
        df = read_frame(p)
        res.update(rows=len(df), columns=list(map(str, df.columns))[:20])

    rt, cols = match_layout(list(map(str, df.columns)))
    decided_by = "rule"
    if rt is None and model is not None:
        rt, cols = _model_layout(df, trace, model)
        decided_by = "model"
    trace.decision(AGENT, "layout", decided_by=decided_by, record_type=rt, columns=cols)
    if rt is None:
        return {"candidates": [], "checks": [], "status": "no_layout"}

    if rt == "prices" and "state" in cols:
        before = len(df)
        df = df[df[cols["state"]].astype(str).str.contains("hhatt|hattis", case=False, regex=True)]
        trace.decision(AGENT, "filter_state", kept=len(df), dropped=before - len(df))

    cands = []
    for i, row in df.iterrows():
        f = {k: _val(row[c]) for k, c in cols.items() if k != "state"}
        if rt == "prices":
            f["unit"] = "INR/quintal"
            if isinstance(f.get("price_date"), str):
                m = re.match(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", f["price_date"])
                if m:
                    f["price_date"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        ref = f"row:{i}"
        cands.append({"record_type": rt, "fields": f, "record_ref": ref, "row_index": int(i),
                      "evidence_text": ", ".join(f"{c}={row[c]}" for c in list(cols.values())[:8])[:400],
                      "method": "api", "agent": AGENT, "confidence": "high"})
    trace.output(AGENT, "candidates", record_type=rt, count=len(cands))
    return {"candidates": cands, "checks": [], "status": "ok"}


def _model_layout(df: pd.DataFrame, trace: Trace, model) -> tuple[str | None, dict]:
    import json
    sample = df.head(3).to_dict(orient="records")
    allowed = {rt: list(f) for rt, f in COLUMN_SYNONYMS.items()}
    prompt = ("Map the columns of this table to schema fields. Return JSON "
              '{"record_type": one of ' + json.dumps(list(allowed)) +
              ' or null, "columns": {field: column name}}. Use only these fields per type: '
              + json.dumps(allowed) + "\nColumns: " + json.dumps(list(map(str, df.columns)),
                                                               ensure_ascii=False)
              + "\nSample rows: " + json.dumps(sample, ensure_ascii=False, default=str)[:1500])
    with trace.tool(AGENT, "model.map_columns", columns=len(df.columns)) as res:
        g = model.chat(prompt, max_tokens=300)
        res.update(seconds=g.seconds, output=g.text[:300])
    out = g.parsed if isinstance(g.parsed, dict) else {}
    rt = out.get("record_type")
    raw = out.get("columns") or {}
    cols = {k: v for k, v in (raw.items() if isinstance(raw, dict) else [])
            if rt in allowed and k in allowed[rt] and v in df.columns}
    if rt not in REQUIRED or not all(r in cols for r in REQUIRED[rt]):
        return None, {}
    return rt, cols
