# Results and changes in v3

| What | Where |
|---|---|
| All v3 numbers in one place | `evaluation/results/results_summary.md` (`python -m evaluation.results_summary`) |
| Workflow evaluation (per agent) | `evaluation/results/agent_eval_v3_adapted.md` |
| Model evaluation (base vs adapter) | `evaluation/results/baseline.json`, `adapted.json`, `adapted_v2.json` |
| Query evaluation (ten benchmark questions) | `evaluation/results/query_eval_v3.md`, questions in `evaluation/queries.yaml` |
| Provenance check | `evaluation/results/provenance_check.md` |
| Spatio-temporal relationships | `evaluation/results/analysis.json`, figures in `reports/figures/` |
| Queries and expected results | `db/queries/` |

## What changed from v2

- **Scanned tables.** A second table engine (Surya) reads every district-table page
  next to Tesseract's ruling grid. The rows are compared district by district; where
  the engines disagree, the assignment that makes the column sum to the printed total
  is kept, and names neither engine could read are matched by elimination against the
  districts still missing from the table. KMS appendix 3: 19/66 → 66/66 correct.
- **Units by reconciliation.** A table printed without a unit gets one only when its
  printed total equals a statewide figure the document states with its unit.
- **Weather for all 33 districts** (NASA POWER at each district headquarters,
  kharif 2023 and 2024, both procurement windows, autumn 2026).
- **Query agent** (`src/query/`): 19 catalogue queries, rule routing with model
  fallback, read-only text-to-SQL as the last resort, every answer with its page.
- **Command line** (`src/demo.py`) and **SQL viewer** (`scripts/sql_viewer.py`).
- **Evaluation:** table P/R/F1, provenance check, query evaluation; held-out labels
  verified against page images and pinned to the bulletin issue they come from.

## Maps

District polygons: geoBoundaries IND ADM2 (2021, from the Local Government Directory,
ODbL); India outline: geoBoundaries IND ADM1 (CC BY 2.5 IN). `python -m
scripts.build_geo` rebuilds `data/geo/*.geojson`; `data/geo/district_hq.csv` holds the
33 headquarters points (each checked to lie inside its district or its 2021 parent).
The five districts created in 2022 are drawn inside their parent polygon and shown as
points. Figures: `python -m src.analytics.run` (maps, charts and the monsoon
animation).
