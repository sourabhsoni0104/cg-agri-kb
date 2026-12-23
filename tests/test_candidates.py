import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.validation.candidates import canonical_kms_year, canonical_unit, validate_candidate


def test_msp_record_is_state_level_policy_per_quintal():
    v = validate_candidate("procurement", {
        "commodity": "धान", "district": None, "kms_year": "2024-25", "variety": "कॉमन",
        "declared_rate": 2300, "rate_unit": None, "quantity": None, "quantity_unit": None,
        "quantity_kind": None, "centre_count": None, "season_start_date": "2024-11-14",
        "season_end_date": "2025-01-31"})
    assert v.ok, v.reasons
    assert v.values["district_code"] == "CG-ALL"
    assert v.values["declared_rate_per_quintal"] == 2300
    assert v.values["variety"] == "common"
    assert v.values["quantity_kind"] == "policy"


def test_estimate_in_tonnes_converts_and_keeps_original():
    v = validate_candidate("procurement", {
        "commodity": "धान", "district": "दन्तेदाड़ा", "kms_year": "2024-25",
        "quantity": 30493, "quantity_unit": "metric_tonne", "quantity_kind": "estimated"})
    assert v.ok, v.reasons
    assert v.values["district_code"] == "CG-DAN"
    assert v.values["quantity_value"] == 30493 and v.values["quantity_mt"] == 30493
    assert "district_fuzzy_match" in v.warnings


def test_standard_bag_capacity_has_no_tonnes():
    v = validate_candidate("storage", {"district": "बीजापुर", "facility_name": "संघ गोदाम",
                                       "location": "भैरमगढ़", "capacity": 4000,
                                       "capacity_unit": "standard_bag"})
    assert v.ok and v.values["capacity_mt"] is None and v.values["capacity_value"] == 4000


def test_unresolvable_district_is_quarantined():
    v = validate_candidate("storage", {"district": "रारेगटदिलाडंगढ़", "facility_name": "x",
                                       "capacity": 10, "capacity_unit": "standard_bag"})
    assert not v.ok and any(r.startswith("district_unresolved") for r in v.reasons)


def test_season_dates_outside_year_rejected():
    v = validate_candidate("procurement", {"commodity": "धान", "kms_year": "2024-25",
                                           "declared_rate": 2300, "season_start_date": "2021-11-14"})
    assert "season_start_outside_kms_year" in v.reasons


def test_unit_and_year_canonicalisation():
    assert canonical_unit("मे.टन") == "metric_tonne"
    assert canonical_unit("वा.बो.") == "standard_bag"
    assert canonical_kms_year("खरीफ वर्ष 2024-25") == "2024-25"
    assert canonical_kms_year("2024-26") is None


def test_weather_ranges():
    v = validate_candidate("weather", {"district": "Raipur", "date": "2024-11-01",
                                       "precipitation_mm": 0.0, "temp_max_c": 30.1,
                                       "temp_min_c": 18.2, "rel_humidity_pct": 64.0})
    assert v.ok
    bad = validate_candidate("weather", {"district": "Raipur", "date": "2024-11-01",
                                         "rel_humidity_pct": 140})
    assert "out_of_range:rel_humidity_pct" in bad.reasons
