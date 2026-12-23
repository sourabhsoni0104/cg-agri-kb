"""v3: second table engine, unit reconciliation, column totals, elimination.

Every case below is a failure observed on the KMS appendix 3 tables
(fcs_kms_2023_24 pages 32-33, fcs_kms_2024_25 pages 27-28), reduced to the
smallest input that reproduces it.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.agents.base import Trace
from src.agents.ocr_agent import (_eliminate_districts, grid_from_surya, merge_engine_rows,
                                  reconcile_units, stated_totals_mt)
from src.agents.validator import date_fragment
from src.extraction.table_mapper import match_columns
from src.normalisation.districts import default as districts

PAGE2 = "4.1 खरीफ वर्ष 2024-25 में राज्य के किसानों से समर्थन मूल्य पर 160 लाख मेट्रिक टन धान उपार्जन"


def row(district, qty, year="2024-25", unit=None, page=28, r=0, **extra):
    return {"record_type": "procurement", "method": "rule", "district_column": True,
            "page_number": page, "table_index": 0, "row_index": r, "evidence_text": f"{district} | {qty}",
            "fields": {"district": district, "quantity": qty, "quantity_unit": unit,
                       "quantity_kind": "estimated", "kms_year": year, "commodity": "धान"}, **extra}


def test_stated_total_is_read_with_its_season():
    assert stated_totals_mt({2: PAGE2}) == {"2024-25": 16_000_000.0}


def test_unit_inferred_only_when_printed_total_matches_stated_figure():
    cands = [row("रायपुर", 9_000_000.0, r=1), row("दुर्ग", 7_000_000.0, r=2), row(None, 16_000_000.0, r=3)]
    tr = Trace()
    keep, checks = reconcile_units(cands, [], {2: PAGE2}, tr)
    assert [c["fields"]["quantity_unit"] for c in keep] == ["metric_tonne", "metric_tonne"]
    assert any(k["kind"] == "grand_total" for k in checks)          # total row is a check
    assert any(k["kind"] == "column_total" and k["ok"] for k in checks)


def test_no_unit_without_a_matching_total():
    cands = [row("रायपुर", 9_000_000.0, r=1), row(None, 12_345_678.0, r=3)]
    keep, _ = reconcile_units(cands, [], {2: PAGE2}, Trace())
    assert all(c["fields"]["quantity_unit"] is None for c in keep)


def test_column_total_chooses_the_only_consistent_reads():
    a = row("बालोद", None, r=1, engine_reads={"tesseract": 826617.0, "surya": 326617.0},
            uncertain_cells={"quantity": "⁇826617|326617"}, engines="disagree")
    b = row("दुर्ग", None, r=2, engine_reads={"tesseract": 648484.0, "surya": 643484.0},
            uncertain_cells={"quantity": "⁇648484|643484"}, engines="disagree")
    rest = row("रायपुर", 16_000_000.0 - 826617 - 648484, r=3, engines="agree")
    keep, checks = reconcile_units([a, b, rest, row(None, 16_000_000.0, r=4)], [], {2: PAGE2}, Trace())
    vals = {c["fields"]["district"]: c["fields"]["quantity"] for c in keep}
    assert vals["बालोद"] == 826617.0 and vals["दुर्ग"] == 648484.0
    assert all(c["engines"] == "resolved_by_column_total" for c in (a, b))
    assert any(k["kind"] == "column_total" and k["ok"] for k in checks)


def test_engines_agree_disagree_and_single():
    t = [row("रायपुर", 787671.0, r=6), row("गरियाबंद", 36768.0, r=4)]
    s = [row("रायपुर", 787671.0, r=6), row("गरियाबंद", 536768.0, r=4), row("धमतरी", 674312.0, r=3)]
    out = merge_engine_rows(t, s, Trace(), 28)
    by = {o["fields"]["district"]: o for o in out}
    assert by["रायपुर"]["engines"] == "agree"
    assert by["गरियाबंद"]["engines"] == "disagree" and by["गरियाबंद"]["fields"]["quantity"] is None
    assert by["धमतरी"]["engines"] == "surya_only"


def test_surya_value_matching_one_of_three_tesseract_reads_is_agreement():
    t = [row("सकती", None, r=16, uncertain_cells={"quantity": "⁇571318|371318|5713"})]
    s = [row("सवती", 571318.0, r=16)]                   # name unreadable to Surya
    out = merge_engine_rows(t, s, Trace(), 27)
    assert len(out) == 1 and out[0]["fields"]["quantity"] == 571318.0
    assert out[0]["engines"] == "agree" and not out[0]["uncertain_cells"]


def test_elimination_resolves_only_against_missing_districts():
    D = districts()
    rows = [row(D._by_code[c].name_hi, 1.0, r=i) for i, c in enumerate(D.codes())
            if c not in ("CG-SUR", "CG-SRJ")]
    rows += [row("रारगजा", 351073.0, r=40), row("ह सरजपर", 361945.0, r=41)]
    _eliminate_districts(rows, "2024-25", Trace())
    assert rows[-2]["district_by_elimination"].startswith("CG-SUR")
    assert rows[-1]["district_by_elimination"].startswith("CG-SRJ")


def test_resolve_among_refuses_close_candidates():
    d, _ = districts().resolve_among("दुरग", {"CG-DUR", "CG-DUR"} | {"CG-SUR"}, min_margin=50.0)
    assert d is None


def test_short_header_does_not_match_long_synonym():
    cols, _ = match_columns(["जिला", "खरीफ वर्ष 2023-24 में अनुमानित घान उपार्जन", "मात्रा"])
    assert cols == {"district": 0, "quantity": 1}


def test_surya_grid_places_lines_and_merges_spanned_text():
    page = {"rows": [{"row_id": 0, "bbox": [0, 0, 100, 10]}, {"row_id": 1, "bbox": [0, 10, 100, 20]},
                     {"row_id": 2, "bbox": [0, 20, 100, 30]}],
            "cols": [{"col_id": 0, "bbox": [0, 0, 50, 30]}, {"col_id": 1, "bbox": [50, 0, 100, 30]}],
            "cells": [{"row_id": 0, "col_id": 0, "rowspan": 2, "colspan": 1, "bbox": [0, 0, 50, 20]}],
            "lines": [{"text": "जिला", "bbox": [5, 12, 40, 18]}, {"text": "241436", "bbox": [55, 22, 95, 28]}]}
    table, spans, _ = grid_from_surya(page)
    assert table[0][0] == "जिला" and table[1][0] == "" and table[2][1] == "241436"
    assert spans == [(0, 0, 1, 0)]


def test_date_fragment_is_not_a_quantity():
    assert date_fragment(1.08, "dl 1.08.2017 wherein")
    assert not date_fragment(2300, "धान कॉमन - रूपए 2300 प्रति क्विंटल")
