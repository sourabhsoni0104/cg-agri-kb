# v2 documentation

Every number in these documents is produced by a
script in the repository and can be regenerated.

| § | Document | Covers |
|---|---|---|
| 1 | [Sources, agents and responsibilities](01_sources_and_agents.md) | 1. Sources, agents and responsibilities |
| 2 | [Challenge and supporting literature](02_challenge.md) | 2. Challenge and literature (+ tested open source tools) |
| 3 | [Individual agent traces](03_agent_demos.md), [traces](traces/) | 3. Individual agent trace |
| 4 | [Orchestration](04_orchestration.md) | 4. Orchestration |
| 5 | [Agent evaluation](05_evaluation.md) | 5. Agent evaluation |
| 6 | [Automation](06_automation.md) | 6. Automation |
| 7 | [Database structure and schema](07_database.md) | 7. Database structure and schema |
| 8 | [Unseen document test](08_unseen_documents.md) | v2 acceptance test (3 unseen documents, one non-English) |

## At a glance

- **Corpus**: 9 artifacts collected automatically from 6 sources (FCS,
  CGMFP, CGSWC, IMD, DESCG, NASA POWER), 2 gated sources reported
  (Agmarknet CAPTCHA, data.gov.in key), plus 4 unseen documents processed
  cold (§8). Manifest: `data/manifest.csv`.
- **Agents**: collector, router (supervisor), structured data, web table,
  document, OCR (with a Surya second opinion on unsure cells), validator,
  loader; LangGraph supervisor/router graph per artifact; retries and
  escalation proven by fault injection.
- **Challenge**: Hindi government PDFs whose text layers lie (scans, Kruti
  Dev, broken Unicode, image pages) and the digits OCR silently gets wrong.
  Kruti conversion 0.05 → 0.80 agreement; table digits 25/49 → 49/49;
  prose digits 7/16 → 16/16; img2table found no table where grid recovery
  found 53 × 9; Surya (transformer OCR) 49/49 and 16/16 untuned.
- **Workflow evaluation** (adapter v1, 11 cases): task completion 1.00,
  tool selection 1.00, tool input accuracy 1.00, groundedness 0.991, value
  accuracy 0.935 (baseline model 0.789); 9/11 inputs without manual help.
- **Adapter vs baseline** (17 real held out spans): field F1 0.34 → 0.75,
  numeric accuracy 0.20 → 0.70, precision of loaded fields 0.65 → 0.93.
  Adapter v2 removes invented records on negative pages but loses recall,
  so v1 stays the default.
- **Unseen documents**: 4/4 processed without intervention; 22/22 checkable
  loaded rows correct; 22 of 25 in-scope facts found; 3 of 4 documents Hindi.
- **Database**: schema v2 with run, agent, page/table/row and evidence on
  every row; snapshot `db/snapshots/agri_v2.db` (1,058 rows, 102
  quarantined with reasons); 10 queries + 1 pending, results in
  `db/queries/expected_results.md`.

## Reproduce

```
bash scripts/setup.sh
bash scripts/regenerate_v2.sh models/adapters/cg-agri-extract-v1   # everything below, in order
.venv/bin/python -m pytest tests -q
.venv/bin/python -m evaluation.experiments.challenge_experiments
.venv/bin/python -m evaluation.harness --config evaluation/configs/baseline.yaml
.venv/bin/python -m evaluation.harness --config evaluation/configs/adapted.yaml
.venv/bin/python -m evaluation.agents.run_agent_eval --label adapted --adapter models/adapters/cg-agri-extract-v1
.venv/bin/python -m scripts.demo_trace imd_raipur_agromet_bulletin_latest --db db/snapshots/agri_v2.db
.venv/bin/python -m scripts.run_queries
```

The adapter weights (`models/adapters/cg-agri-extract-v1/adapters.safetensors`,
~27 MB) are gitignored and published as a release asset;
`python -m models.train_lora` reproduces them from the template training set.

## Pending at v2

Manual verification of eval labels; data.gov.in key and Agmarknet export for
prices; gazetteer coverage (40 CGSWC towns); a training set that pairs long
negatives with long positives; the remaining pending sources in §1.2;
LangSmith upload once a key is available.
