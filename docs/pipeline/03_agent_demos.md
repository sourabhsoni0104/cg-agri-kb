# 3. Individual agent traces

Every trace below is printed live from the database with

```
.venv/bin/python -m scripts.demo_trace <fetch plan item> --db db/snapshots/agri_v2.db
```

which shows **source input → agent decision → tool invocation → tool result
→ extracted output**, marks each decision `[rule]`, `[model]` or `[human]`,
and lists loaded rows (with page/row/evidence) and quarantined rows (with
reasons). Excerpts from the v2 snapshot run are in
`docs/pipeline/traces/`.

## 3.1 What each agent decides, and how

| Agent | Decided by rule (code) | Decided by the model |
|---|---|---|
| Collector | fetch method, robots, rate limit, retry, skip unchanged, manual pending | — |
| Router | modality, per page route (text / Kruti convert / OCR), agent set | — |
| Structured data | column → field mapping for known layouts, state filter, sentinel blanking | column naming for an unrecognised layout only |
| Web table | header → field mapping, row extraction | — |
| Document | text path, Kruti conversion, page gate, document date | which value fills which field; advisory districts, type, summary |
| OCR | rotation, deskew, language, grid, merged cells, digit re-read, header mapping and reuse, district carry, subtotal checks | prose fields on gated pages; column naming when no header is recognised |
| Validator | everything (district, units, dates, ranges, conflicts) | — |
| Loader | everything (keys, provenance, duplicate vs conflict) | — |

## 3.2 Agents and their difficult cases

| Agent | Real example | Difficult case shown and how it is handled |
|---|---|---|
| Collector | `nasa_power_kms_2024_25` (API, 6 points) | `agmarknet_cg_paddy_export`: CAPTCHA → `manual_pending`, counted as a manual intervention; `ogd_mandi_prices_cg`: missing key → `failed` with the reason; re-run of an unchanged file → `skip_unchanged` |
| Router | `imd_raipur_agromet_bulletin_latest` | One PDF, four page states → document pages 1-9, 12, 14-17 (Kruti Dev on 8-9), OCR pages 10, 11, 13 |
| OCR | `cgmfp_godown_list_2025_26` | Merged district union cells, continuation pages with unreadable headers (header reuse, district carry), the Bijapur subtotal that disagrees with its rows (flagged, kept as published) |
| OCR (+model) | `fcs_kms_2024_25_paddy_policy` | Appendix 3 rotated 270° and skewed 0.66°; digits re-read (14 नवंबर, 160 लाख); OCR damaged district names resolved by fuzzy match or quarantined (`रारेगटदिलाडंगढ़`) |
| Document (+model) | IMD bulletin pages 8-9 | Kruti Dev text converted before the model sees it; the model's district list is resolved by the validator; ungrounded numbers are nulled |
| Document | `cgmfp_tendu_gazette_2026`, `descg_gsdp_press_note_2025_26` | Documents with numbers but no in-scope facts → zero rows (task adherence) |
| Web table | `cgswc_branch_offices` | No district column: branch towns resolved through the place gazetteer; unknown towns quarantined, not guessed |
| Validator | all | `district_unresolved:below_threshold`, `unit_missing_or_unknown`, `season_start_outside_kms_year` |
| Loader | re-run | identical natural key → duplicate (skipped); different value → `conflict_with_existing` in quarantine |
