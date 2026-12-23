"""Scanned documents, including Hindi.

Devanagari OCR is required, not optional: the evaluation tests at least one
non English document, and the procurement policy orders and Federation godown
lists are the state's primary Hindi sources.

Three things go wrong on these scans, and each has its own step here:

  orientation  FCS appendix 3 is a landscape table scanned onto a portrait
               page. Tesseract OSD gives the rotation; its *script* guess is
               not trusted (it called a Devanagari table Cyrillic at
               confidence 3.0), so script is decided separately.
  script       A Hindi policy PDF carries English Government of India letters
               as appendices. OCR with `hin` alone turns those into garbage.
               A fast low resolution pass counts Devanagari versus Latin
               characters and picks `hin+eng` or `eng` per page.
  tables       Full page OCR on a ruled table returns noise: the ruling lines
               break Tesseract's layout analysis. Ruling lines are detected
               with morphology, cells are cut out, and each cell is OCRed on
               its own, so every value keeps its row and column.

Everything from this path is written with extraction_confidence = low, so
v3 analysis can be re-run excluding it and the difference reported.
"""

from __future__ import annotations

import io
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pytesseract
from PIL import Image

from src import settings  # noqa: F401  (sets TESSDATA_PREFIX)
from src.tools.base import ExtractionUnit, ModalityTool, register

DPI = 300
OCR_VERSION = 10         # bump when any OCR step changes; invalidates the page cache
_DEV = re.compile(r"[ऀ-ॿ]")
_LAT = re.compile(r"[A-Za-z]")


def render(page, dpi: int = DPI) -> Image.Image:
    return Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png")))


def detect_rotation(img: Image.Image) -> tuple[int, float]:
    """Clockwise degrees needed to correct the page, and confidence."""
    try:
        osd = pytesseract.image_to_osd(img)
    except pytesseract.TesseractError:
        return 0, 0.0
    rot = int(re.search(r"Rotate: (\d+)", osd).group(1))
    conf = float(re.search(r"Orientation confidence: ([\d.]+)", osd).group(1))
    return rot, conf


def detect_script(img: Image.Image) -> tuple[str, dict]:
    """Pick the OCR language from a quick pass at reduced resolution."""
    small = img.copy()
    small.thumbnail((1400, 1400))
    txt = pytesseract.image_to_string(small, lang="hin+eng", config="--psm 3")
    dev, lat = len(_DEV.findall(txt)), len(_LAT.findall(txt))
    lang = "eng" if lat > 2 * dev and lat > 50 else "hin+eng"
    return lang, {"devanagari_chars": dev, "latin_chars": lat}


# Digit recipe, measured on the godown capacity column (49 cells): the hin
# model read 31/49 exactly, this recipe 49/49. The hin model treats a Latin
# "1" like the danda "।" and drops it, so 19000 becomes 9000. The English
# model with a whitelist, a single line page mode, an inner pad that clears
# the ruling and a white border does not.
DIGIT_CONFIG = "--psm 7 -c tessedit_char_whitelist=0123456789./-,()"
_HAS_DIGIT = re.compile(r"[0-9०-९]")


def _digit_read(img: Image.Image, box: tuple[int, int, int, int]) -> str:
    from PIL import ImageOps
    x0, y0, x1, y1 = box
    if x1 - x0 < 4 or y1 - y0 < 4:          # sliver cell left after padding
        return ""
    crop = ImageOps.expand(img.crop(box), border=20, fill="white")
    return pytesseract.image_to_string(crop, lang="eng", config=DIGIT_CONFIG).strip()


def _lost_leading_glyph(img: Image.Image, x: int, y: int, h: int) -> int:
    """Width to extend a digit token leftwards to recover a dropped leading "1".

    The hin model sometimes leaves the "1" out of the word box entirely
    ("14 नवंबर" read as "44" with a box that starts at the 4). Extend only when
    ink sits within an intra-number gap of the box; a full word space means the
    ink belongs to the previous word ("से 31" must not become 131)."""
    span = int(1.2 * h)
    x0 = max(0, x - span)
    if x0 >= x:
        return 0
    region = np.array(img.crop((x0, y, x, y + h)).convert("L")) < 128
    cols = region.any(axis=0)[::-1]          # walk leftwards from the box edge
    gap = 0
    while gap < len(cols) and not cols[gap]:
        gap += 1
    if gap == len(cols) or gap > 0.32 * h:      # measured: lost "1" 7-8px, word space 20px+ at h~34
        return 0
    run = gap
    blank = 0
    while run < len(cols):
        blank = blank + 1 if not cols[run] else 0
        if blank > 0.15 * h:
            break
        run += 1
    width = run - blank
    # A leading "1" is narrow. Anything wider is another glyph, leave it.
    return width + 2 if width - gap <= 0.45 * h else 0


_DEV_LETTER = re.compile(r"[\u0900-\u0963\u0970-\u097F]")   # Devanagari, minus digits and danda


def _is_subsequence(a: str, b: str) -> bool:
    it = iter(b)
    return all(ch in it for ch in a)


def _accept_reread(orig: str, new: str, ext: int, second: str | None = None) -> bool:
    """When to believe the digit recipe over the page read. Measured failure
    modes of an unconditional swap: "परिशिष्ट-3" became "-3" (the Devanagari
    word was thrown away) and "2023-24" became "1023-24" (an equal length
    substitution with nothing to justify it). Accept only when the original
    is digit junk (danda, Devanagari digits), when the re-read adds digits
    around the original ones (3 -> 31, 60 -> 160), when a dropped leading
    glyph was found to the left (44 -> 14), or for an equal length change in
    which every changed digit becomes 1, the hin model's systematic weakness
    (49.07.2024, 74, 2483, 20000 for 19.07.2024, 14, 2183, 10000), confirmed
    by a second, differently cropped digit read."""
    if _DEV_LETTER.search(orig):
        return False
    od, nd = re.sub(r"\D", "", orig), re.sub(r"\D", "", new)
    if not nd:
        return False
    if re.search(r"[^\d.,/\-()]", orig):
        return True
    if len(nd) > len(od) and _is_subsequence(od, nd):
        return True
    if ext > 0 and len(nd) >= len(od) and nd[1:] == od[1:] and nd[:1] == "1":
        return True
    if len(nd) == len(od) and all(a == b or b == "1" for a, b in zip(od, nd)):
        return second is not None and re.sub(r"\D", "", second) == nd
    return False


def ocr_text(img: Image.Image, lang: str, psm: int = 4) -> tuple[str, float, list[dict]]:
    """Page text, mean word confidence (0-100) and the digit corrections made.

    Text is rebuilt from word boxes so that every token containing a digit
    can be re-read with the digit recipe; prose numbers (dates, rates,
    quantities) are what the schema stores."""
    data = pytesseract.image_to_data(img, lang=lang, config=f"--psm {psm}",
                                     output_type=pytesseract.Output.DICT)
    lines: dict[tuple, list[str]] = {}
    confs: list[float] = []
    fixes: list[dict] = []
    for i, w in enumerate(data["text"]):
        if not w.strip():
            continue
        c = float(data["conf"][i])
        if c >= 0:
            confs.append(c)
        if _HAS_DIGIT.search(w):
            x, y, ww, h = (data[k][i] for k in ("left", "top", "width", "height"))
            ext = _lost_leading_glyph(img, x, y, h)
            reread = _digit_read(img, (x - 6 - ext, y - 6, x + ww + 6, y + h + 6))
            second = None
            if reread and re.sub(r"\D", "", reread) != re.sub(r"\D", "", w) and \
                    len(re.sub(r"\D", "", reread)) == len(re.sub(r"\D", "", w)):
                second = _digit_read(img, (x - 12 - ext, y - 10, x + ww + 12, y + h + 10))
            if reread and _HAS_DIGIT.search(reread) and reread != w and \
                    _accept_reread(w, reread, ext, second):
                fixes.append({"from": w, "to": reread, "extended_px": ext})
                w = reread
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(w)
    text = "\n".join(" ".join(ws) for ws in lines.values())
    return text, (sum(confs) / len(confs) if confs else 0.0), fixes


# ------------------------------------------------------------------ tables

@dataclass
class Grid:
    xs: list[int]          # vertical ruling positions, left to right
    ys: list[int]          # horizontal ruling positions, top to bottom
    # Merged cells: (r0, c0, r1, c1) inclusive, one per group of grid cells
    # whose shared rulings are absent on the page. Single cells are groups too.
    spans: list[tuple[int, int, int, int]] = None

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.ys) - 1, len(self.xs) - 1


def _spans(hor: np.ndarray, ver: np.ndarray, xs: list[int], ys: list[int]) -> list[tuple]:
    """Group grid cells across rulings that are missing on the page.

    A header such as "खरीफ वर्ष 2024-25 में अनुमानित धान उपार्जन" spans three
    grid rows; a district union name spans every godown row in its block.
    Cutting those at the grid would hand OCR three partial crops of one
    caption, which is where the garbled headers came from."""
    rows, cols = len(ys) - 1, len(xs) - 1
    parent = list(range(rows * cols))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[find(a)] = find(b)

    band = 4
    for r in range(1, rows):                       # ruling between row r-1 and r
        y = ys[r]
        for c in range(cols):
            seg = hor[max(0, y - band):y + band, xs[c] + band:xs[c + 1] - band]
            if seg.size == 0 or seg.any(axis=0).mean() < 0.5:
                union((r - 1) * cols + c, r * cols + c)
    for c in range(1, cols):                       # ruling between col c-1 and c
        x = xs[c]
        for r in range(rows):
            seg = ver[ys[r] + band:ys[r + 1] - band, max(0, x - band):x + band]
            if seg.size == 0 or seg.any(axis=1).mean() < 0.5:
                union(r * cols + c - 1, r * cols + c)
    groups: dict[int, list[tuple[int, int]]] = {}
    for r in range(rows):
        for c in range(cols):
            groups.setdefault(find(r * cols + c), []).append((r, c))
    out = []
    for cells in groups.values():
        rs, cs = [r for r, _ in cells], [c for _, c in cells]
        out.append((min(rs), min(cs), max(rs), max(cs)))
    return sorted(out)


def _line_positions(mask: np.ndarray, axis: int, min_frac: float, merge_px: int = 10) -> list[int]:
    prof = mask.sum(axis=axis) / 255.0
    length = mask.shape[axis]
    idx = np.where(prof > min_frac * length)[0]
    groups: list[list[int]] = []
    for i in idx:
        if groups and i - groups[-1][-1] <= merge_px:
            groups[-1].append(int(i))
        else:
            groups.append([int(i)])
    return [int(np.mean(g)) for g in groups]


def _masks(g: np.ndarray):
    import cv2
    bw = cv2.adaptiveThreshold(~g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2)
    h, w = bw.shape
    # A short closing first bridges the gaps in faint, broken scan lines (the
    # DES MSP notification's rulings vanished without it); 5 px is too short
    # to join neighbouring characters into a ruling.
    hb = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
    vb = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5)))
    hor = cv2.morphologyEx(hb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 30, 1)))
    ver = cv2.morphologyEx(vb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 40)))
    return hor, ver


def deskew(img: Image.Image) -> tuple[Image.Image, float]:
    """Straighten a page using the angle of its long horizontal strokes.

    FCS appendix 3 sits 0.66 degrees off horizontal after rotation; at that
    angle a ruling line spreads over several pixel rows and its projection
    falls below any sensible threshold, so no grid is found at all."""
    import cv2
    g = np.array(img.convert("L"))
    hor, _ = _masks(g)
    w = g.shape[1]
    lines = cv2.HoughLinesP(hor, 1, np.pi / 1800, 200, minLineLength=w // 6, maxLineGap=30)
    if lines is None:
        return img, 0.0
    L = np.asarray(lines).reshape(-1, 4)
    ang = np.degrees(np.arctan2(L[:, 3] - L[:, 1], L[:, 2] - L[:, 0]))
    ang = ang[np.abs(ang) < 5]
    if len(ang) < 5:
        return img, 0.0
    a = float(np.median(ang))
    if abs(a) < 0.1:
        return img, 0.0
    return img.rotate(a, resample=Image.BICUBIC, expand=False, fillcolor="white"), round(a, 2)


def skew_by_projection(img: Image.Image, limit: float = 8.0, step: float = 0.25) -> float:
    """Skew angle (degrees, PIL rotate convention) that makes text rows
    sharpest: the angle maximising the energy of the row projection profile.

    Fallback for `deskew`, whose ruling line detector sees no lines when a
    scan is tilted by more than a few degrees (KMS 2023-24 appendix 3 page 33
    sits 4.75 degrees off: deskew returned 0 and no grid was found)."""
    small = img.convert("L").copy()
    small.thumbnail((1200, 1200))
    inv = Image.fromarray(255 - np.array(small))
    best, best_angle = -1.0, 0.0
    for a in np.arange(-limit, limit + 1e-9, step):
        prof = np.array(inv.rotate(float(a), resample=Image.BILINEAR), dtype=np.float32).sum(axis=1)
        score = float(((prof[1:] - prof[:-1]) ** 2).sum())
        if score > best:
            best, best_angle = score, float(a)
    return round(best_angle, 2)


def detect_grid(img: Image.Image, min_rows: int = 3, min_cols: int = 3) -> Grid | None:
    """Ruled table grid, or None when the page is not a ruled table.

    Line coverage is measured against the table's own bounding box, not the
    page, so a table that fills two thirds of a landscape page still counts."""
    g = np.array(img.convert("L"))
    hor, ver = _masks(g)
    ys_all, xs_all = np.where((hor | ver) > 0)
    if len(xs_all) == 0:
        return None
    x0, x1, y0, y1 = xs_all.min(), xs_all.max() + 1, ys_all.min(), ys_all.max() + 1
    w = g.shape[1]
    ys = [y + y0 for y in _line_positions(hor[y0:y1, x0:x1], 1, 0.3)]
    xs = [x + x0 for x in _line_positions(ver[y0:y1, x0:x1], 0, 0.3)]
    # Drop page edge artefacts: a "column" narrower than 1.5% of the width.
    xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > 0.015 * w]
    if len(ys) - 1 < min_rows or len(xs) - 1 < min_cols:
        return None
    rows, cols = len(ys) - 1, len(xs) - 1
    spans = [sp for sp in _spans(hor, ver, xs, ys)
             if (sp[2] - sp[0] + 1) * (sp[3] - sp[1] + 1) <= 0.5 * rows * cols]
    return Grid(xs, ys, spans)


_NUM_CLEAN = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5",
                            "०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5",
                            "६": "6", "७": "7", "८": "8", "९": "9"})


def _ocr_cell(img: Image.Image, box: tuple[int, int, int, int], lang: str) -> str:
    x0, y0, x1, y1 = box
    pad = 4
    crop = img.crop((x0 + pad, y0 + pad, x1 - pad, y1 - pad))
    if crop.width < 8 or crop.height < 8:
        return ""
    arr = np.array(crop.convert("L"))
    # Blank cell: skip the OCR call. Absolute ink, not a fraction: a merged
    # district cell spanning 19 rows holds one short word and its ink
    # fraction is far below any sensible ratio threshold.
    if int((arr < 128).sum()) < 120:
        return ""
    txt = pytesseract.image_to_string(crop, lang=lang, config="--psm 6")
    txt = " ".join(txt.split())
    # Numeric cells: map look-alike glyphs, drop stray punctuation.
    if re.fullmatch(r"[\dOolIS|०-९.,\s]+", txt) and re.search(r"[\d०-९]", txt):
        txt = re.sub(r"[^\d.]", "", txt.translate(_NUM_CLEAN))
    return txt


def _is_numeric_cell(s: str) -> bool:
    return bool(s) and bool(re.fullmatch(r"[\d.,\-()\s\[\]|_]+", s)) and bool(re.search(r"\d", s))


def ocr_table(img: Image.Image, grid: Grid, lang: str, workers: int = 8) -> list[list[str]]:
    """Two passes. Pass 1 reads every cell with the page language. A column
    whose non empty cells are mostly numeric is then re-read with the digit
    recipe, because pass 1 drops leading 1s (measured 31/49 vs 49/49)."""
    spans = grid.spans or [(r, c, r, c) for r in range(grid.shape[0]) for c in range(grid.shape[1])]
    # A span that merges more than half the table is a missed ruling, not a
    # real merged cell; fall back to its individual cells.
    rows, cols = grid.shape
    safe = []
    for r0, c0, r1, c1 in spans:
        if (r1 - r0 + 1) * (c1 - c0 + 1) > 0.5 * rows * cols:
            safe += [(r, c, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        else:
            safe.append((r0, c0, r1, c1))
    boxes = [(r0, c0, (grid.xs[c0], grid.ys[r0], grid.xs[c1 + 1], grid.ys[r1 + 1]))
             for r0, c0, r1, c1 in safe]
    out = [["" for _ in range(cols)] for _ in range(rows)]
    with ThreadPoolExecutor(workers) as ex:
        for (r, c, _), txt in zip(boxes, ex.map(lambda b: _ocr_cell(img, b[2], lang), boxes)):
            out[r][c] = txt

    # Script constrained re-read. In a column that is mostly Devanagari, a
    # cell that came back as Latin letters ("Sez", "waz" for district names
    # in FCS appendix 3) is the English model winning inside hin+eng; the
    # Hindi model alone reads it again.
    if lang != "eng":
        for c in range(cols):
            filled = [out[r][c] for r in range(rows) if out[r][c]]
            dev = sum(bool(_DEV.search(v)) for v in filled)
            if len(filled) >= 3 and dev / len(filled) >= 0.6:
                redo_txt = [(r0, c0, b) for (r0, c0, b) in boxes
                            if c0 == c and re.search(r"[A-Za-z]{2,}", out[r0][c0])
                            and not _DEV.search(out[r0][c0])]
                with ThreadPoolExecutor(workers) as ex:
                    for (r0, c0, _), txt in zip(redo_txt, ex.map(
                            lambda b: _ocr_cell(img, b[2], "hin"), redo_txt)):
                        if _DEV.search(txt):
                            out[r0][c0] = txt

    numeric_cols = []
    for c in range(cols):
        filled = [out[r][c] for r in range(rows) if out[r][c]]
        if len(filled) >= 3 and sum(_is_numeric_cell(v) for v in filled) / len(filled) >= 0.6:
            numeric_cols.append(c)
    pad = 8
    redo = [(r, c, (grid.xs[c] + pad, grid.ys[r] + pad, grid.xs[c + 1] - pad, grid.ys[r + 1] - pad))
            for c in numeric_cols for r in range(rows) if re.search(r"\d{2,}", out[r][c])]
    def three_reads(b):
        from PIL import Image as _I, ImageOps
        crop = img.crop(b[2])
        up = crop.resize((crop.width * 2, crop.height * 2), _I.LANCZOS)
        word = pytesseract.image_to_string(ImageOps.expand(crop, border=20, fill="white"), lang="eng",
                                           config="--psm 8 -c tessedit_char_whitelist=0123456789").strip()
        upr = pytesseract.image_to_string(ImageOps.expand(up, border=40, fill="white"), lang="eng",
                                          config=DIGIT_CONFIG).strip()
        return _digit_read(img, b[2]), upr, word

    # Three digit reads per numeric cell (digit recipe, 2x upscaled, single
    # word mode) and a majority vote. Measured: on the 49 godown cells all
    # three agree; on the unseen milling policy the Korba cell read 3163567
    # once and 316567 twice (correct, now chosen); the Rajnandgaon cell has no
    # majority and is marked uncertain ("⁇a|b|c"), so its row is quarantined
    # instead of loading a wrong number.
    with ThreadPoolExecutor(workers) as ex:
        for (r, c, _), reads in zip(redo, ex.map(three_reads, redo)):
            digits = [re.sub(r"\D", "", x) for x in reads]
            if not digits[0]:
                continue
            votes = {d: digits.count(d) for d in digits if d}
            best, n = max(votes.items(), key=lambda kv: kv[1])
            if n >= 2:
                out[r][c] = reads[digits.index(best)]
            else:
                out[r][c] = "⁇" + "|".join(reads)
    return out


# ------------------------------------------------------------------ tool

@register
class OcrTool(ModalityTool):
    name = "ocr"
    needs_llm = True

    def read_page(self, page, page_number: int, document_name: str, document_url: str,
                  *, detect_tables: bool = True) -> ExtractionUnit:
        img = render(page)
        rot, rot_conf = detect_rotation(img)
        if rot:
            img = img.rotate(-rot, expand=True)   # OSD reports clockwise, PIL rotates counter clockwise
        img, skew = deskew(img)
        lang, script_counts = detect_script(img)
        grid = detect_grid(img) if detect_tables else None
        tables = [ocr_table(img, grid, lang)] if grid else []
        text, conf, fixes = ocr_text(img, lang)
        return ExtractionUnit(
            text=text, document_name=document_name, document_url=document_url,
            page_number=page_number, language="en" if lang == "eng" else "hi",
            tables=tables, extraction_confidence="low", method="ocr",
            meta={"rotation": rot, "rotation_confidence": rot_conf, "skew_deg": skew, "ocr_lang": lang,
                  "script_counts": script_counts, "mean_word_confidence": round(conf, 1),
                  "grid_shape": grid.shape if grid else None, "dpi": DPI,
                  "table_spans": [[list(x) for x in grid.spans]] if grid else [],
                  "digit_rereads": fixes})

    def read_page_cached(self, page, page_number: int, sha256: str, document_name: str,
                         document_url: str) -> tuple[ExtractionUnit, bool]:
        """OCR is the slowest step (9 s a prose page, ~28 s a table page), so
        results are cached by content hash, page and OCR_VERSION. A re-run of
        an unchanged document repeats no OCR; bumping OCR_VERSION invalidates."""
        import json
        from dataclasses import asdict
        path = settings.PROCESSED_DIR / "ocr_cache" / f"{sha256[:16]}_p{page_number}_v{OCR_VERSION}.json"
        if path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            d.update(document_name=document_name, document_url=document_url)
            return ExtractionUnit(**d), True
        unit = self.read_page(page, page_number, document_name, document_url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(unit), ensure_ascii=False), encoding="utf-8")
        return unit, False

    def read(self, path: str, pages: list[int] | None = None, **kwargs) -> list[ExtractionUnit]:
        import hashlib
        import pymupdf
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        with pymupdf.open(path) as doc:
            nums = pages or list(range(1, len(doc) + 1))
            return [self.read_page_cached(doc[n - 1], n, sha, kwargs.get("document_name", path),
                                          kwargs.get("document_url", path))[0] for n in nums]
