"""Fault injection on the real LangGraph graph: retries, escalation, failure records.

The final v2 runs needed no retry, so these tests exercise those paths
deliberately: an agent that fails once is retried; a document agent that
fails twice has its pages escalated to OCR; an agent that always fails is
recorded as the artifact's error without stopping anything else.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest

from src.kb import store
from src.orchestration import graph as G


class _NoCollect:
    """Collector stub: the tests pass a manifest row directly (ad hoc path)."""
    plan = {"items": []}


@pytest.fixture
def pdf(tmp_path, monkeypatch):
    p = tmp_path / "doc.pdf"
    p.write_bytes(b"%PDF-1.4 stub")
    monkeypatch.setattr(G.settings, "ROOT", tmp_path)
    return p


def _row(p):
    return {"doc_id": "t@00000000", "file": p.name, "source_id": "adhoc_upload", "url": "file://t",
            "collected_on": "2026-10-26", "modality": "digital_pdf", "language": "",
            "licence": "official_unstated", "commodities": "", "pages": "1",
            "sha256": "0" * 64, "notes": "", "title": "t"}


def _route(agents, pages):
    def fake(path, trace):
        trace.decision("router", "route", agents=agents, modality="digital_pdf")
        return {"agents": agents, "pages": pages, "modality": "digital_pdf", "probes": [],
                "language": "hi"}
    return fake


def _run(monkeypatch, pdf, extractors, agents, pages):
    con = store.init_db(":memory:")
    run = store.start_run(con, "test")
    monkeypatch.setattr(G, "route_artifact", _route(agents, pages))
    monkeypatch.setattr(G, "EXTRACTORS", extractors)
    g = G.build_graph(con, run, model=None, collector=_NoCollect())
    return g.invoke({"item": {"id": "t", "source_id": "adhoc_upload"}, "manifest_row": _row(pdf)})


def test_transient_agent_failure_is_retried(monkeypatch, pdf):
    calls = {"n": 0}

    def flaky(path, trace, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("tesseract timed out")
        return {"candidates": [], "checks": []}

    out = _run(monkeypatch, pdf, {"ocr": flaky}, ["ocr"], {"ocr": [1]})
    assert calls["n"] == 2
    assert any(s["step_type"] == "retry" for s in out["trace"])
    assert out["status"] == "no_records" and not out.get("error")


def test_document_agent_failing_twice_escalates_pages_to_ocr(monkeypatch, pdf):
    seen = {}

    def broken_document(path, trace, **kw):
        raise ValueError("unreadable text layer")

    def ocr(path, trace, pages=None, **kw):
        seen["pages"] = pages
        return {"candidates": [], "checks": []}

    out = _run(monkeypatch, pdf, {"document": broken_document, "ocr": ocr},
               ["document"], {"document": [3, 4], "ocr": []})
    assert seen["pages"] == [3, 4]
    assert any(s["name"] == "escalate_to_ocr" for s in out["trace"])
    assert out["agents_run"] == ["document", "ocr"]


def test_permanent_failure_is_recorded_not_raised(monkeypatch, pdf):
    def always(path, trace, **kw):
        raise RuntimeError("model server down")

    out = _run(monkeypatch, pdf, {"ocr": always}, ["ocr"], {"ocr": [1]})
    assert out["status"] == "failed"
    assert "model server down" in out["error"]
    assert sum(1 for s in out["trace"] if s["step_type"] == "error") == 2
