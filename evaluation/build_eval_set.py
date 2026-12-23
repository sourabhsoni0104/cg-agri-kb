"""Build data/eval/extraction_eval.jsonl from data/eval/ground_truth.yaml.

Each span is read through the pipeline's own text path for that page
(router probe -> text layer | Kruti Dev conversion | OCR), so the model is
evaluated on exactly the text the pipeline would hand it.

    python -m evaluation.build_eval_set
"""

from __future__ import annotations

import hashlib
import json
import pathlib

import yaml

from src import settings
from src.agents.collector import read_manifest
from src.tools.legacy_font import krutidev_to_unicode
from src.tools.ocr import OcrTool
from src.tools.pdf_probe import ROUTE_FOR_LABEL, probe_page

GT = settings.DATA_DIR / "eval" / "ground_truth.yaml"
OUT = settings.DATA_DIR / "eval" / "extraction_eval.jsonl"


def doc_path(prefix: str) -> tuple[pathlib.Path, dict]:
    """`name@sha8` pins one collected artifact (a live source such as the IMD
    bulletin is overwritten upstream, so "latest" would move the held-out set
    to another issue); a bare name takes the latest collected copy."""
    if "@" in prefix:
        rows = [r for r in read_manifest().values() if r["doc_id"] == prefix]
        if not rows:
            raise SystemExit(f"{prefix}: pinned artifact not in data/manifest.csv")
        return settings.ROOT / rows[0]["file"], rows[0]
    rows = [r for r in read_manifest().values() if r["doc_id"].startswith(prefix + "@")]
    if not rows:
        raise SystemExit(f"{prefix}: not in data/manifest.csv; run the collector first")
    row = sorted(rows, key=lambda r: r["collected_on"])[-1]
    return settings.ROOT / row["file"], row


def page_text(path: pathlib.Path, n: int) -> tuple[str, str]:
    import pymupdf
    with pymupdf.open(path) as doc:
        page = doc[n - 1]
        probe = probe_page(page, n)
        route = ROUTE_FOR_LABEL[probe.label]
        if route == "text_layer":
            return page.get_text(), "text_layer"
        if route == "krutidev_convert":
            return krutidev_to_unicode(page.get_text()), "krutidev_convert"
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        u, _ = OcrTool().read_page_cached(page, n, sha, path.name, str(path))
        return u.text, "ocr"


def select(text: str, span: dict, item_id: str) -> str:
    if span.get("page"):
        return text
    import unicodedata
    nfc = lambda x: unicodedata.normalize("NFC", x)   # ड़ is one or two code points
    lines = text.splitlines()
    out, start = [], 0
    for a in span["lines"]:
        for i in range(start, len(lines)):
            if nfc(a) in nfc(lines[i]):
                out.append(lines[i].strip())
                start = i + 1
                break
        else:
            raise SystemExit(f"{item_id}: anchor {a!r} not found in page text")
    return "\n".join(out)


def main() -> None:
    gt = yaml.safe_load(GT.read_text(encoding="utf-8"))
    default_verified = gt.get("defaults", {}).get("verified_by")
    out = []
    for it in gt["items"]:
        path, row = doc_path(it["doc"])
        text, method = page_text(path, it["page"])
        span = select(text, it["span"], it["id"])
        gts = [{k: (str(v) if k.endswith(("_date", "kms_year", "valid_until")) and v is not None else v)
                for k, v in r.items()} for r in it["ground_truth"]]
        out.append({
            "id": it["id"], "record_type": it["record_type"],
            "modality": {"ocr": "scanned_pdf_ocr"}.get(method, "digital_pdf"),
            "text_method": method, "language": it.get("language"),
            "source_id": row["source_id"], "input_text": span,
            "context": {k: (str(v) if not isinstance(v, list) else v)
                        for k, v in (it.get("context") or {}).items()},
            "ground_truth": gts,
            "provenance": {"doc_id": row["doc_id"], "document_name": row.get("title"),
                           "page_number": it["page"]},
            "verified_by": it.get("verified_by", default_verified),
        })
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n", encoding="utf-8")
    n_rec = sum(len(r["ground_truth"]) for r in out)
    print(f"wrote {len(out)} items ({n_rec} ground truth records) to {OUT}")
    for r in out:
        print(f"  {r['id']}  {r['record_type']:12s} {r['text_method']:16s} "
              f"{len(r['input_text']):5d} chars  {len(r['ground_truth'])} records")


if __name__ == "__main__":
    main()
