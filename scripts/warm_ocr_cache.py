"""Pre-compute the OCR page cache for scanned documents in the manifest.

Optional: the pipeline fills the same cache on first use. Running this ahead
of a run keeps it from waiting on Tesseract.

    python -m scripts.warm_ocr_cache [--workers 4]
"""

from __future__ import annotations

import argparse
import hashlib
import time
from concurrent.futures import ProcessPoolExecutor

from src import settings
from src.agents.collector import read_manifest
from src.tools.pdf_probe import ROUTE_FOR_LABEL, probe_pdf


def _one(args):
    path, n, sha = args
    import pymupdf
    from src.tools.ocr import OcrTool
    t = time.time()
    with pymupdf.open(path) as doc:
        _, cached = OcrTool().read_page_cached(doc[n - 1], n, sha, path, path)
    return path, n, cached, time.time() - t


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    jobs = []
    for row in read_manifest().values():
        p = settings.ROOT / row["file"]
        if p.suffix.lower() != ".pdf" or not p.exists():
            continue
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        for probe in probe_pdf(p):
            if ROUTE_FOR_LABEL[probe.label] == "ocr":
                jobs.append((str(p), probe.page_number, sha))
    print(f"{len(jobs)} pages need OCR")
    with ProcessPoolExecutor(args.workers) as ex:
        for path, n, cached, dt in ex.map(_one, jobs):
            print(f"{'cached' if cached else 'ocr   '} {dt:5.1f}s p{n:<3d} {path.split('/')[-1]}", flush=True)


if __name__ == "__main__":
    main()
