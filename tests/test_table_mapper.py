import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.extraction.table_mapper import map_table, rows_to_records

# Shape of the CGMFP godown list after OCR (page 1, first block), with the
# district union cell merged over the block and the column index row.
GODOWN = [
    ["क्र", "जिला यूनियन का नाम", "गोदाम का नाम", "गोदाम का स्थान", "गोदाम का भडारण क्षमता (वा.बो.)"],
    ["1", "3", "5", "6", "7"],
    ["1", "बीजापुर", "लघु वनोपज भंडारण गोदाम बांस डिपो", "बीजापुर", "1500"],
    ["2", "", "लघु वनोपज संघ गोदाम कमांक- 01", "भैरमगढ़", "4000"],
    ["3", "", "तेन्दूपत्ता गोदाम मद्देड़", "नकुलनार", "19000"],
    ["", "योग:-", "", "", "46000"],
]
SPANS = [(2, 1, 4, 1)]


def test_godown_table_maps_to_storage_with_forward_fill():
    m = map_table(GODOWN, SPANS, "संघ के गोदामों का विवरण वर्ष 2025-26")
    assert m.record_type == "storage"
    recs, checks = rows_to_records(GODOWN, m, SPANS)
    assert [r["fields"]["capacity"] for r in recs] == [1500, 4000, 19000]
    assert all(r["fields"]["district"] == "बीजापुर" for r in recs)
    assert recs[0]["fields"]["capacity_unit"] == "standard_bag"
    assert recs[0]["fields"]["reference_year"] == "2025-26"


def test_subtotal_mismatch_is_reported_not_corrected():
    m = map_table(GODOWN, SPANS, "")
    _, checks = rows_to_records(GODOWN, m, SPANS)
    assert checks == [{"row_index": 5, "kind": "subtotal", "stated_total": 46000.0,
                       "sum_of_rows": 24500.0, "rows": 3, "ok": False}]


def test_place_name_containing_kul_is_not_a_subtotal():
    # नकुलनार contains कुल; it is a godown row, not a total.
    m = map_table(GODOWN, SPANS, "")
    recs, _ = rows_to_records(GODOWN, m, SPANS)
    assert any(r["fields"]["location"] == "नकुलनार" for r in recs)


def test_unrecognised_headers_give_no_record_type():
    table = [["foo", "bar"], ["1", "2"], ["x", "12345"]]
    assert map_table(table).record_type is None
