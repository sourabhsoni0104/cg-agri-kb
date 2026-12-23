"""Write the dashboard's datasets (JSON row files) from the v2 result files.

    python -m scripts.dashboard_datasets OUT_DIR

Every row is read from evaluation/results/*, the snapshot DB or unseen.db;
nothing is typed in. Reference values for "rows correct" on the unseen
documents come from config/unseen_docs.yaml and evaluation/agents/cases.yaml
(the milling policy repeats FCS appendix 3, whose references are there).
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

import yaml

from src import settings

R = settings.ROOT / "evaluation" / "results"


def load(n):
    return json.loads((R / n).read_text())


def main(out: pathlib.Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ae = load("agent_eval_adapted.json")
    wf = ae["workflow"]
    snap = sqlite3.connect(settings.DB_DIR / "snapshots" / "agri_v2.db")
    rows = sum(snap.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
               for t in ("procurement", "prices", "storage", "advisories", "weather_observation"))
    quar = snap.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
    auto = ae["automation"]
    kpis = [
        {"metric": "automation", "display": f"{auto['inputs_completed_automatically']} of {auto['inputs_attempted']}",
         "value": auto["inputs_completed_automatically"] / auto["inputs_attempted"],
         "detail": "manual: Agmarknet CAPTCHA, data.gov.in key"},
        {"metric": "task_completion", "display": f"{wf['task_completion']:.2f}", "value": wf["task_completion"],
         "detail": "every artifact reached its expected status"},
        {"metric": "tool_selection", "display": f"{wf['tool_selection']:.2f}", "value": wf["tool_selection"],
         "detail": "router: agents and per page routes"},
        {"metric": "value_accuracy", "display": f"{wf['value_accuracy']:.3f}", "value": wf["value_accuracy"],
         "detail": "loaded values vs page-image references"},
        {"metric": "groundedness", "display": f"{wf['groundedness']:.3f}", "value": wf["groundedness"],
         "detail": "rows whose numbers occur in their evidence"},
        {"metric": "rows_loaded", "display": f"{rows:,}", "value": rows,
         "detail": f"{quar} quarantined with a reason"},
    ]
    m = {x["label"]: x for x in (load(f"{n}.json") | {"label": n} for n in ("baseline", "adapted", "adapted_v2"))
         if True}
    def mv(n):
        return load(f"{n}.json")["model_view"]
    names = {"baseline": "Baseline (prompt only)", "adapted": "QLoRA adapter v1", "adapted_v2": "QLoRA adapter v2"}
    metrics = [("f1", "Field F1"), ("precision", "Precision"), ("recall", "Recall"),
               ("numeric_accuracy", "Numeric acc."), ("negative_hallucination_rate", "Negatives invented")]
    models = [{"model": names[n], "metric": lbl, "value": mv(n)[k]} for n in names for k, lbl in metrics]
    best = max(names, key=lambda n: mv(n)["f1"])
    kpis.append({"metric": "takeaway", "display": "", "value": None,
                 "detail": (f"The workflow finished {auto['inputs_completed_automatically']} of "
                            f"{auto['inputs_attempted']} inputs on its own with task completion "
                            f"{wf['task_completion']:.2f} and value accuracy {wf['value_accuracy']:.3f}; "
                            f"the {names[best].split(' (')[0]} lifts field F1 from {mv('baseline')['f1']:.2f} "
                            f"to {mv(best)['f1']:.2f} on the held out set.")})
    cases = [{"case": c["case"], "group": c["agent_group"], "status": c["status"],
              **{k: c["scores"].get(k, {}).get("score") for k in
                 ("task_completion", "tool_selection", "tool_input_accuracy", "tool_call_success",
                  "groundedness", "trajectory_superset", "record_coverage", "value_accuracy")}}
             for c in ae["cases"]]
    ex = load("challenge_experiments.json")
    e4, e5, e9 = ex["E4_table_digits"], ex["E5_prose_digits"], ex.get("E9_surya", {})
    ocr = [
        {"reference": "49 table cells", "method": "Tesseract hin (as shipped)", "correct": e4["hin_eng_psm6_exact"], "total": e4["cells"]},
        {"reference": "49 table cells", "method": "Our pipeline (Tesseract + digit recipe)", "correct": e4["digit_recipe_exact"], "total": e4["cells"]},
        {"reference": "16 prose values", "method": "Tesseract hin (as shipped)", "correct": e5["page_read_only"], "total": e5["checks"]},
        {"reference": "16 prose values", "method": "Our pipeline (Tesseract + digit recipe)", "correct": e5["with_reread"], "total": e5["checks"]},
    ]
    if e9:
        ocr += [{"reference": "49 table cells", "method": "Surya 0.17 (transformer OCR)", "correct": e9["table_cells_exact"], "total": e9["table_cells"]},
                {"reference": "16 prose values", "method": "Surya 0.17 (transformer OCR)", "correct": e9["prose_values_found"], "total": e9["prose_values"]}]
    # Unseen documents
    cfg = yaml.safe_load((settings.CONFIG_DIR / "unseen_docs.yaml").read_text(encoding="utf-8"))["documents"]
    appendix = yaml.safe_load((settings.ROOT / "evaluation" / "agents" / "cases.yaml").read_text())["cases"]
    est = next(c for c in appendix if c["id"] == "kms2425")["procurement_checks"]["estimates"]
    un = sqlite3.connect(settings.ROOT / "unseen.db")
    un.row_factory = sqlite3.Row
    run = un.execute("SELECT run_id FROM extraction_run ORDER BY started_at DESC LIMIT 1").fetchone()[0]
    summ = json.loads((settings.RUNS_DIR / f"{run}.json").read_text())
    forms = {"des_msp_kharif_2026_27": "scanned table", "fcs_custom_milling_2024_25": "scanned prose + appendix",
             "imd_raipur_press_2026_10_25": "text, broken Unicode", "cgmfp_herbals_distribution_policy": "scanned (negative)"}
    unseen = []
    for d, item in zip(cfg, summ["items"]):
        did = un.execute("SELECT document_id FROM document WHERE manifest_doc_id=?", (item["item"],)).fetchone()
        prows = [dict(r) for r in un.execute(
            "SELECT p.*, l.district_code, c.commodity_key FROM procurement p JOIN location l USING(location_id) "
            "JOIN commodity c USING(commodity_id) WHERE p.document_id=?", (did[0],))] if did else []
        other = sum(un.execute(f"SELECT COUNT(*) FROM {t} WHERE document_id=?", (did[0],)).fetchone()[0]
                    for t in ("storage", "advisories", "prices")) if did else 0
        correct = 0
        for r in prows:
            if any(str(e.get("kms_year")) == r["kms_year"] and e.get("declared_rate_per_quintal") == r["declared_rate_per_quintal"]
                   and e.get("commodity") == r["commodity_key"] for e in d.get("expected") or []):
                correct += 1
            elif r["quantity_kind"] == "estimated" and r["kms_year"] == str(est["kms_year"]) \
                    and r["district_code"] not in est.get("ambiguous", []) \
                    and est["values"].get(r["district_code"]) == r["quantity_value"]:
                correct += 1
        unseen.append({"document": d["title"].split(" (")[0][:60], "language": d["language"],
                       "form": forms.get(d["id"], ""), "status": item["status"],
                       "rows_loaded": len(prows) + other, "rows_correct": correct,
                       "quarantined": item["quarantined"], "seconds": round(item["seconds"])})
    estimates = [{"district": r[0], "tonnes": r[1]} for r in snap.execute(
        "SELECT l.district_name, p.quantity_value FROM procurement p JOIN location l USING(location_id) "
        "WHERE p.quantity_kind='estimated' AND p.kms_year='2024-25' AND l.district_code<>'CG-ALL' "
        "ORDER BY p.quantity_value DESC")]
    msp = [{"kms": r[0], "commodity": r[1], "variety": r[2], "msp": r[3], "source": r[4]} for r in snap.execute(
        "SELECT p.kms_year, c.commodity_name, COALESCE(p.variety,'-'), p.declared_rate_per_quintal, s.source_key "
        "FROM procurement p JOIN commodity c USING(commodity_id) JOIN source s USING(source_id) "
        "WHERE p.quantity_kind='policy' GROUP BY 1,2,3 ORDER BY 1,2,3")]
    msp += [{"kms": r[0], "commodity": r[1], "variety": r[2], "msp": r[3], "source": "DES notification (unseen run)"}
            for r in un.execute(
                "SELECT p.kms_year, c.commodity_name, COALESCE(p.variety,'-'), p.declared_rate_per_quintal "
                "FROM procurement p JOIN commodity c USING(commodity_id) WHERE p.quantity_kind='policy' "
                "AND p.kms_year='2026-27' GROUP BY 1,2,3 ORDER BY 1,2,3")]
    quarantine = [{"reason": r[0], "rows": r[1]} for r in snap.execute(
        "SELECT substr(failure_reason,1,instr(failure_reason||':',':')-1), COUNT(*) FROM quarantine "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 7")]
    for name, data in (("kpis", kpis), ("workflow_cases", cases), ("models", models), ("ocr_experiments", ocr),
                       ("unseen", unseen), ("estimates", estimates), ("msp", msp), ("quarantine", quarantine)):
        (out / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
        print(f"{name}: {len(data)} rows")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
