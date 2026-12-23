# Evaluation

This directory is deliberately separate from
`models/` so that the person training the adapter is not the person measuring it.

## Why one harness and not two directories

An earlier layout had `evaluation/baseline/` and `evaluation/lora/` as separate
trees. That was rejected. Two copies of evaluation code drift: one gets a bug
fix, one normalises whitespace before comparing, one uses a different prompt.
The reported gap between the models then reflects the harness as much as the
adapter, and there is no way to tell how much of it is real.

Both models run on the same held out set. One harness, one metrics
module and one eval file are shared; the only substantive model-setting difference
is `adapter_path` (the `name` field only labels each output report).

## Running

```
python3 evaluation/harness.py --config evaluation/configs/baseline.yaml --dry-run
python3 evaluation/harness.py --config evaluation/configs/baseline.yaml
python3 evaluation/harness.py --config evaluation/configs/adapted.yaml
python3 evaluation/metrics.py evaluation/results/baseline.json \
                             evaluation/results/adapted.json
```

## Contamination guard

`harness.py` refuses to run if any record in the eval set also appears under
`data/processed/`. Eval set contamination is a red flag
requiring a fresh held out set, so the check runs before every evaluation
rather than being left to discipline.

Each results file records a fingerprint of the eval set. If the baseline and
adapted results carry different fingerprints, the comparison is void.

## Reporting

If the adapter does not beat the baseline, that result is reported. Adjusting
the eval set until the adapter looks better is the exact failure the held out
set exists to prevent.

## Running the evaluation

Needs the corpus (`bash scripts/fetch_assets.sh corpus`); every script writes JSON and
Markdown to `results/`.

```
python -m evaluation.agents.run_agent_eval --label v3_adapted --adapter models/adapters/cg-agri-extract-v1
python -m evaluation.harness --config evaluation/configs/baseline.yaml     # model, base
python -m evaluation.harness --config evaluation/configs/adapted.yaml      # model, adapter v1
python -m evaluation.provenance_check     # every loaded value at its cited page / row
python -m evaluation.query_eval           # ten benchmark questions (queries.yaml), references from the sources
python -m evaluation.results_summary       # all headline numbers in one file
```

The held-out labels (`data/eval/ground_truth.yaml`) were checked value by value against
the rendered pages (`verified_by`); the advisory items are pinned to bulletin
90/2026 by artifact hash, because the live bulletin URL is overwritten twice a week.
