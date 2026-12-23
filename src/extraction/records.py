"""Schema field definitions shared by the extractor, the prompt, the validator
and the evaluation harness.

Single definition so they cannot disagree. A mismatch between the prompt's
field list and the evaluator's field list would silently distort every
schema_validity figure.

Version 2. Fields were added where real documents carried
information version 1 could not hold: the FCS policy states a variety
(common / grade A) and season dates next to each rate, appendix 3 is an
estimate rather than an actual, and godown capacity is in standard bags.
"""

from __future__ import annotations

PROCUREMENT_FIELDS = ["commodity", "district", "kms_year", "variety", "declared_rate",
                      "rate_unit", "quantity", "quantity_unit", "quantity_kind",
                      "centre_count", "season_start_date", "season_end_date"]
PROCUREMENT_NUMERIC = ["declared_rate", "quantity", "centre_count"]

PRICE_FIELDS = ["commodity", "district", "market", "variety", "price_date",
                "price_min", "price_modal", "price_max", "arrivals", "unit"]
PRICE_NUMERIC = ["price_min", "price_modal", "price_max", "arrivals"]

STORAGE_FIELDS = ["district", "facility_name", "location", "agency_type", "capacity",
                  "capacity_unit", "reference_year"]
STORAGE_NUMERIC = ["capacity"]

ADVISORY_FIELDS = ["districts", "commodity", "issue_date", "valid_until", "advisory_type",
                   "summary_text"]
ADVISORY_NUMERIC: list[str] = []

SCHEMAS: dict[str, dict] = {
    "procurement": {"fields": PROCUREMENT_FIELDS, "numeric_fields": PROCUREMENT_NUMERIC},
    "prices": {"fields": PRICE_FIELDS, "numeric_fields": PRICE_NUMERIC},
    "storage": {"fields": STORAGE_FIELDS, "numeric_fields": STORAGE_NUMERIC},
    "advisories": {"fields": ADVISORY_FIELDS, "numeric_fields": ADVISORY_NUMERIC},
}

# Closed vocabularies. The prompt lists them, the validator enforces them.
ENUMS: dict[str, list[str]] = {
    "quantity_kind": ["actual", "estimated", "target", "policy"],
    "rate_unit": ["per_quintal", "per_standard_bag"],
    "advisory_type": ["weather", "pest", "irrigation", "sowing", "harvest", "nutrient",
                      "marketing", "departmental"],
    "agency_type": ["state_warehousing", "central_warehousing", "fci", "private_registered",
                    "mfp_federation", "cooperative"],
}

# One line per field, used verbatim in the extraction prompt.
FIELD_NOTES: dict[str, str] = {
    "commodity": "crop name as written, e.g. धान, Paddy, मक्का",
    "district": "district name as written, or null if the figure is state-wide",
    "districts": "list of district names the advisory applies to, as written",
    "kms_year": "Kharif marketing season, e.g. 2024-25",
    "variety": "grade or variety as written, e.g. कॉमन, ग्रेड ए, or null",
    "declared_rate": "support price or declared rate, a number",
    "rate_unit": "per_quintal or per_standard_bag",
    "quantity": "quantity procured or estimated, a number as written",
    "quantity_unit": "unit of quantity as written, e.g. metric_tonne, quintal, lakh_metric_tonne",
    "quantity_kind": "actual, estimated, target or policy",
    "centre_count": "number of purchase centres, a number",
    "season_start_date": "first procurement day, YYYY-MM-DD",
    "season_end_date": "last procurement day, YYYY-MM-DD",
    "market": "mandi name",
    "price_date": "YYYY-MM-DD",
    "price_min": "minimum price, a number", "price_modal": "modal price, a number",
    "price_max": "maximum price, a number", "arrivals": "arrivals, a number",
    "unit": "unit as written",
    "facility_name": "godown or warehouse name as written",
    "location": "place where the godown is",
    "agency_type": "owning agency type",
    "capacity": "storage capacity, a number",
    "capacity_unit": "unit as written, e.g. standard_bag, metric_tonne",
    "reference_year": "year the listing refers to, e.g. 2025-26",
    "issue_date": "date the advisory was issued, YYYY-MM-DD",
    "valid_until": "last date the advisory covers, YYYY-MM-DD, or null",
    "advisory_type": "weather, pest, irrigation, sowing, harvest, nutrient, marketing or departmental",
    "summary_text": "one sentence stating the advice, in the document's language",
}


def empty(fields: list[str]) -> dict:
    """A record with every field null. The extractor starts here and fills
    only what the document actually states."""
    return {f: None for f in fields}
