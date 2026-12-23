"""Per artifact orchestration graph (LangGraph).

Pattern: supervisor/router. One graph invocation processes one artifact:

    collect ─► route ─► dispatch ─┬─► extract ─┐
       │                          │     ▲      │ (retry on transient error,
       │                          │     └──────┘  escalate pages to OCR)
       │                          └─► validate ─► load ─► END
       └─► END   (manual_pending / blocked / failed / already_loaded)

`route` decides WHICH extraction agents run (one or more: a mixed PDF needs
both the document and the OCR agent) and on which pages. `dispatch` is the
supervisor loop: it pops the next pending agent, or moves on to validation
when none are left. Status, candidates and the trace are carried in graph
state; every node appends to the same trace, which becomes agent_step rows.

Why not a fixed sequential pipeline: the agent set depends on the artifact
(a CSV needs one agent, the IMD bulletin needs two with different pages), and
OCR escalation is a runtime decision. Why not a free running LLM planner:
routing must be reproducible and auditable, and a 3B model choosing tools
would add a failure mode to the one step that is currently 100% correct
(see evaluation/agents). Why not hierarchical: there is one level of
delegation; a manager of managers would add hops without adding decisions.
"""

from __future__ import annotations

import operator
import pathlib
import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from src import settings
from src.agents import document, loader, ocr_agent, structured, validator, webtable
from src.agents.base import Trace
from src.agents.collector import CollectorAgent
from src.agents.router import route as route_artifact

EXTRACTORS = {"structured_data": structured.run, "web_table": webtable.run,
              "document": document.run, "ocr": ocr_agent.run}
MAX_ATTEMPTS = 2
CONFIDENCE_FOR_MODALITY = {"api_csv": "high", "html_table": "high", "digital_pdf": "medium",
                           "scanned_pdf_ocr": "low", None: "medium"}


class ArtifactState(TypedDict, total=False):
    item: dict                                   # fetch plan item
    manifest_row: dict
    collect_status: str
    manual: bool
    route: dict
    pending: list[str]
    current: str | None
    attempts: dict
    candidates: Annotated[list, operator.add]
    checks: Annotated[list, operator.add]
    agents_run: Annotated[list, operator.add]
    validation: dict
    result: dict
    status: str                                  # loaded | no_records | manual_pending | ...
    error: str | None
    trace: Annotated[list, operator.add]
    timings: Annotated[list, operator.add]


def build_graph(con, run_id: str, model=None, collector: CollectorAgent | None = None,
                force: bool = False):
    collector = collector or CollectorAgent()

    def collect(state: ArtifactState) -> dict:
        t0 = time.perf_counter()
        item = state["item"]
        if state.get("manifest_row"):              # ad hoc file: already "collected"
            return {"collect_status": "collected", "manual": False,
                    "timings": [("collect", 0.0)]}
        from src.agents.collector import read_manifest
        c = collector.collect(item, read_manifest())
        if c.manifest_row:
            from src.agents.collector import write_manifest
            m = read_manifest()
            m[c.manifest_row["doc_id"]] = c.manifest_row
            write_manifest(m)
        out: dict[str, Any] = {"collect_status": c.status, "manual": c.manual, "trace": c.trace,
                               "timings": [("collect", time.perf_counter() - t0)]}
        if c.manifest_row:
            out["manifest_row"] = c.manifest_row
        if c.status not in ("collected", "unchanged"):
            out["status"] = c.status
            out["error"] = c.message
        elif c.status == "unchanged" and not force:
            row = con.execute(
                """SELECT d.document_id FROM document d JOIN agent_step s ON s.document_id = d.document_id
                   WHERE d.sha256 = ? AND s.agent = 'loader' LIMIT 1""",
                (c.manifest_row["sha256"],)).fetchone()
            if row:
                out["status"] = "already_loaded"
                out["trace"] = c.trace + [{"agent": "supervisor", "step_type": "decision",
                                           "name": "skip_already_loaded", "decided_by": "rule",
                                           "payload": {"document_id": row[0],
                                                       "reason": "identical bytes already extracted"}}]
        return out

    def after_collect(state: ArtifactState) -> str:
        return END if state.get("status") else "route"

    def do_route(state: ArtifactState) -> dict:
        t0 = time.perf_counter()
        tr = Trace()
        path = settings.ROOT / state["manifest_row"]["file"]
        r = route_artifact(path, tr)
        out = {"route": r, "pending": list(r["agents"]), "attempts": {}, "trace": tr.steps,
               "timings": [("route", time.perf_counter() - t0)]}
        if r.get("unsupported") or not r["agents"]:
            out["status"] = "unroutable"
        return out

    def dispatch(state: ArtifactState) -> dict:
        pending = list(state.get("pending") or [])
        if not pending:
            return {"current": None}
        nxt = pending.pop(0)
        return {"current": nxt, "pending": pending,
                "trace": [{"agent": "supervisor", "step_type": "decision", "name": "dispatch",
                           "decided_by": "rule", "payload": {"agent": nxt, "remaining": pending}}]}

    def after_dispatch(state: ArtifactState) -> str:
        if state.get("status") == "unroutable":
            return "load"
        return "extract" if state.get("current") else "validate"

    def extract(state: ArtifactState) -> dict:
        agent = state["current"]
        r = state["route"]
        path = str(settings.ROOT / state["manifest_row"]["file"])
        item = state.get("item") or {}
        hints = {"commodities": item.get("commodities") or [],
                 **(item.get("hints") or {})}
        attempts = dict(state.get("attempts") or {})
        tr = Trace()
        t0 = time.perf_counter()
        kwargs = {}
        if agent in ("document", "ocr"):
            kwargs = {"pages": r["pages"].get(agent, []), "probes": r["probes"],
                      "language": r.get("language")}
        while True:
            attempts[agent] = attempts.get(agent, 0) + 1
            try:
                out = EXTRACTORS[agent](path, tr, model=model, hints=hints, **kwargs)
                break
            except Exception as e:  # noqa: BLE001  -- any tool failure is retried, then reported
                tr.error(agent, "agent_failed", f"{type(e).__name__}: {e}",
                         attempt=attempts[agent])
                if attempts[agent] >= MAX_ATTEMPTS:
                    upd = {"attempts": attempts, "trace": tr.steps, "agents_run": [agent],
                           "timings": [(agent, time.perf_counter() - t0)]}
                    # Escalation: a failed text layer path falls back to OCR.
                    if agent == "document" and "ocr" not in (state.get("pending") or []):
                        tr.decision("supervisor", "escalate_to_ocr", pages=kwargs.get("pages"),
                                    reason="document agent failed twice")
                        r = dict(r, pages=dict(r["pages"], ocr=sorted(
                            set(r["pages"].get("ocr", [])) | set(kwargs.get("pages", [])))))
                        upd.update(route=r, pending=list(state.get("pending") or []) + ["ocr"],
                                   trace=tr.steps)
                    else:
                        upd["error"] = f"{agent} failed after {MAX_ATTEMPTS} attempts: {e}"
                    return upd
                tr.retry("supervisor", agent, attempts[agent], str(e)[:200])
        return {"candidates": out["candidates"], "checks": out.get("checks", []),
                "attempts": attempts, "agents_run": [agent], "trace": tr.steps,
                "timings": [(agent, time.perf_counter() - t0)]}

    def validate(state: ArtifactState) -> dict:
        tr = Trace()
        t0 = time.perf_counter()
        item = state.get("item") or {}
        out = validator.run(state.get("candidates") or [], state.get("checks") or [], tr,
                            hints={"commodity": (item.get("commodities") or [None])[0],
                                   **(item.get("hints") or {})})
        return {"validation": out, "trace": tr.steps,
                "timings": [("validator", time.perf_counter() - t0)]}

    def load(state: ArtifactState) -> dict:
        tr = Trace()
        t0 = time.perf_counter()
        v = state.get("validation") or {"accepted": [], "quarantined": []}
        r = state.get("route") or {}
        res = loader.run(con, run_id, state["manifest_row"], r.get("modality"), v["accepted"],
                         v["quarantined"], tr, CONFIDENCE_FOR_MODALITY.get(r.get("modality"), "medium"),
                         r.get("language"))
        n = sum(res["inserted"].values()) + res["duplicates"]
        status = state.get("status") or ("failed" if state.get("error") and not n else
                                         "loaded" if n else "no_records")
        steps = (state.get("trace") or []) + tr.steps
        from src.kb import store
        store.record_steps(con, run_id, res["document_id"], steps)
        con.commit()
        return {"result": res, "status": status, "trace": tr.steps,
                "timings": [("loader", time.perf_counter() - t0)]}

    g = StateGraph(ArtifactState)
    g.add_node("collect", collect)
    g.add_node("route", do_route)
    g.add_node("dispatch", dispatch)
    g.add_node("extract", extract)
    g.add_node("validate", validate)
    g.add_node("load", load)
    g.add_edge(START, "collect")
    g.add_conditional_edges("collect", after_collect, {"route": "route", END: END})
    g.add_edge("route", "dispatch")
    g.add_conditional_edges("dispatch", after_dispatch,
                            {"extract": "extract", "validate": "validate", "load": "load"})
    g.add_edge("extract", "dispatch")
    g.add_edge("validate", "load")
    g.add_edge("load", END)
    return g.compile()
