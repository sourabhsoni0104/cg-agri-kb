"""Unseen document test: download, run cold with --file, write a verification sheet.

    python -m scripts.unseen_test [--adapter models/adapters/cg-agri-extract-v1]

1. Downloads every document in config/unseen_docs.yaml (polite, cached by URL).
2. Runs the full workflow on them as ad hoc files, on a fresh database.
3. Writes evaluation/results/unseen_test.md: per document the router's
   decision, agents, model calls, time, every loaded row with its page and
   evidence (to be ticked against the page image), quarantined rows by
   reason, and recall against the facts listed under `expected`.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import time

import requests
import yaml

from src import settings

CFG = settings.CONFIG_DIR / "unseen_docs.yaml"
DL = settings.DATA_DIR / "unseen"
OUT = settings.ROOT / "evaluation" / "results" / "unseen_test.md"
DB = settings.ROOT / "unseen.db"


def download(docs: list[dict]) -> list[pathlib.Path]:
    DL.mkdir(parents=True, exist_ok=True)
    paths = []
    for d in docs:
        p = DL / f"{d['id']}.pdf"
        if not p.exists():
            r = requests.get(d["url"], timeout=120, headers={"User-Agent": settings.USER_AGENT})
            r.raise_for_status()
            p.write_bytes(r.content)
            time.sleep(3)
        paths.append(p)
    return paths


def facts(con, doc_id: int) -> list[dict]:
    out = []
    for t in ("procurement", "storage", "advisories", "prices", "weather_observation"):
        has_c = t in ("procurement", "advisories", "prices")
        sql = (f"SELECT f.*, l.district_code, {'c.commodity_key' if has_c else 'NULL AS commodity_key'} "
               f"FROM {t} f JOIN location l USING(location_id) "
               + ("LEFT JOIN commodity c ON c.commodity_id = f.commodity_id " if has_c else "")
               + "WHERE f.document_id=?")
        out += [dict(r, table=t) for r in con.execute(sql, (doc_id,))]
    return out


def matches(row: dict, exp: dict) -> bool:
    if row["table"] != exp["record_type"]:
        return False
    for k, v in exp.items():
        if k == "record_type":
            continue
        got = row.get("commodity_key") if k == "commodity" else row.get(k)
        if str(got) != str(v) and not (isinstance(got, float) and float(v) == got):
            return False
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default=None)
    ap.add_argument("--reuse-run", default=None, help="rebuild the report from an existing run")
    args = ap.parse_args()
    docs = yaml.safe_load(CFG.read_text(encoding="utf-8"))["documents"]
    paths = download(docs)
    if args.reuse_run:
        summary = json.loads((settings.RUNS_DIR / f"{args.reuse_run}.json").read_text())
    else:
        from src.orchestration.run import main as run_main
        argv = ["--db", str(DB), "--reset-db", "--force", "--trigger", "unseen", "--file", *map(str, paths)]
        if args.adapter:
            argv += ["--adapter", args.adapter]
        summary = run_main(argv)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    lines = ["# Unseen document test", "",
             f"Run `{summary['run_id']}`, model `{summary['model']}`, {summary['seconds']} s total. "
             "Documents never seen by the pipeline, the eval set or the training set "
             "(`config/unseen_docs.yaml`). Every loaded row below is to be ticked against the page image.", ""]
    total_exp = found_exp = 0
    for d, p, item in zip(docs, paths, summary["items"]):
        did = con.execute("""SELECT d.document_id FROM document d WHERE d.manifest_doc_id = ?""",
                          (item["item"],)).fetchone()
        rows = facts(con, did[0]) if did else []
        route = con.execute("""SELECT payload_json FROM agent_step WHERE document_id=? AND name='route'""",
                            (did[0],)).fetchone() if did else None
        q = con.execute("""SELECT failure_reason, COUNT(*) n FROM quarantine WHERE document_id=?
                           GROUP BY substr(failure_reason,1,40) ORDER BY n DESC""",
                        (did[0],)).fetchall() if did else []
        exp = d.get("expected") or []
        hit = [e for e in exp if any(matches(r, e) for r in rows)]
        total_exp += len(exp)
        found_exp += len(hit)
        r = json.loads(route[0]) if route else {}
        lines += [f"## {d['title']}", "",
                  f"- Language: {d['language']}; status **{item['status']}**; agents {item['agents']}; "
                  f"model calls {item['model_calls']}; OCR pages {item['ocr_pages']}; {item['seconds']} s",
                  f"- Router: {r.get('reason', '')}",
                  f"- Rows loaded **{len(rows)}**, quarantined {item['quarantined']}"
                  + (f"; expected facts found **{len(hit)}/{len(exp)}**" if exp else ""), ""]
        if rows:
            lines += ["| ✓ | table | page | district | commodity | kms / date | value | unit | evidence |",
                      "|---|---|---|---|---|---|---|---|---|"]
            for x in rows[:40]:
                val = next((x[k] for k in ("declared_rate", "quantity_value", "centre_count",
                                            "capacity_value", "price_modal") if x.get(k) is not None), "")
                unit = x.get("declared_rate_unit") or x.get("quantity_unit") or x.get("capacity_unit") or ""
                when = x.get("kms_year") or x.get("issue_date") or x.get("observation_date") or ""
                ev = (x.get("evidence_text") or x.get("summary_text") or "").replace("\n", " ").replace("|", "/")[:90]
                lines.append(f"| ☐ | {x['table']} | {x.get('page_number')} | {x['district_code']} | "
                             f"{x.get('commodity_key') or ''} | {when} | {val} | {unit} | {ev} |")
            lines.append("")
        if q:
            lines += ["Quarantined by reason: " + "; ".join(f"{a[:40]} ×{n}" for a, n in q), ""]
    if total_exp:
        lines += [f"**Expected in-scope facts found: {found_exp}/{total_exp}**", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
