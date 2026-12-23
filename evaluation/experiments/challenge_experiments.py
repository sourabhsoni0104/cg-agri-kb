"""Reproduce the measurements behind docs/pipeline/challenge.md.

    python -m evaluation.experiments.challenge_experiments

Writes evaluation/results/challenge_experiments.json. Every reference value
here was read off the page image by a person (see the comments); none comes
from the pipeline.

  E1  text layer probe labels across the corpus
  E2  Kruti Dev pages: raw text layer vs converted, agreement with OCR
  E3  broken Unicode page: text layer vs Tesseract, CER on a transcribed span
  E4  digits in a scanned table: hin model vs the digit recipe (49 cells)
  E5  prose digits: page read vs page read + justified digit re-read
  E6  ruled table detection: img2table (open source) vs grid recovery
  E7  Tesseract OSD script detection on Devanagari scans
  E8  EasyOCR (deep learning, hi+en) on the E4 and E5 references
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time

import pymupdf
import pytesseract
from PIL import Image

from src import settings
from src.tools import ocr as O
from src.tools.legacy_font import krutidev_to_unicode
from src.tools.pdf_probe import probe_pdf

RAW = settings.RAW_DIR
IMD = next((RAW / "imd_gkms").glob("imd_raipur_agromet_bulletin_latest_*.pdf"))
GODOWN = next((RAW / "cgmfp_federation").glob("cgmfp_godown_list_2025_26_*.pdf"))
KMS2425 = next((RAW / "cg_fcs_procurement_policy").glob("fcs_kms_2024_25_paddy_policy_*.pdf"))
KMS2324 = next((RAW / "cg_fcs_procurement_policy").glob("fcs_kms_2023_24_paddy_maize_policy_*.pdf"))

# Godown list page 1, capacity column, godowns 1-46 (read from the image).
GODOWN_P1 = [1500, 4000, 19000, 4000, 19000, 46000, 16000, 8000, 2000, 2000, 2000, 19000, 19000,
             8000, 2000, 2000, 80000, 1338, 963, 4808, 10276, 1800, 19185, 3900, 8500, 3900, 3900,
             3500, 2500, 3900, 3900, 3900, 1030, 2500, 1030, 1030, 16300, 1030, 1030, 1030, 2500,
             10000, 19000, 2500, 2500, 1030, 1330, 19200, 19200]   # 46 godowns + 3 subtotals = 49 cells

# IMD bulletin page 1 header block, transcribed from the rendered page.
IMD_P1_GT = ("कृषि मौसम परामर्श बुलेटिन राज्य : छत्तीसगढ़ (बुलेटिन मे उल्लेखित सलाह विभिन्न एएमएफयू "
             "द्वारा तैयार की गई है) बुलेटिन संख्या 90/2026 जारी करने का दिनांक 19.10.2026")

# Prose digits on the two policy first/second pages, verified on the images.
PROSE_DIGITS = [(KMS2425, 1, "19.07.2024"), (KMS2425, 1, "14 नवंबर"), (KMS2425, 1, "31 जनवरी"),
                (KMS2425, 1, "सीमा 21"), (KMS2425, 1, "2300"), (KMS2425, 1, "2320"),
                (KMS2425, 2, "160 लाख"), (KMS2425, 2, "2739"),
                (KMS2324, 1, "2183"), (KMS2324, 1, "2203"), (KMS2324, 1, "2090"),
                (KMS2324, 1, "20.06.2023"), (KMS2324, 1, "28 फरवरी"),
                (KMS2324, 2, "2617"), (KMS2324, 2, "130 लाख"), (KMS2324, 2, "10000")]


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(pred: str, gt: str) -> float:
    p, g = " ".join(pred.split()), " ".join(gt.split())
    return round(lev(p, g) / len(g), 3)


def trigram_agreement(a: str, b: str) -> float:
    g = lambda s: {s[i:i + 3] for i in range(len(s) - 2)}
    A, B = g(" ".join(a.split())), g(" ".join(b.split()))
    return round(len(A & B) / max(1, len(A | B)), 3)


def e1_probe() -> dict:
    out = {}
    for p in sorted(RAW.rglob("*.pdf")):
        labels = {}
        for pr in probe_pdf(p):
            labels[pr.label] = labels.get(pr.label, 0) + 1
        out[p.name] = labels
    return out


def e2_kruti() -> dict:
    d = pymupdf.open(IMD)
    res = {}
    for n in (8, 9):
        raw = d[n - 1].get_text()
        ocr = pytesseract.image_to_string(O.render(d[n - 1], 200), lang="hin+eng", config="--psm 4")
        res[f"page_{n}"] = {"raw_vs_ocr": trigram_agreement(raw, ocr),
                            "converted_vs_ocr": trigram_agreement(krutidev_to_unicode(raw), ocr)}
    return res


def e3_broken_unicode() -> dict:
    d = pymupdf.open(IMD)
    p = d[0]
    r = p.rect
    clip = pymupdf.Rect(0, r.height * 0.08, r.width, r.height * 0.26)
    img = Image.open(io.BytesIO(p.get_pixmap(dpi=300, clip=clip).tobytes("png")))
    import pdfplumber
    with pdfplumber.open(IMD) as pdf:
        pl = pdf.pages[0].within_bbox((0, float(r.height) * 0.08, float(r.width), float(r.height) * 0.26)).extract_text() or ""
    return {"pymupdf_text_layer_cer": cer(p.get_text(clip=clip), IMD_P1_GT),
            "pdfplumber_text_layer_cer": cer(pl, IMD_P1_GT),
            "tesseract_hin_cer": cer(pytesseract.image_to_string(img, lang="hin", config="--psm 6"), IMD_P1_GT),
            "tesseract_hin_eng_cer": cer(pytesseract.image_to_string(img, lang="hin+eng", config="--psm 6"), IMD_P1_GT),
            "note": "text layer keeps 19.10.2026; OCR reads it as 9.0.20"}


def e4_table_digits() -> dict:
    d = pymupdf.open(GODOWN)
    img = O.render(d[0])
    grid = O.detect_grid(img)
    col = 7
    rows = list(range(3, 3 + len(GODOWN_P1)))
    boxes = [(grid.xs[col], grid.ys[r], grid.xs[col + 1], grid.ys[r + 1]) for r in rows]
    num = lambda s: int(re.sub(r"\D", "", s)) if re.sub(r"\D", "", s) else None
    hin = [num(pytesseract.image_to_string(img.crop((b[0] + 4, b[1] + 4, b[2] - 4, b[3] - 4)),
                                           lang="hin+eng", config="--psm 6")) for b in boxes]
    rec = [num(O._digit_read(img, (b[0] + 8, b[1] + 8, b[2] - 8, b[3] - 8))) for b in boxes]
    return {"cells": len(GODOWN_P1),
            "hin_eng_psm6_exact": sum(a == b for a, b in zip(hin, GODOWN_P1)),
            "digit_recipe_exact": sum(a == b for a, b in zip(rec, GODOWN_P1)),
            "hin_errors": [(g, h) for g, h in zip(GODOWN_P1, hin) if g != h][:12]}


def e5_prose_digits() -> dict:
    out = {"checks": len(PROSE_DIGITS), "page_read_only": 0, "with_reread": 0, "detail": []}
    cache = {}
    for path, n, want in PROSE_DIGITS:
        if (path, n) not in cache:
            d = pymupdf.open(path)
            img, _ = O.deskew(O.render(d[n - 1]))
            plain = pytesseract.image_to_string(img, lang="hin+eng", config="--psm 4")
            fixed, _, _ = O.ocr_text(img, "hin+eng")
            cache[(path, n)] = (" ".join(plain.split()), " ".join(fixed.split()))
        plain, fixed = cache[(path, n)]
        a, b = want in plain, want in fixed
        out["page_read_only"] += a
        out["with_reread"] += b
        out["detail"].append({"doc": path.name[:30], "page": n, "value": want, "page_read": a, "reread": b})
    return out


def e6_tables() -> dict:
    d = pymupdf.open(GODOWN)
    img = O.render(d[0])
    t = time.time()
    grid = O.detect_grid(img)
    ours = {"grid_shape": grid.shape if grid else None, "seconds": round(time.time() - t, 2)}
    res = {"ours": ours}
    try:
        from img2table.document import Image as I2TImage
        from img2table.ocr import TesseractOCR
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        tmp = settings.PROCESSED_DIR / "exp_godown_p1.png"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(buf.getvalue())
        ocr = TesseractOCR(n_threads=4, lang="hin+eng")
        for name, kw in (("default", dict(implicit_rows=False, borderless_tables=False)),
                         ("implicit_borderless", dict(implicit_rows=True, borderless_tables=True))):
            tabs = I2TImage(str(tmp)).extract_tables(ocr=ocr, min_confidence=1, **kw)
            res[f"img2table_{name}"] = {"tables_found": len(tabs),
                                        "shapes": [list(tb.df.shape) for tb in tabs]}
    except Exception as e:  # noqa: BLE001
        res["img2table_error"] = str(e)
    return res


def e7_osd() -> dict:
    out = []
    for path, n in ((GODOWN, 1), (KMS2425, 1), (KMS2425, 27)):
        d = pymupdf.open(path)
        osd = pytesseract.image_to_osd(O.render(d[n - 1]))
        script = re.search(r"Script: (\w+)", osd).group(1)
        sconf = float(re.search(r"Script confidence: ([\d.]+)", osd).group(1))
        rot = int(re.search(r"Rotate: (\d+)", osd).group(1))
        lang, counts = O.detect_script(O.render(d[n - 1]))
        out.append({"doc": path.name[:30], "page": n, "osd_script": script, "osd_script_conf": sconf,
                    "osd_rotate": rot, "our_lang": lang, "our_counts": counts})
    return {"pages": out}


def e8_easyocr() -> dict:
    """Same references as E4 (49 table cells) and E5 (16 prose values)."""
    try:
        import easyocr
    except ImportError:
        return {"skipped": "easyocr not installed (pip install -r requirements-experiments.txt)"}
    import numpy as np
    t0 = time.time()
    reader = easyocr.Reader(["hi", "en"], gpu=False, verbose=False)
    load_s = round(time.time() - t0, 1)
    d = pymupdf.open(GODOWN)
    img = O.render(d[0])
    grid = O.detect_grid(img)
    col = 7
    rows = list(range(3, 3 + len(GODOWN_P1)))
    t0 = time.time()
    got = []
    for r in rows:
        crop = img.crop((grid.xs[col] + 8, grid.ys[r] + 8, grid.xs[col + 1] - 8, grid.ys[r + 1] - 8))
        txt = " ".join(reader.readtext(np.array(crop.convert("RGB")), detail=0, allowlist="0123456789"))
        got.append(int(re.sub(r"\D", "", txt)) if re.sub(r"\D", "", txt) else None)
    cells_s = round(time.time() - t0, 1)
    prose = {"checks": len(PROSE_DIGITS), "found": 0, "detail": []}
    t0 = time.time()
    cache = {}
    for path, n, want in PROSE_DIGITS:
        if (path, n) not in cache:
            page_img, _ = O.deskew(O.render(pymupdf.open(path)[n - 1]))
            cache[(path, n)] = " ".join(reader.readtext(np.array(page_img.convert("RGB")), detail=0,
                                                        paragraph=True))
        hit = want in " ".join(cache[(path, n)].split())
        prose["found"] += hit
        prose["detail"].append({"value": want, "found": hit})
    prose_s = round(time.time() - t0, 1)
    return {"model_load_s": load_s,
            "table_cells_exact": sum(a == b for a, b in zip(got, GODOWN_P1)), "table_cells": len(GODOWN_P1),
            "table_seconds": cells_s, "table_errors": [(g, h) for g, h in zip(GODOWN_P1, got) if g != h][:12],
            "prose_values_found": prose["found"], "prose_values": prose["checks"], "prose_seconds": prose_s,
            "prose_detail": prose["detail"], "device": "cpu"}


def main() -> None:
    import sys
    only = sys.argv[1:]
    out = settings.ROOT / "evaluation" / "results" / "challenge_experiments.json"
    res = json.loads(out.read_text()) if only and out.exists() else {}
    for name, fn in (("E1_probe_labels", e1_probe), ("E2_kruti_conversion", e2_kruti),
                     ("E3_broken_unicode", e3_broken_unicode), ("E4_table_digits", e4_table_digits),
                     ("E5_prose_digits", e5_prose_digits), ("E6_table_detection", e6_tables),
                     ("E7_osd_script", e7_osd), ("E8_easyocr", e8_easyocr)):
        if only and name.split("_")[0] not in only:
            continue
        t = time.time()
        res[name] = fn()
        print(f"{name} ({time.time() - t:.0f}s): {json.dumps(res[name], ensure_ascii=False)[:400]}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
