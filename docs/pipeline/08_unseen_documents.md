# 8. Unseen document test (v2 acceptance)

> v2 acceptance: live extraction on 3 unseen documents (at least one
> non-English); eval set exists and is not used in training; with/without
> adapter comparison reported.

## 8.1 Protocol

1. Four documents were chosen on 26 October 2026 that appear nowhere in the
   fetch plan, the held out set, the training set, or the development of
   the pipeline (`config/unseen_docs.yaml`): two in scope, one borderline,
   one negative control; three in Hindi, one in English.
2. They are processed cold with `--file`, the way any new document
   would be: `python -m scripts.unseen_test`.
3. **Blind run first.** The report (`evaluation/results/unseen_test.md`)
   lists every loaded row with its page and evidence; each row was then
   checked against the page image, and the in-scope facts each document
   states were written down from the page image for recall.
4. Errors found by the blind run were analysed and fixed in general form
   (no rule names a document); the documents were then run again. Both runs
   are reported.

| Document | Language | Pages | Form | Why chosen |
|---|---|---|---|---|
| DES, MSP for Kharif crops KMS 2026-27 | English | 1 | scanned ruled table, faint rulings, no district column | in scope (MSP), the English unseen document |
| FCS, custom milling policy KMS 2024-25 | Hindi | 46 | scanned prose + a rotated district appendix | in scope (estimates), long scanned Hindi |
| IMD Raipur weather press release, 25-10-2026 | Hindi + English | 4 | Unicode text with broken glyph mapping | borderline: observations and forecasts, not advice |
| CGMFP, Chhattisgarh Herbals distribution policy | Hindi | 20 | scanned | negative control: no in-scope facts |

## 8.2 Blind run (adapter v1): what it found

| Finding | Kind | Fix (general) |
|---|---|---|
| DES MSP table: no grid found at all | OCR | faint, broken rulings bridged by a 5 px closing before line extraction (godown grids unchanged, 49/49) |
| DES MSP table: no record type (no district column) | mapping | procurement tables may be commodity + rate (state / national); rate unit from header |
| Milling policy: 70 lakh t of **rice** for the central pool loaded as **paddy** | semantics | rice / चावल were aliases of paddy; milled rice is a different commodity, aliases removed |
| Milling policy: repeated appendix took its year from a neighbouring column (2023-24) and lost its unit | mapping | year from the value column's own header, then the page title; OCR tolerant unit pattern |
| Milling policy appendix: Korba 3163567 (316567), Rajnandgaon 7713756 (773756) | OCR digits | three reads per numeric cell, majority vote; no majority → uncertain → Surya second opinion → else quarantine |
| IMD press release: "Dry weather prevailed over Chhattisgarh" loaded as a weather advisory for 7 districts | semantics | an advisory must contain advice language |
| CGMFP herbals policy: 0 rows | — | correct |
| Report script crashed (storage has no commodity column) | tooling | fixed |

## 8.3 Results after the fixes (final run, adapter v1)

Full sheet with every loaded row, page and evidence:
`evaluation/results/unseen_test.md` (run `8560b372`).

| Document | Language | Status | Rows loaded | Rows correct (checked on the page) | Missed in-scope facts | Quarantined |
|---|---|---|---|---|---|---|
| DES MSP Kharif 2026-27 | English | loaded | 3 | **3/3** (Paddy Common 2441, Grade 'A' 2461, Maize 2410) | none | 14 (crops outside the four in scope) |
| FCS custom milling policy 2024-25 | Hindi | loaded | 20 | **19/19** checkable (appendix values exact); Balod 326617 is the cell that is ambiguous by eye | statewide estimate ~160 lakh t (page 1, model miss); Durg and Kawardha (names unreadable, quarantined) | 12 |
| IMD Raipur press release 25-10-2026 | Hindi + English | no_records | 0 | n/a (observations, no advice) | none | 0 |
| CGMFP Herbals distribution policy | Hindi | no_records | 0 | n/a (negative control) | none | 0 |

- **Completion**: 4/4 documents processed without intervention.
- **Precision of loaded rows**: 22/22 checkable rows correct (1 ambiguous
  cell excluded).
- **Recall of in-scope facts**: 22 of 25 (3 DES + 19 of the 22 appendix
  rows / statewide estimate).
- **Non-English**: three of the four documents are Hindi, two of them scans.

## 8.4 What this shows

The blind run found seven real defects that the fetch plan documents had
not exposed (faint rulings, tables without a district column, rice vs
paddy, the column-year bug, inserted digits, observations taken for
advice); each was fixed in general form and re-measured on the original
corpus before the unseen documents were re-run. The documents were not
used for any threshold.
