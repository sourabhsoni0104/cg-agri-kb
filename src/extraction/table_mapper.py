"""Deterministic table -> schema records.

Every value in a record produced here was copied out of a table cell; none
was generated. The language model is only consulted (by the calling agent)
when no record type's headers can be recognised, and even then it names
columns, it never supplies values.

Steps:
  1. header rows   rows above the first data row, minus the column index row
                   (1 2 3 4 ...) that Indian government tables print
  2. header text   per column, including captions of merged parent headers
  3. field match   fuzzy match of header text against HEADER_SYNONYMS
  4. record type   the type whose required fields are all matched, best score
  5. rows          forward fill merged cells (district union spans), set aside
                   subtotal rows (योग / Total) for the arithmetic check
  6. context       kms year, unit, estimate flag and commodity from the header
                   and the page text
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from src.extraction import records as R
from src.normalisation.districts import _fuzzy_key

HEADER_SYNONYMS: dict[str, list[str]] = {
    "district": ["जिला यूनियन का नाम", "जिला यूनियन", "जिला", "district union", "district"],
    "facility_name": ["गोदाम का नाम", "godown name", "name of godown", "warehouse name",
                      "branch name", "name of branch", "warehouse"],
    "location": ["गोदाम का स्थान", "location", "place"],
    "capacity": ["गोदाम का भंडारण क्षमता", "भंडारण क्षमता", "भण्डारण क्षमता", "storage capacity",
                 "capacity"],
    "quantity": ["अनुमानित धान उपार्जन", "धान उपार्जन", "उपार्जित मात्रा", "procurement",
                 "quantity procured"],
    "declared_rate": ["समर्थन मूल्य", "minimum support price", "msp", "declared rate"],
    "centre_count": ["उपार्जन केन्द्रों की संख्या", "खरीदी केन्द्रों की संख्या", "number of centres"],
    "market": ["market name", "market", "mandi"],
    "commodity": ["commodity", "crop", "फसल", "जिंस"],
    "variety": ["variety", "किस्म"],
    "price_min": ["min price", "minimum price", "न्यूनतम मूल्य"],
    "price_max": ["max price", "maximum price", "अधिकतम मूल्य"],
    "price_modal": ["modal price", "मॉडल मूल्य"],
    "arrivals": ["arrivals", "arrival quantity", "आवक"],
    "price_date": ["arrival date", "price date", "reported date"],
}

# A record type is only chosen when all of its required fields are found.
# Each record type lists alternative requirement sets; one must be met in full.
REQUIRED: dict[str, list[list[list[str]]]] = {
    # Capacity is not required: the CGSWC branch listing names warehouses
    # without capacities, and a null capacity is a correct answer there.
    "storage": [[["facility_name"]]],
    "procurement": [
        [["district"], ["quantity", "declared_rate", "centre_count"]],   # district-wise appendix
        [["commodity"], ["declared_rate"]],                              # MSP table (state / national)
    ],
    "prices": [[["commodity", "market"], ["price_modal", "price_min", "price_max"]]],
}
MATCH_THRESHOLD = 85.0

# Standalone token only: "कुल" also occurs inside place names (नकुलनार).
_SUBTOTAL = re.compile(r"(?:^|[\s|])(?:कुल\s*|महा)?(?:योग|total|grand total)\s*[:ः\-–—.]*(?=[\s|]|$)", re.I)
_YEAR = re.compile(r"(20\d\d)\s*[-–—]\s*(\d{2,4})")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass
class TableMapping:
    record_type: str | None
    columns: dict[str, int]                       # field -> column index
    scores: dict[str, float]
    header_rows: int
    header_text: list[str]
    decided_by: str = "rule"
    context: dict = field(default_factory=dict)


def _is_numeric(s: str) -> bool:
    return bool(re.fullmatch(r"[\d.,\s\-–()]+", s or "")) and bool(re.search(r"\d", s or ""))


def _number(s: str) -> float | None:
    if "⁇" in (s or ""):          # two OCR reads disagreed: no value, never a guess
        return None
    m = _NUM.search((s or "").replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def usable_spans(spans, table) -> list:
    """Drop spans covering more than half the table: those are missed
    rulings (the page border), not merged cells."""
    if not spans or not table:
        return []
    area = len(table) * max(len(r) for r in table)
    return [tuple(s) for s in spans
            if (s[2] - s[0] + 1) * (s[3] - s[1] + 1) <= 0.5 * area]


def _span_top(spans, r: int, c: int):
    for r0, c0, r1, c1 in spans or []:
        if r0 <= r <= r1 and c0 <= c <= c1:
            return r0, c0
    return r, c


def find_header_rows(table: list[list[str]]) -> int:
    """Index of the first data row: a row mixing a numeric cell with a text
    cell. Header rows hold no numeric-only cell, except the column index row
    (1 2 3 ...) which is entirely numeric and is part of the header."""
    for i, row in enumerate(table):
        filled = [c for c in row if c]
        nums = [c for c in filled if _is_numeric(c)]
        small = [c for c in nums if re.fullmatch(r"\d{1,2}", c.strip())]
        # Column index row, even when OCR garbles some of its cells
        # ("| ह", "pd", "a ._", "4", "5", "6", "7"): several small integers
        # and no real quantity.
        if len(small) >= 3 and len(small) == len(nums):
            continue
        texts = [c for c in filled if re.search(r"[\u0900-\u097FA-Za-z]{2,}", c)]
        if nums and texts and len(nums) < len(filled):
            return i
    return min(3, len(table))


def header_texts(table, spans, n_header: int) -> list[str]:
    cols = max(len(r) for r in table) if table else 0
    out = []
    for c in range(cols):
        parts = []
        for r in range(n_header):
            r0, c0 = _span_top(spans, r, c)
            cell = table[r0][c0] if r0 < len(table) and c0 < len(table[r0]) else ""
            # Column index rows ("1", "2", ...) carry no meaning.
            if cell and not re.fullmatch(r"[\d\s.|]+", cell) and cell not in parts:
                parts.append(cell)
        out.append(" ".join(parts))
    return out


def match_columns(headers: list[str]) -> tuple[dict[str, int], dict[str, float]]:
    best: dict[str, tuple[float, int]] = {}
    keys = [_fuzzy_key(h) for h in headers]
    for f, syns in HEADER_SYNONYMS.items():
        for c, hk in enumerate(keys):
            if not hk:
                continue
            for s in syns:
                sk = _fuzzy_key(s)
                # partial_ratio lets "गोदाम का भंडारण क्षमता (वा.बो.)" match
                # "भंडारण क्षमता"; short synonyms must match nearly whole headers.
                # partial_ratio aligns the shorter string inside the longer, so
                # a bare "मात्रा" header would score 100 against "उपार्जित
                # मात्रा": a header shorter than the synonym must cover most of it.
                if (len(sk) >= 5 or len(hk) <= 2.5 * len(sk)) and len(hk) >= 0.6 * len(sk):
                    sc = fuzz.partial_ratio(sk, hk)
                else:
                    sc = fuzz.ratio(sk, hk)
                if sc >= MATCH_THRESHOLD and sc > best.get(f, (0, -1))[0]:
                    best[f] = (sc, c)
    # One column, one field: keep the higher scoring claim.
    by_col: dict[int, tuple[float, str]] = {}
    for f, (sc, c) in best.items():
        if c not in by_col or sc > by_col[c][0]:
            by_col[c] = (sc, f)
    cols = {f: c for c, (sc, f) in by_col.items()}
    return cols, {f: round(best[f][0], 1) for f in cols}


def choose_record_type(cols: dict[str, int], scores: dict[str, float]) -> str | None:
    ranked = []
    for rt, alternatives in REQUIRED.items():
        if any(all(any(f in cols for f in g) for g in groups) for groups in alternatives):
            fields = set(R.SCHEMAS[rt]["fields"]) | {"district"}
            ranked.append((sum(scores[f] for f in cols if f in fields), rt))
    return max(ranked)[1] if ranked else None


def page_context(header: str, page_text: str, hints: dict | None = None) -> dict:
    ctx: dict = {}
    blob = f"{header}\n{page_text}"
    m = _YEAR.search(header) or _YEAR.search(page_text)
    if m:
        y2 = m.group(2)[-2:]
        ctx["year"] = f"{m.group(1)}-{y2}"
    if re.search(r"वा\.?\s?बो|मानक बोरा|standard bag", blob, re.I):
        ctx["capacity_unit"] = "standard_bag"
    if re.search(r"मे\W{0,2}\s?टन|मैट्रिक टन|मेट्रिक टन|मीट्रिक टन|metric ton|\bMT\b", blob, re.I):
        ctx["quantity_unit"] = "metric_tonne"
    if re.search(r"quintal|क्विंटल|क्विन्टल", header, re.I):
        ctx["rate_unit"] = "per_quintal"
    if re.search(r"अनुमानित|estimate", header, re.I) or re.search(r"अनुमानित", page_text[:400]):
        ctx["quantity_kind"] = "estimated"
    for word, key in (("धान", "धान"), ("paddy", "Paddy"), ("मक्का", "मक्का"),
                      ("तेन्दूपत्ता", "तेन्दूपत्ता"), ("तेंदूपत्ता", "तेंदूपत्ता")):
        if word.lower() in blob.lower():
            ctx.setdefault("commodity", key)
    if hints:
        for k, v in hints.items():
            ctx.setdefault(k, v)
    return ctx


def map_table(table: list[list[str]], spans=None, page_text: str = "",
              hints: dict | None = None) -> TableMapping:
    spans = usable_spans(spans, table)
    n_header = find_header_rows(table)
    headers = header_texts(table, spans, n_header)
    cols, scores = match_columns(headers)
    rt = choose_record_type(cols, scores)
    ctx = page_context(" ".join(headers), page_text, hints)
    # The season belongs to the value column, not to whichever header comes
    # first: appendix 3 has "खरीफ वर्ष 2024-25 में अनुमानित..." beside
    # "गत वर्ष 2023-24 में ...". Prefer the value column's own year, then the
    # page title (first lines), then any header.
    for f in ("quantity", "declared_rate", "capacity"):
        if f in cols:
            m = _YEAR.search(headers[cols[f]])
            if m:
                ctx["year"] = f"{m.group(1)}-{m.group(2)[-2:]}"
                break
    else:
        m = _YEAR.search("\n".join(page_text.splitlines()[:4]))
        if m:
            ctx["year"] = f"{m.group(1)}-{m.group(2)[-2:]}"
    return TableMapping(rt, cols, scores, n_header, headers, "rule", ctx)


def rows_to_records(table: list[list[str]], mapping: TableMapping, spans=None,
                    table_index: int = 0) -> tuple[list[dict], list[dict]]:
    """Return (records, subtotal_checks). Each record carries its row index and
    the row text as evidence, so the provenance query can show the cells."""
    rt = mapping.record_type
    if rt is None:
        return [], []
    spans = usable_spans(spans, table)
    fields = R.SCHEMAS[rt]["fields"]
    ctx = mapping.context
    records, checks, block = [], [], []
    for r in range(mapping.header_rows, len(table)):
        row = table[r]
        cells = {}
        for f, c in mapping.columns.items():
            if c >= len(row):
                continue
            r0, c0 = _span_top(spans, r, c)
            val = table[r0][c0] if r0 >= mapping.header_rows else row[c]
            cells[f] = (val or "").strip()
        text = " | ".join(x for x in row if x)
        if not text:
            continue
        non_empty = [c for c, x in enumerate(row) if x]
        num_col = mapping.columns.get("capacity" if rt == "storage" else "quantity")
        # A subtotal whose "योग" label OCR lost: the only content is the number.
        label_lost = non_empty == [num_col] and _is_numeric(row[num_col])
        if _SUBTOTAL.search(text) or label_lost:
            num_field = "capacity" if rt == "storage" else "quantity"
            total = _number(cells.get(num_field, "")) or _number(row[-1] if row else "")
            if re.search(r"महायोग|grand\s*total", text, re.I):
                # A grand total covers the whole document, not this page's
                # last block; it is checked across pages by the evaluation.
                checks.append({"row_index": r, "kind": "grand_total", "stated_total": total,
                               "sum_of_rows": None, "rows": None, "ok": None})
                continue
            parts = [b for b in block if b is not None]
            checks.append({"row_index": r, "kind": "subtotal", "stated_total": total,
                           "sum_of_rows": sum(parts),
                           "rows": len(parts),
                           "ok": total is not None and abs(total - sum(parts)) < 0.5})
            block = []
            continue
        rec = R.empty(fields)
        if rt == "storage":
            rec.update(district=cells.get("district") or None,
                       facility_name=cells.get("facility_name") or None,
                       location=cells.get("location") or None,
                       capacity=_number(cells.get("capacity", "")),
                       capacity_unit=ctx.get("capacity_unit"),
                       reference_year=ctx.get("year"),
                       agency_type=ctx.get("agency_type"))
            block.append(rec["capacity"])
            if rec["capacity"] is None and len(non_empty) < 2:     # page footer ("Page 1")
                continue
        elif rt == "procurement":
            rate = _number(cells.get("declared_rate", ""))
            rec.update(district=cells.get("district") or None,
                       commodity=cells.get("commodity") or ctx.get("commodity"),
                       variety=cells.get("variety") or None,
                       kms_year=ctx.get("year"),
                       quantity=_number(cells.get("quantity", "")),
                       quantity_unit=ctx.get("quantity_unit") if cells.get("quantity") else None,
                       quantity_kind=ctx.get("quantity_kind", "actual") if cells.get("quantity") else None,
                       declared_rate=rate,
                       rate_unit=ctx.get("rate_unit") if rate is not None else None,
                       centre_count=_number(cells.get("centre_count", "")))
            if rate is not None and rec["quantity"] is None:
                rec["quantity_kind"] = "policy"
            block.append(rec["quantity"])
            has_doubt = any("⁇" in (cells.get(f) or "") for f in ("quantity", "declared_rate", "centre_count"))
            if rec["quantity"] is None and rate is None and rec["centre_count"] is None and not has_doubt:
                continue                      # category rows ("Cereals"), headings
        elif rt == "prices":
            rec.update({f: cells.get(f) or None for f in ("commodity", "market", "variety",
                                                         "price_date", "district")})
            for f in ("price_min", "price_max", "price_modal", "arrivals"):
                rec[f] = _number(cells.get(f, ""))
            rec["unit"] = ctx.get("unit", "INR/quintal")
        uncertain = {f: cells[f] for f in cells if "⁇" in (cells[f] or "")}
        records.append({"record_type": rt, "fields": rec, "table_index": table_index,
                        "uncertain_cells": uncertain,
                        "row_index": r, "evidence_text": text[:500], "method": "rule",
                        "district_column": "district" in mapping.columns})
    return records, checks
