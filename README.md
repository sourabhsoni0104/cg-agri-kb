# Intelligent Agriculture Information System: Chhattisgarh

Course project for CS U407.

An agentic pipeline that reads Chhattisgarh's paddy procurement policies, godown and
warehouse lists, IMD agromet advisories and NASA POWER weather, including scanned and
rotated Hindi tables and legacy-font (Kruti Dev) PDFs, and loads a SQLite knowledge base
in which every number keeps its source document, page, table row, evidence text, agent
and run. A query agent answers questions in English or Hindi with the page behind each
number.

| Result | Value | n |
|---|---|---|
| Scanned district tables, correct estimates | 66/66 (first version: 19/66) | 66 values, 2 policies |
| Macro-average F1 over six agents | 0.94 (P 0.97, R 0.91) | 6 agent groups |
| Provenance accuracy (value found at its cited page or row) | 1.000 | 18,358 rows |
| QLoRA adapter vs base model, field F1 | 0.34 → 0.76 | 17 held-out spans |
| Benchmark queries correct (3 spatial, 4 temporal, 3 provenance) | 10/10 | 10 queries |
| Inputs completed without a person | 14/16 (88%) | 16 fetch-plan items |

## What is in the repository

| Item | Where |
|---|---|
| Knowledge base | `db/snapshots/agri_v3.db`, schema `db/schema.sql`, dictionary `db/data_dictionary.md` |
| Sample queries + expected results | `db/queries/` (19 SQL files), `db/queries/expected_results.md` |
| Source manifest | `data/manifest.csv` |
| Corpus, adapter weights | release assets `corpus.zip`, `cg-agri-extract-v1.zip` (`scripts/fetch_assets.sh`) |
| Evaluation scripts and results | `evaluation/`, `evaluation/results/` |
| Figures and maps | `reports/figures/` |
| Design and evaluation notes | `docs/` |

## Quick start (about 3 minutes)

Needs Python 3.12 and Tesseract 5 (`brew install python@3.12 tesseract`, or
`sudo apt install python3.12-venv tesseract-ocr`).

```bash
git clone https://github.com/sourabhsoni0104/cg-agri-kb.git && cd cg-agri-kb
bash scripts/setup.sh                    # .venv, packages, Hindi OCR model -> "setup complete"
cp .env.example .env                     # every variable is optional
.venv/bin/python -m pytest tests/ -q     # 82 passed

# Ask the bundled knowledge base (creates agri.db as a copy of the bundled snapshot)
.venv/bin/python -m src.demo ask "Which district had the largest estimated paddy procurement in KMS 2024-25?"
#  A: Mahasamund has the largest estimated paddy procurement in KMS 2024-25: 1,245,963 tonnes ...
#     source: ... (KMS 2024-25 paddy procurement policy), page 28

# Process a new document, then query it
.venv/bin/python -m src.demo ingest samples/msp_kharif_2026_27.pdf --no-model
.venv/bin/python -m src.demo ask "Where does the Rs 2441 per quintal support price for KMS 2026-27 come from?"
```

Optional, for the full system:

```bash
bash scripts/fetch_assets.sh             # corpus -> data/raw/, adapter -> models/adapters/
python3.12 -m venv .venv-exp && .venv-exp/bin/pip install -r requirements-experiments.txt   # Surya, second OCR engine
```

On Apple Silicon drop `--no-model` to let the adapted Llama 3.2 3B read prose pages (the
base model, 1.8 GB, downloads on first use). Elsewhere the deterministic agents run
unchanged and prose facts are skipped.

## Command line

```bash
.venv/bin/python -m src.demo ingest their.pdf      # route, extract, validate, load; prints rows with page and evidence, and the quarantine
.venv/bin/python -m src.demo show latest           # the same report again
.venv/bin/python -m src.demo ask "..." [--model]   # a question; --model lets the model write read-only SQL when no catalogue query fits
.venv/bin/python -m src.demo sql "SELECT ..."      # any read-only SQL
.venv/bin/python -m src.demo shell                 # questions, SQL, .ingest, .show, .schema in one session
.venv/bin/python -m src.query.ask --demo           # the ten benchmark questions
.venv/bin/python -m src.query.ask --list           # the 19 catalogue queries
```

## SQL viewer (browser)

```bash
.venv/bin/python -m scripts.sql_viewer     # http://127.0.0.1:8001/agri ; installs Datasette on first use
```

Browse and filter every table, type any SQL (read-only), run the 19 catalogue queries
as forms, or click one of the ten benchmark questions with its parameters filled in.
Documents ingested with `src.demo ingest` appear on the next refresh. Any desktop
SQLite tool (e.g. DB Browser for SQLite) can also open `agri.db` directly.

## Running the pipeline

```bash
.venv/bin/python -m src.orchestration.run --adapter models/adapters/cg-agri-extract-v1   # whole fetch plan (~17 min)
.venv/bin/python -m src.orchestration.run --only nasa_power_kms_2023_24_districts --no-model
.venv/bin/python -m src.orchestration.run --file some.pdf --db scratch.db
.venv/bin/python -m scripts.demo_trace cgmfp_godown_list_2025_26   # one document's agent trace
```

Each run writes `runs/<run_id>.json` and one `agent_step` row per decision. With
`LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` the same steps go to LangSmith
(project `cg-agri`).

## Reproducing the results

```bash
bash scripts/fetch_assets.sh corpus                                    # evaluation reads the raw files
.venv/bin/python -m evaluation.agents.run_agent_eval --label v3_adapted --adapter models/adapters/cg-agri-extract-v1
.venv/bin/python -m evaluation.harness --config evaluation/configs/baseline.yaml
.venv/bin/python -m evaluation.harness --config evaluation/configs/adapted.yaml
.venv/bin/python -m evaluation.provenance_check
.venv/bin/python -m evaluation.query_eval
.venv/bin/python -m evaluation.results_summary
.venv/bin/python -m src.analytics.run && .venv/bin/python -m src.analytics.eval_figures
```

Adapter training: `python -m models.build_training_set` then `python -m models.train_lora`
(QLoRA, rank 8, 42 min on an M4 Pro); the training builder never reads `data/eval/`.

## Repository structure

```
config/        sources.yaml (34-source registry), fetch_plan.yaml, selectors.yaml: configuration, not code
data/          manifest.csv; eval/ (held-out labels); geo/ (district polygons, HQ points); raw/ (corpus, release asset)
db/            schema.sql, data_dictionary.md, migrations/, queries/ (19 SQL + expected results), snapshots/
src/
  agents/        collector, router, structured data, web table, document, OCR, validator, loader
  orchestration/ LangGraph supervisor/router graph and the run CLI
  tools/         HTTP, PDF probe, OCR (Tesseract grid), Surya table reader, Kruti Dev converter, ...
  extraction/    table mapping, schema mapping; normalisation/ districts and commodities; validation/
  kb/            database writes with provenance; llm/ model wrapper (MLX, adapter optional)
  query/         query agent (catalogue routing, read-only text-to-SQL fallback); demo.py command line
  analytics/     relationships, maps, animation and evaluation figures
models/        training set builder, LoRA training, configs; adapters/ (release asset)
evaluation/    harness (model), agents/ (workflow), query_eval, provenance_check, results/
reports/       figures/, diagrams/
samples/       two small documents for the quick start
scripts/       setup.sh, fetch_assets.sh, run_queries.py, demo_trace.py, ...
tests/         82 tests
docs/          design, schema, orchestration and evaluation notes
```

## Design decisions worth knowing

- **Deterministic first.** APIs and HTML tables never reach the language model; the model
  reads prose only. Code converts units, resolves districts and checks totals.
- **Two OCR engines and the document's own arithmetic.** Scanned district tables are read
  by Tesseract's ruling grid and by Surya's table model, compared district by district;
  where they disagree, the assignment that makes the column sum to the printed total wins.
- **Failures are counted, not dropped.** Rejected candidates go to `quarantine` with the
  reason and page.
- **The evaluation set has its own path.** `data/eval/` is read only by the harness; the
  training builder refuses to read it and the harness checks n-gram overlap before each run.
- **District reorganisation.** Chhattisgarh created five districts in 2022; every district
  carries its 2021 parent, so maps and joins never drop or double-count them.

## Data, licences and privacy

data.gov.in sources are OGL-India; NASA POWER is open data; state portals without a
stated licence are used for non-commercial research only. District boundaries: geoBoundaries
(ODbL); the base model and the adapter are
under the Llama 3.2 Community License (Built with Llama). The collector honours
robots.txt, waits 3 s per host and never bypasses a CAPTCHA. Only aggregate,
district-level data is stored; no personal data is collected. Secrets live in `.env`
(gitignored); `.env.example` lists the variable names.
