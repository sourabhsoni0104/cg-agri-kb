# 1. Sources, agents and responsibilities

Chhattisgarh, v2.

## 1.1 Why agents are grouped by artifact, not by source

Sources are grouped by **what the artifact needs to be read**, not by who
publishes it. The router decides from the file itself (suffix, text layer,
per page probe), never from the source id, because the evaluation supplies
unseen documents. The grouping that fell out of the real corpus:

| Agent | Artifact it reads | Why it is one group |
|---|---|---|
| Collector | URLs and API calls in `config/fetch_plan.yaml` | Same politeness, licence and manifest rules for every source |
| Router (supervisor) | Any collected artifact | One decision: which extraction agents, on which pages |
| Structured data | CSV, JSON, Excel, API exports | Columns already exist; mapping by name, no model |
| Web table | HTML tables | Same deterministic table mapper as OCR tables, but no OCR noise |
| Document | PDF pages with a usable text layer, incl. Kruti Dev pages | Text is extractable (after conversion); model maps prose to fields |
| OCR | Scanned or image-only PDF pages | Needs rotation, deskew, script choice, grid recovery before anything else |
| Validator | Candidates from every agent | One set of checks for every path, so rows are comparable |
| Loader | Accepted and rejected rows | The only writer; provenance and natural keys enforced in one place |

A document is not tied to one agent. The IMD bulletin needs **Document** for
14 pages (two of them Kruti Dev) and **OCR** for 3 image pages; one FCS
policy PDF is all OCR, but carries English Government of India appendices
that need a different OCR language. This is why routing is per page.

## 1.2 Every source mapped

Status legend: **demonstrated** = collected, extracted and loaded in the
v2 run; **gated** = agent path implemented and exercised, live access
blocked (reason given); **pending** = agent path exists for its modality,
artifact not yet in the fetch plan (v3 coverage).

| # | Source (`config/sources.yaml` id) | Language | Access | Agent(s) | Status | Note |
|---|---|---|---|---|---|---|
| 1 | `cg_fcs_procurement_policy` FCS paddy/maize policy orders | hi (+en appendices) | PDF download | Collector → Router → **OCR** (+model on prose) | **demonstrated** | KMS 2024-25 (47 p) and 2023-24 (67 p), all scanned |
| 2 | `cgmfp_federation` MFP Federation | hi, en | PDF download | **OCR** (godown list), **Document** (gazette, Kruti Dev) | **demonstrated** | Godown list: 315 of 325 rows loaded; gazette yields, correctly, zero facts |
| 3 | `cgswc` State Warehousing Corporation | en | HTML | **Web table** | **demonstrated** | 141 branches; 101 resolved to districts (gazetteer, 'attached to' parents, strict fuzzy spelling) |
| 4 | `imd_gkms` IMD Raipur agromet bulletin | hi, en, Kruti Dev | PDF download (refreshed twice weekly) | **Document** + **OCR** (+model) | **demonstrated** | Four page states in one file |
| 5 | `descg` Directorate of Economics and Statistics | hi | PDF download | **Document** | **demonstrated** (negative control) | GSDP press note: no in-scope facts, 0 rows expected and produced. Economic Survey is a 440 page scan, see 1.4 |
| 6 | `nasa_power` NASA POWER daily API | en | REST API (no key) | **Structured data** | **demonstrated** | 590 weather rows, 6 district HQ points |
| 7 | `agmarknet` Agmarknet 2.0 | en | JSON API behind CAPTCHA | Collector (manual item) → **Structured data** | **gated** | `TOKEN_OR_CAPTCHA_REQUIRED`; not circumvented. Human export → same agent |
| 8 | `ogd_mandi_prices` data.gov.in mandi prices | en | REST API (key) | Collector (API adapter) → **Structured data** | **gated** | Public sample key: "Rate limit exceeded". Needs `DATA_GOV_IN_API_KEY` |
| 9 | `ogd_procurement_centres` | en | REST API (key) | **Structured data** | pending (key) | Same adapter as #8 |
| 10 | `ogd_district_crop_production` | en | REST API (key) | **Structured data** | pending (key) | |
| 11 | `ogd_paddy_sown_area` | en | REST API (key) | **Structured data** | pending (key) | |
| 12 | `imd_agrimet` district crop advisories | en | HTML + session AJAX | **Web table** | gated | Form endpoints answer "You are not Authorised" without a browser session |
| 13 | `imd_public_api` | en | API | **Structured data** | pending | Needs IMD API registration |
| 14 | `icrisat_dld`, 15 `icrisat_apy` | en | CSV download | **Structured data** | pending | Historical backbone (ends ~2017) |
| 16 | `kcc_chakshu` Kisan Call Centre archive | en, hi | CSV export | **Structured data** | pending | Pre transcribed; audio path not needed |
| 17 | `upag`, 18 `bhuvan` | en | API | **Structured data** | pending (needs verification) | |
| 19 | `cg_agri_directorate` | en, hi | HTML | **Web table** | pending | |
| 20 | `cg_mandi_board` | en, hi | HTML | **Web table** | pending | Location dimension (mandi list) |
| 21 | `cg_khadya_pds` | hi, en | HTML | **Web table** | pending | Aggregate views only (no citizen records) |
| 22 | `enam`, 23 `fci_depots`, 24 `cg_seed_corp`, 25 `cg_revenue_bazar_bhav` | en/hi | HTML | **Web table** | pending (needs verification; #25 login gated) | |
| 26 | `wdra`, 27 `desagri_state_reports`, 28 `desagri_glance`, 29 `desagri_land_use`, 30 `igkv`, 31 `icar_kharif_advisories`, 32 `icar_dacp`, 33 `cg_revenue_agristats` | en/hi | PDF | Router → **Document** or **OCR** per page | pending | icar.gov.in and krishi.icar.gov.in timed out from our network during v2 |
| 34 | `icar_regional_languages` | hi, mixed | PDF (scanned) | **OCR** | pending | |
| 35 | `adhoc_upload` (new documents) | any | `--file` | Router decides | **demonstrated** | 4 unseen documents (DES MSP 2026-27, FCS milling policy, IMD press release, CGMFP herbals policy), §8 |

Nothing is unmapped: every registry row has an agent by modality. Six sources
are demonstrated end to end, two are gated with the gate exercised and
reported, and the rest are pending collection, which is v3 coverage work.

## 1.3 The agents

For each: sources, responsibility, inputs → outputs, models and tools with
the reason for each, decisions by **rule** vs **model**, status and limits.

### Collector (`src/agents/collector.py`)
- **Sources**: every fetch plan item. **Input**: plan item. **Output**: file
  under `data/raw/<source>/`, one `data/manifest.csv` row (URL, date, licence,
  language hint, pages, sha256).
- **Tools**: `requests` with robots.txt check (`urllib.robotparser`), per
  host 3 s interval (20 req/min, `config/selectors.yaml` policy), retry with
  backoff on 429/5xx (max 3); API adapters for NASA POWER and data.gov.in.
- **Rule decisions**: skip unchanged bytes (sha256), blocked by robots,
  manual pending (CAPTCHA items), retry. **No model.**
- **Limits**: cannot pass CAPTCHA or session gated forms (by design).

### Router / supervisor (`src/agents/router.py`, `src/orchestration/graph.py`)
- **Input**: artifact path. **Output**: agent list, pages per agent, document
  modality and language.
- **Tools**: `pdf_probe.probe_pdf` (PyMuPDF text layer + our probe).
- **Rule decisions**: everything. Per page labels `no_text_layer`,
  `image_only`, `legacy_krutidev`, `legacy_unknown`, `unicode_text`
  (`src/tools/pdf_probe.py`); then document vs OCR per page.
- **Why no model**: routing must be reproducible and is 100% correct on the
  corpus (tool_selection = 1.00, see evaluation); a 3B model choosing tools
  would add a failure mode where there is none.

### Structured data agent (`src/agents/structured.py`)
- **Sources**: NASA POWER (demonstrated), data.gov.in, Agmarknet export, ICRISAT, KCC.
- **Tools**: pandas. Column names matched to weather or price fields.
- **Model**: only when no layout is recognised (`model.map_columns`): the
  model names columns, code copies values.
- **Status**: 590/590 NASA rows loaded, 100% equal to the API CSV.

### Web table agent (`src/agents/webtable.py`)
- **Sources**: CGSWC (demonstrated), Directorate, Mandi Board pages.
- **Tools**: BeautifulSoup + lxml; the same `table_mapper` as OCR tables.
- **Limits**: CGSWC lists branches without districts; 40/141 branch towns
  are still not resolvable and are quarantined, not guessed.

### Document agent (`src/agents/document.py`)
- **Sources**: IMD bulletin, CGMFP gazette, DESCG press note; any text PDF.
- **Tools**: PyMuPDF text layer; `legacy_font.krutidev_to_unicode` (ours,
  Kruti Dev 010 table + i-matra and reph reordering); rule gate; the model.
- **Model**: Llama 3.2 3B Instruct (4 bit, MLX), greedy, with or without the
  QLoRA adapter. Chosen because Hindi is officially supported, the licence
  permits fine tuning and adapter redistribution, and it runs locally (no
  document leaves the machine, no API cost, reproducible).
- **Model decisions**: which values belong to which fields, which districts
  an advisory names, advisory type, the summary. **Rule decisions**: text
  path, Kruti conversion, page gate, document date, grounding, enums.

### OCR agent (`src/agents/ocr_agent.py`, `src/tools/ocr.py`)
- **Sources**: FCS policies, CGMFP godown list, image pages of IMD.
- **Tools**: Tesseract 5 (`hin` from tessdata_best + `eng`), OSD for rotation,
  OpenCV morphology for ruling lines, deskew, merged cell detection, cell
  OCR, the digit recipe, page cache.
- **Rule decisions**: rotation, deskew, OCR language, table vs prose, header
  mapping (fuzzy, Hindi/English synonyms), header reuse on continuation pages,
  district carry across pages, subtotal checks.
- **Model decisions**: prose fields (MSP, season dates, centre counts,
  estimates); column naming only when no header is recognised.
- **Limits**: two appendix digits are unreadable even by eye (flagged); OCR
  of district names in narrow cells still fails on some appendix rows
  (quarantined, never defaulted to state level); English appendix pages
  that pass the gate can yield a wrong model row (one in the v2 run).

### Validator (`src/agents/validator.py`, `src/validation/candidates.py`)
- One `validate_candidate` for every agent: district (exact, place
  gazetteer, fuzzy with margin, or explicit state level), commodity, units
  (tonne conversion only where one exists), KMS year, season date
  plausibility, ranges, price ordering, personal data guard. Flags rows in
  blocks whose subtotal disagrees. **No model.**

### Loader (`src/agents/loader.py`)
- The only writer. Full provenance block on every row, natural key,
  duplicate vs conflict distinction (conflicts are quarantined), document row
  keyed by sha256. **No model.**

## 1.4 What the real sources taught us about the registry

- Registry modality is an expectation, not a fact. DESCG is registered as
  `digital_pdf`, but its 2025-26 Economic Survey is a 440 page scan; CGMFP is
  registered as `scanned_pdf_ocr`, but its gazette has a (Kruti Dev) text
  layer. The router's per artifact decision is what is stored
  (`document.routed_modality`).
- Digital PDFs are rare among Chhattisgarh government sources. Of the seven
  PDFs collected, three are fully scanned, and the four with text layers all
  contain at least one non Unicode or broken page.
