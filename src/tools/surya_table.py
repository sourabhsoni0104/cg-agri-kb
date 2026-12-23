"""Surya table reader: page image -> cells with text (runs in .venv-exp).

The fast path reads tables by finding their rulings (src/tools/ocr.py). On
scans whose rulings are faint, broken or tilted it finds no grid, or a grid
with merged rows, and the table is lost (KMS 2023-24 appendix 3: page 32 read
17 of 22 rows, page 33 none). This tool reads the same page a second way,
without rulings: Surya's table recogniser predicts the rows, columns and
merged cells from the image, Surya's OCR reads every text line, and each line
is placed in the cell that contains its centre.

Both engines' rows then go through the same deterministic table mapper, and
the OCR agent compares them district by district (src/agents/ocr_agent.py).

Protocol: stdin JSON {"images": ["page.png", ...]}
          stdout, last line, JSON {"pages": [{"size", "rows", "cols", "cells", "lines"}, ...]}
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    from PIL import Image
    from surya.detection import DetectionPredictor
    from surya.foundation import FoundationPredictor
    from surya.recognition import RecognitionPredictor
    from surya.table_rec import TableRecPredictor

    req = json.loads(sys.stdin.read())
    images = [Image.open(p).convert("RGB") for p in req["images"]]
    tables = TableRecPredictor()(images)
    ocr = RecognitionPredictor(FoundationPredictor())(images, det_predictor=DetectionPredictor())
    pages = []
    for img, t, o in zip(images, tables, ocr):
        pages.append({
            "size": list(img.size),
            "rows": [{"row_id": r.row_id, "bbox": r.bbox, "is_header": r.is_header} for r in t.rows],
            "cols": [{"col_id": c.col_id, "bbox": c.bbox, "is_header": c.is_header} for c in t.cols],
            "cells": [{"row_id": c.row_id, "col_id": c.col_id, "rowspan": c.rowspan or 1,
                       "colspan": c.colspan or 1, "bbox": c.bbox} for c in t.cells],
            "lines": [{"text": l.text, "bbox": l.bbox, "confidence": l.confidence}
                      for l in o.text_lines],
        })
    print(json.dumps({"pages": pages}, ensure_ascii=False))


if __name__ == "__main__":
    main()
