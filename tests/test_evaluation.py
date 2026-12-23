import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from evaluation.metrics import MultiSchemaExtractionEvaluator


SCHEMAS = {
    "procurement": {
        "fields": ["commodity", "quantity"],
        "numeric_fields": ["quantity"],
    },
    "advisories": {
        "fields": ["district", "summary_text"],
        "numeric_fields": [],
    },
}


def test_multi_schema_evaluation_aggregates_record_types():
    ev = MultiSchemaExtractionEvaluator(SCHEMAS)
    ev.add("procurement", {"commodity": "Paddy", "quantity": 10},
           {"commodity": "Paddy", "quantity": 10})
    ev.add("advisories", {"district": "Raipur", "summary_text": None},
           {"district": "Raipur", "summary_text": None})
    report = ev.report()
    assert report["records"] == 2
    assert report["exact_match"] == 1.0
    assert set(report["by_record_type"]) == {"procurement", "advisories"}


def test_multi_schema_rejects_unknown_record_type():
    ev = MultiSchemaExtractionEvaluator(SCHEMAS)
    try:
        ev.add("storage", {}, {})
    except ValueError as exc:
        assert "unknown record_type" in str(exc)
        return
    raise AssertionError("unknown record types must be rejected")


def test_schema_validity_requires_every_configured_key():
    ev = MultiSchemaExtractionEvaluator(SCHEMAS)
    ev.add("procurement", {"commodity": "Paddy"},
           {"commodity": "Paddy", "quantity": 10})
    report = ev.report()
    assert report["schema_validity"] == 0.0
    assert report["exact_match"] == 0.0
    assert report["counts"]["numeric_total"] == 1
