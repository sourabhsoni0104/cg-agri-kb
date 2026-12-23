"""Page level text layer probe for PDFs.

A character count is not enough to decide between the text path and OCR.
Measured on the v2 corpus (docs/pipeline/challenge.md), a Hindi
government PDF page is in one of five states:

  no_text_layer     scanned image. FCS policy orders, CGMFP godown list.
  legacy_krutidev   text layer in Kruti Dev, a pre Unicode font on ASCII code
                    points. IMD bulletin pages 8-9. Converts exactly.
  legacy_unknown    text layer in another legacy font (Latin-1 range glyphs).
                    CGMFP tendu gazette. No converter, so OCR.
  unicode_text      proper Unicode. May still carry broken glyph mappings
                    (IMD page 1 reads षिभिन्न for विभिन्न); `invalid_seq_rate`
                    measures that, and the page keeps the text layer because
                    OCR loses digits on these pages (19.10.2026 -> 9.0.20).
  image_only        a page that is a map or figure with a few caption chars.

The probe is cheap (no OCR) and runs on every page, so routing is per page,
not per document: one IMD bulletin needs four different decisions.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from src.tools.legacy_font import kruti_score

TEXT_LAYER_MIN_CHARS = 100        # below this a page is treated as having no text layer
KRUTI_THRESHOLD = 0.08            # measured: Kruti pages 0.25-0.28, English and Unicode pages 0.0
LATIN1_THRESHOLD = 0.15           # share of letters in U+00C0-U+00FF, legacy font signature

_DEV = re.compile(r"[ऀ-ॿ]")
_LAT = re.compile(r"[A-Za-z]")
_LAT1 = re.compile(r"[À-ÿŒ-ƒˆ-˜–-›]")
# Code point orders that cannot occur in well formed Devanagari: a dependent
# vowel sign after a space or after a virama, or two dependent signs in a row.
_INVALID = re.compile(r"(?:^|\s)[ा-ौं]|्[ा-ौ]|[ि-ौ][ि-ौ]")


@dataclass
class PageProbe:
    page_number: int
    chars: int
    devanagari_ratio: float
    latin_ratio: float
    latin1_ratio: float
    kruti_score: float
    invalid_seq_rate: float          # invalid Devanagari sequences per 100 Devanagari chars
    image_cover: float               # share of page area covered by raster images
    label: str
    language: str | None             # en | hi | mixed | None (unknown until OCR)

    def as_dict(self) -> dict:
        return asdict(self)


def _image_cover(page) -> float:
    area = page.rect.width * page.rect.height or 1.0
    cover = 0.0
    try:
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            cover += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    except Exception:
        return 0.0
    return min(1.0, cover / area)


def probe_page(page, page_number: int) -> PageProbe:
    text = page.get_text()
    stripped = "".join(text.split())
    n = len(stripped)
    dev, lat, lat1 = len(_DEV.findall(text)), len(_LAT.findall(text)), len(_LAT1.findall(text))
    letters = dev + lat + lat1 or 1
    k = kruti_score(text)
    inv = len(_INVALID.findall(text)) * 100.0 / dev if dev else 0.0
    cover = _image_cover(page)

    if n < TEXT_LAYER_MIN_CHARS:
        label = "image_only" if n > 0 else "no_text_layer"
        lang = None
    elif k >= KRUTI_THRESHOLD:
        label, lang = "legacy_krutidev", "hi"
    elif lat1 / letters >= LATIN1_THRESHOLD:
        label, lang = "legacy_unknown", "hi"
    else:
        label = "unicode_text"
        d, l = dev / letters, lat / letters
        lang = "hi" if d > 0.7 else "en" if l > 0.7 else "mixed"

    return PageProbe(page_number, n, round(dev / letters, 3), round(lat / letters, 3),
                     round(lat1 / letters, 3), round(k, 3), round(inv, 2), round(cover, 2),
                     label, lang)


def probe_pdf(path) -> list[PageProbe]:
    import pymupdf
    with pymupdf.open(path) as doc:
        return [probe_page(p, i + 1) for i, p in enumerate(doc)]


# Route per label. 'ocr' pages get their language from Tesseract OSD.
ROUTE_FOR_LABEL = {
    "unicode_text": "text_layer",
    "legacy_krutidev": "krutidev_convert",
    "legacy_unknown": "ocr",
    "no_text_layer": "ocr",
    "image_only": "ocr",
}
