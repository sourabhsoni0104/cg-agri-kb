"""OCR agent: scanned or image-only PDF pages -> candidates.

Sources: FCS paddy and maize procurement policies (Hindi, scanned, with
English Government of India appendices), CGMFP godown list (scanned Hindi
ruled table), CGMFP gazette header, IMD bulletin map pages, any unseen scan.

Per page:
  1. tool ocr.page            rotation (OSD), deskew, script choice, cached
  2. if a ruled table was recovered:
       tool table_mapper.map  deterministic header match -> record type
       fallback model.map_columns when no record type is recognised; the model
       names columns, code copies values
       tool table_mapper.rows values + subtotal checks
  3. prose: rule gate, then model.extract per chunk (same as document agent)

Everything is written with confidence low (OCR path).
"""

from __future__ import annotations

import hashlib
import re
import json
import pathlib

from src.agents.base import Trace
from src.agents.document import document_context
from src.extraction import records as R
from src.extraction.llm_extractor import LlmExtractor, chunks, gate, inherit_document_fields, evidence_for
from src.extraction.table_mapper import (TableMapping, choose_record_type, map_table,
                                         rows_to_records, usable_spans)
from src.tools.ocr import OcrTool

AGENT = "ocr"


def _model_map_columns(table, mapping: TableMapping, page_text: str, model, trace: Trace) -> TableMapping:
    fields = sorted({f for rt in ("storage", "procurement", "prices") for f in R.SCHEMAS[rt]["fields"]})
    sample = [r for r in table[mapping.header_rows:mapping.header_rows + 3]]
    prompt = ("A table was read by OCR from a Chhattisgarh government document. Name the schema "
              "field each column holds, or null. Return JSON {\"columns\": {\"<column index>\": "
              "\"<field or null>\"}}.\nFields: " + json.dumps(fields) +
              "\nPage title: " + page_text[:300].replace("\n", " ") +
              "\nColumn headers: " + json.dumps(dict(enumerate(mapping.header_text)), ensure_ascii=False) +
              "\nFirst rows: " + json.dumps(sample, ensure_ascii=False))
    with trace.tool(AGENT, "model.map_columns", columns=len(mapping.header_text)) as res:
        g = model.chat(prompt, max_tokens=300)
        res.update(seconds=g.seconds, output=g.text[:300])
    cols = {}
    raw = (g.parsed or {}).get("columns", {}) if isinstance(g.parsed, dict) else {}
    # Small models return {"0": "district", ...} or ["district", null, ...];
    # anything else is ignored rather than allowed to fail the document.
    pairs = raw.items() if isinstance(raw, dict) else enumerate(raw) if isinstance(raw, list) else []
    ncols = max(len(r) for r in table) if table else 0
    for k, v in pairs:
        # The model may name a column the table does not have; ignore it.
        if isinstance(v, str) and v in fields and str(k).isdigit() and int(k) < ncols and v not in cols:
            cols[v] = int(k)
    rt = choose_record_type(cols, {f: 90.0 for f in cols})
    return TableMapping(rt, cols, {f: 90.0 for f in cols}, mapping.header_rows,
                        mapping.header_text, "model", mapping.context)


def run(path: str, trace: Trace, model=None, hints: dict | None = None, pages=None,
        probes=None, language: str | None = None) -> dict:
    import pymupdf
    p = pathlib.Path(path)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    tool = OcrTool()
    extractor = LlmExtractor(model) if model else None
    cands, checks, units = [], [], {}
    with pymupdf.open(p) as doc:
        for n in pages or []:
            with trace.tool(AGENT, "ocr.page", page=n) as res:
                u, cached = tool.read_page_cached(doc[n - 1], n, sha, p.name, str(p))
                res.update(cached=cached, rotation=u.meta.get("rotation"),
                           skew_deg=u.meta.get("skew_deg"), lang=u.meta.get("ocr_lang"),
                           mean_word_confidence=u.meta.get("mean_word_confidence"),
                           grid=u.meta.get("grid_shape"),
                           digit_rereads=len(u.meta.get("digit_rereads", [])))
            units[n] = u
    first = units[min(units)].text if units else ""
    ctx = document_context(first, hints)
    plan_hints = {k: v for k, v in (hints or {}).items() if k in ("agency_type",)}

    # Second table engine (Surya, layout free) on the pages that hold a
    # district-wise table, or that are rotated landscape pages without a
    # recovered grid: the pages where ruling-based reading loses rows.
    surya_pages = [n for n, u in units.items() if _wants_second_engine(u, plan_hints)]
    surya = read_tables_with_surya(p, sha, surya_pages, units, trace) if surya_pages else {}

    surya_maps = map_surya_pages(surya, units, plan_hints, trace)
    pending: dict[int, tuple[list, list]] = {}

    carry: dict[str, str] = {}
    last_mapping: dict[int, TableMapping] = {}
    for n, u in units.items():
        table_found_records = False
        page_recs: list[dict] = []
        for ti, table in enumerate(u.tables):
            spans = usable_spans((u.meta.get("table_spans") or [[]])[ti], table)
            m = map_table(table, spans, u.text, plan_hints)
            # A table continuing from the previous page repeats its header, but
            # OCR can lose it (CGMFP godown list pages 4, 6 and 8). When this
            # page's header gives no record type, or fewer fields than the
            # previous page's, and the column count is the same, the previous
            # mapping is reused. Same layout, same document: a rule, logged.
            ncols = max(len(r) for r in table) if table else 0
            prev = last_mapping.get(ncols)
            if prev and (m.record_type is None or
                         (m.record_type == prev.record_type and len(m.columns) < len(prev.columns))):
                trace.decision(AGENT, "reuse_header_from_previous_page", page=n, table_index=ti,
                               columns=prev.columns, own_columns=m.columns,
                               reason="continuation table: same column count, header unreadable")
                m = TableMapping(prev.record_type, prev.columns, prev.scores, m.header_rows,
                                 m.header_text, "rule", {**prev.context, **m.context})
            if m.record_type is None and extractor is not None and len(table) >= 5:
                trace.decision(AGENT, "escalate_header_mapping", page=n, table_index=ti,
                               reason="no record type recognised from headers",
                               headers=m.header_text[:8])
                m = _model_map_columns(table, m, u.text, model, trace)
            trace.decision(AGENT, "map_table", decided_by=m.decided_by, page=n, table_index=ti,
                           record_type=m.record_type, columns=m.columns, context=m.context)
            if m.record_type is None:
                continue
            if len(m.columns) >= len(getattr(last_mapping.get(ncols), "columns", {})):
                last_mapping[ncols] = m
            with trace.tool(AGENT, "table_mapper.rows", page=n, table_index=ti) as res:
                recs, chk = rows_to_records(table, m, spans, ti)
                res.update(records=len(recs), subtotal_checks=len(chk),
                           subtotal_mismatches=sum(not c["ok"] for c in chk))
            if n not in surya_maps:   # the full page second read supersedes the cell re-read
                try:
                    recs = _second_opinion(recs, m, spans, table, doc_page=(p, n, u.meta), trace=trace)
                except Exception as e:  # noqa: BLE001 -- an optional check must never fail the page
                    trace.error(AGENT, "second_opinion_failed", f"{type(e).__name__}: {e}", page=n)
            # A table continued from the previous page starts mid block, with
            # the merged district cell left behind on that page (CGMFP godown
            # list pages 7-8). Leading rows inherit the last district seen,
            # and say so.
            prev = carry.get(m.record_type)
            for r in recs:
                if r["fields"].get("district"):
                    break
                if prev:
                    r["fields"]["district"] = prev
                    r["carried_district_from_page"] = n - 1
            if recs and any(x["fields"].get("district") for x in recs):
                carry[m.record_type] = [x["fields"]["district"] for x in recs
                                        if x["fields"].get("district")][-1]
            carried = sum(1 for r in recs if r.get("carried_district_from_page"))
            if carried:
                trace.decision(AGENT, "carry_district_across_page", page=n, rows=carried,
                               district=prev, reason="table continues from previous page")
            for r in recs:
                r.update(agent=AGENT, confidence="low", page_number=n,
                         record_ref=f"p{n}:t{ti}:r{r['row_index']}")
            for c in chk:
                c.update(page_number=n, table_index=ti)
            cands += recs
            page_recs += recs
            checks += chk
            table_found_records = table_found_records or bool(recs)

        if n in surya_maps:
            table, spans, m = surya_maps[n]
            s_recs, _ = rows_to_records(table, m, spans, 0)
            for r in s_recs:
                r.update(agent=AGENT, confidence="low", page_number=n, engine="surya",
                         record_ref=f"p{n}:surya:r{r['row_index']}")
            t_recs = [r for r in page_recs if r["record_type"] == "procurement"
                      and r.get("district_column")]
            # Merged after every page is read: names are settled table-wide first.
            pending[n] = (t_recs, s_recs)
            ids = {id(t) for t in t_recs}
            cands = [c for c in cands if id(c) not in ids]
            table_found_records = table_found_records or bool(t_recs or s_recs)

        # Prose pass. A page whose table was mapped is not also sent to the
        # model: the same figures would come back twice, once ungrounded.
        if table_found_records:
            continue
        types = gate(u.text)
        trace.decision(AGENT, "gate", page=n, record_types=types,
                       reason="advisory vocabulary / number with unit" if types else
                       "nothing the schema stores on this page")
        if not types or extractor is None:
            continue
        for rt in types:
            for ci, ch in enumerate(chunks(u.text)):
                with trace.tool(AGENT, "model.extract", page=n, chunk=ci, record_type=rt,
                                chars=len(ch)) as res:
                    r = extractor.extract(rt, ch, u.language or "hi", ctx)
                    res.update(records=len(r.records), schema_valid=r.schema_valid,
                               nulled_ungrounded=r.nulled, problems=r.problems[:5],
                               seconds=r.seconds)
                for rec in r.records:
                    if inherit_document_fields(rec, rt, ctx):
                        trace.decision(AGENT, "inherit_issue_date", page=n,
                                       issue_date=ctx["document_date"], reason="bulletin date from page 1")
                    cands.append({"record_type": rt, "fields": rec, "page_number": n,
                                  "evidence_text": evidence_for(rec, rt, ch), "method": "model", "agent": AGENT,
                                  "confidence": "low"})
    if pending:
        for engine, idx in (("tesseract", 0), ("surya", 1)):
            rows = [r for n in pending for r in pending[n][idx]]
            for year in sorted({r["fields"].get("kms_year") for r in rows} - {None}):
                _eliminate_districts([r for r in rows if r["fields"].get("kms_year") == year],
                                     year, trace, engine=engine)
        for n in sorted(pending):
            cands += merge_engine_rows(*pending[n], trace, n)
    cands, checks = reconcile_units(cands, checks, {n: u.text for n, u in units.items()}, trace)
    trace.output(AGENT, "candidates", count=len(cands), subtotal_checks=len(checks))
    return {"candidates": cands, "checks": checks, "status": "ok", "context": ctx}


# ------------------------------------------------------------------ unit reconciliation

_LAKH_MT = re.compile(r"(\d{2,3}(?:\.\d+)?)\s*लाख\s*(?:मे\W{0,2}\s?टन|मेट्रिक\s*टन|मैट्रिक\s*टन|मीट्रिक\s*टन)")
_YEAR_IN = re.compile(r"(20\d\d)\s*[-–—]\s*(\d{2})")


def stated_totals_mt(page_texts: dict[int, str]) -> dict[str, float]:
    """Statewide quantities the document states in prose, by season:
    "खरीफ वर्ष 2024-25 में ... 160 लाख मेट्रिक टन धान" -> {"2024-25": 16_000_000}.
    The season is the last one named in the 200 characters before the figure."""
    out: dict[str, float] = {}
    for n in sorted(page_texts):
        t = page_texts[n] or ""
        for m in _LAKH_MT.finditer(t):
            years = list(_YEAR_IN.finditer(t[max(0, m.start() - 200):m.start()]))
            if not years:
                continue
            y = f"{years[-1].group(1)}-{years[-1].group(2)}"
            out.setdefault(y, float(m.group(1)) * 100_000)
    return out


def _eliminate_districts(rows: list[dict], year, trace: Trace, engine: str = "merged") -> None:
    """A district-wise table lists each district once. Names an engine could
    not resolve are matched only against the districts still missing from
    that engine's reading of the table (districts.resolve_among), clearest
    first; when exactly one row and one district are left, they pair.
    Each assignment is logged with its score and the remaining set."""
    from src.normalisation.districts import default as districts
    D = districts()
    done = {_district_code(r["fields"].get("district")) for r in rows} - {None}
    loose = [r for r in rows if r["fields"].get("district")
             and not _district_code(r["fields"]["district"])]
    if not loose or len(done) < 0.6 * len(D.codes()):
        return
    remaining = set(D.codes()) - done
    while loose and remaining:
        scored = []
        for r in loose:
            d, score = D.resolve_among(r["fields"]["district"], remaining, min_margin=10.0)
            if d is not None:
                scored.append((score, r, d, "elimination"))
        if not scored and len(loose) == 1 and len(remaining) == 1:
            r = loose[0]
            d = D._by_code[next(iter(remaining))]
            scored.append((0.0, r, d, "last_one_left"))
        if not scored:
            break
        score, r, d, how = max(scored, key=lambda x: x[0])
        trace.decision(AGENT, "district_by_elimination", engine=engine, kms_year=year,
                       page=r.get("page_number"), read=r["fields"]["district"], district=d.code,
                       score=score, method=how, remaining=sorted(remaining),
                       reason="one row per district; the unreadable name is matched only "
                              "against districts not yet in the table")
        r["fields"]["district"] = d.name_hi
        r["district_by_elimination"] = f"{d.code}:{how}"
        remaining.discard(d.code)
        loose.remove(r)


def reconcile_units(cands: list[dict], checks: list[dict], page_texts: dict[int, str],
                    trace: Trace, tolerance: float = 0.01) -> tuple[list[dict], list[dict]]:
    """Arithmetic against the document's own totals, for district-wise
    procurement tables (KMS appendix 3).

    1. The printed total row (district cell empty) is a check, not a record.
    2. Unit: appendix 3 prints its unit on the first page only (2024-25,
       page 27) or nowhere (2023-24). When the printed total equals a
       statewide figure the same document states with its unit ("160 लाख
       मेट्रिक टन", page 2) within 1%, the column is metric tonnes. No match:
       no unit, the rows stay quarantined.
    3. Column total: the rows must sum to the printed total. Where the two OCR
       engines disagreed on a few cells, the one assignment of their reads
       that makes the column sum exactly to the printed total is taken; none
       or several: the cells stay uncertain and are quarantined."""
    from itertools import product
    stated = stated_totals_mt(page_texts)
    table_rows = [c for c in cands if c.get("record_type") == "procurement" and c.get("method") == "rule"
                  and c.get("district_column") and c["fields"].get("quantity_kind") == "estimated"]
    if not table_rows and not any(c.get("engine_reads") for c in cands):
        return cands, checks
    in_table = {id(c) for c in table_rows}
    totals, keep = {}, []
    for c in cands:
        f = c["fields"]
        target = stated.get(f.get("kms_year"))
        q = f.get("quantity")
        is_total = (id(c) in in_table and not f.get("district") and q is not None and target
                    and abs(q - target) <= tolerance * target)
        # The same total read by both engines (or on both pages) is one check.
        if is_total:
            if f.get("kms_year") not in totals:
                totals[f.get("kms_year")] = c
                checks.append({"row_index": c.get("row_index"), "page_number": c.get("page_number"),
                               "table_index": c.get("table_index"), "kind": "grand_total",
                               "stated_total": q, "sum_of_rows": None, "rows": None, "ok": None})
        else:
            keep.append(c)
    years = sorted({c["fields"].get("kms_year") for c in keep if id(c) in in_table} - {None})
    for year in years:
        rows = [c for c in keep if id(c) in in_table and c["fields"].get("kms_year") == year]
        _eliminate_districts(rows, year, trace)
        t = totals.get(year)
        unitless = [c for c in rows if c["fields"].get("quantity") is not None
                    and not c["fields"].get("quantity_unit")]
        if unitless or any(c.get("engine_reads") for c in rows):
            if t is None:
                trace.decision(AGENT, "unit_not_reconciled", kms_year=year,
                               stated_total_mt=stated.get(year),
                               reason="no printed total row equal to a stated statewide figure",
                               action="unitless rows stay quarantined")
                continue
        if t is None:
            continue
        printed, target = t["fields"]["quantity"], stated[year]
        for c in rows:
            if not c["fields"].get("quantity_unit") and (c["fields"].get("quantity") is not None
                                                        or c.get("engine_reads")):
                c["fields"]["quantity_unit"] = "metric_tonne"
                c["unit_inferred"] = f"printed_total={printed:.0f}~stated_{target / 1e5:g}_lakh_mt"
        if unitless:
            trace.decision(AGENT, "infer_unit_by_reconciliation", kms_year=year, rows=len(unitless),
                           printed_total=printed, total_page=t.get("page_number"),
                           stated_total_mt=target, unit="metric_tonne",
                           reason="the table's printed total equals the statewide figure the "
                                  "document states in lakh metric tonnes")
        # Column total, with adjudication of engine disagreements.
        fixed = sum(c["fields"]["quantity"] for c in rows if c["fields"].get("quantity") is not None)
        open_ = [c for c in rows if c.get("engine_reads") and c["fields"].get("quantity") is None]
        solutions = []
        if len(open_) <= 10:
            options = [[v for v in (c["engine_reads"]["tesseract"], c["engine_reads"]["surya"])
                        if v is not None] for c in open_]
            for choice in product(*options):
                if abs(fixed + sum(choice) - printed) < 0.5:
                    solutions.append(choice)
        # The source's own arithmetic may be off by rounding (2023-24: rows sum
        # to 13,000,370 t, printed 13,000,369): one part per million tolerated
        # and the difference recorded.
        tol = max(0.5, 1e-6 * printed)
        solutions = [c for c in solutions] if solutions else [
            ch for ch in product(*[[v for v in (c["engine_reads"]["tesseract"], c["engine_reads"]["surya"])
                                    if v is not None] for c in open_])
            if abs(fixed + sum(ch) - printed) <= tol] if open_ and len(open_) <= 10 else solutions
        if open_ and len(solutions) == 1:
            for c, v in zip(open_, solutions[0]):
                c["fields"]["quantity"] = v
                c["uncertain_cells"].pop("quantity", None)
                c["engines"] = "resolved_by_column_total"
            fixed += sum(solutions[0])
            trace.decision(AGENT, "resolve_by_column_total", kms_year=year, cells=len(open_),
                           chosen=list(solutions[0]), printed_total=printed,
                           reason="the only combination of the two engines' reads that sums to "
                                  "the printed total")
        ok = abs(fixed - printed) <= tol and not [c for c in open_ if c["fields"].get("quantity") is None]
        checks.append({"row_index": t.get("row_index"), "page_number": t.get("page_number"),
                       "table_index": t.get("table_index"), "kind": "column_total",
                       "stated_total": printed, "sum_of_rows": fixed, "rows": len(rows), "ok": ok,
                       "difference": fixed - printed})
        if ok:
            # Two engines read the same value (or the arithmetic chose between
            # them) and the column adds up to the printed total: medium, not low.
            for c in rows:
                if c.get("engines") in ("agree", "resolved_by_column_total"):
                    c["confidence"] = "medium"
        trace.decision(AGENT, "column_total_check", kms_year=year, rows=len(rows), sum_of_rows=fixed,
                       printed_total=printed, difference=fixed - printed, ok=ok,
                       action="values kept as read" if ok else "rows reported; disagreeing cells stay uncertain")
    # The evidence span must contain the value that was loaded: when the
    # second engine's read was kept, its row text is the evidence.
    for c in keep:
        q, ev2 = c["fields"].get("quantity"), c.get("second_engine_evidence")
        if c.get("engines") and q is not None and ev2:
            qs = f"{q:.0f}"
            if qs not in (c.get("evidence_text") or "").replace(",", "") and qs in ev2.replace(",", ""):
                c["evidence_text"], c["second_engine_evidence"] = ev2, c.get("evidence_text")
        if c.get("engines"):
            c["evidence_text"] = f"{(c.get('evidence_text') or '')[:480]} [read: {c['engines']}]"
    return keep, checks


# ------------------------------------------------------------------ second table engine

SURYA_TABLE_VERSION = 1      # bump when the Surya read or the grid building changes


def map_surya_pages(surya: dict, units: dict, plan_hints: dict, trace: Trace) -> dict[int, tuple]:
    """Map each Surya grid with the same deterministic mapper. Only pages
    whose grid maps to a district-wise procurement table are kept."""
    out, last = {}, None
    for n in sorted(surya):
        table, spans, stext = surya[n]
        if not table:
            continue
        page_text = f"{stext}\n{units[n].text}"
        m = map_table(table, spans, page_text, plan_hints)
        # The grid can start with the page title line ("दिनांक 17.09.2024"),
        # which the header finder takes for a data row.
        for k in range(1, 4):
            if m.record_type is not None or k >= len(table):
                break
            tk = table[k:]
            sk = [(a - k, b, c - k, d) for a, b, c, d in spans if a >= k]
            mk = map_table(tk, sk, page_text, plan_hints)
            if mk.record_type is not None:
                table, spans, m = tk, sk, mk
                trace.decision(AGENT, "skip_title_rows", engine="surya", page=n, rows=k)
        ncols = max(len(r) for r in table)
        if last and m.record_type is None and ncols == last[1]:
            m = TableMapping(last[0].record_type, last[0].columns, last[0].scores, m.header_rows,
                             m.header_text, "rule", {**last[0].context, **m.context})
        trace.decision(AGENT, "map_table", engine="surya", page=n, record_type=m.record_type,
                       columns=m.columns, context=m.context)
        if m.record_type == "procurement" and "district" in m.columns:
            out[n] = (table, spans, m)
            last = (m, ncols)
    return out


def _wants_second_engine(u, plan_hints) -> bool:
    """A district-wise table page: a recovered table that maps to procurement
    with a district column, or a rotated (landscape) page where no grid was
    recovered at all (KMS 2023-24 page 33)."""
    for ti, table in enumerate(u.tables):
        spans = usable_spans((u.meta.get("table_spans") or [[]])[ti], table)
        m = map_table(table, spans, u.text, plan_hints)
        if m.record_type == "procurement" and "district" in m.columns:
            return True
    return u.meta.get("rotation") in (90, 270) and not u.tables and \
        bool(re.search(r"जिल[ाे]", u.text or "")) and bool(re.search(r"\d{5,}", u.text or ""))


def grid_from_surya(page: dict) -> tuple[list[list[str]], list[tuple], str]:
    """Place each OCR line in the predicted cell holding its centre. Cells
    spanning several rows become spans, so the mapper forward fills them as it
    does for ruled tables."""
    rows = sorted(page["rows"], key=lambda r: r["row_id"])
    cols = sorted(page["cols"], key=lambda c: c["col_id"])
    if not rows or not cols:
        return [], [], " ".join(l["text"] for l in page["lines"])

    def index(boxes, v, axis):
        for i, b in enumerate(boxes):
            lo, hi = (b["bbox"][0], b["bbox"][2]) if axis == 0 else (b["bbox"][1], b["bbox"][3])
            if lo <= v <= hi:
                return i
        return None

    grid = [[[] for _ in cols] for _ in rows]
    for line in sorted(page["lines"], key=lambda l: (l["bbox"][1], l["bbox"][0])):
        b = line["bbox"]
        r, c = index(rows, (b[1] + b[3]) / 2, 1), index(cols, (b[0] + b[2]) / 2, 0)
        if r is not None and c is not None:
            grid[r][c].append(line["text"].strip())
    table = [[" ".join(x for x in cell if x) for cell in row] for row in grid]
    rid = {r["row_id"]: i for i, r in enumerate(rows)}
    cid = {c["col_id"]: i for i, c in enumerate(cols)}
    spans = []
    for cell in page.get("cells", []):
        if (cell.get("rowspan") or 1) > 1 and cell["row_id"] in rid and cell.get("col_id") in cid:
            r0, c0 = rid[cell["row_id"]], cid[cell["col_id"]]
            r1 = min(r0 + cell["rowspan"] - 1, len(rows) - 1)
            c1 = min(c0 + (cell.get("colspan") or 1) - 1, len(cols) - 1)
            # The mapper reads a merged cell from its top left; the text may
            # sit on any of the rows the cell covers.
            text = " ".join(table[r][c] for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)
                            if table[r][c])
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    table[r][c] = ""
            table[r0][c0] = text
            spans.append((r0, c0, r1, c1))
    return table, spans, "\n".join(l["text"] for l in page["lines"])


def read_tables_with_surya(path: pathlib.Path, sha: str, pages: list[int], units: dict,
                           trace: Trace) -> dict[int, tuple]:
    """Surya table structure + OCR for the given pages, cached by content
    hash and page. The page is rotated as the fast path found it and then
    straightened (ruling angle, else the projection profile angle)."""
    import subprocess
    import tempfile

    import pymupdf

    from src import settings
    from src.tools import ocr as O
    cache_dir = settings.PROCESSED_DIR / "surya_cache"
    cache = {n: cache_dir / f"{sha[:16]}_p{n}_s{SURYA_TABLE_VERSION}.json" for n in pages}
    todo = [n for n in pages if not cache[n].exists()]
    py = _surya_python()
    if todo and py is None:
        trace.decision(AGENT, "second_engine_unavailable", pages=todo,
                       reason="Surya environment (.venv-exp) not installed; ruling-based read only")
        todo, pages = [], [n for n in pages if cache[n].exists()]
    if todo:
        images, angles = [], {}
        tmp = pathlib.Path(tempfile.mkdtemp())
        with pymupdf.open(path) as doc:
            for n in todo:
                img = O.render(doc[n - 1], dpi=200).convert("RGB")
                rot = units[n].meta.get("rotation") or 0
                if rot:
                    img = img.rotate(-rot, expand=True)
                img, a = O.deskew(img)
                if not a:
                    a = O.skew_by_projection(img)
                    if abs(a) >= 0.3:
                        img = img.rotate(a, resample=O.Image.BICUBIC, fillcolor="white")
                angles[n] = a
                f = tmp / f"p{n}.png"
                img.save(f)
                images.append(str(f))
        with trace.tool(AGENT, "surya.read_tables", pages=todo, angles=angles) as res:
            out = subprocess.run([str(py), str(pathlib.Path(__file__).resolve().parents[1] / "tools"
                                              / "surya_table.py")],
                                 input=json.dumps({"images": images}), capture_output=True,
                                 text=True, timeout=3600)
            lines = out.stdout.strip().splitlines()
            ok = out.returncode == 0 and lines
            res.update(returncode=out.returncode, pages_read=len(todo) if ok else 0)
        if not ok:
            trace.error(AGENT, "second_engine_failed", (out.stderr or "")[-300:])
            pages = [n for n in pages if cache[n].exists()]
        else:
            cache_dir.mkdir(parents=True, exist_ok=True)
            for n, pg in zip(todo, json.loads(lines[-1])["pages"]):
                pg["deskew_deg"] = angles[n]
                cache[n].write_text(json.dumps(pg, ensure_ascii=False))
    result = {}
    for n in pages:
        if cache[n].exists():
            result[n] = grid_from_surya(json.loads(cache[n].read_text()))
    return result


def _district_code(name):
    from src.normalisation.districts import default as districts
    if not name:
        return None
    d = districts().resolve_fuzzy(name)[0] or districts().resolve_place(name)
    return d.code if d else None


def merge_engine_rows(t_recs: list[dict], s_recs: list[dict], trace: Trace, page: int) -> list[dict]:
    """Two independent reads of one district-wise table, compared district by
    district. Agree: load. Disagree: no value, the row carries both reads and
    is quarantined unless the printed column total later decides it
    (reconcile_units). One engine only: load that read, saying which."""
    def key(r):
        f = r["fields"]
        return (_district_code(f.get("district")), f.get("kms_year"))

    by_t, loose_t = {}, []
    for r in t_recs:
        k = key(r)
        (by_t.setdefault(k, r) if k[0] else loose_t.append(r))
    out, stats = [], {"agree": 0, "disagree": 0, "surya_only": 0, "tesseract_only": 0,
                      "district_from_surya": 0}
    used, pairs, only_s = set(), [], {}
    for s in s_recs:
        k = key(s)
        sq = s["fields"].get("quantity")
        t = by_t.get(k) if k[0] else None
        if t is None and k[0]:
            # The fast path may have read the value but lost the district name.
            t = next((x for x in loose_t if x["fields"].get("quantity") == sq and id(x) not in used), None)
            if t is not None:
                stats["district_from_surya"] += 1
        if t is None:
            twin = next((x for x in t_recs if not key(x)[0] and x["fields"].get("quantity") == sq
                         and sq is not None), None) if not k[0] else None
            if twin is not None:               # same unresolved row read twice: keep one
                used.add(id(twin))
                twin["engines"] = "agree"
                stats["agree"] += 1
                out.append(twin)
                continue
            alt_t = next((x for x in t_recs if id(x) not in used and sq is not None
                          and str(int(sq)) in re.split(r"[⁇|]", (x.get("uncertain_cells") or {})
                                                        .get("quantity", ""))), None) if not k[0] else None
            if alt_t is not None:
                # Surya could not read the name; its value is one of the fast
                # path's conflicting reads of the same row.
                used.add(id(alt_t))
                alt_t["uncertain_cells"].pop("quantity", None)
                alt_t["fields"]["quantity"] = sq
                alt_t["engines"] = "agree"
                alt_t["second_engine_evidence"] = s["evidence_text"]
                stats["agree"] += 1
                out.append(alt_t)
                continue
            if not k[0] and (s["fields"].get("district") or (sq or 0) < 1e6):
                # A second engine adds only rows it can place in a district
                # (or a possible printed total, district cell empty).
                stats["surya_unplaced"] = stats.get("surya_unplaced", 0) + 1
                continue
            s["engines"] = "surya_only"
            stats["surya_only"] += 1
            out.append(s)
            only_s[s["row_index"]] = s
            continue
        used.add(id(t))
        pairs.append((t["row_index"], s["row_index"]))
        tq = t["fields"].get("quantity")
        if k[0]:
            t["fields"]["district"] = s["fields"]["district"]
        t["second_engine_evidence"] = s["evidence_text"]
        alt = (t.get("uncertain_cells") or {}).get("quantity", "")
        if tq is None and sq is not None and str(int(sq)) in re.split(r"[⁇|]", alt):
            # Tesseract's three reads disagreed; Surya's read is one of them.
            t["uncertain_cells"].pop("quantity", None)
            t["fields"]["quantity"] = sq
            t["engines"] = "agree"
            stats["agree"] += 1
        elif tq == sq or (tq is None and sq is not None and not t.get("uncertain_cells")):
            t["fields"]["quantity"] = sq if tq is None else tq
            t["engines"] = "agree" if tq == sq else "surya_only_value"
            stats["agree" if tq == sq else "surya_only"] += 1
        elif sq is None:
            t["engines"] = "tesseract_only"
            stats["tesseract_only"] += 1
        else:
            t["engines"] = "disagree"
            t["engine_reads"] = {"tesseract": tq, "surya": sq}
            t["fields"]["quantity"] = None
            t.setdefault("uncertain_cells", {})["quantity"] = f"⁇{tq:.0f}|{sq:.0f}" if tq else f"⁇|{sq:.0f}"
            stats["disagree"] += 1
        out.append(t)
    # Row alignment: both engines read the same physical rows, so an unplaced
    # fast path row pairs with the Surya row at the same position (offset
    # learned from the rows already paired). Then it is compared like any pair.
    if pairs:
        from collections import Counter
        offset = Counter(sr - tr for tr, sr in pairs).most_common(1)[0][0]
        for t in t_recs:
            sr = only_s.get(t["row_index"] + offset)
            if id(t) in used or key(t)[0] or sr is None or t["fields"].get("quantity") is None:
                continue
            used.add(id(t))
            out.remove(sr)
            stats["surya_only"] -= 1
            stats["aligned_by_row"] = stats.get("aligned_by_row", 0) + 1
            t["fields"]["district"] = sr["fields"]["district"]
            t["second_engine_evidence"] = sr["evidence_text"]
            tq, sq = t["fields"]["quantity"], sr["fields"].get("quantity")
            if tq == sq or sq is None:
                t["engines"] = "agree" if tq == sq else "tesseract_only"
            else:
                t["engines"] = "disagree"
                t["engine_reads"] = {"tesseract": tq, "surya": sq}
                t["fields"]["quantity"] = None
                t.setdefault("uncertain_cells", {})["quantity"] = f"⁇{tq:.0f}|{sq:.0f}"
            out.append(t)
    for t in t_recs:
        if id(t) not in used:
            if not key(t)[0] and s_recs:
                # Unplaced fast path row (merged cells from missing rulings)
                # on a page the second engine placed row by row.
                stats["tesseract_unplaced"] = stats.get("tesseract_unplaced", 0) + 1
                continue
            t["engines"] = "tesseract_only"
            stats["tesseract_only"] += 1
            out.append(t)
    trace.decision(AGENT, "merge_table_engines", page=page, **stats,
                   rule="agree -> load; disagree -> column total decides or quarantine; "
                        "one engine -> load, marked")
    return out


# ------------------------------------------------------------------ second opinion

SURYA_PY = None


def _surya_python():
    from src import settings
    p = settings.ROOT / ".venv-exp" / "bin" / "python"
    return p if p.exists() else None


def _second_opinion(recs, mapping, spans, table, doc_page, trace: Trace):
    """Ask Surya (experiment E9: 49/49 cells, 16/16 prose values) to re-read
    only the cells the fast path is unsure of: numeric cells whose three
    Tesseract reads disagreed, and district cells that are empty or that the
    normaliser refuses. A re-read is used only if it parses (digits) or
    resolves (district); otherwise the row keeps its doubt and is quarantined."""
    import json
    import re
    import subprocess
    import tempfile

    from src.extraction.table_mapper import _span_top
    from src.normalisation.districts import default as districts
    need = []                                     # (rec, field, r0, c0)
    for rec in recs:
        for f in list(rec.get("uncertain_cells") or {}):
            if f in mapping.columns:
                need.append((rec, f) + _span_top(spans, rec["row_index"], mapping.columns[f]))
        if "district" in mapping.columns and not rec.get("carried_district_from_page"):
            d = rec["fields"].get("district")
            ok = d and (districts().resolve_fuzzy(d)[0] or districts().resolve_place(d))
            if not ok:
                need.append((rec, "district") + _span_top(spans, rec["row_index"], mapping.columns["district"]))
    if not need:
        return recs
    py = _surya_python()
    if py is None:
        trace.decision(AGENT, "second_opinion_unavailable", cells=len(need),
                       reason="Surya environment (.venv-exp) not installed")
        return recs
    import pymupdf
    from src.tools import ocr as O
    path, n, meta = doc_page
    with pymupdf.open(path) as doc:
        img = O.render(doc[n - 1])
    if meta.get("rotation"):
        img = img.rotate(-meta["rotation"], expand=True)
    img, _ = O.deskew(img)
    grid = O.detect_grid(img)
    if grid is None:
        return recs
    span_of = {(s[0], s[1]): s for s in (spans or [])}
    rows_g, cols_g = grid.shape
    need = [x for x in need if x[2] < rows_g and x[3] < cols_g]
    cells = sorted({(r0, c0) for _, _, r0, c0 in need})
    if not cells:
        return recs
    boxes = []
    for r0, c0 in cells:
        s = span_of.get((r0, c0), (r0, c0, r0, c0))
        boxes.append([int(grid.xs[s[1]]) + 6, int(grid.ys[s[0]]) + 6,
                      int(grid.xs[s[3] + 1]) - 6, int(grid.ys[s[2] + 1]) - 6])
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
        img.save(fh.name)
        image_path = fh.name
    with trace.tool(AGENT, "surya.second_opinion", page=n, cells=len(cells)) as res:
        out = subprocess.run([str(py), str(pathlib.Path(__file__).resolve().parents[1] / "tools" / "surya_cells.py")],
                             input=json.dumps({"image": image_path, "boxes": boxes}),
                             capture_output=True, text=True, timeout=900)
        lines = out.stdout.strip().splitlines()
        texts = json.loads(lines[-1])["texts"] if out.returncode == 0 and lines else []
        res.update(returncode=out.returncode, read=len(texts))
    reading = dict(zip(cells, texts))
    changes = []
    for rec, f, r0, c0 in need:
        txt = (reading.get((r0, c0)) or "").strip(" .٠-_")
        if f == "district":
            name = re.sub(r"[^\u0900-\u097FA-Za-z\s,\-]", "", txt).strip()
            if name and (districts().resolve_fuzzy(name)[0] or districts().resolve_place(name)):
                changes.append({"row": rec["row_index"], "field": f, "from": rec["fields"].get(f), "to": name})
                rec["fields"]["district"] = name
        else:
            digits = re.sub(r"\D", "", txt)
            if digits:
                changes.append({"row": rec["row_index"], "field": f,
                                "from": rec["uncertain_cells"][f], "to": digits})
                rec["fields"][f] = float(digits)
                rec["uncertain_cells"].pop(f, None)
        if changes and changes[-1]["row"] == rec["row_index"]:
            rec["second_opinion"] = "surya"
    trace.decision(AGENT, "second_opinion_applied", page=n, asked=len(cells), changed=len(changes),
                   changes=changes[:12], reason="cells the fast path was unsure of")
    return recs
