# 6. Automation

Computed by `scripts/automation_report.py` from the run summary and the
run's database rows (not written by hand). Full per item tables:
`evaluation/results/automation_adapted.md`, `automation_baseline.md`.

## 6.1 Headline (adapted run, fetch plan of 11 items)

| Metric | Value |
|---|---|
| **Inputs completed without manual intervention / inputs attempted** | **9 / 11 = 0.82** |
| Manual interventions required | 2 (both access gates, below) |
| Rows loaded / quarantined | 1058 / 102 (quarantine share 0.088; baseline model 0.113) |
| Model calls | 47; 113 pages skipped by the rule gate, 22 pages sent to the model |
| Surya second opinions | only on unsure cells (numeric cells without a majority, refused district cells), one batched call per page |
| Retries / escalations to OCR | 0 / 0 in the final runs (paths exercised by `tests/test_orchestration.py`) |
| Wall time, OCR cache warm | 310 s |
| Cold start OCR cost (first run on new scans) | 125 pages, ~1600 s of Tesseract time (3 workers ≈ 9-12 min) |
| Unseen documents (§8) | 4 / 4 completed without intervention |

## 6.2 Step by step: what is manual

| Step | Automated? | Notes |
|---|---|---|
| Source selection | Manual, once | Fetch plan entries are written by hand (source inventory → `config/fetch_plan.yaml`). Not per run. |
| Downloading | Automatic | robots.txt, rate limit, retry, unchanged skip. Two exceptions below. |
| Routing | Automatic | Per page, rule based, 1.00 tool selection |
| Extraction | Automatic | OCR, Kruti conversion, table mapping, model extraction |
| Correction | None per run | No human edits values. One time reference data: 25 Hindi forest division / town names in `places.csv` (source `manual_reference`), 6 towns from a cached OpenStreetMap lookup (`osm_nominatim`, no new requests) |
| Database insertion | Automatic | Validator + loader; quarantine instead of manual triage |

Manual interventions and their purpose:
1. `agmarknet_cg_paddy_export`: download the Agmarknet daily price report
   by hand. The API requires a CAPTCHA (`TOKEN_OR_CAPTCHA_REQUIRED`); the
   pipeline does not circumvent it. When the file is placed, the run counts
   it as a manual intervention and the structured data agent processes it.
2. `ogd_mandi_prices_cg`: register a personal data.gov.in key
   (`DATA_GOV_IN_API_KEY`); the public sample key is rate limited. One time.

## 6.3 Unnecessary calls, repeated work, retries

- **Model calls avoided**: the rule gate skipped 113 of 135 text/OCR pages
  (pages with no number next to a unit, and no advisory vocabulary).
- **Repeated OCR avoided**: all 125 OCR pages came from the page cache
  (content hash + page + OCR version); a re-run repeats no OCR.
- **Repeated downloads avoided**: unchanged artifacts are recognised by
  sha256 (`skip_unchanged`), and with `--force` absent an already extracted
  document is skipped entirely (`already_loaded`).
- **Still wasteful**: the model is called on noisy English appendix pages
  (FCS GoI letters) that pass the gate; one produced a wrong row. On 2023-24
  page 2 the model is called per record type even when a page holds only
  procurement prose. Retries: none needed in the final runs; the retry and
  escalation paths were exercised during development (one model output
  shape crashed the OCR agent twice before it was made tolerant).

## 6.4 Remaining barriers to automation

| Barrier | Effect | Path |
|---|---|---|
| CAPTCHA on Agmarknet price report | Prices need a manual export | Manual export per season, or data.gov.in key |
| data.gov.in key | 4 OGD sources pending | One time registration |
| IMD Agrimet session gated forms | District advisories via Agrimet pending | Use the IMD GKMS bulletin (done) |
| icar.gov.in unreachable from our network | ICAR advisories pending | Retry / mirror |
| Gazetteer coverage | 40 CGSWC branch towns quarantined (was 67 before parent/fuzzy resolution) | Extend `places.csv` from a Census / LGD town list |
| Live sources change under the evaluation | the IMD bulletin was re-issued during v2 (90 → 91/2026) | references kept per issue (sha256); new issues need a checked reference before they score |
| Eval label verification | Ground truth drafted, not yet verified | Manual sign off (`verified_by`) |
