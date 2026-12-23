"""Print one artifact's trace.

    python -m scripts.demo_trace cgmfp_godown_list_2025_26 [--db agri.db] [--run <run_id>] [--rows 3]

Source input -> agent decision -> tool invocation -> tool result ->
extracted output, with who decided each step (rule / model / human), then a
few loaded rows with their provenance and the quarantined rows with reasons.
"""

from __future__ import annotations

import argparse
import json
import sqlite3

from src import settings

ICON = {"decision": "DECIDE", "tool_call": "CALL  ", "tool_result": "RESULT", "output": "OUTPUT",
        "error": "ERROR ", "retry": "RETRY "}


def short(p, n=150) -> str:
    s = json.dumps(p, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("item")
    ap.add_argument("--db", default=str(settings.DEFAULT_DB))
    ap.add_argument("--run", default=None)
    ap.add_argument("--rows", type=int, default=3)
    ap.add_argument("--max-steps", type=int, default=60)
    ap.add_argument("--out", default=None, help="write the trace here instead of stdout")
    args = ap.parse_args()
    if args.out:
        import contextlib
        with open(args.out, "w", encoding="utf-8") as fh, contextlib.redirect_stdout(fh):
            _main(args)
        return
    _main(args)


def _main(args) -> None:
    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row
    run = args.run or con.execute(
        """SELECT s.run_id FROM agent_step s JOIN document d ON d.document_id=s.document_id
           WHERE d.manifest_doc_id LIKE ? ORDER BY s.step_id DESC LIMIT 1""", (args.item + "@%",)).fetchone()[0]
    doc = con.execute("""SELECT d.*, s.source_key, s.source_name FROM document d JOIN source s USING(source_id)
                         JOIN agent_step a ON a.document_id = d.document_id
                         WHERE d.manifest_doc_id LIKE ? AND a.run_id = ? LIMIT 1""",
                      (args.item + "@%", run)).fetchone()
    r = con.execute("SELECT * FROM extraction_run WHERE run_id=?", (run,)).fetchone()
    print(f"SOURCE INPUT  {doc['source_name']} ({doc['source_key']})")
    print(f"              {doc['document_name']}")
    print(f"              {doc['document_url']}  pages={doc['page_count']}  sha256={doc['sha256'][:12]}")
    print(f"RUN           {run}  model={r['model_name']}  adapter={r['adapter_path']}\n")
    steps = con.execute("SELECT * FROM agent_step WHERE run_id=? AND document_id=? ORDER BY seq",
                        (run, doc["document_id"])).fetchall()
    shown = 0
    for s in steps:
        if shown >= args.max_steps:
            print(f"   … {len(steps) - shown} more steps (agent_step table)")
            break
        who = f"[{s['decided_by']}]" if s["decided_by"] else ""
        dur = f" {s['duration_ms']}ms" if s["duration_ms"] else ""
        print(f"{ICON.get(s['step_type'], s['step_type']):6s} {s['agent']:15s} {s['name']:34s} {who:8s}"
              f"{short(json.loads(s['payload_json'] or 'null'))}{dur}")
        shown += 1
    print()
    for t in ("procurement", "storage", "advisories", "prices", "weather_observation"):
        rows = con.execute(f"SELECT * FROM {t} WHERE document_id=? AND extraction_run_id=? LIMIT ?",
                           (doc["document_id"], run, args.rows)).fetchall()
        n = con.execute(f"SELECT COUNT(*) FROM {t} WHERE document_id=? AND extraction_run_id=?",
                        (doc["document_id"], run)).fetchone()[0]
        if not n:
            continue
        print(f"OUTPUT  {t}: {n} rows. First {len(rows)}:")
        for row in rows:
            d = {k: row[k] for k in row.keys() if row[k] is not None and k not in ("extraction_run_id",)}
            print("   ", short(d, 400))
    q = con.execute("SELECT failure_reason, payload_json, page_number FROM quarantine WHERE document_id=? "
                    "AND extraction_run_id=? LIMIT ?", (doc["document_id"], run, args.rows)).fetchall()
    nq = con.execute("SELECT COUNT(*) FROM quarantine WHERE document_id=? AND extraction_run_id=?",
                     (doc["document_id"], run)).fetchone()[0]
    if nq:
        print(f"\nQUARANTINE  {nq} rows. First {len(q)}:")
        for row in q:
            print(f"    p{row['page_number']} {row['failure_reason'][:80]}  {short(json.loads(row['payload_json']).get('fields'), 200)}")


if __name__ == "__main__":
    main()
