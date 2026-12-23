# Data dictionary

Field level documentation for `db/schema.sql` (version 2). Changes from version 1 and the reason for each are in
`db/migrations/002_provenance.sql`.

## Conventions

- Every fact row carries the **provenance block** (below) and a `natural_key`.
- Values are stored **as published** (value + unit). Converted columns
  (`quantity_mt`, `capacity_mt`, `declared_rate_per_quintal`) are filled only
  where a conversion exists.
- `NULL` means the source did not state the value. It never means zero.
- Dates are ISO 8601. KMS years are `YYYY-YY` with consecutive years.
- District codes are project codes (`CG-RAI`); `CG-ALL` is the state level
  location for state wide figures.

## Provenance block (all fact tables)

| Field | Type | Notes |
|---|---|---|
| source_id | INTEGER FK | → `source`; which registry source |
| document_id | INTEGER FK | → `document`; which collected artifact (URL, file, sha256) |
| page_number | INTEGER | Page inside the document (PDF sources) |
| table_index | INTEGER | Table on the page (OCR / HTML tables) |
| row_index | INTEGER | Row inside the table (grid row for OCR) |
| record_ref | TEXT | `p1:t0:r4` for OCR tables, `table0:row12` for HTML, `row:37` for API exports |
| evidence_text | TEXT | The row cells or the prose span the value was read from (≤ 600 chars) |
| extraction_run_id | TEXT FK | → `extraction_run` (model, adapter, commit, time) |
| agent | TEXT | `ocr`, `document`, `structured_data`, `web_table` |
| extraction_method | TEXT | `api` (structured export), `rule` (deterministic table mapping), `model` (LLM prose extraction) |
| confidence | TEXT | `high` (API/HTML), `medium` (text layer, model, fuzzy district), `low` (OCR, subtotal mismatch block) |
| natural_key | TEXT UNIQUE | Deduplication key; collision with different values → quarantine as conflict |

## source

| Field | Type | Notes |
|---|---|---|
| source_id | INTEGER PK | |
| source_key | TEXT UNIQUE | `id` in `config/sources.yaml` |
| source_name, organisation, base_url | TEXT | |
| modality | TEXT | Registry expectation: api_csv, html_table, digital_pdf, scanned_pdf_ocr, voice_audio |
| licence | TEXT | ogl_india, official_unstated, third_party |
| update_frequency, status | TEXT | status: verified / needs_verification |

## document

| Field | Type | Notes |
|---|---|---|
| document_id | INTEGER PK | |
| source_id | INTEGER FK | |
| manifest_doc_id | TEXT UNIQUE | `data/manifest.csv` doc_id: `<plan item>@<sha8>` |
| document_name, document_url | TEXT | Title and exact retrieval URL (API: base URL + parameters) |
| file_path | TEXT | Under `data/raw/` |
| sha256 | TEXT UNIQUE | Identical re-downloads are recognised |
| page_count | INTEGER | |
| routed_modality | TEXT | What the router actually chose (may differ from the registry) |
| language | TEXT | en, hi, mixed (from the page probe) |
| collected_on | DATE | Our retrieval date |
| extraction_confidence | TEXT | Document level default |

## extraction_run and agent_step

| Field | Notes |
|---|---|
| extraction_run.run_id | uuid4; one per orchestrator invocation |
| trigger | cli, eval, demo |
| git_commit, model_name, adapter_path | Code and model that produced the rows; adapter NULL for baseline |
| inputs_attempted, inputs_completed, manual_interventions | Automation metrics, written by the orchestrator |
| agent_step.seq, agent, step_type, name | Ordered trace: decision, tool_call, tool_result, output, error, retry |
| agent_step.decided_by | rule, model or human |
| agent_step.payload_json, duration_ms | Arguments / result summary and time |

## location and commodity

| Field | Notes |
|---|---|
| location.district_code, district_name, district_name_hi | 33 districts + `CG-ALL` |
| location.place_name, place_type | mandi, sub_mandi, purchase_centre, godown, society, weather_point; NULL for district level |
| location.latitude, longitude | Weather points |
| location.predecessor_district_code | Parent of districts created 2012 / 2020 / 2022 (pending gazette verification) |
| commodity.commodity_key | paddy, maize, chana, tendu |
| commodity_alias.alias | Every observed spelling (Devanagari and English) |

## procurement

| Field | Type | Notes |
|---|---|---|
| kms_year | TEXT | e.g. 2024-25 |
| quantity_kind | TEXT | actual, estimated (FCS appendix 3), target, policy (MSP rows) |
| season_start_date, season_end_date | DATE | From the policy order |
| quantity_value, quantity_unit | REAL, TEXT | As published (metric_tonne, lakh_metric_tonne, quintal) |
| quantity_mt | REAL | Converted where possible |
| declared_rate, declared_rate_unit | REAL, TEXT | per_quintal or per_standard_bag |
| declared_rate_per_quintal | REAL | Only when the unit is per quintal |
| variety | TEXT | common, grade_a, or as written |
| centre_count | INTEGER | Purchase centres (the season they refer to is the row's kms_year) |
| farmer_count | INTEGER | Aggregate only |

## prices

`price_date`, `price_min`, `price_modal`, `price_max` (INR/quintal,
`price_unit`), `arrivals_tonnes`, `variety`; location is the mandi. Empty in
v2 (price sources gated).

## storage

| Field | Notes |
|---|---|
| facility_name | Godown or branch name as written |
| agency_type | state_warehousing, central_warehousing, fci, private_registered, mfp_federation, cooperative |
| capacity_value, capacity_unit | As published: CGMFP in standard_bag (वा.बो.) |
| capacity_mt | NULL for standard bags (a count, not a mass) |
| reference_year | Year the listing states (2025-26) |
| snapshot_date | Our collection date |

## advisories

`issue_date`, `valid_until`, `advisory_type` (weather, pest, irrigation,
sowing, harvest, departmental, nutrient, marketing), `language`,
`summary_text`, nullable `commodity_id` (crops outside the four in scope are
kept in the summary). One row per district the advisory names.

## weather_observation

`observation_date`, `precipitation_mm`, `temp_max_c`, `temp_min_c`,
`rel_humidity_pct`; location is a `weather_point` with lat/lon inside its
district. NASA POWER's −999 missing sentinel is stored as NULL.

## quarantine

| Field | Notes |
|---|---|
| target_table | Where the row would have gone |
| payload_json | Extracted fields, evidence, row index |
| failure_reason | `;` separated reasons from the validator, or `conflict_with_existing:{...}` |
| document_id, page_number, extraction_run_id, agent | Traceable like an accepted row |
