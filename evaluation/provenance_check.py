"""Provenance accuracy: does every loaded value really sit where its row says?

    python -m evaluation.provenance_check [--db db/snapshots/agri_v3.db]

For each fact row the cited location is re-opened from the collected artifact,
independently of the loader, and the value is looked for there:

  table rows (OCR, rule)     the page's OCR text (Tesseract page cache) or
                             Surya's lines for that page contain the value's digits
  model rows (MSP, prose)    the cited page's text (text layer, Kruti Dev
                             converted, or OCR text) contains the number; for
                             advisories, at least half of the evidence words
                             occur on the cited page
  API rows (weather)         row `record_ref` of the raw CSV holds the same date,
                             district and rainfall
  HTML rows (warehouses)     the raw HTML contains the facility name

A row passes when its value is found at its cited location. Reported per agent
and source, with the failing rows listed. Writes
evaluation/results/provenance_check.json and .md.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from collections import defaultdict
from functools import lru_cache

from src import settings
from src.tools.legacy_font import kruti_score, krutidev_to_unicode

RESULTS = settings.ROOT / "evaluation" / "results"
_WORD = re.compile(r"[ऀ-ॿA-Za-z]{3,}")


def digits(s: str) -> str:
    """Thousands separators removed; other separators kept so that
    neighbouring numbers do not fuse."""
    return re.sub(r"(?<=\d),(?=\d)", "", s or "")


@lru_cache(maxsize=None)
def page_text(file_path: str, sha: str, page: int) -> str:
    """Every independent reading of one page we hold: text layer (converted
    when it is Kruti Dev), Tesseract OCR cache, Surya cache."""
    parts = []
    p = settings.ROOT / file_path
    if p.suffix.lower() == ".pdf" and p.exists():
        import pymupdf
        with pymupdf.open(p) as d:
            if 1 <= page <= len(d):
                t = d[page - 1].get_text()
                parts.append(t)
                if kruti_score(t) > 0.1:
                    parts.append(krutidev_to_unicode(t))
    cache = settings.PROCESSED_DIR
    for f in sorted((cache / "ocr_cache").glob(f"{sha[:16]}_p{page}_v*.json")):
        parts.append(json.loads(f.read_text()).get("text") or "")
        tables = json.loads(f.read_text()).get("tables") or []
        parts += [" ".join(c for row in t for c in row) for t in tables]
    for f in sorted((cache / "surya_cache").glob(f"{sha[:16]}_p{page}_s*.json")):
        parts.append(" ".join(l["text"] for l in json.loads(f.read_text())["lines"]))
    return "\n".join(parts)


@lru_cache(maxsize=None)
def csv_rows(file_path: str) -> list[dict]:
    with open(settings.ROOT / file_path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@lru_cache(maxsize=None)
def raw_text(file_path: str) -> str:
    return (settings.ROOT / file_path).read_text(encoding="utf-8", errors="replace")


def number_on_page(value, text: str) -> bool:
    if value is None:
        return False
    s = f"{value:.0f}" if float(value).is_integer() else f"{value:g}"
    t = digits(text)
    return re.search(rf"(?<!\d){re.escape(s)}(?!\d)", t) is not None


def check(con) -> list[dict]:
    con.row_factory = sqlite3.Row
    out = []
    docs = {r["document_id"]: dict(r) for r in con.execute("SELECT * FROM document")}
    for table, value_sql in (
            ("procurement", "COALESCE(quantity_value, declared_rate)"),
            ("storage", "capacity_value"), ("advisories", "NULL"),
            ("weather_observation", "precipitation_mm")):
        extra = "facility_name," if table == "storage" else ""
        extra += "observation_date," if table == "weather_observation" else ""
        page = "page_number" if table != "weather_observation" else "NULL AS page_number"
        ev = "f.evidence_text" if table != "weather_observation" else "NULL AS evidence_text"
        rows = con.execute(f"""SELECT f.rowid AS id, f.document_id, {page}, f.record_ref, {ev},
                                      f.agent, f.extraction_method, {extra} {value_sql} AS value,
                                      l.district_name
                               FROM {table} f JOIN location l USING(location_id)""").fetchall()
        for r in rows:
            r = dict(r)
            d = docs.get(r["document_id"]) or {}
            fp, sha = d.get("file_path") or "", d.get("sha256") or ""
            ok, how = False, ""
            if table == "weather_observation":
                i = int((r["record_ref"] or "row:-1").split(":")[1])
                src = csv_rows(fp)[i] if 0 <= i < len(csv_rows(fp)) else {}
                ok = (src.get("date") == r["observation_date"] and src.get("district") == r["district_name"]
                      and ((src.get("PRECTOTCORR") in ("", None) and r["value"] is None) or
                           (r["value"] is not None and abs(float(src["PRECTOTCORR"]) - r["value"]) < 1e-6)))
                how = "raw CSV row"
            elif r["agent"] == "web_table":
                ok = bool(r.get("facility_name")) and r["facility_name"] in raw_text(fp)
                how = "raw HTML"
            elif table == "advisories":
                text = page_text(fp, sha, r["page_number"] or 0)
                ev = re.sub(r"\[read:.*?\]", "", r["evidence_text"] or "")
                words = _WORD.findall(ev)
                hit = sum(1 for w in words if w in text)
                ok = bool(words) and hit / len(words) >= 0.5
                how = f"evidence words on page {hit}/{len(words)}"
            else:
                text = page_text(fp, sha, r["page_number"] or 0)
                ok = number_on_page(r["value"], text)
                how = f"value on page {r['page_number']}"
            out.append({"table": table, "agent": r["agent"], "method": r["extraction_method"],
                        "document": d.get("manifest_doc_id"), "page": r["page_number"],
                        "record_ref": r["record_ref"], "value": r["value"], "ok": ok, "how": how})
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(settings.DB_DIR / "snapshots" / "agri_v3.db"))
    args = ap.parse_args(argv)
    if not any(settings.RAW_DIR.glob("*/*")):
        raise SystemExit("the collected corpus is not in data/raw/ (it is a release asset): "
                         "run `bash scripts/fetch_assets.sh corpus` first")
    res = check(sqlite3.connect(args.db))
    by = defaultdict(lambda: [0, 0])
    for r in res:
        k = f"{r['agent']} / {r['table']} ({r['method']})"
        by[k][0] += r["ok"]
        by[k][1] += 1
    summary = {"db": settings.rel(args.db), "rows": len(res), "ok": sum(r["ok"] for r in res),
               "accuracy": round(sum(r["ok"] for r in res) / len(res), 4) if res else None,
               "by_agent": {k: {"ok": v[0], "n": v[1], "accuracy": round(v[0] / v[1], 4)}
                            for k, v in sorted(by.items())},
               "failures": [r for r in res if not r["ok"]][:50]}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "provenance_check.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    md = ["# Provenance check", "", f"Database `{summary['db']}`: **{summary['ok']}/{summary['rows']}** loaded "
          f"values found at their cited location ({summary['accuracy']:.3f}).", "",
          "| agent / table (method) | rows | found at cited location | accuracy |", "|---|---|---|---|"]
    for k, v in summary["by_agent"].items():
        md.append(f"| {k} | {v['n']} | {v['ok']} | {v['accuracy']:.3f} |")
    if summary["failures"]:
        md += ["", "## Not found", ""] + [f"- {r['agent']} {r['table']} {r['document']} p{r['page']} "
                                          f"{r['record_ref']} value {r['value']} ({r['how']})"
                                          for r in summary["failures"]]
    (RESULTS / "provenance_check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:20 + len(summary["by_agent"])]))
    return summary


if __name__ == "__main__":
    main()
