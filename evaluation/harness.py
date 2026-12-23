"""One evaluation harness, two configurations.

Baseline and adapted runs execute identical code on the identical held out
set. The only difference is the adapter named in the config file. Two
parallel evaluation trees were deliberately rejected: they drift, and then
the reported gap between the models is partly the harness rather than the
adapter.

Each eval item is a real span from the corpus (data/eval/ground_truth.yaml)
read through the pipeline's own text path; it may hold zero, one or several
records. Two views are scored:

  model     the model's parsed output, before any pipeline check
  pipeline  after the grounding and contract checks the agents apply

Usage:
    python -m evaluation.harness --config evaluation/configs/baseline.yaml
    python -m evaluation.harness --config evaluation/configs/adapted.yaml
    python -m evaluation.metrics evaluation/results/baseline.json evaluation/results/adapted.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
from datetime import datetime, timezone

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from evaluation.metrics import MultiSchemaExtractionEvaluator  # noqa: E402
from evaluation.record_matching import COMPARATORS, align  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
TRAIN_DIR = ROOT / "data" / "processed"
EVAL_DIR = ROOT / "data" / "eval"
NGRAM = 13


def load_eval_set(path: pathlib.Path):
    """Load the held out set and fingerprint it.

    The fingerprint is written into the results file so that a reviewer can
    confirm both runs saw the same data. If the two result files carry
    different fingerprints the comparison is void.
    """
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return records, digest


def _ngrams(text: str, n: int = NGRAM) -> set[str]:
    # Whitespace words: \w splits Devanagari at every vowel sign, which would
    # turn 13 "tokens" into three or four real words.
    toks = [t.strip(".,;:|()-–—\"'") for t in text.split()]
    toks = [t for t in toks if t]
    return {" ".join(toks[i:i + n]) for i in range(len(toks) - n + 1)}


def assert_not_contaminated(eval_path: pathlib.Path) -> None:
    """Refuse to run if eval content also appears under the training directory.

    Two checks: an identical record, and any shared 13-token span between an
    eval input and a training input. The second catches a training example
    built from the same page as an eval item even when the labels differ.
    """
    if not TRAIN_DIR.exists():
        return
    evals = [json.loads(l) for l in eval_path.read_text().splitlines() if l.strip()]
    eval_hashes = {hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest() for r in evals}
    eval_grams = set().union(*(_ngrams(r["input_text"]) for r in evals)) if evals else set()
    for train_file in TRAIN_DIR.rglob("*.jsonl"):
        for line in train_file.read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            h = hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()
            text = " ".join(m.get("content", "") for m in rec.get("messages", [])) or \
                rec.get("input_text", "")
            shared = _ngrams(text) & eval_grams
            if h in eval_hashes or shared:
                raise SystemExit(
                    f"CONTAMINATION: eval content appears in {train_file} "
                    f"({'identical record' if h in eval_hashes else 'shared span: ' + next(iter(shared))[:80]}). "
                    "Build a fresh held out set before reporting any comparison.")


def load_model(cfg: dict):
    """The adapter path is the only difference between the two configurations."""
    from src.extraction.llm_extractor import LlmExtractor
    from src.llm.model import ExtractionModel
    if not cfg.get("base_model"):
        raise SystemExit("base_model is not set in the config")
    return LlmExtractor(ExtractionModel(cfg["base_model"], cfg.get("adapter_path")))


def _raw_records(raw_text: str) -> tuple[list, bool]:
    from src.llm.model import parse_json
    p = parse_json(raw_text)
    if isinstance(p, dict) and isinstance(p.get("records"), list):
        return p["records"], True
    if isinstance(p, list):
        return p, False
    if isinstance(p, dict):
        return [p], False
    return [], False


def score(items: list[dict], outputs: dict[str, dict], schemas: dict, view: str) -> dict:
    ev = MultiSchemaExtractionEvaluator(schemas, COMPARATORS)
    negatives = {"items": 0, "hallucinated": 0}
    rec = {"truth": 0, "pred": 0, "matched_exact": 0}
    exact_items = 0
    per_item = []
    for it in items:
        rt = it["record_type"]
        fields = schemas[rt]["fields"]
        out = outputs[it["id"]]
        preds = {"model": out["model_records"], "pipeline": out["pipeline_records"],
                 "validated": out.get("validated_records", [])}[view]
        truths = it["ground_truth"]
        pairs, extra, missed = align(preds, truths, fields)
        item_exact = not extra and not missed
        for p, t in pairs:
            full = {f: p.get(f) for f in fields} if out["schema_valid"] or view == "pipeline" else p
            before = ev.evaluators[rt].c.exact_matches
            ev.add(rt, full, t)
            ok = ev.evaluators[rt].c.exact_matches > before
            rec["matched_exact"] += ok
            item_exact = item_exact and ok
        for p in extra:
            ev.add(rt, {f: p.get(f) for f in fields}, {f: None for f in fields})
        for t in missed:
            ev.add(rt, {f: None for f in fields}, t)
        rec["truth"] += len(truths)
        rec["pred"] += len(preds)
        if not truths:
            negatives["items"] += 1
            negatives["hallucinated"] += bool(preds)
        exact_items += item_exact
        per_item.append({"id": it["id"], "record_type": rt, "truth": len(truths), "pred": len(preds),
                         "missed": len(missed), "invented": len(extra), "exact": item_exact,
                         "verified": bool(it.get("verified_by"))})
    report = ev.report()
    report["item_exact_match"] = round(exact_items / len(items), 4) if items else 0.0
    report["record_precision"] = round(rec["matched_exact"] / rec["pred"], 4) if rec["pred"] else 0.0
    report["record_recall"] = round(rec["matched_exact"] / rec["truth"], 4) if rec["truth"] else 0.0
    report["negative_hallucination_rate"] = (round(negatives["hallucinated"] / negatives["items"], 4)
                                             if negatives["items"] else None)
    report["per_item"] = per_item
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="Validate config and eval set without loading a model.")
    ap.add_argument("--rescore", action="store_true",
                    help="Recompute all views from the outputs stored in the results file (no model).")
    args = ap.parse_args()

    from src.extraction.records import SCHEMAS
    cfg = yaml.safe_load(open(args.config))
    eval_path = ROOT / cfg["eval_set"]
    if not eval_path.exists():
        raise SystemExit(f"Eval set not found at {eval_path}. Build it with "
                         "`python -m evaluation.build_eval_set` (see data/eval/README.md).")

    assert_not_contaminated(eval_path)
    items, digest = load_eval_set(eval_path)
    schemas = {k: v for k, v in SCHEMAS.items() if k in {i["record_type"] for i in items}}

    print(f"config          : {cfg['name']}")
    print(f"base model      : {cfg['base_model']}")
    print(f"adapter         : {cfg.get('adapter_path') or 'none (baseline)'}")
    print(f"eval set        : {cfg['eval_set']}  ({len(items)} items, "
          f"{sum(len(i['ground_truth']) for i in items)} records, "
          f"{sum(1 for i in items if i.get('verified_by'))} verified)")
    print(f"eval fingerprint: {digest}")
    if args.dry_run:
        print("dry run complete, no model loaded")
        return

    out_path = ROOT / "evaluation" / "results" / f"{cfg['name']}.json"
    if args.rescore:
        from src.validation.candidates import validate_candidate
        prev = json.loads(out_path.read_text())
        if prev["run"]["eval_fingerprint"] != digest:
            raise SystemExit("stored outputs were produced on a different eval set; re-run without --rescore")
        outputs = prev["outputs"]
        for it in items:
            o = outputs[it["id"]]
            o["validated_records"] = [x for x in o["pipeline_records"]
                                      if validate_candidate(it["record_type"], x).ok]
        extractor = None
    else:
        extractor = load_model(cfg)
        outputs = {}
    for it in (items if extractor else []):
        r = extractor.extract(it["record_type"], it["input_text"], it.get("language") or "",
                              it.get("context") or {})
        raw, wrapped = _raw_records(r.raw_output)
        # What would actually reach the database: grounded records that also
        # pass the validator agent's checks.
        from src.validation.candidates import validate_candidate
        validated = [x for x in r.records if validate_candidate(it["record_type"], x).ok]
        outputs[it["id"]] = {"model_records": raw, "pipeline_records": r.records,
                             "validated_records": validated,
                             "schema_valid": r.schema_valid, "raw_output": r.raw_output,
                             "problems": r.problems, "nulled": r.nulled, "seconds": r.seconds}
        print(f"  {it['id']}  truth={len(it['ground_truth'])} model={len(raw)} "
              f"pipeline={len(r.records)} valid={r.schema_valid} {r.seconds:.1f}s")

    report = {"model_view": score(items, outputs, schemas, "model"),
              "pipeline_view": score(items, outputs, schemas, "pipeline"),
              "validated_view": score(items, outputs, schemas, "validated")}
    # Headline metrics are the model view: that is what the adapter changes.
    for k in ("exact_match", "field_accuracy", "precision", "recall", "f1", "numeric_accuracy",
              "item_exact_match", "record_precision", "record_recall", "negative_hallucination_rate"):
        report[k] = report["model_view"][k]
    report["schema_validity"] = round(sum(o["schema_valid"] for o in outputs.values()) / len(items), 4)
    report["outputs"] = outputs
    report["run"] = {
        "config_name": cfg["name"], "base_model": cfg["base_model"],
        "adapter_path": cfg.get("adapter_path"), "eval_set": cfg["eval_set"],
        "eval_fingerprint": digest,
        "run_at": prev["run"]["run_at"] if args.rescore else datetime.now(timezone.utc).isoformat(),
        "verified_items": sum(1 for i in items if i.get("verified_by")),
    }
    out = out_path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nwrote {out}")
    for k in ("item_exact_match", "field_accuracy", "precision", "recall", "f1",
              "numeric_accuracy", "schema_validity", "record_recall", "negative_hallucination_rate"):
        print(f"  {k:28s} model {report[k]}   grounded {report['pipeline_view'].get(k, report[k])}"
              f"   validated {report['validated_view'].get(k, report[k])}")


if __name__ == "__main__":
    main()
