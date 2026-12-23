# 2. Challenge: Hindi government PDFs whose text cannot be trusted, and the numbers inside them

All numbers below are reproduced by
`python -m evaluation.experiments.challenge_experiments`
(output: `evaluation/results/challenge_experiments.json`). Reference values
were read off the page images by a person.

## 2.1 The challenge as we found it

We planned for "scanned Hindi PDFs need OCR". The real corpus is harder in
two specific ways.

**(a) The text layer lies.** A Chhattisgarh or IMD PDF page is in one of five
states, and three of them look like a healthy digital PDF to a character
count router:

| State | Example in our corpus | What extraction returns |
|---|---|---|
| No text layer (scan) | FCS policies (114 pages), CGMFP godown list | nothing |
| Legacy font: Kruti Dev | IMD bulletin pp 8-9, CGMFP gazette body, DESCG press note pp 2-3 | `fdlkuksa dks lykg` for किसानों को सलाह |
| Legacy font: unknown | CGMFP gazette header | `“ârkÂàçy qàçÐ¹þ` |
| Unicode, broken glyph map | IMD bulletin pp 1-7, 12-17 | षिभिन्न for विभिन्न, द्िारा for द्वारा |
| Image only | IMD maps pp 10-11, 13 | a caption |

One file (the IMD bulletin) contains four of these states, so the decision
has to be made **per page**.

**(b) The values we store are the digits OCR gets wrong.** Everything the
schema keeps is a number or date: rates, quantities, capacities, season
dates. Tesseract's Hindi model reads Hindi prose well (mean word confidence
89 on FCS page 1) but systematically misreads Latin digits in these
documents: a leading `1` is dropped or read as `4`, `7` or `2`. The result is
not a gap, it is a **plausible wrong number**: 19000 becomes 9000, 14
November becomes 44 November, the 2023-24 maize estimate of 10000 tonnes
becomes 20000.

Geographic names are the third, smaller part: OCR damages district names
(`दन्तेदाड़ा`), and CGMFP organises godowns by forest division unions
(`पूर्व भानुप्रतापपुर`, `केशकाल`) that are not revenue districts.

## 2.2 What existing approaches address, and what they leave open

| Approach | What it addresses | What remains, for our sources |
|---|---|---|
| Tesseract LSTM OCR (Smith, 2007; LSTM engine since v4) with `hin` traineddata | Devanagari text recognition | Its OSD script detector is unreliable on these scans (E7: called a Devanagari table *Cyrillic*, confidence 3.0); the `hin` model mis-reads Latin digits (E4, E5). These are properties of the released models on this kind of document, i.e. a limitation of existing tools, not of our code. |
| Multilingual Indic OCR research (e.g. Mathew, Jain & Jawahar, DAS 2016) | Recognition across Indic scripts with LSTM models | Evaluated on Indic text lines; mixed Latin digits inside Devanagari government forms and table cells are not the target. |
| Table structure recognition: TableBank (Li et al., 2020), PubTables-1M / Table Transformer (Smock et al., CVPR 2022) | Learned detection of table structure in document images | Trained mostly on English born-digital or scientific tables; not tested by us here (size). |
| Rule based table extraction from images: **img2table** (open source) | Ruled table detection + OCR | **Tested (E6): found no table** on the CGMFP godown scan in either its default or borderless/implicit-row configuration. |
| Transformer OCR: **Surya** (open source), Docling (Auer et al., 2024) | Layout, OCR, tables, reading order with learned models | **Surya tested (E9): 49/49 table digits and 16/16 prose values with no tuning**, but ~10x slower per page than Tesseract and it pins library versions the pipeline cannot share. Used as a second opinion on uncertain cells (2.3). Docling not run (model size). |
| PDF text extraction: PyMuPDF, pdfplumber | Text layers | Both return whatever the font's ToUnicode map says. On the broken IMD page pdfplumber's CER was **0.54**, PyMuPDF's **0.30** (E3); neither can detect Kruti Dev. |
| Kruti Dev → Unicode converters (widely used mapping tables) | Legacy font text | Practitioner tools without a published evaluation; they convert whole strings, which garbles the English and Unicode lines that share a page with Kruti text. |
| Toponym resolution (Gritta et al., 2018, survey of geoparsing) | Matching place mentions to gazetteer entries | General gazetteers do not list CGMFP unions or Chhattisgarh's 2022 districts in Devanagari; OCR noise is not modelled. |
| LLM extraction with LoRA / QLoRA (Hu et al., 2021; Dettmers et al., 2023) | Adapting a small model cheaply | A model can only extract the digits it is given; it cannot repair `9000` into `19000`. Digit errors must be fixed *before* the model. |

## 2.3 What we selected and why

1. **Per page text layer probe** (`src/tools/pdf_probe.py`): script ratios,
   Latin-1 glyph share, Kruti Dev function word score, invalid Devanagari
   sequence rate. Cheap (no OCR), so it runs on every page.
2. **Our own Kruti Dev converter** (`src/tools/legacy_font.py`): the standard
   Kruti Dev 010 table plus i-matra and reph reordering, applied **line by
   line and token by token** so that Unicode lines, `DATE 8/1/2025`, `File
   No.:GENCOR-35/...`, `GSDP(Gross State` and `(N:P:K)` survive. Conversion
   rather than OCR because it is exact where the mapping is known and keeps
   digits that OCR loses.
3. **Keep the broken Unicode text layer** rather than OCR it: measured lower
   CER (0.30 vs 0.54) and it keeps `19.10.2026`, which OCR reads as `9.0.20`.
   Pages are marked medium confidence.
4. **OCR pipeline for scans** (`src/tools/ocr.py`): OSD rotation only (not
   script), Hough deskew (0.66° hid every ruling line on appendix 3), our own
   script choice from a fast Devanagari/Latin character count, morphology
   based grid recovery with **merged cell detection** (missing rulings), cell
   level OCR, and a **digit recipe**: English model, single line mode, digit
   whitelist, inner padding and white border.
5. **Justified digit re-read**: every page token containing a digit is
   re-read with the digit recipe, and the re-read is only accepted when the
   original is digit junk, when it adds digits around the original
   (60 → 160), when a dropped leading glyph is found within an intra-number
   gap (44 → 14, but `से 31` must not become 131), or when every change is
   to `1` **and a second, differently cropped read agrees**. Each rule was
   added after a measured failure of the simpler one.
6. **Second opinion where unsure** (`src/agents/ocr_agent.py`): numeric
   cells are read three ways (digit recipe, 2x upscaled, single word) and a
   majority taken; a cell with no majority, and a district cell that is
   empty or refused, is re-read by Surya in its own environment. The
   re-read is used only if it parses or resolves; otherwise the row is
   quarantined as `uncertain_digits` / `district_unresolved`. On the unseen
   milling appendix this turned Korba 3163567 into 316567 (vote) and
   Rajnandgaon 7713756 into 773756 (Surya), and recovered मुंगेली and
   सारंगढ़-बिलाईगढ़ from garbled cells.
7. **Geography**: fuzzy district match with a score threshold *and* a margin
   over the next district (refuse when ambiguous), direction prefix stripping,
   and a place gazetteer built from the Agmarknet market list (185 places)
   plus a short manual reference list of forest division names.

## 2.4 What we tested and what we learned

| # | Experiment | Result |
|---|---|---|
| E2 | Kruti Dev pages: trigram agreement of text with OCR | raw **0.047 / 0.011** → converted **0.804 / 0.774** |
| E3 | Broken Unicode header span, CER | PyMuPDF **0.296**, pdfplumber 0.543, Tesseract hin 0.543, hin+eng 0.617 |
| E4 | Godown capacity column, 49 cells exact | Tesseract hin+eng **25/49**; digit recipe **49/49** |
| E5 | 16 verified prose values on FCS pages 1-2 | page read **7/16**; with justified re-read **16/16** |
| E6 | Ruled table detection, godown page 1 | img2table **0 tables** (2 configs); ours **53 × 9 grid**, 0.12 s |
| E7 | OSD script on 3 scanned pages | wrong or near zero confidence; our counter picks the right language |
| E8 | EasyOCR (deep learning, hi+en) on E4/E5 | not measurable: its model weights host (GitHub release assets) resets connections from our network |
| E9 | **Surya OCR 0.17** on E4/E5 | **49/49** table cells, **16/16** prose values, no tuning; 0.5 s/cell, 16 s/page (Tesseract ~9 s/page) |
| — | Adapter vs baseline on the held out set | see `docs/pipeline/05_evaluation.md` |

What we learned:
- The decisive failure is **silent**: wrong digits that look right. The
  evaluation therefore reports *value precision* (loaded values that are
  right) separately from coverage (values found).
- Every unconditional fix created a new error (`परिशिष्ट-3` → `-3`,
  `2023-24` → `1023-24`). Accepting a correction needs evidence.
- Some values are not recoverable: two appendix digits are ambiguous to a
  human reader. They are flagged, not guessed.

## 2.5 Limitations: existing research vs our implementation

- **Existing tools**: Tesseract `hin`'s Latin digit errors and unreliable OSD
  script detection; img2table's failure on these scans; PDF libraries'
  dependence on the embedded ToUnicode map. These we measured.
- **Our implementation**: the place gazetteer is incomplete (40/141 CGSWC
  branches unresolved); district names in narrow OCR cells still fail on
  some appendix rows (15/20 appendix values loaded exactly); Docling and Table Transformer were not compared;
  the unknown legacy font (gazette header) is routed to OCR without a
  converter; Surya is used only as a second opinion (speed), so cells the
  fast path is wrongly confident about are not re-checked; Kruti Dev detection uses a function word list and would miss a
  page of pure tables in Kruti Dev.

## References

- Smith, R. (2007). An overview of the Tesseract OCR engine. *ICDAR*.
- Mathew, M., Jain, A. K., & Jawahar, C. V. (2016). Multilingual OCR for Indic scripts. *DAS*.
- Li, M. et al. (2020). TableBank: Table benchmark for image-based table detection and recognition. *LREC*.
- Smock, B., Pesala, R., & Abraham, R. (2022). PubTables-1M: Towards comprehensive table extraction from unstructured documents. *CVPR*.
- Auer, C. et al. (2024). Docling Technical Report. arXiv:2408.09869.
- Gritta, M., Pilehvar, M. T., Limsopatham, N., & Collier, N. (2018). What's missing in geographical parsing? *Language Resources and Evaluation*.
- Hu, E. J. et al. (2021). LoRA: Low-rank adaptation of large language models. arXiv:2106.09685.
- Dettmers, T. et al. (2023). QLoRA: Efficient finetuning of quantized LLMs. *NeurIPS*.
- Paruchuri, V. Surya: OCR, layout and table recognition toolkit (open source, github.com/VikParuchuri/surya), v0.17.
- Open source tools used or tested: Tesseract 5.5, PyMuPDF, pdfplumber, OpenCV, img2table, Surya, EasyOCR (attempted), rapidfuzz, truststore, LangGraph, agentevals, LangSmith, MLX / mlx-lm.
