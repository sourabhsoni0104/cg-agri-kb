"""Router agent (the supervisor's decision step).

Decides, from the artifact itself, which extraction agents must run and on
which pages. Rules only: the routing decision is cheap, must be reproducible,
and is the first thing an evaluator checks (tool selection accuracy), so a
sampled decision would be a liability. Source identity is never used:
new, unseen documents must work too.

  .csv .tsv .json .xlsx .xls       -> structured_data
  .html .htm (or html content)     -> web_table
  .pdf                             -> probe every page, then
        unicode_text, legacy_krutidev  -> document   (text layer, converted if Kruti Dev)
        no_text_layer, image_only,
        legacy_unknown                 -> ocr
  audio                            -> unsupported in v2 (no raw recordings collected)
"""

from __future__ import annotations

import pathlib

from src.agents.base import Trace
from src.tools.pdf_probe import ROUTE_FOR_LABEL, probe_pdf

AGENT = "router"

STRUCTURED = {".csv", ".tsv", ".json", ".xlsx", ".xls", ".xml"}
HTML = {".html", ".htm"}
AUDIO = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}


def route(path: str | pathlib.Path, trace: Trace) -> dict:
    """Return {"agents": [...], "pages": {agent: [page numbers]}, "modality": str,
    "probes": [...], "language": str|None}."""
    p = pathlib.Path(path)
    suffix = p.suffix.lower()
    if suffix == ".bin" or not suffix:
        head = p.read_bytes()[:512].lower()
        suffix = ".pdf" if head.startswith(b"%pdf") else ".html" if b"<html" in head else suffix

    if suffix in STRUCTURED:
        trace.decision(AGENT, "route", agents=["structured_data"], modality="api_csv",
                       reason=f"structured file {suffix}, parsed deterministically, no model")
        return {"agents": ["structured_data"], "pages": {}, "modality": "api_csv", "probes": [],
                "language": None}
    if suffix in HTML:
        trace.decision(AGENT, "route", agents=["web_table"], modality="html_table",
                       reason="HTML markup, table parsed deterministically")
        return {"agents": ["web_table"], "pages": {}, "modality": "html_table", "probes": [],
                "language": None}
    if suffix in AUDIO:
        trace.decision(AGENT, "route", agents=[], modality="voice_audio",
                       reason="raw audio: transcription path not implemented in v2")
        return {"agents": [], "pages": {}, "modality": "voice_audio", "probes": [],
                "language": None, "unsupported": True}
    if suffix != ".pdf":
        trace.decision(AGENT, "route", agents=[], modality=None,
                       reason=f"unroutable artifact type {suffix!r}; quarantined, not guessed")
        return {"agents": [], "pages": {}, "modality": None, "probes": [], "language": None,
                "unsupported": True}

    with trace.tool(AGENT, "pdf_probe.probe_pdf", file=p.name) as res:
        probes = probe_pdf(p)
        labels: dict[str, int] = {}
        for pr in probes:
            labels[pr.label] = labels.get(pr.label, 0) + 1
        res.update(pages=len(probes), labels=labels)

    pages: dict[str, list[int]] = {"document": [], "ocr": []}
    for pr in probes:
        r = ROUTE_FOR_LABEL[pr.label]
        pages["ocr" if r == "ocr" else "document"].append(pr.page_number)
    agents = [a for a in ("document", "ocr") if pages[a]]
    langs = {pr.language for pr in probes if pr.language}
    language = "mixed" if len(langs) > 1 or "mixed" in langs else (langs.pop() if langs else None)
    modality = "scanned_pdf_ocr" if len(pages["ocr"]) > len(pages["document"]) else "digital_pdf"
    trace.decision(AGENT, "route", agents=agents, modality=modality,
                   document_pages=pages["document"], ocr_pages=pages["ocr"],
                   reason="per page text layer probe: " + ", ".join(
                       f"{k}={v}" for k, v in sorted(labels.items())))
    return {"agents": agents, "pages": pages, "modality": modality,
            "probes": [pr.as_dict() for pr in probes], "language": language}
