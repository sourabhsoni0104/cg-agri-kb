# 5. Agent evaluation

Two evaluation layers run alongside the pipeline:

1. **Agent and workflow evaluation** (`evaluation/agents/`): every fetch plan
   item is a test case with references taken from the source documents
   themselves; the whole workflow runs on a fresh database and each case is
   scored per agent, per source group and for the whole workflow.
2. **Model extraction evaluation** (`evaluation/harness.py`): the held out set
   of real spans, baseline vs adapter, identical code and data, one config
   field different.

Results are written to `evaluation/results/` (JSON + Markdown). With
`LANGSMITH_API_KEY` set, runs are traced by LangGraph and the agent cases are
uploaded as a LangSmith dataset and scored as experiments using the same
evaluator functions (`upload_langsmith` in `run_agent_eval.py`).

## 5.1 Evaluators: used, skipped, why

Menu: Azure AI Foundry agent evaluators.

| Foundry evaluator | Used? | How we implement it | Why |
|---|---|---|---|
| Task Completion | **yes** | terminal status equals expected status; record coverage = rows loaded / rows the document contains | The workflow's job is to finish each artifact correctly, including correctly reporting a gate (manual pending, missing key) |
| Tool Selection | **yes** | router's agents and per page routes vs the reference page classification | Routing is the decision that most changes the outcome (OCR vs text vs Kruti conversion) |
| Tool Input Accuracy | **yes** | tool arguments vs references: OCR rotation on appendix 3, OCR language on the 14 English pages, Kruti conversion on exactly the Kruti pages | Wrong arguments to the right tool (hin on an English page) silently degrade output |
| Tool Call Success | **yes** | tool results with status ok / tool calls | Catches crashes and retries |
| Tool Output Utilization | **yes** | candidates accounted for (accepted + quarantined) / candidates produced | Proves no tool output is silently dropped between agents |
| Task Adherence | **yes** | zero-fact documents (gazette order, GSDP press note) must produce zero rows; null contract in the model harness | The instruction "extract only what is stated" is the main adherence requirement |
| Groundedness | **yes** | every number in a loaded row must occur in its evidence span (deterministic); model harness: grounding check removes ungrounded values | Our failure mode is plausible invented numbers |
| Response Completeness | **yes** (as recall) | record recall and field recall against ground truth; value coverage on reference values | Missing figures are the second failure mode |
| Intent Resolution | skipped | — | No conversational user intent; the "intent" is fixed by the fetch plan |
| Relevance, Coherence, Fluency | skipped | — | No natural language answer is produced in v2 (the query agent is v3) |
| Retrieval / Document Retrieval | skipped | — | No retrieval step; documents are addressed directly |
| LLM-as-judge trajectory (agentevals) | skipped in v2 | — | Only a local 3B model is available as a judge, weaker than the deterministic references we have; an external judge would send documents off machine |

Additional evaluators (distinct evidence, not counted for their number):
- **agentevals trajectory match** (`superset` mode, tool names): every
  reference tool call occurs in the run; plus an ordered check.
- **Value accuracy**: loaded values equal hand checked references (godown
  page 1 capacities, appendix 3 estimates, MSP rates, NASA rows vs the API
  CSV), reported with **value precision** (loaded values that are right) so
  that coverage and correctness are not averaged together.
- **Grand total recovered**: sum of loaded godown capacities vs the
  document's own printed grand total.
- **Negative hallucination rate** (model harness): share of negative items
  where the model produced any record.

## 5.2 Test cases, references and acceptance criteria

| Layer | Cases | References from |
|---|---|---|
| Agent / workflow | 11 (one per fetch plan item) across 7 agent groups | page images, table serials and grand total, API row counts |
| Model extraction | 17 items, 18 ground truth records (procurement 10, advisory 8; 5 negative items) | page images (`data/eval/ground_truth.yaml`) |
| Unseen documents | 4 documents (3 Hindi, 1 English) never used in development | page images after a blind run (`config/unseen_docs.yaml`, §8) |
| Fault injection | 3 graph runs (retry, escalation, permanent failure) | `tests/test_orchestration.py` |
| Direct value checks | 46 godown capacities, 22 appendix estimates (2 ambiguous excluded), 5 MSP rates, 590 weather rows, 16 prose digits, 49 table digits | page images, API CSV |

Acceptance criteria (set before the runs):
- Task completion = 1.00, tool selection = 1.00, tool call success ≥ 0.95,
  tool output utilization = 1.00, task adherence = 1.00.
- Groundedness ≥ 0.98 and **value precision ≥ 0.95** on loaded rows: a loaded
  number must be right; missing is preferable to wrong.
- Record coverage reported, no threshold in v2 (v3 target 0.9).
- Model: adapter must not raise the negative hallucination rate; it is
  reported against baseline whatever the direction.

## 5.3 Model results: baseline vs QLoRA adapters

Same base (Llama 3.2 3B Instruct, 4 bit), same prompt, same 17 held out
spans (eval fingerprint `11219f9def49b1a3` in every result file), greedy
decoding; only the adapter differs. "Model output" is the parsed answer
before any pipeline check; "loaded" is what survives grounding and the
validator, i.e. what would reach the database.

| Metric | Baseline | Adapter v1 | Adapter v2 |
|---|---|---|---|
| Field F1, model output | 0.344 | **0.753** | 0.300 |
| Field accuracy | 0.383 | **0.833** | 0.506 |
| Precision / recall (populated fields) | 0.299 / 0.406 | 0.689 / **0.832** | **0.947** / 0.178 |
| Numeric accuracy | 0.20 | **0.70** | 0.00 |
| Schema validity | 0.94 | **1.00** | **1.00** |
| Record recall (record exactly right) | 0.06 | **0.44** | 0.17 |
| Negative items with an invented record | 1.00 | 1.00 | **0.00** |
| Field F1, loaded | 0.389 | **0.789** | 0.226 |
| Precision, loaded | 0.651 | **0.932** | 0.929 |
| Negative items with a loaded record | 0.00 | 0.00 | 0.00 |

By record type (model output F1 / field accuracy): procurement 0.22 / 0.32
→ v1 **0.71 / 0.83**; advisories 0.60 / 0.59 → v1 **0.84 / 0.87**.

**What fine tuning added over prompt engineering alone** (same prompt and
schema): field F1 0.34 → 0.75, numeric accuracy 0.20 → 0.70, records
exactly right 6% → 44%. From the per item outputs (`evaluation/results/*.json`):

- The baseline returns one record where the page holds two or three; puts
  the ministry's address (नवा रायपुर) in `district`; writes Hindi into enum
  fields (`rate_unit: प्रति क्विंटल`, `quantity_kind: नगद`) and the string
  `"null"`; invents a quantity (100000) that the grounding check removes.
- Adapter v1 returns every variety with the right rate and unit, keeps state
  level figures at `district: null`, keeps lakh tonnes as a unit, separates
  last season's centre count from this season's estimate, and resolves
  advisory districts from the header or context.
- v1's remaining failure is **shell records** on negative pages (commodity
  and year, no rate, quantity or centre count). The validator rejects them
  (`no_measure`), which is why no negative item loads a record.

### 5.3b A second adapter, and why it is not the default

Adapter v2 was trained on training set v2 (1200 template examples, a third
negative, mostly long negative pages; `models/build_training_set.py
--version v2`), designed from v1's failure *categories* (no eval text), and
early stopped at iteration 200 of 450 on the training valid split
(validation loss 0.047 → 0.018 → 0.014 → 0.016).

v2 fixed what it was built for (no invented records on negative pages,
precision 0.95) and over-corrected: it returns an empty list on all four
procurement pages, the long noisy OCR pages, having learned "long page,
nothing to extract" from its long negatives. Checkpoints were not
re-selected on the held out set (that would contaminate it), so v2 is
reported as selected. **v1 stays the pipeline's adapter**: its failure mode
is caught downstream by the validator; v2's (silence) cannot be. Later
training keeps v2's long negatives but pairs each with a long positive of
the same length and noise.

## 5.4 Workflow results (all agents, all source groups)

Fresh database per run, every fetch plan item (11), OCR cache warm, Surya
second opinion on. Full tables with every evaluator comment:
`evaluation/results/agent_eval_adapted.md` / `agent_eval_baseline.md`; run
summaries in `evaluation/results/runs/`; the adapted run's database is the
snapshot `db/snapshots/agri_v2.db`.

| Evaluator (mean over applicable cases) | Baseline model | Adapter v1 | Acceptance |
|---|---|---|---|
| task_completion | 0.909 | **1.00** | 1.00 ✔ (v1) |
| tool_selection | 1.00 | 1.00 | 1.00 ✔ |
| tool_input_accuracy | 1.00 | 1.00 | ✔ |
| tool_call_success | 1.00 | 1.00 | ≥ 0.95 ✔ |
| tool_output_utilization | 1.00 | 1.00 | 1.00 ✔ |
| task_adherence (zero-fact documents) | 1.00 | 1.00 | 1.00 ✔ |
| groundedness | 0.988 | 0.991 | ≥ 0.98 ✔ |
| trajectory superset / order (agentevals) | 1.00 / 1.00 | 1.00 / 1.00 | ✔ |
| record_coverage | 0.922 | 0.922 | reported |
| value_accuracy | 0.789 | **0.935** | reported |
| godown grand total recovered | 0.967 | 0.967 | reported |
| rows quarantined / produced | 0.113 | **0.088** | reported |

The baseline's task completion is 0.909 because on the 2023-24 policy it
loads nothing valid (all three MSPs missed); v1 finds all three.

By agent group (adapter v1):

| Agent group | Cases | Key results |
|---|---|---|
| OCR, scanned Hindi table | godown | 316/325 godowns loaded; page 1 value precision 40/40, coverage 40/46; 96.7% of the printed grand total recovered; Bijapur subtotal mismatch flagged |
| OCR + model, scanned Hindi policy | kms2425, kms2324 | rotation 270° and the 14 English pages chosen correctly (tool input 1.00); appendix 3 estimates **18/20** (Surya second opinion on the unsure cells); MSPs **5/5** (2300, 2320, 2183, 2203, 2090) |
| Document + OCR + model, mixed bulletin | imd | the collector fetched the new issue 91/2026; per page routing 17/17 against that issue's reference; Kruti Dev on exactly pages 8-9; 24 advisory rows, 20/24 dated 2026-10-23 |
| Web table | cgswc | 141/141 branches read; **101** resolved to districts (place gazetteer, "attached to" parents, strict fuzzy spelling), 40 quarantined |
| Structured data | nasa_kms, nasa_oct | 590/590 rows, 100% equal to the API CSV |
| Document, zero-fact | tendu, press | 0 rows, as required |
| Collector, gated | agmarknet, ogd | manual_pending / failed with the reason |

Direct value checks: godown page 1 value precision **1.00**; appendix 3
**18/20**; MSP rates **5/5**; weather **590/590**; unseen DES MSP **3/3**,
unseen milling appendix **19/19** checkable rows exact.

Failures kept in the record: the wrong 2017-18 row from an English GoI
letter (baseline run); 2 appendix districts whose names OCR destroys
(Durg, Kawardha, quarantined); 40 CGSWC towns not in the gazetteer;
4 advisories whose date differs from the bulletin's.

LangSmith: tracing and experiment upload are implemented
(`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`); no key was available, so
results are recorded locally. `run_agent_eval` with the key set uploads
the dataset and both experiments with the same evaluator functions.
