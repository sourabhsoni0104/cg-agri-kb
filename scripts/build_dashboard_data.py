"""Collect every v2 metric into one JSON for the dashboard.

    python -m scripts.build_dashboard_data

Reads only result files written by the evaluation scripts (no number is
typed here): evaluation/results/{baseline,adapted,adapted_v2}.json,
agent_eval_*.json, challenge_experiments.json, runs/*.json, the snapshot DB
and data/manifest.csv. Writes evaluation/results/dashboard_data.json.
"""

from __future__ import annotations

import csv
import json
import sqlite3

from src import settings

R = settings.ROOT / "evaluation" / "results"


def _load(name):
    p = R / name
    return json.loads(p.read_text()) if p.exists() else None


def model_block(name):
    r = _load(f"{name}.json")
    if not r:
        return None
    keep = ("field_accuracy", "precision", "recall", "f1", "numeric_accuracy", "item_exact_match",
            "record_recall", "negative_hallucination_rate")
    return {"label": name, "adapter": r["run"].get("adapter_path"),
            "model": {k: r["model_view"].get(k) for k in keep} | {"schema_validity": r.get("schema_validity")},
            "loaded": {k: r["validated_view"].get(k) for k in keep} if "validated_view" in r else None,
            "by_type": {t: {"f1": v["f1"], "field_accuracy": v["field_accuracy"]}
                        for t, v in r["model_view"].get("by_record_type", {}).items()},
            "items": len(r["model_view"]["per_item"])}


def main() -> None:
    out = {"models": [m for m in (model_block(n) for n in ("baseline", "adapted", "adapted_v2")) if m]}
    out["workflow"] = {}
    for lab in ("baseline", "adapted", "adapted_v2"):
        a = _load(f"agent_eval_{lab}.json")
        if a:
            out["workflow"][lab] = {"run_id": a["run_id"], "workflow": a["workflow"],
                                    "by_agent_group": a["by_agent_group"],
                                    "automation": a["automation"],
                                    "cases": [{"case": c["case"], "group": c["agent_group"], "status": c["status"],
                                               "scores": {k: v["score"] for k, v in c["scores"].items()},
                                               "comments": {k: v["comment"] for k, v in c["scores"].items()}}
                                              for c in a["cases"]]}
    out["experiments"] = _load("challenge_experiments.json")
    db = settings.DB_DIR / "snapshots" / "agri_v2.db"
    if db.exists():
        con = sqlite3.connect(db)
        out["database"] = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                           for t in ("procurement", "prices", "storage", "advisories", "weather_observation",
                                     "quarantine", "document", "agent_step", "extraction_run")}
        out["quarantine_reasons"] = [
            {"reason": r[0], "n": r[1]} for r in con.execute(
                "SELECT substr(failure_reason,1,instr(failure_reason||':',':')-1), COUNT(*) FROM quarantine "
                "GROUP BY 1 ORDER BY 2 DESC LIMIT 8")]
        out["estimates_2024_25"] = [
            {"district": r[0], "t": r[1]} for r in con.execute(
                "SELECT l.district_name, p.quantity_mt FROM procurement p JOIN location l USING(location_id) "
                "WHERE p.quantity_kind='estimated' AND p.kms_year='2024-25' AND l.district_code<>'CG-ALL' "
                "ORDER BY p.quantity_mt DESC")]
        out["msp"] = [{"kms": r[0], "commodity": r[1], "variety": r[2], "msp": r[3]} for r in con.execute(
            "SELECT p.kms_year, c.commodity_name, COALESCE(p.variety,'-'), p.declared_rate_per_quintal "
            "FROM procurement p JOIN commodity c USING(commodity_id) WHERE p.quantity_kind='policy' "
            "ORDER BY p.kms_year, c.commodity_name, p.variety")]
    with open(settings.MANIFEST_CSV, encoding="utf-8") as fh:
        man = list(csv.DictReader(fh))
    out["corpus"] = {"artifacts": len(man), "sources": sorted({m["source_id"] for m in man}),
                     "pages": sum(int(m["pages"]) for m in man if m["pages"].isdigit())}
    u = R / "unseen_test.md"
    out["unseen_report"] = u.read_text(encoding="utf-8") if u.exists() else None
    (R / "dashboard_data.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    print(f"wrote {R / 'dashboard_data.json'}: models={len(out['models'])}, workflow={list(out['workflow'])}")


if __name__ == "__main__":
    main()
