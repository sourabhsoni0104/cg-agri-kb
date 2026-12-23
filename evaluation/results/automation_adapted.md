### Run `4f2cfe75-7879-4fd5-a324-79fb6f48df85`

- Model: `mlx-community/Llama-3.2-3B-Instruct-4bit + models/adapters/cg-agri-extract-v1`; wall time 310.3 s
- **Inputs completed without manual intervention / attempted: 9 / 11 = 0.82**
- Rows loaded 1058; rows quarantined 102 (quarantine share 0.088)
- Model calls 47; pages skipped by the rule gate (no model call) 113, pages sent to the model 22
- OCR pages 125, served from cache 125
- Retries 0; escalations to OCR 0; duplicate rows skipped 0; conflicts 0

| Stage | seconds |
|---|---|
| ocr | 213.2 |
| document | 61.5 |
| collect | 34.8 |
| route | 0.6 |
| loader | 0.1 |
| structured_data | 0.0 |
| validator | 0.0 |
| web_table | 0.0 |

| Item | status | agents | rows | quarantined | model calls | OCR pages (cached) | s |
|---|---|---|---|---|---|---|---|
| fcs_kms_2024_25_paddy_policy | loaded | ocr | 22 | 23 | 17 | 47 (47) | 88.7 |
| fcs_kms_2023_24_paddy_maize_policy | loaded | ocr | 5 | 24 | 13 | 67 (67) | 67.6 |
| cgmfp_tendu_gazette_2026 | no_records | document | 0 | 0 | 0 | 0 (0) | 0.8 |
| cgmfp_godown_list_2025_26 | loaded | ocr | 316 | 11 | 0 | 8 (8) | 54.3 |
| cgswc_branch_offices | loaded | web_table | 101 | 40 | 0 | 0 (0) | 0.5 |
| imd_raipur_agromet_bulletin_latest | loaded | document,ocr | 24 | 4 | 17 | 3 (3) | 75.8 |
| descg_gsdp_press_note_2025_26 | no_records | document | 0 | 0 | 0 | 0 (0) | 0.9 |
| nasa_power_kms_2024_25 | loaded | structured_data | 552 | 0 | 0 | 0 (0) | 16.3 |
| nasa_power_oct_2026 | loaded | structured_data | 38 | 0 | 0 | 0 (0) | 5.4 |
| agmarknet_cg_paddy_export | manual_pending | - | 0 | 0 | 0 | 0 (0) | 0.0 |
| ogd_mandi_prices_cg | failed | - | 0 | 0 | 0 | 0 (0) | 0.0 |

Manual interventions needed:
- `agmarknet_cg_paddy_export` (manual_pending): download the Agmarknet report by hand (CAPTCHA protected API)
- `ogd_mandi_prices_cg` (failed): register for a personal data.gov.in API key
