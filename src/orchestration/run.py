"""Run the pipeline: every fetch plan item, or ad hoc files, through the graph.

    python -m src.orchestration.run                       # whole fetch plan
    python -m src.orchestration.run --only cgmfp_godown_list_2025_26
    python -m src.orchestration.run --file unseen.pdf     # any new document
    python -m src.orchestration.run --adapter models/adapters/cg-agri-extract-v1
    python -m src.orchestration.run --no-model            # deterministic agents only

Execution starts from the fetch plan (or --file), one graph invocation per
artifact, sequentially: the bottleneck is the single local model and
Tesseract, both already parallel internally, and sequential runs keep the
politeness interval per host trivially correct.

Processing is complete when every artifact has reached a terminal status
(loaded, no_records, already_loaded, manual_pending, blocked, unroutable,
failed). The run summary written to runs/<run_id>.json is the automation
report's raw data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from datetime import date

from src import settings
from src.agents.collector import CollectorAgent, read_manifest, write_manifest
from src.kb import store
from src.orchestration.graph import build_graph

TERMINAL_OK = {"loaded", "no_records", "already_loaded"}


def adhoc_item(path: str, source_id: str) -> tuple[dict, dict]:
    src = settings.ROOT / path if not os.path.isabs(path) else __import__("pathlib").Path(path)
    body = src.read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    dest = settings.RAW_DIR / source_id / f"adhoc_{sha[:8]}{src.suffix.lower()}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(src, dest)
    from src.agents.collector import _page_count, load_registry
    reg = load_registry()[source_id]
    row = {"doc_id": f"adhoc_{src.stem[:40]}@{sha[:8]}", "file": str(dest.relative_to(settings.ROOT)),
           "source_id": source_id, "url": f"file://{src.name}", "collected_on": date.today().isoformat(),
           "modality": reg["modality"], "language": "", "licence": reg["licence"], "commodities": "",
           "pages": _page_count(dest), "sha256": sha, "notes": "supplied at run time", "title": src.name}
    m = read_manifest()
    m[row["doc_id"]] = row
    write_manifest(m)
    return {"id": row["doc_id"], "source_id": source_id, "kind": "adhoc"}, row


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", help="fetch plan item ids")
    ap.add_argument("--file", nargs="*", help="ad hoc files to process")
    ap.add_argument("--source-id", default="adhoc_upload")
    ap.add_argument("--adapter", default=None, help="LoRA adapter path (omit for baseline)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--no-model", action="store_true", help="skip model calls (deterministic only)")
    ap.add_argument("--db", default=str(settings.DEFAULT_DB))
    ap.add_argument("--reset-db", action="store_true")
    ap.add_argument("--force", action="store_true", help="re-extract unchanged artifacts")
    ap.add_argument("--trigger", default="cli")
    args = ap.parse_args(argv)

    con = store.init_db(args.db, reset=args.reset_db)
    model = None
    if not args.no_model:
        from src.llm.model import ExtractionModel
        model = ExtractionModel(args.model, args.adapter)
    run_id = store.start_run(con, args.trigger, model.model_name if model else None,
                             args.adapter)
    collector = CollectorAgent()
    graph = build_graph(con, run_id, model, collector, force=args.force)

    if args.file:
        jobs = [adhoc_item(f, args.source_id) for f in args.file]
    else:
        jobs = [(it, None) for it in collector.plan["items"] if not args.only or it["id"] in args.only]

    print(f"run {run_id}  model={model.label if model else 'none'}  items={len(jobs)}")
    summary_items = []
    t_run = time.perf_counter()
    for item, row in jobs:
        t0 = time.perf_counter()
        state = {"item": item}
        if row:
            state["manifest_row"] = row
        cfg = {"run_name": f"artifact:{item['id']}", "tags": ["v2", args.trigger],
               "metadata": {"run_id": run_id, "source_id": item["source_id"],
                            "adapter": args.adapter}}
        out = graph.invoke(state, config=cfg)
        res = out.get("result") or {}
        steps = out.get("trace") or []
        item_summary = {
            "item": item["id"], "source_id": item["source_id"], "status": out.get("status"),
            "error": out.get("error"), "manual": bool(out.get("manual")),
            "routed_modality": (out.get("route") or {}).get("modality"),
            "agents": out.get("agents_run") or [],
            "candidates": len(out.get("candidates") or []),
            "inserted": res.get("inserted", {}), "duplicates": res.get("duplicates", 0),
            "conflicts": res.get("conflicts", 0), "quarantined": res.get("quarantined", 0),
            "subtotal_mismatches": len((out.get("validation") or {}).get("subtotal_mismatches", [])),
            "model_calls": sum(1 for s in steps if s["step_type"] == "tool_call"
                               and s["name"].startswith("model.")),
            "ocr_pages": sum(1 for s in steps if s["step_type"] == "tool_call" and s["name"] == "ocr.page"),
            "ocr_cache_hits": sum(1 for s in steps if s["step_type"] == "tool_result"
                                  and s["name"] == "ocr.page" and s["payload"].get("cached")),
            "retries": sum(1 for s in steps if s["step_type"] == "retry"),
            "escalations": sum(1 for s in steps if s["name"] == "escalate_to_ocr"),
            "seconds": round(time.perf_counter() - t0, 1),
            "timings": out.get("timings") or [],
        }
        summary_items.append(item_summary)
        print(f"  {item_summary['status'] or '?':15s} {item['id'][:42]:42s} "
              f"agents={','.join(item_summary['agents']) or '-':22s} "
              f"rows={sum(item_summary['inserted'].values()):4d} q={item_summary['quarantined']:3d} "
              f"llm={item_summary['model_calls']:3d} {item_summary['seconds']:6.1f}s")

    attempted = [s for s in summary_items if s["status"] != "already_loaded"]
    completed_auto = [s for s in attempted if s["status"] in TERMINAL_OK and not s["manual"]]
    manual = [s for s in summary_items if s["manual"]]
    store.finish_run(con, run_id, attempted=len(attempted), completed=len(completed_auto),
                     manual_interventions=sum(1 for s in manual if s["status"] in TERMINAL_OK),
                     status="completed")
    summary = {"run_id": run_id, "model": model.label if model else None,
               "adapter": args.adapter, "seconds": round(time.perf_counter() - t_run, 1),
               "inputs_attempted": len(attempted), "inputs_completed_automatically": len(completed_auto),
               "manual_items": [s["item"] for s in manual], "items": summary_items}
    settings.RUNS_DIR.mkdir(exist_ok=True)
    (settings.RUNS_DIR / f"{run_id}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"completed automatically: {len(completed_auto)}/{len(attempted)}   "
          f"summary: runs/{run_id}.json")
    return summary


if __name__ == "__main__":
    main()
