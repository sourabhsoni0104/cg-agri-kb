import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.extraction.llm_extractor import check_record, gate
from src.extraction.records import PROCUREMENT_FIELDS
from src.llm.model import parse_json

PASSAGE = ("धान कॉमन - रूपए 2300 प्रति क्विंटल\nधान ग्रेड ए - रूपए 2320 प्रति क्विंटल\n"
           "खरीदी दिनांक 14 नवंबर, 2024 से 31 जनवरी, 2025 तक की जावेगी")


def _rec(**kw):
    r = {f: None for f in PROCUREMENT_FIELDS}
    r.update(kw)
    return r


def test_invented_number_is_nulled_and_reported():
    # The base model returned quantity 100000 for FCS page 1; nothing like it is on the page.
    chk, _ = check_record(_rec(commodity="धान", kms_year="2024-25", declared_rate=2300,
                               quantity=100000), "procurement", PASSAGE + " 2024-25", {})
    assert chk.fields["declared_rate"] == 2300
    assert chk.fields["quantity"] is None and "quantity" in chk.nulled


def test_dates_need_day_month_and_year_in_passage():
    chk, _ = check_record(_rec(commodity="धान", season_start_date="2024-11-14",
                               season_end_date="2025-01-30"), "procurement", PASSAGE, {})
    assert chk.fields["season_start_date"] == "2024-11-14"
    assert chk.fields["season_end_date"] is None


def test_context_date_is_grounded():
    chk, _ = check_record({"districts": ["बस्तर"], "commodity": "धान", "issue_date": "2026-10-19",
                           "valid_until": None, "advisory_type": "pest", "summary_text": "धान में छिड़काव करें"},
                          "advisories", "❖ धान में छिड़काव करें", {"document_date": "2026-10-19"})
    assert chk.fields["issue_date"] == "2026-10-19"


def test_district_not_in_passage_is_dropped():
    passage = "एएमएफयू जगदलपुर (बस्तर, सुकमा)\n❖ धान में सिंचाई करें"
    chk, _ = check_record({"districts": ["बस्तर", "सुकमा", "ग्वालियर"], "commodity": "धान",
                           "issue_date": None, "valid_until": None, "advisory_type": "irrigation",
                           "summary_text": "धान में सिंचाई करें"}, "advisories", passage, {})
    assert chk.fields["districts"] == ["बस्तर", "सुकमा"]


def test_weather_observation_is_not_an_advisory():
    rec = {"districts": ["रायपुर"], "commodity": None, "issue_date": None, "valid_until": None,
           "advisory_type": "weather", "summary_text": "Dry weather prevailed over Chhattisgarh."}
    chk, probs = check_record(rec, "advisories", "Dry weather prevailed over Chhattisgarh. रायपुर", {})
    assert chk is None and "no_advice_language" in probs


def test_enum_outside_vocabulary_is_nulled():
    chk, _ = check_record(_rec(commodity="धान", declared_rate=2300, rate_unit="प्रति क्विंटल",
                               quantity_kind="नगद"), "procurement", PASSAGE, {})
    assert chk.fields["rate_unit"] is None and chk.fields["quantity_kind"] is None


def test_missing_key_is_a_contract_problem():
    _, probs = check_record({"commodity": "धान", "declared_rate": 2300}, "procurement", PASSAGE, {})
    assert any(p.startswith("missing_fields") for p in probs)


def test_gate_needs_a_number_with_a_unit():
    assert "procurement" in gate(PASSAGE)
    assert gate("बायोमेट्रिक आधारित खरीदी प्रणाली के प्रशिक्षण की उपयुक्त व्यवस्था की जाए 8.6") == []


def test_parse_json_recovers_wrapped_output():
    assert parse_json('Here you go:\n```json\n{"records": []}\n```') == {"records": []}
