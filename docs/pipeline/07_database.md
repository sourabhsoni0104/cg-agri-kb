# 7. Database structure and schema

Schema: `db/schema.sql` (version 2). Change log with reasons:
`db/migrations/002_provenance.sql`. Field documentation:
`db/data_dictionary.md`.

## 7.1 Shape

```
source ──< document ──< fact rows >── location (district / place)
                           │    >── commodity ──< commodity_alias
extraction_run ──< agent_step (trace)          quarantine (rejected rows)
       └────────────< fact rows (extraction_run_id, agent)
fact tables: procurement, prices, storage, advisories, weather_observation
```

## 7.2 What every stored record identifies 

| Requirement | Columns |
|---|---|
| Source and source type | `source_id` → `source.source_key`, `source.modality`, `source.licence`; `document.routed_modality` (what the router actually chose) |
| Extracting agent and run | `agent`, `extraction_method` (`api`/`rule`/`model`), `extraction_run_id` → `extraction_run` (model, adapter, git commit, time) |
| Location inside the source | `document_id` (URL, file, sha256), `page_number`, `table_index`, `row_index`, `record_ref` (API row id / HTML row), `evidence_text` (the span or row the value was read from) |
| Crop, place, time, units | `commodity_id`, `location_id` (district code, place, place type, lat/lon), `kms_year` / `price_date` / `issue_date` / `observation_date` / `reference_year`, and unit columns kept as published (`quantity_unit`, `declared_rate_unit`, `capacity_unit`, `price_unit`) beside converted columns (`quantity_mt`, `capacity_mt`, `declared_rate_per_quintal`) |

## 7.3 Identifiers and relationships

- Integer surrogate keys everywhere; natural keys for joins and dedup:
  `source.source_key` (= registry id), `document.sha256` and
  `document.manifest_doc_id` (= manifest row), `location` unique on
  (district_code, place_name, place_type), `commodity.commodity_key`.
- Districts use project codes (`CG-RAI`, ...), 33 current districts plus
  `CG-ALL` for state level figures (MSP, statewide estimates), so a state
  figure is never attached to Raipur by default. `predecessor_district_code`
  maps districts created in 2012/2020/2022 onto their parent.

## 7.4 Missing values

`NULL` means the source did not state the value, never zero. The extraction
contract makes the model return null for absent fields; the grounding check
nulls any number not present in the passage. Converted columns are NULL
where no conversion exists (standard bags have no mass), so an aggregate over
`capacity_mt` cannot silently mix bags and tonnes.

## 7.5 Duplicates and conflicts

Every fact table has `natural_key UNIQUE`, built from source, place, crop,
time and measure (e.g. procurement:
`source|district|commodity|kms_year|quantity_kind|variety|measure`). On a
collision the loader compares the values: identical → duplicate, skipped
(re-running a document is idempotent); different → the new row goes to
`quarantine` with reason `conflict_with_existing:{...}`. Two disagreeing
figures are never resolved by load order.

## 7.6 Validation rules (before any write)

Required fields per type; district resolves (exact → place gazetteer → fuzzy
with threshold and margin → else quarantine); commodity in scope; units
canonical; KMS year well formed (`2024-25`, consecutive years); season start
before end and inside the KMS year; positive and plausible magnitudes;
price min ≤ modal ≤ max; weather ranges (humidity 0-100, tmin ≤ tmax);
no personal data fields; subtotal mismatch flags the block (confidence low).
SQL `CHECK` constraints repeat the critical ones so a bypass of the
validator still fails at the database.

## 7.7 One agent output mapped into the schema (real row)

CGMFP godown list, page 1, table row 4, OCR agent:

```
OCR cell row:   ['', '', '', '', '2', 'लघु वनोपज संघ गोदाम कमांक- 01', 'भैरमगढ़', '4000', '']
merged cell:    district union span rows 3-7 = 'बीजापुर'      (forward filled)
header context: 'गोदाम का भंडारण क्षमता (वा.बो.)', 'वर्ष 2025-26'
candidate:      {district: बीजापुर, facility_name: ..., location: भैरमगढ़, capacity: 4000,
                 capacity_unit: standard_bag, reference_year: 2025-26}
validator:      district_code CG-BIJ (exact), capacity_unit standard_bag, capacity_mt NULL
storage row:    location_id -> (CG-BIJ, भैरमगढ़, godown), capacity_value 4000,
                capacity_unit standard_bag, capacity_mt NULL, reference_year 2025-26,
                snapshot_date 2026-10-21, source_id -> cgmfp_federation,
                document_id -> cgmfp_godown_list_2025_26@f7dee8f0, page_number 1,
                table_index 0, row_index 4, record_ref p1:t0:r4, evidence_text '2 | लघु...| 4000',
                extraction_run_id <run>, agent ocr, extraction_method rule, confidence low
```

Trace back (provenance query, `db/queries/q05_provenance_lookup.sql`):
value → row → document URL + page + table row + evidence span + run + agent.

## 7.8 Populated database

`db/snapshots/agri_v2.db` is the database produced by the final workflow
run (adapter v1): 27 procurement, 417 storage, 24 advisory and 590 weather
rows (1,058), 102 quarantined rows, 9 documents and 776 agent steps, all
from one `extraction_run`. `db/queries/expected_results.md` is generated
from it (`python -m scripts.run_queries`); q05 and q08 trace a value back to
its source URL, page, table row, evidence span, agent, run and model.
