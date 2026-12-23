# v3 summary (v3_adapted)

Run `beaa884b-70b7-4899-bc0b-847a72567b28`, mlx-community/Llama-3.2-3B-Instruct-4bit + models/adapters/cg-agri-extract-v1.

| Agent | n | P | R | F1 | Provenance | Tool sel. | Task compl. |
|---|---|---|---|---|---|---|---|
| OCR: scanned Hindi district tables | 66 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| OCR: scanned Hindi godown list (p. 1) | 46 | 1.00 | 0.87 | 0.93 | 1.00 | 1.00 | 1.00 |
| OCR + LLM: MSP in policy prose | 5 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| Document + LLM: advisories (held-out spans) | 9 | 0.85 | 0.87 | 0.86 | 1.00 | 1.00 | 1.00 |
| Web table: CGSWC branches (HTML) | 141 | 1.00 | 0.72 | 0.83 | 1.00 | 1.00 | 1.00 |
| Structured data: NASA POWER API | 17853 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| **Macro-average** | | **0.97** | **0.91** | **0.94** | **1.00** | **1.00** | **1.00** |

## Appendix tables, v2 vs v3

- KMS 2023-24 appendix 3 (pages 32-33): v2 0/33 correct (0 loaded); v3 33/33 (33 loaded); loaded sum 13,000,370 vs printed 13,000,369
- KMS 2024-25 appendix 3 (pages 27-28): v2 19/33 correct (19 loaded); v3 33/33 (33 loaded); loaded sum 16,000,000 vs printed 16,000,000

Rows loaded 18358, quarantined 66: {'required_field_missing': 50, 'no_measure': 11, 'district_unresolved': 4, 'unit_missing_or_unknown': 1}
Table engines: {'district_by_elimination': 12, 'agree': 42, 'disagree': 3, 'surya_only': 19, 'tesseract_only': 0, 'aligned_by_row': 4, 'surya_unplaced': 0, 'tesseract_unplaced': 2, 'district_from_surya': 7, 'resolved_by_column_total': 7, 'column_total_ok': 2}
Automation: {'inputs_attempted': 16, 'inputs_completed_automatically': 14, 'manual_items': ['agmarknet_cg_paddy_export']}
Query evaluation: 10/10
Provenance accuracy: 1.0
