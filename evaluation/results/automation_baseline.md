### Run `3cb3e47d-501c-408a-8b8f-7031d1e9b4e8`

- Model: `mlx-community/Llama-3.2-3B-Instruct-4bit`; wall time 286.1 s
- **Inputs completed without manual intervention / attempted: 9 / 11 = 0.82**
- Rows loaded 1038; rows quarantined 132 (quarantine share 0.113)
- Model calls 47; pages skipped by the rule gate (no model call) 112, pages sent to the model 22
- OCR pages 125, served from cache 125
- Retries 0; escalations to OCR 0; duplicate rows skipped 0; conflicts 0

| Stage | seconds |
|---|---|
| ocr | 185.3 |
| document | 70.5 |
| collect | 29.4 |
| route | 0.6 |
| loader | 0.1 |
| structured_data | 0.0 |
| validator | 0.0 |
| web_table | 0.0 |

| Item | status | agents | rows | quarantined | model calls | OCR pages (cached) | s |
|---|---|---|---|---|---|---|---|
| fcs_kms_2024_25_paddy_policy | loaded | ocr | 21 | 55 | 17 | 47 (47) | 74.3 |
| fcs_kms_2023_24_paddy_maize_policy | no_records | ocr | 0 | 22 | 13 | 67 (67) | 49.2 |
| cgmfp_tendu_gazette_2026 | no_records | document | 0 | 0 | 0 | 0 (0) | 0.7 |
| cgmfp_godown_list_2025_26 | loaded | ocr | 316 | 11 | 0 | 8 (8) | 54.9 |
| cgswc_branch_offices | loaded | web_table | 101 | 40 | 0 | 0 (0) | 0.6 |
| imd_raipur_agromet_bulletin_latest | loaded | document,ocr | 10 | 4 | 17 | 3 (3) | 83.7 |
| descg_gsdp_press_note_2025_26 | no_records | document | 0 | 0 | 0 | 0 (0) | 1.0 |
| nasa_power_kms_2024_25 | loaded | structured_data | 552 | 0 | 0 | 0 (0) | 15.8 |
| nasa_power_oct_2026 | loaded | structured_data | 38 | 0 | 0 | 0 (0) | 5.8 |
| agmarknet_cg_paddy_export | manual_pending | - | 0 | 0 | 0 | 0 (0) | 0.0 |
| ogd_mandi_prices_cg | failed | - | 0 | 0 | 0 | 0 (0) | 0.0 |

Manual interventions needed:
- `agmarknet_cg_paddy_export` (manual_pending): download the Agmarknet report by hand (CAPTCHA protected API)
- `ogd_mandi_prices_cg` (failed): register for a personal data.gov.in API key
