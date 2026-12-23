"""Web table agent: HTML pages -> candidates.

Sources: CGSWC branch listing, Directorate and Mandi Board pages, Agmarknet
and IMD Agrimet when an export is obtained (both are CAPTCHA or session
gated live; see config/fetch_plan.yaml).

Tables are read with BeautifulSoup and mapped by the same deterministic
mapper the OCR agent uses, so a header recognised in a scanned Hindi table is
recognised in an English HTML table too. Cells keep their row index as
record_ref, which is the HTML equivalent of a page number.
"""

from __future__ import annotations

import pathlib

from bs4 import BeautifulSoup

from src.agents.base import Trace
from src.extraction.table_mapper import map_table, rows_to_records

AGENT = "web_table"


def read_tables(path: pathlib.Path) -> list[list[list[str]]]:
    soup = BeautifulSoup(path.read_bytes(), "lxml")
    out = []
    for t in soup.find_all("table"):
        rows = []
        for tr in t.find_all("tr"):
            cells = [" ".join(c.get_text(" ").split()) for c in tr.find_all(["th", "td"])]
            if any(cells):
                rows.append(cells)
        if len(rows) >= 2:
            out.append(rows)
    return out


def run(path: str, trace: Trace, model=None, hints: dict | None = None) -> dict:
    p = pathlib.Path(path)
    with trace.tool(AGENT, "bs4.read_tables", file=p.name) as res:
        tables = read_tables(p)
        res.update(tables=len(tables), shapes=[(len(t), len(t[0])) for t in tables][:5])
    cands, checks = [], []
    for ti, table in enumerate(tables):
        m = map_table(table, None, "", hints)
        trace.decision(AGENT, "map_table", decided_by=m.decided_by, table_index=ti,
                       record_type=m.record_type, columns=m.columns, headers=m.header_text[:8])
        if m.record_type is None:
            continue
        recs, chk = rows_to_records(table, m, None, ti)
        for r in recs:
            r.update(agent=AGENT, confidence="high", record_ref=f"table{ti}:row{r['row_index']}")
        cands += recs
        checks += chk
    trace.output(AGENT, "candidates", count=len(cands))
    return {"candidates": cands, "checks": checks, "status": "ok" if tables else "no_tables"}
