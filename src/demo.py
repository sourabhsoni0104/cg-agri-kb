"""Command line: ingest a document, show what reached the
database, and run any question or SQL against it.

    python -m src.demo ingest path/to/their.pdf        # process it, then show what was loaded
    python -m src.demo show [latest | <doc_id prefix>] # what one document produced (rows, quarantine, routing)
    python -m src.demo ask "Which district had the largest paddy estimate in KMS 2024-25?"
    python -m src.demo sql "SELECT district_name, quantity_mt FROM procurement JOIN location USING(location_id) LIMIT 5"
    python -m src.demo schema                          # tables and columns, for writing SQL live
    python -m src.demo docs                            # documents in the database
    python -m src.demo shell                           # interactive: questions, SQL, .show, .ingest

The demo database is `agri.db` (AGRI_DB in .env). On first use it is created
as a copy of the v3 snapshot (db/snapshots/agri_v3.db), so an
ingested document lands next to everything already collected and the
snapshot itself is never modified. `--fresh` starts from an empty schema.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sqlite3
import sys
import textwrap

from src import settings

SNAPSHOT = settings.DB_DIR / "snapshots" / "agri_v3.db"
ADAPTER = settings.ROOT / "models" / "adapters" / "cg-agri-extract-v1"
FACTS = ("procurement", "storage", "advisories", "prices", "weather_observation")


def demo_db(path: str, fresh: bool = False) -> str:
    p = pathlib.Path(path)
    if fresh and p.exists():
        p.unlink()
    if not p.exists() and not fresh and SNAPSHOT.exists():
        shutil.copyfile(SNAPSHOT, p)
        print(f"[demo database {settings.rel(p)} created from {settings.rel(SNAPSHOT)}]")
    return str(p)


def table(rows: list[dict], cols: list[str] | None = None, width: int = 160, max_rows: int = 40) -> None:
    if not rows:
        print("   (no rows)")
        return
    cols = cols or list(rows[0].keys())
    cells = [[("" if r.get(c) is None else str(r.get(c))).replace("\n", " ") for c in cols] for r in rows[:max_rows]]
    w = [min(max(len(c), *(len(x[i]) for x in cells)), 42) for i, c in enumerate(cols)]
    line = "   " + "  ".join(c[:w[i]].ljust(w[i]) for i, c in enumerate(cols))
    print(line[:width])
    print("   " + "  ".join("-" * w[i] for i in range(len(cols)))[:width])
    for x in cells:
        print(("   " + "  ".join(x[i][:w[i]].ljust(w[i]) for i in range(len(cols))))[:width])
    if len(rows) > max_rows:
        print(f"   … {len(rows) - max_rows} more rows")


def find_document(con, ref: str):
    con.row_factory = sqlite3.Row
    if ref in ("", "latest"):
        return con.execute("SELECT * FROM document ORDER BY document_id DESC LIMIT 1").fetchone()
    return con.execute("SELECT * FROM document WHERE manifest_doc_id LIKE ? OR document_name LIKE ? "
                       "ORDER BY document_id DESC LIMIT 1", (ref + "%", f"%{ref}%")).fetchone()


def show(db: str, ref: str = "latest", rows: int = 40) -> None:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    d = find_document(con, ref)
    if d is None:
        print(f"no document matches {ref!r}; `python -m src.demo docs` lists them")
        return
    did = d["document_id"]
    run = con.execute("SELECT run_id FROM agent_step WHERE document_id=? ORDER BY step_id DESC LIMIT 1",
                      (did,)).fetchone()
    run = run[0] if run else None
    print(f"\nDOCUMENT   {d['document_name']}")
    print(f"           {d['manifest_doc_id']}  pages={d['page_count']}  routed={d['routed_modality']}  "
          f"language={d['language']}  sha256={d['sha256'][:12]}")
    route = con.execute("SELECT payload_json FROM agent_step WHERE document_id=? AND run_id=? AND name='route'",
                        (did, run)).fetchone()
    if route:
        r = json.loads(route[0])
        print(f"ROUTING    agents={r.get('agents')}  text pages={r.get('document_pages')}  "
              f"OCR pages={r.get('ocr_pages')}")
        print(f"           {r.get('reason', '')}")
    special = con.execute("""SELECT name, COUNT(*) n FROM agent_step WHERE document_id=? AND run_id=? AND name IN
            ('merge_table_engines','resolve_by_column_total','infer_unit_by_reconciliation','district_by_elimination',
             'column_total_check','second_opinion_applied','escalate_to_ocr','reuse_header_from_previous_page')
            GROUP BY name""", (did, run)).fetchall()
    if special:
        print("DECISIONS  " + ", ".join(f"{s['name']} x{s['n']}" for s in special))
    total = 0
    for t in FACTS:
        n = con.execute(f"SELECT COUNT(*) FROM {t} WHERE document_id=?", (did,)).fetchone()[0]
        total += n
    print(f"\nLOADED     {total} rows")
    con2 = sqlite3.connect(db)
    con2.row_factory = sqlite3.Row
    sql = (settings.DB_DIR / "queries" / "q15_document_extract.sql").read_text()
    out = [dict(r) for r in con2.execute(sql, {"doc": d["manifest_doc_id"]}).fetchall()]
    if out:
        table(out, ["fact", "page_number", "row_index", "district_name", "item", "period", "value", "unit",
                    "kind", "confidence", "evidence"], max_rows=rows)
    wx = con.execute("SELECT COUNT(*) FROM weather_observation WHERE document_id=?", (did,)).fetchone()[0]
    if wx:
        print(f"   + {wx} weather rows")
    q = [dict(r) for r in con.execute(
        "SELECT page_number, failure_reason, payload_json FROM quarantine WHERE document_id=? ORDER BY page_number",
        (did,)).fetchall()]
    print(f"\nQUARANTINE {len(q)} rows (rejected by the validator, with the reason)")
    for r in q[:15]:
        f = json.loads(r["payload_json"]).get("fields", {})
        brief = {k: v for k, v in f.items() if v not in (None, "", [])}
        print(f"   p{r['page_number']}  {r['failure_reason'][:70]:70s} {json.dumps(brief, ensure_ascii=False)[:90]}")
    if len(q) > 15:
        print(f"   … {len(q) - 15} more")


def ingest(path: str, db: str, model: bool = True, adapter: str | None = None) -> None:
    from src.orchestration.run import main as run_main
    argv = ["--file", path, "--db", db, "--trigger", "demo", "--force"]
    if model:
        import importlib.util
        if importlib.util.find_spec("mlx_lm") is None:
            print("[mlx-lm is not installed (it needs Apple Silicon): ingesting without the language model; "
                  "tables, text layers and APIs are read as usual, prose facts are skipped]")
            model = False
    if not model:
        argv.append("--no-model")
    elif (adapter or ADAPTER) and pathlib.Path(adapter or ADAPTER).exists():
        argv += ["--adapter", str(adapter or ADAPTER)]
    summary = run_main(argv)
    item = summary["items"][0] if summary["items"] else {}
    print(f"\nSTATUS     {item.get('status')}  agents={item.get('agents')}  inserted={item.get('inserted')}  "
          f"quarantined={item.get('quarantined')}  model calls={item.get('model_calls')}  {item.get('seconds')} s")
    if item.get("error"):
        print(f"ERROR      {item['error']}")
    con = sqlite3.connect(db)
    did = con.execute("SELECT manifest_doc_id FROM document ORDER BY document_id DESC LIMIT 1").fetchone()
    show(db, did[0] if did else "latest")


def ask(question: str, db: str, use_model: bool) -> None:
    from src.query.agent import ask as qa
    model = None
    if use_model:
        from src.llm.model import ExtractionModel
        model = ExtractionModel(None, None)
    a = qa(question, db, model)
    print(f"\nQ  {question}")
    print(f"   -> {a.intent} ({a.kind}, decided by {a.decided_by})  {a.sql_file or ''}  "
          f"{ {k: v for k, v in a.params.items() if k != 'sql'} }")
    if a.params.get("sql"):
        print("   SQL: " + a.params["sql"])
    print("A  " + "\n   ".join(textwrap.wrap(a.text, 150)))
    if a.rows:
        table(a.rows, max_rows=20)
    for s in a.sources[:5]:
        print(f"   source: {s['document']}, page {s['page']}")


def run_sql(sql: str, db: str) -> None:
    from src.query.text2sql import clean_sql, readonly
    q = clean_sql(sql)
    if q is None:
        print("only a single SELECT / WITH statement is run here (the connection is read-only)")
        return
    try:
        rows = [dict(r) for r in readonly(db).execute(q).fetchmany(200)]
    except sqlite3.Error as e:
        print(f"SQL error: {e}")
        return
    table(rows, max_rows=60)
    print(f"   ({len(rows)} rows)")


def schema(db: str) -> None:
    con = sqlite3.connect(db)
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        cols = [c[1] for c in con.execute(f"PRAGMA table_info({t})")]
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"{t} ({n} rows)")
        print("   " + "\n   ".join(textwrap.wrap(", ".join(cols), 140)))


def docs(db: str) -> None:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        """SELECT d.document_id AS id, d.manifest_doc_id, d.page_count AS pages, d.routed_modality AS modality,
                  (SELECT COUNT(*) FROM procurement p WHERE p.document_id=d.document_id) +
                  (SELECT COUNT(*) FROM storage s WHERE s.document_id=d.document_id) +
                  (SELECT COUNT(*) FROM advisories a WHERE a.document_id=d.document_id) +
                  (SELECT COUNT(*) FROM weather_observation w WHERE w.document_id=d.document_id) AS rows_loaded,
                  (SELECT COUNT(*) FROM quarantine q WHERE q.document_id=d.document_id) AS quarantined
           FROM document d ORDER BY d.document_id""")]
    table(rows)


def shell(db: str, use_model: bool) -> None:
    print("Questions in English or Hindi, SQL (SELECT …), or commands: .show [doc], .ingest <file>, "
          ".docs, .schema, .quit")
    while True:
        try:
            line = input("agri> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        if line in (".quit", ".exit", "quit", "exit"):
            return
        if line.startswith(".show"):
            show(db, line[5:].strip() or "latest")
        elif line.startswith(".ingest"):
            ingest(line[7:].strip().strip('"'), db, use_model)
        elif line == ".docs":
            docs(db)
        elif line == ".schema":
            schema(db)
        elif line.lower().startswith(("select", "with")):
            run_sql(line, db)
        else:
            ask(line, db, use_model)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["ingest", "show", "ask", "sql", "schema", "docs", "shell"])
    ap.add_argument("arg", nargs="?", default="")
    ap.add_argument("--db", default=str(settings.DEFAULT_DB))
    ap.add_argument("--fresh", action="store_true", help="start the demo database from an empty schema")
    ap.add_argument("--no-model", action="store_true", help="ingest without the language model")
    ap.add_argument("--adapter", default=None)
    ap.add_argument("--model", action="store_true",
                    help="ask: let the model write SQL when no catalogue query matches")
    args = ap.parse_args(argv)
    db = demo_db(args.db, args.fresh)
    if args.command == "ingest":
        if not args.arg:
            ap.error("ingest needs a file path")
        ingest(args.arg, db, not args.no_model, args.adapter)
    elif args.command == "show":
        show(db, args.arg or "latest")
    elif args.command == "ask":
        ask(args.arg, db, args.model)
    elif args.command == "sql":
        run_sql(args.arg, db)
    elif args.command == "schema":
        schema(db)
    elif args.command == "docs":
        docs(db)
    else:
        shell(db, args.model)


if __name__ == "__main__":
    main(sys.argv[1:])
