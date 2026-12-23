"""Document agent: PDF pages with a usable text layer -> candidates.

Sources: IMD GKMS agromet bulletins, DES and DESCG publications, ICAR
advisories, the CGMFP gazette (its Kruti Dev body), and any unseen PDF page
the router finds a text layer on.

Per page:
  1. tool pdf.text_layer                      (pymupdf, page text)
  2. tool legacy_font.krutidev_to_unicode     only on legacy_krutidev pages
  3. rule gate: which record types the page could hold; skip if none
  4. tool model.extract per chunk and record type, then grounding checks

Model decisions: which values belong to which fields, which districts an
advisory names, what the advice is. Rule decisions: everything else.
"""

from __future__ import annotations

import pathlib
import re

from src.agents.base import Trace
from src.extraction.llm_extractor import LlmExtractor, chunks, gate, inherit_document_fields, evidence_for
from src.tools.legacy_font import krutidev_to_unicode

AGENT = "document"

_ISSUE = re.compile(r"(?:जारी करने का\s*\S*नांक|दिनांक|issued on|date of issue)\s*[:\-]?\s*"
                    r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", re.I)


def document_context(first_page_text: str, hints: dict | None) -> dict:
    """Document level facts found by rule on page 1, passed to the model as
    context so a passage on page 9 can still be dated. The grounding check
    accepts values found here."""
    ctx = {}
    m = _ISSUE.search(first_page_text)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            ctx["document_date"] = f"{y}-{mo:02d}-{d:02d}"
    if hints:
        if hints.get("commodities"):
            ctx["document_commodities"] = hints["commodities"]
    return ctx


def page_texts(path: pathlib.Path, pages: list[int], probes: dict[int, dict], trace: Trace):
    import pymupdf
    out = {}
    with pymupdf.open(path) as doc:
        for n in pages:
            label = probes.get(n, {}).get("label")
            with trace.tool(AGENT, "pdf.text_layer", page=n, label=label) as res:
                text = doc[n - 1].get_text()
                res.update(chars=len(text))
            method, conf = "text_layer", "high"
            if label == "legacy_krutidev":
                with trace.tool(AGENT, "legacy_font.krutidev_to_unicode", page=n) as res:
                    text = krutidev_to_unicode(text)
                    res.update(devanagari_chars=len(re.findall(r"[ऀ-ॿ]", text)))
                method, conf = "krutidev_convert", "medium"
            elif probes.get(n, {}).get("invalid_seq_rate", 0) > 1.0:
                # Broken glyph mapping (IMD page 1). Kept, measured better than
                # OCR on digits, but marked medium confidence.
                conf = "medium"
            out[n] = (text, method, conf)
    return out


def run(path: str, trace: Trace, model=None, hints: dict | None = None, pages=None,
        probes=None, language: str | None = None) -> dict:
    p = pathlib.Path(path)
    probes = {pr["page_number"]: pr for pr in (probes or [])}
    texts = page_texts(p, pages or [], probes, trace)
    first = texts.get(min(texts)) [0] if texts else ""
    ctx = document_context(first, hints)
    if ctx:
        trace.decision(AGENT, "document_context", **ctx)
    extractor = LlmExtractor(model) if model else None
    cands, empty_pages = [], []
    for n, (text, method, conf) in texts.items():
        types = gate(text)
        trace.decision(AGENT, "gate", page=n, record_types=types,
                       reason="advisory vocabulary / number with unit" if types else
                       "nothing the schema stores on this page")
        if not types or extractor is None:
            continue
        found = 0
        for rt in types:
            for ci, ch in enumerate(chunks(text)):
                lang = probes.get(n, {}).get("language") or language or ""
                with trace.tool(AGENT, "model.extract", page=n, chunk=ci, record_type=rt,
                                chars=len(ch)) as res:
                    r = extractor.extract(rt, ch, lang, ctx)
                    res.update(records=len(r.records), schema_valid=r.schema_valid,
                               nulled_ungrounded=r.nulled, problems=r.problems[:5],
                               seconds=r.seconds)
                for rec in r.records:
                    if inherit_document_fields(rec, rt, ctx):
                        trace.decision(AGENT, "inherit_issue_date", page=n,
                                       issue_date=ctx["document_date"], reason="bulletin date from page 1")
                    found += 1
                    cands.append({"record_type": rt, "fields": rec, "page_number": n,
                                  "evidence_text": evidence_for(rec, rt, ch), "method": "model", "agent": AGENT,
                                  "confidence": "medium" if conf == "high" else "low",
                                  "extraction": {"text_method": method, "chunk": ci}})
        if found == 0:
            empty_pages.append(n)
    trace.output(AGENT, "candidates", count=len(cands), pages_without_records=empty_pages)
    return {"candidates": cands, "checks": [], "status": "ok", "empty_pages": empty_pages,
            "context": ctx}
