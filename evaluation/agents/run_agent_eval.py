"""Agent and workflow evaluation.

    python -m evaluation.agents.run_agent_eval --label baseline
    python -m evaluation.agents.run_agent_eval --label adapted --adapter models/adapters/cg-agri-extract-v1
    python -m evaluation.agents.run_agent_eval --label rules --no-model
    python -m evaluation.agents.run_agent_eval --reuse-run <run_id> --db agri.db   # score an existing run

Runs the whole workflow on a fresh database (or scores an existing run),
then applies evaluators per case. Evaluators follow the Azure AI Foundry
agent evaluator menu where one applies, implemented deterministically
against checked references, plus agentevals trajectory matching and direct
value checks:

  task_completion        terminal status as expected, records found / expected
  tool_selection         router chose the expected agents and per page routes
  tool_input_accuracy    tool arguments: OCR rotation, OCR language per page,
                         Kruti Dev conversion on exactly the Kruti pages
  tool_call_success      tool results with status ok / tool calls
  tool_output_utilization candidates accounted for (accepted + quarantined) /
                         candidates produced: no tool output silently dropped
  task_adherence         zero-fact documents produce zero rows
  groundedness           loaded rows whose every number occurs in their evidence span
  trajectory_superset    agentevals: every reference tool call occurs in the run
  trajectory_order       reference tools occur in reference order
  value_accuracy         loaded values equal hand checked reference values

Results go to evaluation/results/agent_eval_<label>.{json,md}. With
LANGSMITH_API_KEY set, the cases are also uploaded as a LangSmith dataset and
scored as an experiment with the same evaluator functions.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sqlite3
from collections import defaultdict
from statistics import mean

import yaml

from src import settings
from src.agents.base import to_openai_trajectory

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = settings.ROOT / "evaluation" / "results"


# ------------------------------------------------------------------ gather

def gather(con: sqlite3.Connection, run_id: str, summary: dict, case: dict) -> dict:
    """Everything the evaluators need for one case, from the run's DB rows."""
    item = next((s for s in summary["items"] if s["item"] == case["item"]), None) or {}
    out = {"case": case["id"], "item": case["item"], "status": item.get("status"),
           "error": item.get("error"), "agents": item.get("agents", []), "summary": item,
           "steps": [], "facts": {}, "quarantined": 0, "document_id": None}
    doc = con.execute(
        """SELECT d.document_id, d.file_path FROM document d JOIN agent_step s ON s.document_id=d.document_id
           WHERE d.manifest_doc_id LIKE ? AND s.run_id=? ORDER BY d.document_id DESC LIMIT 1""",
        (case["item"] + "@%", run_id)).fetchone()
    if not doc:
        return out
    did = doc["document_id"]
    out["document_id"], out["file_path"] = did, doc["file_path"]
    out["sha8"] = con.execute("SELECT sha256 FROM document WHERE document_id=?", (did,)).fetchone()[0][:8]
    out["steps"] = [{"agent": r["agent"], "step_type": r["step_type"], "name": r["name"],
                     "decided_by": r["decided_by"], "payload": json.loads(r["payload_json"] or "null")}
                    for r in con.execute("SELECT * FROM agent_step WHERE run_id=? AND document_id=? ORDER BY seq",
                                         (run_id, did))]
    for t in ("procurement", "prices", "storage", "advisories", "weather_observation"):
        rows = [dict(r) for r in con.execute(
            f"SELECT f.*, l.district_code FROM {t} f JOIN location l USING(location_id) "
            f"WHERE f.document_id=? AND f.extraction_run_id=?", (did, run_id))]
        if rows:
            out["facts"][t] = rows
    out["quarantined"] = con.execute("SELECT COUNT(*) FROM quarantine WHERE document_id=? AND extraction_run_id=?",
                                     (did, run_id)).fetchone()[0]
    return out


# ------------------------------------------------------------------ evaluators
# Each takes (outputs, reference) and returns {"key", "score", "comment"} or None
# when it does not apply to the case. Scores are in [0, 1].

def _r(key, score, comment=""):
    return {"key": key, "score": round(float(score), 4), "comment": comment}


def ev_task_completion(o, ref):
    ok = o["status"] == ref["expected_status"]
    if ref.get("expected_error_contains"):
        ok = ok and ref["expected_error_contains"] in (o.get("error") or "")
    return _r("task_completion", ok, f"status={o['status']} expected={ref['expected_status']}")


def ev_record_coverage(o, ref):
    n = ref.get("expected_record_count")
    if not n:
        return None
    rows = sum(len(v) for v in o["facts"].values())
    # A record skipped as an identical duplicate of one already in the
    # database (overlapping weather requests) is present, not missing.
    dup = int((o.get("summary") or {}).get("duplicates") or 0)
    return _r("record_coverage", min((rows + dup) / n, 1.0),
              f"loaded {rows} of {n} expected, {dup} already present as identical duplicates; "
              f"quarantined {o['quarantined']}")


def ev_tool_selection(o, ref):
    if "expected_agents" not in ref:
        return None
    agents_ok = set(o["agents"]) == set(ref["expected_agents"])
    route = next((s["payload"] for s in o["steps"] if s["agent"] == "router" and s["name"] == "route"), None)
    exp = ref.get("expected_pages")
    if not exp or not route:
        return _r("tool_selection", agents_ok, f"agents={o['agents']}")
    got = {"document": set(route.get("document_pages") or []), "ocr": set(route.get("ocr_pages") or [])}
    allp = got["document"] | got["ocr"]
    correct = 0
    for p in allp:
        want = next((a for a, pages in exp.items() if pages == "all" or p in pages), None)
        correct += want is not None and p in got[want]
    score = correct / len(allp) if allp else float(agents_ok)
    return _r("tool_selection", score * agents_ok,
              f"agents={o['agents']} pages correctly routed {correct}/{len(allp)}")


def ev_tool_input_accuracy(o, ref):
    checks, notes = [], []
    # A tool result follows its call; the page number is on the call.
    ocr_calls, page = {}, None
    for s in o["steps"]:
        if s["name"] != "ocr.page":
            continue
        if s["step_type"] == "tool_call":
            page = (s.get("payload") or {}).get("page")
        elif s["step_type"] == "tool_result" and page is not None:
            ocr_calls[page] = s.get("payload") or {}
    for page, rot in (ref.get("expected_rotation") or {}).items():
        got = (ocr_calls.get(int(page)) or {}).get("rotation")
        checks.append(got == rot)
        notes.append(f"p{page} rotation {got} (want {rot})")
    if ref.get("expected_english_pages"):
        eng = set(ref["expected_english_pages"])
        for page, res in ocr_calls.items():
            want = "eng" if page in eng else "hin+eng"
            checks.append(res.get("lang") == want)
        wrong = [p for p, r in ocr_calls.items() if r.get("lang") != ("eng" if p in eng else "hin+eng")]
        notes.append(f"OCR language wrong on pages {wrong}")
    if "expected_kruti_pages" in ref:
        got = {s["payload"].get("page") for s in o["steps"]
               if s["step_type"] == "tool_call" and s["name"] == "legacy_font.krutidev_to_unicode"}
        want = set(ref["expected_kruti_pages"])
        checks.append(got == want)
        notes.append(f"Kruti conversion on {sorted(got)} (want {sorted(want)})")
    if not checks:
        return None
    return _r("tool_input_accuracy", sum(checks) / len(checks), "; ".join(notes))


def ev_tool_call_success(o, ref):
    res = [s for s in o["steps"] if s["step_type"] == "tool_result"]
    if not res:
        return None
    ok = sum(1 for s in res if (s.get("payload") or {}).get("status") == "ok")
    return _r("tool_call_success", ok / len(res), f"{ok}/{len(res)} tool calls ok")


def ev_tool_output_utilization(o, ref):
    cands = sum((s["payload"] or {}).get("count", 0) for s in o["steps"]
                if s["step_type"] == "output" and s["name"] == "candidates")
    v = next((s["payload"] for s in o["steps"] if s["name"] == "validate"), None)
    if not v or not cands:
        return None
    acc = v["accepted"] + v["quarantined"]
    return _r("tool_output_utilization", acc / cands, f"{acc} of {cands} candidates accounted for")


def ev_task_adherence(o, ref):
    if ref.get("expected_record_count") != 0:
        return None
    rows = sum(len(v) for v in o["facts"].values())
    return _r("task_adherence", rows == 0, f"{rows} rows from a document with no in scope facts")


_NUMCOLS = ["quantity_value", "declared_rate", "centre_count", "capacity_value", "price_modal",
            "price_min", "price_max"]


def ev_groundedness(o, ref):
    rows = [r for t, rs in o["facts"].items() if t != "weather_observation" for r in rs]
    if not rows:
        return None
    ok = 0
    for r in rows:
        ev = (r.get("evidence_text") or "").replace(",", "")
        nums = [r[c] for c in _NUMCOLS if r.get(c) is not None]
        good = all(re.search(rf"(?<![\d.]){re.escape(_fmt(n))}(?![\d])", ev) for n in nums)
        ok += good
    return _r("groundedness", ok / len(rows), f"{ok}/{len(rows)} rows: every number found in its evidence span")


def _fmt(n) -> str:
    return str(int(n)) if float(n) == int(float(n)) else str(n)


def _ref_messages(names):
    return [{"role": "assistant", "content": "",
             "tool_calls": [{"function": {"name": n, "arguments": "{}"}}]} for n in names]


def ev_trajectory_superset(o, ref):
    if not ref.get("reference_trajectory") or not o["steps"]:
        return None
    from agentevals.trajectory.match import create_trajectory_match_evaluator
    ev = create_trajectory_match_evaluator(trajectory_match_mode="superset", tool_args_match_mode="ignore")
    actual = to_openai_trajectory(o["steps"])
    res = ev(outputs=actual, reference_outputs=_ref_messages(ref["reference_trajectory"]))
    used = {s["name"] for s in o["steps"] if s["step_type"] == "tool_call"}
    missing = [t for t in ref["reference_trajectory"] if t not in used]
    return _r("trajectory_superset", bool(res["score"]), f"missing tools: {missing}" if missing else "all reference tools called")


def ev_trajectory_order(o, ref):
    if not ref.get("reference_trajectory") or not o["steps"]:
        return None
    seq = [s["name"] for s in o["steps"] if s["step_type"] == "tool_call"]
    it = iter(seq)
    ordered = all(any(x == t for x in it) for t in ref["reference_trajectory"])
    return _r("trajectory_order", ordered, "reference tools in order" if ordered else f"order differs: {seq[:12]}")


def ev_table_prf(o, ref):
    """District-wise table extraction as field level P / R / F1: a loaded
    (district, value) is a true positive when it equals the reference;
    precision over loaded rows, recall over reference rows."""
    ests = (ref.get("procurement_checks") or {}).get("estimates") or []
    if not ests:
        return None
    procs = o["facts"].get("procurement", [])
    tp = loaded = ref_n = 0
    parts = []
    for e in (ests if isinstance(ests, list) else [ests]):
        got = {r["district_code"]: r["quantity_value"] for r in procs
               if r["quantity_kind"] == "estimated" and r["kms_year"] == str(e["kms_year"])
               and r["district_code"] != "CG-ALL"}
        ok = sum(got.get(c) == v for c, v in e["values"].items())
        tp, loaded, ref_n = tp + ok, loaded + len(got), ref_n + len(e["values"])
        s = sum(v for v in got.values() if v is not None)
        parts.append(f"{e['kms_year']}: {ok}/{len(e['values'])} correct, {len(got)} loaded, "
                     f"loaded sum {s:,.0f} vs printed {e.get('printed_total', 0):,}")
    p = tp / loaded if loaded else 0.0
    r = tp / ref_n if ref_n else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return _r("table_f1", f1, f"precision {p:.3f}, recall {r:.3f}; " + "; ".join(parts))


def ev_value_accuracy(o, ref):
    hits, total, notes = 0, 0, []
    vc = ref.get("value_checks")
    if vc and o["facts"].get("storage"):
        # Align by table row, not by load order: a quarantined row must not
        # shift every later comparison.
        rows_idx, r = [], vc.get("first_row", 0)
        while len(rows_idx) < len(vc["values"]):
            if r not in vc.get("skip_rows", []):
                rows_idx.append(r)
            r += 1
        by_row = {x["row_index"]: x for x in o["facts"]["storage"] if x.get("page_number") == vc["page"]}
        loaded_checked = correct = 0
        for ri, want in zip(rows_idx, vc["values"]):
            total += 1
            got = by_row.get(ri)
            if got is not None:
                loaded_checked += 1
                ok = got[vc["field"]] is not None and float(got[vc["field"]]) == float(want)
                correct += ok
        hits += correct
        notes.append(f"page {vc['page']} {vc['field']}: {correct}/{len(vc['values'])} reference values "
                     f"loaded correctly; {correct}/{loaded_checked} of loaded rows correct "
                     f"(value precision {correct / loaded_checked if loaded_checked else 0:.2f})")
    pc = ref.get("procurement_checks") or {}
    procs = o["facts"].get("procurement", [])
    ests = pc.get("estimates") or []
    for e in (ests if isinstance(ests, list) else [ests]):
        got = {r["district_code"]: r["quantity_value"] for r in procs
               if r["quantity_kind"] == "estimated" and r["kms_year"] == str(e["kms_year"])
               and r["district_code"] != "CG-ALL"}
        h = t = 0
        for code, want in e["values"].items():
            if code in e.get("ambiguous", []):
                continue
            t += 1
            h += got.get(code) == want
        hits, total = hits + h, total + t
        notes.append(f"appendix estimates {e['kms_year']}: {h}/{t} correct, "
                     f"{len(got)} district rows loaded")
    for rc in pc.get("rates") or []:
        total += 1
        match = [r for r in procs if r["declared_rate_per_quintal"] == rc["declared_rate_per_quintal"]
                 and r["kms_year"] == str(rc["kms_year"])
                 and (rc.get("variety") is None or r.get("variety") == rc["variety"])]
        hits += bool(match)
        notes.append(f"rate {rc.get('variety') or rc.get('commodity')} {rc['declared_rate_per_quintal']}: {'found' if match else 'missing'}")
    if ref.get("expected_advisory_issue_date") and o["facts"].get("advisories"):
        adv = o["facts"]["advisories"]
        good = sum(r["issue_date"] == str(ref["expected_advisory_issue_date"]) for r in adv)
        hits, total = hits + good, total + len(adv)
        notes.append(f"advisory issue_date {good}/{len(adv)}")
    if ref.get("raw_value_check") and o["facts"].get("weather_observation"):
        import csv
        raw = {}
        with open(settings.ROOT / o["file_path"], encoding="utf-8") as fh:
            for i, row in enumerate(csv.DictReader(fh)):
                raw[f"row:{i}"] = row
        h = t = 0
        for r in o["facts"]["weather_observation"]:
            src = raw.get(r["record_ref"])
            t += 1
            h += src is not None and all(
                (src[k] == "" and r[c] is None) or (src[k] != "" and r[c] is not None and abs(float(src[k]) - r[c]) < 1e-6)
                for k, c in (("PRECTOTCORR", "precipitation_mm"), ("T2M_MAX", "temp_max_c"),
                             ("T2M_MIN", "temp_min_c"), ("RH2M", "rel_humidity_pct")))
        hits, total = hits + h, total + t
        notes.append(f"weather rows equal to the API CSV: {h}/{t}")
    if not total:
        return None
    return _r("value_accuracy", hits / total, "; ".join(notes))


def ev_grand_total(o, ref):
    gt = ref.get("expected_grand_total")
    if not gt:
        return None
    s = sum(r["capacity_value"] or 0 for r in o["facts"].get("storage", []))
    return _r("grand_total_recovered", min(s / gt, gt / s) if s else 0.0,
              f"sum of loaded capacities {int(s)} vs stated grand total {gt}")


EVALUATORS = [ev_task_completion, ev_record_coverage, ev_tool_selection, ev_tool_input_accuracy,
              ev_tool_call_success, ev_tool_output_utilization, ev_task_adherence, ev_groundedness,
              ev_trajectory_superset, ev_trajectory_order, ev_value_accuracy, ev_table_prf, ev_grand_total]


# ------------------------------------------------------------------ run

def resolve_reference(o, ref) -> dict:
    """A live source keeps references per collected issue (keyed by sha256
    prefix); merge the block for the issue this run actually collected."""
    if "issues" not in ref:
        return ref
    block = ref["issues"].get(o.get("sha8") or "")
    merged = {k: v for k, v in ref.items() if k != "issues"}
    if block:
        merged.update(block)
    else:
        merged["unreferenced_issue"] = o.get("sha8")
    return merged


def score_case(o, ref) -> dict:
    ref = resolve_reference(o, ref)
    scores = {r["key"]: r for r in (ev(o, ref) for ev in EVALUATORS) if r}
    if ref.get("unreferenced_issue"):
        scores["reference"] = _r("reference", 0, f"no checked reference for issue {ref['unreferenced_issue']}")
    return scores


def to_markdown(label: str, summary: dict, results: list[dict]) -> str:
    keys = [ev.__name__[3:] for ev in EVALUATORS]
    keys = [k for k in ["task_completion", "record_coverage", "tool_selection", "tool_input_accuracy",
                        "tool_call_success", "tool_output_utilization", "task_adherence", "groundedness",
                        "trajectory_superset", "trajectory_order", "value_accuracy", "table_f1", "grand_total_recovered"]]
    lines = [f"# Agent evaluation: {label}", "",
             f"Run `{summary['run_id']}`, model `{summary.get('model')}`, "
             f"{summary['inputs_completed_automatically']}/{summary['inputs_attempted']} inputs completed "
             f"without manual intervention, {summary['seconds']} s.", "",
             "| case | agent group | " + " | ".join(keys) + " |",
             "|---|---|" + "---|" * len(keys)]
    for r in results:
        cells = [(f"{r['scores'][k]['score']:.2f}" if k in r["scores"] else "–") for k in keys]
        lines.append(f"| {r['case']} | {r['agent_group']} | " + " | ".join(cells) + " |")
    lines += ["", "## By agent group (mean of applicable evaluators)", ""]
    for g, vals in group_means(results).items():
        lines.append(f"- **{g}**: " + ", ".join(f"{k} {v:.2f}" for k, v in vals.items()))
    lines += ["", "## Whole workflow", ""]
    for k, v in workflow_means(results).items():
        lines.append(f"- {k}: {v:.3f}")
    lines += ["", "## Evaluator comments", ""]
    for r in results:
        lines.append(f"**{r['case']}** ({r['status']})")
        for k, s in r["scores"].items():
            if s["comment"]:
                lines.append(f"- {k}: {s['comment']}")
        lines.append("")
    return "\n".join(lines)


def group_means(results):
    g = defaultdict(lambda: defaultdict(list))
    for r in results:
        for k, s in r["scores"].items():
            g[r["agent_group"]][k].append(s["score"])
    return {grp: {k: mean(v) for k, v in ks.items()} for grp, ks in g.items()}


def workflow_means(results):
    agg = defaultdict(list)
    for r in results:
        for k, s in r["scores"].items():
            agg[k].append(s["score"])
    return {k: mean(v) for k, v in agg.items()}


def upload_langsmith(label: str, cases: list[dict], outputs: dict, results: list[dict]) -> str | None:
    if not os.environ.get("LANGSMITH_API_KEY"):
        return None
    from langsmith import Client, evaluate
    client = Client()
    name = "cg-agri-v2-agent-cases"
    if not client.has_dataset(dataset_name=name):
        ds = client.create_dataset(name, description="Chhattisgarh: one case per fetch plan item, checked references")
        client.create_examples(dataset_id=ds.id, examples=[
            {"inputs": {"item": c["item"], "case": c["id"]}, "outputs": c} for c in cases])
    lite = {k: {kk: vv for kk, vv in v.items() if kk != "facts"} | {"facts": v["facts"]} for k, v in outputs.items()}

    def target(inputs):
        return lite[inputs["case"]]

    def wrap(fn):
        def _ev(inputs, outputs, reference_outputs):
            r = fn(outputs, reference_outputs)
            return r or {"key": fn.__name__[3:], "score": None, "comment": "not applicable"}
        _ev.__name__ = fn.__name__
        return _ev

    res = evaluate(target, data=name, evaluators=[wrap(f) for f in EVALUATORS],
                   experiment_prefix=f"v2-{label}", max_concurrency=1)
    return getattr(res, "experiment_name", None)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--adapter", default=None)
    ap.add_argument("--no-model", action="store_true")
    ap.add_argument("--db", default=None)
    ap.add_argument("--reuse-run", default=None)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args(argv)
    cases = yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))["cases"]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    db = args.db or str(settings.ROOT / f"eval_{args.label}.db")

    if args.reuse_run:
        summary = json.loads((settings.RUNS_DIR / f"{args.reuse_run}.json").read_text())
    else:
        from src.orchestration.run import main as run_main
        argv2 = ["--db", db, "--reset-db", "--force", "--trigger", "eval", "--only", *[c["item"] for c in cases]]
        if args.adapter:
            argv2 += ["--adapter", args.adapter]
        if args.no_model:
            argv2 += ["--no-model"]
        summary = run_main(argv2)

    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    outputs, results = {}, []
    for c in cases:
        o = gather(con, summary["run_id"], summary, c)
        outputs[c["id"]] = o
        results.append({"case": c["id"], "item": c["item"], "agent_group": c["agent_group"],
                        "status": o["status"], "scores": score_case(o, c)})
    report = {"label": label_of(args), "run_id": summary["run_id"], "model": summary.get("model"),
              "adapter": summary.get("adapter"),
              "automation": {"inputs_attempted": summary["inputs_attempted"],
                             "inputs_completed_automatically": summary["inputs_completed_automatically"],
                             "manual_items": summary["manual_items"]},
              "cases": results, "by_agent_group": group_means(results),
              "workflow": workflow_means(results), "test_case_count": len(cases)}
    exp = upload_langsmith(args.label, cases, outputs, results)
    report["langsmith_experiment"] = exp
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"agent_eval_{args.label}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    (RESULTS / f"agent_eval_{args.label}.md").write_text(to_markdown(args.label, summary, results))
    print(to_markdown(args.label, summary, results).split("## Evaluator comments")[0])
    if exp:
        print(f"LangSmith experiment: {exp}")
    return report


def label_of(args):
    return args.label


if __name__ == "__main__":
    main()
