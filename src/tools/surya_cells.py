"""Surya as a second-opinion OCR for single table cells (runs in .venv-exp).

The pipeline's fast path is Tesseract. Surya (transformer OCR, open source)
read all 49 godown capacity cells and all 16 verified prose values correctly
in experiment E9, but is ~10x slower and pins library versions the pipeline
cannot share, so it lives in its own environment and is only asked about
the cells the pipeline is unsure of: numeric cells whose three Tesseract
reads disagree, and district cells the normaliser refuses.

Protocol: stdin JSON {"image": <png path>, "boxes": [[x0,y0,x1,y1], ...]}
          stdout JSON {"texts": ["...", ...]}
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    from PIL import Image
    from surya.detection import DetectionPredictor
    from surya.foundation import FoundationPredictor
    from surya.recognition import RecognitionPredictor
    req = json.loads(sys.stdin.read())
    img = Image.open(req["image"]).convert("RGB")
    crops = [img.crop(tuple(b)) for b in req["boxes"]]
    rec = RecognitionPredictor(FoundationPredictor())
    preds = rec(crops, det_predictor=DetectionPredictor()) if crops else []
    print(json.dumps({"texts": [" ".join(l.text for l in p.text_lines) for p in preds]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
