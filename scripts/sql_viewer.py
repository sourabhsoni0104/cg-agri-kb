"""Open the knowledge base in a SQL viewer in the browser (Datasette).

    .venv/bin/python -m scripts.sql_viewer                # agri.db (created from the v3 snapshot if missing)
    .venv/bin/python -m scripts.sql_viewer --db db/snapshots/agri_v3.db --port 8002

What you get at http://127.0.0.1:8001/agri :
  - every table, browsable and filterable (facets on district, source, confidence ...);
  - a SQL box that runs any read-only query you type;
  - the 19 catalogue queries (db/queries/*.sql) as forms, one box per parameter;
  - the ten benchmark questions as links with their parameters already filled in.

Datasette opens the database read-only for SQL typed in the browser, so nothing
can be changed from the viewer. Documents ingested with `python -m src.demo
ingest` while the viewer runs show up on the next page refresh.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import shutil
import subprocess
import sys
from urllib.parse import urlencode

from src import settings

QUERIES = settings.DB_DIR / "queries"
SNAPSHOT = settings.DB_DIR / "snapshots" / "agri_v3.db"
GATE = settings.ROOT / "evaluation" / "results" / "query_eval_v3.json"
EXAMPLES = {  # parameter values the benchmark questions use (evaluation/queries.yaml)
    "kms_year": "2024-25", "descending": "1", "start_date": "2024-06-01", "end_date": "2024-10-31",
    "from_year": "2023-24", "to_year": "2024-25", "district_code": "CG-MAH", "quantity_kind": "estimated",
    "rate": "2300", "year_a": "2023", "year_b": "2024", "commodity": "paddy", "doc": "",
}


def header(sql: str) -> str:
    lines = []
    for ln in sql.splitlines():
        if not ln.startswith("--"):
            break
        lines.append(ln[2:].strip())
    return " ".join(lines)


def metadata(db_name: str) -> dict:
    canned = {}
    for f in sorted(QUERIES.glob("q*.sql")):
        sql = f.read_text(encoding="utf-8")
        params = sorted(set(re.findall(r":([a-z_]+)", re.sub(r"--.*", "", sql))))
        desc = header(sql)
        if params:
            desc += "  Example: " + ", ".join(f"{p} = {EXAMPLES.get(p, '…')!r}" for p in params)
        canned[f.stem] = {"sql": sql, "title": f.stem.replace("_", " "), "description": desc}

    links = []
    if GATE.exists():
        for r in json.loads(GATE.read_text(encoding="utf-8"))["results"]:
            name = r["sql_file"].removesuffix(".sql")
            sql = canned.get(name, {}).get("sql", "")
            want = set(re.findall(r":([a-z_]+)", re.sub(r"--.*", "", sql)))
            p = {k: str(v) for k, v in (r.get("params") or {}).items() if k in want}
            p.update({k: EXAMPLES.get(k, "") for k in want if k not in p})
            url = f"/{db_name}/{name}" + (("?" + urlencode(p)) if p else "")
            tag = " (extra)" if r.get("extra") else ""
            links.append(f'<li><a href="{url}">{r["id"]}{tag}</a> [{r["type"]}] {html.escape(r["question"])}</li>')
    desc = ("<p>Chhattisgarh agricultural knowledge base. Every fact row carries its document, "
            "page, table row, evidence text, agent and run. Type SQL in the box below, open a table, or "
            "run a catalogue query.</p>"
            "<p><b>Benchmark questions</b> (parameters filled in):</p><ol>" + "".join(links) + "</ol>"
            "<p>Useful joins: facts → <code>location USING(location_id)</code>, "
            "<code>commodity USING(commodity_id)</code>, <code>document USING(document_id)</code>.</p>")
    return {
        "title": "CG-Agri KB (Chhattisgarh)",
        "license": "Research use; see README (Data, licences and privacy)",
        "databases": {db_name: {
            "description_html": desc,
            "queries": canned,
            "tables": {
                "procurement": {"facets": ["kms_year", "quantity_kind", "confidence", "agent"]},
                "storage": {"facets": ["capacity_unit", "agency_type", "confidence"]},
                "advisories": {"facets": ["issue_date", "advisory_type"]},
                "quarantine": {"facets": ["target_table", "agent"]},
                "location": {"facets": ["place_type"]},
            },
        }},
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(settings.DEFAULT_DB))
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    args = ap.parse_args(argv)

    db = pathlib.Path(args.db)
    if not db.exists():
        shutil.copyfile(SNAPSHOT, db)
        print(f"[{settings.rel(db)} created from {settings.rel(SNAPSHOT)}]")
    exe = pathlib.Path(sys.executable).with_name("datasette")
    if not exe.exists():
        print("installing Datasette into this environment (pip install -r requirements-viewer.txt) …")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r",
                        str(settings.ROOT / "requirements-viewer.txt")], check=True)
    meta = settings.ROOT / "runs" / "datasette_metadata.json"
    meta.parent.mkdir(exist_ok=True)
    meta.write_text(json.dumps(metadata(db.stem), indent=1, ensure_ascii=False), encoding="utf-8")
    cmd = [str(exe), "serve", str(db), "--metadata", str(meta), "--port", str(args.port),
           "--setting", "sql_time_limit_ms", "10000", "--setting", "max_returned_rows", "5000"]
    if not args.no_open:
        cmd.append("--open")
    print(f"SQL viewer on http://127.0.0.1:{args.port}/{db.stem}   (Ctrl+C to stop)")
    subprocess.run(cmd)


if __name__ == "__main__":
    main()
