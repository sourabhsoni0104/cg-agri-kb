"""E9: Surya OCR (open source, transformer based, Hindi capable) on the E4/E5 references.

Runs in the separate experiments environment because Surya pins Pillow and
transformers versions the pipeline does not use:

    python3.12 -m venv .venv-exp && .venv-exp/bin/pip install "surya-ocr==0.17.0" pymupdf
    .venv/bin/python -m evaluation.experiments.surya_compare --export     # cell boxes + references (main env)
    .venv-exp/bin/python evaluation/experiments/surya_compare.py          # Surya run (experiments env)

Result is merged into evaluation/results/challenge_experiments.json as E9.
"""

from __future__ import annotations

import io
import json
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = ROOT / "data" / "processed" / "surya_spec.json"
OUT = ROOT / "evaluation" / "results" / "challenge_experiments.json"


def export() -> None:
    """Main environment: write cell boxes, page list and references."""
    sys.path.insert(0, str(ROOT))
    import pymupdf
    from evaluation.experiments.challenge_experiments import GODOWN, GODOWN_P1, PROSE_DIGITS
    from src.tools import ocr as O
    img = O.render(pymupdf.open(GODOWN)[0])
    g = O.detect_grid(img)
    boxes = [[int(g.xs[7]) + 8, int(g.ys[r]) + 8, int(g.xs[8]) - 8, int(g.ys[r + 1]) - 8]
             for r in range(3, 3 + len(GODOWN_P1))]
    spec = {"godown": str(GODOWN), "boxes": boxes, "cells": GODOWN_P1,
            "prose": [[str(p), n, v] for p, n, v in PROSE_DIGITS]}
    SPEC.parent.mkdir(parents=True, exist_ok=True)
    SPEC.write_text(json.dumps(spec, ensure_ascii=False))
    print(f"wrote {SPEC}")


def run() -> None:
    import pymupdf
    from PIL import Image
    from surya.detection import DetectionPredictor
    from surya.foundation import FoundationPredictor
    from surya.recognition import RecognitionPredictor
    spec = json.loads(SPEC.read_text())
    t0 = time.time()
    rec = RecognitionPredictor(FoundationPredictor())
    det = DetectionPredictor()
    load_s = round(time.time() - t0, 1)

    def render(path, n, dpi=300):
        return Image.open(io.BytesIO(pymupdf.open(path)[n].get_pixmap(dpi=dpi).tobytes("png"))).convert("RGB")

    page = render(spec["godown"], 0)
    t0 = time.time()
    crops = [page.crop(tuple(b)) for b in spec["boxes"]]
    preds = rec(crops, det_predictor=det)
    got = []
    for p in preds:
        txt = " ".join(l.text for l in p.text_lines)
        d = re.sub(r"\D", "", txt)
        got.append(int(d) if d else None)
    cells_s = round(time.time() - t0, 1)

    t0 = time.time()
    pages = {}
    for path, n, _ in spec["prose"]:
        if (path, n) not in pages:
            pr = rec([render(path, n - 1, 200)], det_predictor=det)[0]
            pages[(path, n)] = " ".join(" ".join(l.text for l in pr.text_lines).split())
    found = [v for p, n, v in spec["prose"] if v in pages[(p, n)]]
    prose_s = round(time.time() - t0, 1)

    res = {"surya_version": "0.17.0", "model_load_s": load_s,
           "table_cells_exact": sum(a == b for a, b in zip(got, spec["cells"])),
           "table_cells": len(spec["cells"]), "table_seconds": cells_s,
           "table_errors": [(a, b) for a, b in zip(spec["cells"], got) if a != b][:12],
           "prose_values_found": len(found), "prose_values": len(spec["prose"]),
           "prose_missing": [v for _, _, v in spec["prose"] if v not in found],
           "prose_seconds": prose_s, "device": "cpu/mps (torch default)"}
    allres = json.loads(OUT.read_text()) if OUT.exists() else {}
    allres["E9_surya"] = res
    OUT.write_text(json.dumps(allres, indent=2, ensure_ascii=False))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    export() if "--export" in sys.argv else run()
