# 4. Orchestration

## 4.1 Pattern: supervisor/router, one graph per artifact (LangGraph)

```
            ┌──────────── per artifact (src/orchestration/graph.py) ─────────────┐
 fetch plan │ collect ─► route ─► dispatch ─┬─► extract ─┐                       │
 or --file ─┤   │                           │     ▲      │ retry (max 2)          │
            │   │                           │     └──────┘ escalate pages to OCR  │
            │   │                           └─► validate ─► load ─► END           │
            │   └─► END  manual_pending | blocked | failed | already_loaded       │
            └────────────────────────────────────────────────────────────────────┘
 run level (src/orchestration/run.py): one extraction_run row, artifacts in sequence,
 summary JSON (automation metrics) in runs/<run_id>.json
```

- **collect**: the collector agent fetches the item (or accepts an ad hoc
  file), writes the manifest row, and ends the graph early for terminal
  outcomes: CAPTCHA item not yet placed (`manual_pending`), robots
  disallow (`blocked`), missing key or HTTP failure after retries
  (`failed`), identical bytes already extracted (`already_loaded`).
- **route**: the router probes the artifact and sets `pending` to the list of
  extraction agents with their pages: `[structured_data]`, `[web_table]`,
  `[document]`, `[ocr]` or `[document, ocr]`.
- **dispatch** (supervisor loop): pops the next pending agent; when none is
  left, moves to validation.
- **extract**: runs the agent. An exception is retried once; a document agent
  that fails twice is **escalated**: its pages are added to the OCR agent's
  pages. Any other second failure is recorded as the artifact's error.
- **validate** → **load**: one validator and one loader for every agent;
  every trace step is written to `agent_step`.

## 4.2 Why this pattern, and not the alternatives

| Alternative | Why it was less suitable for these sources |
|---|---|
| Fixed sequential pipeline (collect → OCR → extract → load) | The agent set depends on the artifact: a CSV needs one agent, the IMD bulletin needs two with different pages, a scan needs OCR first. A fixed chain either runs OCR on everything (2-3 min per document wasted on text PDFs and CSVs) or cannot handle mixed files. |
| LLM planner choosing tools (ReAct style) | Routing is the step that is currently 100% correct (tool_selection 1.00) and fully reproducible. A 3B local model choosing tools would add a failure mode at the first step, cost a model call per decision, and make runs non-deterministic. The model is used where semantics are needed: prose to fields. |
| Hierarchical (manager of managers) | There is one level of delegation: artifact → extraction agents. A second manager layer would add hops without adding a decision. |
| Parallel fan-out per page | Bottlenecks are one local model and Tesseract, both already parallel internally (8 OCR threads per table page). Sequential artifacts also keep the per host politeness interval trivially correct. |

## 4.3 How execution starts and agents are selected

`python -m src.orchestration.run` reads `config/fetch_plan.yaml` (11 items),
starts an `extraction_run`, and invokes the graph once per item.
`--file doc.pdf` runs unseen documents through the same graph. Agent
selection is the router's decision, logged as a `decision` step with its
reason, e.g. for the IMD bulletin:

```
router  decision  route  agents=['document','ocr'] modality=digital_pdf
        document_pages=[1..9,12,14..17] ocr_pages=[10,11,13]
        reason="per page text layer probe: image_only=3, legacy_krutidev=2, unicode_text=12"
```

## 4.4 How outputs and status pass between agents

Graph state (`ArtifactState`) carries: the manifest row, the route,
`pending`/`current` agent, `candidates` and `checks` (appended by each
extraction agent), `validation` (accepted / quarantined / subtotal
mismatches), `result` (rows inserted, duplicates, conflicts), `status`,
`error`, and `trace`, the shared list every node appends to. A candidate is
`{record_type, fields, page_number, table_index, row_index, record_ref,
evidence_text, method, agent, confidence}`, so provenance travels with the
value from the moment it is read.

## 4.5 Dependencies, retries and failures

- **Dependencies**: validation needs all extraction agents for the artifact
  to have run (the dispatch loop guarantees it); the loader needs the
  document row, which it creates first.
- **Retries**: HTTP 429/5xx and timeouts in the collector (3 attempts,
  exponential backoff); agent exceptions (2 attempts); both logged as
  `retry` steps and counted in the run summary.
- **Escalation**: document agent failure → OCR on the same pages.
- **Second opinion inside the OCR agent**: numeric cells without a majority
  among three Tesseract reads, and district cells that are empty or refused,
  are re-read by Surya in a separate environment (one batched call per
  page); the step is skipped and logged when that environment is absent.
- **Evidence that these paths work**: the final runs needed no retry, so
  `tests/test_orchestration.py` injects faults into the real LangGraph
  graph: an agent failing once is retried (`retry` step, artifact
  completes); a document agent failing twice has its pages escalated to OCR
  (`escalate_to_ocr`, OCR receives exactly those pages); an agent that
  always fails ends as `failed` with the error recorded and two `error`
  steps, without raising. During development, a real model output shape
  error took the retry path twice before the agent was made tolerant.
- **Failures are recorded, never dropped**: rows failing validation go to
  `quarantine` with a reason; duplicate natural keys with different values
  are quarantined as conflicts; an artifact that fails keeps its error in the
  run summary.
- **Idempotence**: identical bytes already extracted are skipped
  (`already_loaded`); OCR results are cached by content hash, page and OCR
  version, so a re-run repeats no OCR.

## 4.6 When processing is complete

An artifact is complete when the graph reaches END with a terminal status:
`loaded`, `no_records`, `already_loaded`, `manual_pending`, `blocked`,
`unroutable` or `failed`. The run is complete when every planned artifact is
terminal; `finish_run` then records attempted, completed-without-manual-help
and manual intervention counts in `extraction_run`.

## 4.7 Demonstrated workflow

See `docs/pipeline/06_automation.md` for the full run table. The IMD bulletin
is the representative multi agent case: collector (download) → router
(4 page states) → document agent (14 pages, Kruti Dev conversion on 2) →
OCR agent (3 image pages) → validator (district resolution for each advisory)
→ loader (one advisory row per district, all with page and evidence).
