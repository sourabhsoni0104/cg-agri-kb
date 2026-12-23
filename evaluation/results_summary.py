"""Results in one place: every number the documentation and figures
quote, assembled from the result files and the evaluated database.

    python -m evaluation.results_summary [--label v3_adapted]

Inputs:  evaluation/results/agent_eval_<label>.json (workflow evaluation),
         eval_<label>.db (the database that run wrote),
         evaluation/results/{baseline,adapted,adapted_v2}.json (model harness),
         evaluation/results/provenance_check.json, query_eval_v3.json,
         db/snapshots/agri_v2.db (v2 snapshot, for before/after).
Output:  evaluation/results/results_summary.json and .md
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter

import yaml

from src import settings

RES = settings.ROOT / "evaluation" / "results"
CASES = settings.ROOT / "evaluation" / "agents" / "cases.yaml"
RATES = {("2023-24", "paddy", "common"): 2183, ("2023-24", "paddy", "grade_a"): 2203,
         ("2023-24", "maize", None): 2090, ("2024-25", "paddy", "common"): 2300,
         ("2024-25", "paddy", "grade_a"): 2320}


def prf(tp, loaded, ref):
    p = tp / loaded if loaded else 0.0
    r = tp / ref if ref else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)


def estimates(con, year):
    return {r[0]: r[1] for r in con.execute(
        """SELECT l.district_code, pr.quantity_value FROM procurement pr JOIN location l USING(location_id)
           JOIN commodity c USING(commodity_id) WHERE pr.quantity_kind='estimated' AND pr.kms_year=?
           AND c.commodity_key='paddy' AND l.district_code<>'CG-ALL'""", (year,))}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="v3_adapted")
    args = ap.parse_args(argv)
    ev = json.loads((RES / f"agent_eval_{args.label}.json").read_text())
    con = sqlite3.connect(settings.ROOT / f"eval_{args.label}.db")
    p2 = sqlite3.connect(settings.DB_DIR / "snapshots" / "agri_v2.db")
    prov = json.loads((RES / "provenance_check.json").read_text())["by_agent"]
    qe = json.loads((RES / "query_eval_v3.json").read_text())["summary"]
    harness = {k: json.loads((RES / f"{k}.json").read_text()) for k in ("baseline", "adapted", "adapted_v2")}
    cases = {c["id"]: c for c in yaml.safe_load(CASES.read_text(encoding="utf-8"))["cases"]}
    by_case = {c["case"]: c for c in ev["cases"]}

    def sc(case, key):
        s = by_case.get(case, {}).get("scores", {}).get(key)
        return s["score"] if s else None

    def prov_acc(key):
        v = prov.get(key)
        return v["accuracy"] if v else None

    rows = []
    # 1. OCR agent, district tables (both appendices)
    tp = loaded = ref = 0
    tables = []
    for cid in ("kms2324", "kms2425"):
        e = cases[cid]["procurement_checks"]["estimates"][0]
        got, old = estimates(con, e["kms_year"]), estimates(p2, e["kms_year"])
        ok = sum(got.get(c) == v for c, v in e["values"].items())
        tp, loaded, ref = tp + ok, loaded + len(got), ref + len(e["values"])
        tables.append({"table": f"KMS {e['kms_year']} appendix 3 (pages {e['pages'][0]}-{e['pages'][1]})",
                       "n": len(e["values"]), "v2_loaded": len(old),
                       "v2_correct": sum(old.get(c) == v for c, v in e["values"].items()),
                       "v3_loaded": len(got), "v3_correct": ok,
                       "sum_loaded": sum(got.values()), "printed_total": e["printed_total"]})
    p, r, f = prf(tp, loaded, ref)
    rows.append({"agent": "OCR: scanned Hindi district tables", "n": ref, "precision": p, "recall": r, "f1": f,
                 "provenance": prov_acc("ocr / procurement (rule)"),
                 "tool_selection": sc("kms2425", "tool_selection"),
                 "task_completion": min(sc("kms2425", "task_completion") or 0, sc("kms2324", "task_completion") or 0)})
    # 2. OCR agent, godown table page 1
    c = by_case.get("godown", {}).get("scores", {}).get("value_accuracy", {}).get("comment", "")
    m = re.search(r"(\d+)/(\d+) reference values loaded correctly; (\d+)/(\d+) of loaded rows", c)
    if m:
        ok, n, ok2, ld = map(int, m.groups())
        p, r, f = prf(ok, ld, n)
        rows.append({"agent": "OCR: scanned Hindi godown list (p. 1)", "n": n, "precision": p, "recall": r,
                     "f1": f, "provenance": prov_acc("ocr / storage (rule)"),
                     "tool_selection": sc("godown", "tool_selection"),
                     "task_completion": sc("godown", "task_completion")})
    # 3. OCR + model: support prices from policy prose
    pol = con.execute("""SELECT pr.kms_year, c.commodity_key, pr.variety, pr.declared_rate_per_quintal
                         FROM procurement pr JOIN commodity c USING(commodity_id)
                         WHERE pr.quantity_kind='policy' AND pr.declared_rate_per_quintal IS NOT NULL""").fetchall()
    ok = sum(1 for y, cm, v, rate in pol if RATES.get((y, cm, v if cm != "maize" else None)) == rate)
    p, r, f = prf(ok, len(pol), len(RATES))
    rows.append({"agent": "OCR + LLM: MSP in policy prose", "n": len(RATES), "precision": p, "recall": r, "f1": f,
                 "provenance": prov_acc("ocr / procurement (model)"),
                 "tool_selection": sc("kms2324", "tool_selection"),
                 "task_completion": sc("kms2324", "task_completion")})
    # 4. Document + model: advisories (held-out spans, adapter v1)
    adv = harness["adapted"]["model_view"]["by_record_type"]["advisories"] \
        if "by_record_type" in harness["adapted"]["model_view"] else harness["adapted"]["model_view"]["by_type"]["advisories"]
    rows.append({"agent": "Document + LLM: advisories (held-out spans)", "n": adv["records"],
                 "precision": round(adv["precision"], 3), "recall": round(adv["recall"], 3),
                 "f1": round(adv["f1"], 3), "provenance": prov_acc("document / advisories (model)"),
                 "tool_selection": sc("imd", "tool_selection"), "task_completion": sc("imd", "task_completion")})
    # 5. Web table
    n_html = cases["cgswc"]["expected_record_count"]
    placed = con.execute("""SELECT COUNT(*) FROM storage s JOIN source so USING(source_id)
                            WHERE so.source_key='cgswc'""").fetchone()[0]
    p, r, f = prf(placed, placed, n_html)
    rows.append({"agent": "Web table: CGSWC branches (HTML)", "n": n_html, "precision": p, "recall": r, "f1": f,
                 "provenance": prov_acc("web_table / storage (rule)"),
                 "tool_selection": sc("cgswc", "tool_selection"), "task_completion": sc("cgswc", "task_completion")})
    # 6. Structured data
    wx_cases = [k for k in by_case if k.startswith("nasa")]
    n_wx = sum(cases[k]["expected_record_count"] for k in wx_cases)
    va = [sc(k, "value_accuracy") for k in wx_cases if sc(k, "value_accuracy") is not None]
    cov = [sc(k, "record_coverage") for k in wx_cases if sc(k, "record_coverage") is not None]
    n_unique = con.execute("SELECT COUNT(*) FROM weather_observation").fetchone()[0]
    rows.append({"agent": "Structured data: NASA POWER API", "n": n_unique, "n_requested": n_wx,
                 "precision": round(min(va), 3) if va else None, "recall": round(min(cov), 3) if cov else None,
                 "f1": round(2 * min(va) * min(cov) / (min(va) + min(cov)), 3) if va and cov else None,
                 "provenance": prov_acc("structured_data / weather_observation (api)"),
                 "tool_selection": min(sc(k, "tool_selection") for k in wx_cases),
                 "task_completion": min(sc(k, "task_completion") for k in wx_cases)})
    keys = ["precision", "recall", "f1", "provenance", "tool_selection", "task_completion"]
    macro = {k: round(sum(r[k] for r in rows if r[k] is not None) / sum(1 for r in rows if r[k] is not None), 3)
             for k in keys}

    # Errors by type, from the evaluated database
    q = Counter()
    for (reason,) in con.execute("SELECT failure_reason FROM quarantine"):
        first = reason.split(";")[0].split(":")[0]
        q[first] += 1
    steps = con.execute("""SELECT name, payload_json FROM agent_step WHERE name IN
                           ('merge_table_engines','resolve_by_column_total','district_by_elimination',
                            'infer_unit_by_reconciliation','column_total_check','second_opinion_applied')""").fetchall()
    eng = Counter()
    for name, pj in steps:
        pl = json.loads(pj or "{}")
        if name == "merge_table_engines":
            for k in ("agree", "disagree", "surya_only", "tesseract_only", "aligned_by_row",
                      "surya_unplaced", "tesseract_unplaced", "district_from_surya"):
                eng[k] += pl.get(k, 0)
        elif name == "resolve_by_column_total":
            eng["resolved_by_column_total"] += pl.get("cells", 0)
        elif name == "district_by_elimination":
            eng["district_by_elimination"] += 1
        elif name == "column_total_check":
            eng["column_total_ok" if pl.get("ok") else "column_total_failed"] += 1
    rows_loaded = sum(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("procurement", "storage", "advisories", "prices", "weather_observation"))
    out = {
        "label": args.label, "run_id": ev["run_id"], "model": ev["model"],
        "per_agent": rows, "macro_average": macro,
        "workflow": ev["workflow"], "automation": ev["automation"],
        "appendix_tables": tables,
        "model_harness": {k: {"f1": round(v["model_view"]["f1"], 3),
                              "numeric_accuracy": round(v["model_view"]["numeric_accuracy"], 3),
                              "record_recall": round(v["model_view"]["record_recall"], 3),
                              "precision_loaded": round(v["validated_view"]["precision"], 3),
                              "f1_loaded": round(v["validated_view"]["f1"], 3),
                              "negative_hallucination": v["model_view"]["negative_hallucination_rate"],
                              "schema_validity": v["model_view"]["schema_validity"]}
                          for k, v in harness.items()},
        "query_eval": qe,
        "provenance": json.loads((RES / "provenance_check.json").read_text())["accuracy"],
        "rows_loaded": rows_loaded, "quarantined": sum(q.values()), "quarantine_by_reason": dict(q.most_common()),
        "table_engines": dict(eng),
    }
    (RES / "results_summary.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    md = [f"# v3 summary ({args.label})", "", f"Run `{ev['run_id']}`, {ev['model']}.", "",
          "| Agent | n | P | R | F1 | Provenance | Tool sel. | Task compl. |", "|---|---|---|---|---|---|---|---|"]
    fmt = lambda x: "–" if x is None else f"{x:.2f}"
    for r in rows:
        md.append(f"| {r['agent']} | {r['n']} | " + " | ".join(fmt(r[k]) for k in keys) + " |")
    md.append("| **Macro-average** | | " + " | ".join(f"**{fmt(macro[k])}**" for k in keys) + " |")
    md += ["", "## Appendix tables, v2 vs v3", ""] + [
        f"- {t['table']}: v2 {t['v2_correct']}/{t['n']} correct ({t['v2_loaded']} loaded); "
        f"v3 {t['v3_correct']}/{t['n']} ({t['v3_loaded']} loaded); loaded sum "
        f"{t['sum_loaded']:,.0f} vs printed {t['printed_total']:,}" for t in tables]
    md += ["", f"Rows loaded {rows_loaded}, quarantined {sum(q.values())}: {dict(q.most_common())}",
           f"Table engines: {dict(eng)}", f"Automation: {ev['automation']}",
           f"Query evaluation: {qe['correct']}/{qe['queries']}", f"Provenance accuracy: {out['provenance']}"]
    (RES / "results_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
