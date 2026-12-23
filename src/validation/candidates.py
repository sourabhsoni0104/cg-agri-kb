"""Validation and normalisation of extracted candidates (schema v2).

One entry point, `validate_candidate`, used for every record type and every
agent, so a row from the OCR agent and a row from the structured data agent
clear exactly the same checks. The result is either a set of normalised
values ready for the loader, or the reasons the row goes to quarantine.

Nothing is corrected silently. Where a value is changed (a unit spelled
मे.टन becomes metric_tonne, a district resolved by fuzzy match) the change is
recorded in `notes` so the trace shows it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from src.extraction import records as R
from src.normalisation import commodities as cm
from src.normalisation.districts import default as districts

STATE_CODE = "CG-ALL"

UNIT_ALIASES = {
    "metric_tonne": ["metric_tonne", "metric tonne", "metric ton", "mt", "m.t.", "मे.टन", "मे. टन",
                     "मेट्रिक टन", "मैट्रिक टन", "मीट्रिक टन", "टन", "tonne", "tonnes"],
    "lakh_metric_tonne": ["lakh_metric_tonne", "lakh metric tonne", "lakh mt", "lmt",
                          "लाख मेट्रिक टन", "लाख मैट्रिक टन", "लाख मे.टन", "लाख टन"],
    "quintal": ["quintal", "qtl", "क्विंटल", "क्विन्टल", "per_quintal", "प्रति क्विंटल"],
    "standard_bag": ["standard_bag", "standard bag", "वा.बो.", "मानक बोरा", "मानक बोरे"],
    "kg": ["kg", "किलोग्राम", "कि.ग्रा."],
}
TO_MT = {"metric_tonne": 1.0, "lakh_metric_tonne": 100_000.0, "quintal": 0.1, "kg": 0.001,
         "standard_bag": None}

VARIETY_ALIASES = {"common": ["कॉमन", "कामन", "common", "साधारण"],
                   "grade_a": ["ग्रेड ए", "ग्रेड-ए", "grade a", "grade-a", "ग्रेड 'ए'"]}


def _fold(s) -> str:
    return " ".join(str(s or "").casefold().replace("'", "").split())


def canonical_unit(raw) -> str | None:
    f = _fold(raw)
    if not f:
        return None
    for canon, aliases in UNIT_ALIASES.items():
        if f in (_fold(a) for a in aliases):
            return canon
    return None


def canonical_variety(raw) -> str | None:
    f = _fold(raw)
    for canon, aliases in VARIETY_ALIASES.items():
        if any(_fold(a) in f for a in aliases):
            return canon
    return f or None


def parse_date(raw) -> date | None:
    if raw is None:
        return None
    s = str(raw).strip()
    for pat, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"), (r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", "dmy")):
        m = re.fullmatch(pat, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            y, mo, d = (a, b, c) if order == "ymd" else (c, b, a)
            try:
                return date(y, mo, d)
            except ValueError:
                return None
    return None


def canonical_kms_year(raw) -> str | None:
    m = re.search(r"(20\d\d)\s*[-–/]\s*(\d{2,4})", str(raw or ""))
    if not m:
        return None
    y1, y2 = int(m.group(1)), int(m.group(2)[-2:])
    return f"{y1}-{y2:02d}" if (y1 + 1) % 100 == y2 else None


@dataclass
class Validated:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    values: dict = field(default_factory=dict)       # normalised, DB column names
    notes: list[str] = field(default_factory=list)   # changes made, for the trace
    warnings: list[str] = field(default_factory=list)

    def fail(self, reason: str) -> None:
        self.ok = False
        self.reasons.append(reason)


def _resolve_district(raw, v: Validated, *, allow_state: bool, place=None) -> str | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if place:
            d = districts().resolve_place(place)
            if d:
                v.notes.append(f"district_from_place:{place}->{d.code}")
                return d.code
        if allow_state:
            v.notes.append("state_level")
            return STATE_CODE
        v.fail("required_field_missing:district")
        return None
    d, score, method = districts().resolve_fuzzy(raw)
    if d is None:
        dp = districts().resolve_place(raw)
        if dp:
            v.notes.append(f"district_from_place:{raw}->{dp.code}")
            return dp.code
        v.fail(f"district_unresolved:{method}:{score}")
        return None
    if method == "fuzzy":
        v.notes.append(f"district_fuzzy:{raw}->{d.code}@{score}")
        v.warnings.append("district_fuzzy_match")
    return d.code


def _resolve_commodity(raw, v: Validated, hint: str | None = None) -> str | None:
    c = cm.resolve(raw) if raw else None
    if c is None and hint:
        c = cm.resolve(hint)
        if c:
            v.notes.append(f"commodity_from_document_hint:{hint}")
    if c is None:
        v.fail("commodity_out_of_scope_or_unresolved" if raw else "required_field_missing:commodity")
        return None
    return c.key


def _positive(v: Validated, name: str, x, upper: float) -> float | None:
    if x is None:
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        v.fail(f"non_numeric:{name}")
        return None
    if x <= 0:
        v.fail(f"non_positive:{name}")
        return None
    if x > upper:
        v.fail(f"implausible_magnitude:{name}")
        return None
    return float(x)


def validate_candidate(record_type: str, f: dict, *, hints: dict | None = None) -> Validated:
    hints = hints or {}
    v = Validated(ok=True)
    for forbidden in ("farmer_name", "aadhaar", "account_number", "beneficiary_id", "mobile"):
        if forbidden in f:
            v.fail(f"personal_data_present:{forbidden}")

    if record_type == "procurement":
        # A row read from a district-wise table with an empty district cell is
        # an OCR loss, not a state level figure. Defaulting it to CG-ALL let
        # three appendix 3 rows collide with the statewide estimate (caught by
        # the loader's conflict check). Only prose figures may be state level.
        v.values["district_code"] = _resolve_district(f.get("district"), v,
                                                      allow_state=not hints.get("from_table"))
        v.values["commodity_key"] = _resolve_commodity(f.get("commodity"), v, hints.get("commodity"))
        kms = canonical_kms_year(f.get("kms_year"))
        if kms is None:
            v.fail("required_field_missing:kms_year" if not f.get("kms_year") else "invalid:kms_year")
        v.values["kms_year"] = kms
        qty = _positive(v, "quantity", f.get("quantity"), 1e8)
        qunit = canonical_unit(f.get("quantity_unit"))
        if qty is not None and qunit is None:
            v.fail("unit_missing_or_unknown:quantity_unit")
        rate = _positive(v, "declared_rate", f.get("declared_rate"), 100_000)
        runit = f.get("rate_unit") or ("per_quintal" if rate is not None and
                                       v.values.get("commodity_key") in ("paddy", "maize", "chana") else None)
        if rate is not None and runit is None:
            v.fail("unit_missing_or_unknown:rate_unit")
        if qty is None and rate is None and f.get("centre_count") is None:
            v.fail("no_measure:quantity_rate_or_centres")
        start, end = parse_date(f.get("season_start_date")), parse_date(f.get("season_end_date"))
        if start and end and start > end:
            v.fail("season_dates_reversed")
        if kms and start and not (int(kms[:4]) <= start.year <= int(kms[:4]) + 1):
            v.fail("season_start_outside_kms_year")
        v.values.update(
            quantity_value=qty, quantity_unit=qunit,
            quantity_mt=(qty * TO_MT[qunit]) if qty is not None and qunit and TO_MT.get(qunit) else None,
            quantity_kind=f.get("quantity_kind") or ("policy" if rate is not None and qty is None else "actual"),
            declared_rate=rate, declared_rate_unit=runit,
            declared_rate_per_quintal=rate if runit == "per_quintal" else None,
            variety=canonical_variety(f.get("variety")),
            centre_count=int(f["centre_count"]) if isinstance(f.get("centre_count"), (int, float)) else None,
            season_start_date=start.isoformat() if start else None,
            season_end_date=end.isoformat() if end else None)

    elif record_type == "storage":
        # A warehouse branch is named after its town (CGSWC), so the facility
        # name is a place fallback when no location column exists.
        v.values["district_code"] = _resolve_district(f.get("district"), v, allow_state=False,
                                                      place=f.get("location") or f.get("facility_name"))
        if not f.get("facility_name") and not f.get("location"):
            v.fail("required_field_missing:facility_name")
        cap = _positive(v, "capacity", f.get("capacity"), 5e6)
        unit = canonical_unit(f.get("capacity_unit"))
        if cap is not None and unit is None:
            v.fail("unit_missing_or_unknown:capacity_unit")
        v.values.update(facility_name=f.get("facility_name"), place_name=f.get("location"),
                        agency_type=f.get("agency_type") or hints.get("agency_type"),
                        capacity_value=cap, capacity_unit=unit,
                        capacity_mt=(cap * TO_MT[unit]) if cap is not None and unit and TO_MT.get(unit) else None,
                        reference_year=f.get("reference_year"))

    elif record_type == "advisories":
        raw = f.get("districts")
        if isinstance(raw, str):
            raw = [x for x in re.split(r"[,;/]|\s+और\s+|\s+and\s+", raw) if x.strip()]
        codes, bad = [], []
        for name in raw or []:
            sub = Validated(ok=True)
            code = _resolve_district(name, sub, allow_state=False)
            (codes.append(code) if code else bad.append(str(name)))
            v.notes += sub.notes
        if not raw:
            codes = [STATE_CODE]
            v.notes.append("state_level")
        if bad:
            v.warnings.append(f"districts_unresolved:{bad}")
        if not codes:
            v.fail("district_unresolved:all")
        v.values["district_codes"] = codes
        issued = parse_date(f.get("issue_date"))
        if issued is None:
            v.fail("required_field_missing:issue_date")
        if not (f.get("summary_text") or "").strip():
            v.fail("required_field_missing:summary_text")
        atype = f.get("advisory_type")
        if atype and atype not in R.ENUMS["advisory_type"]:
            v.fail("invalid:advisory_type")
        c = cm.resolve(f.get("commodity")) if f.get("commodity") else None
        v.values.update(issue_date=issued.isoformat() if issued else None,
                        valid_until=(parse_date(f.get("valid_until")) or None) and
                        parse_date(f.get("valid_until")).isoformat(),
                        advisory_type=atype, summary_text=(f.get("summary_text") or "").strip()[:1000],
                        commodity_key=c.key if c else None)
        if f.get("commodity") and c is None:
            v.notes.append(f"commodity_not_in_scope:{f.get('commodity')}")

    elif record_type == "prices":
        v.values["district_code"] = _resolve_district(f.get("district"), v, allow_state=False,
                                                      place=f.get("market"))
        v.values["commodity_key"] = _resolve_commodity(f.get("commodity"), v)
        d = parse_date(f.get("price_date"))
        if d is None:
            v.fail("required_field_missing:price_date")
        lo, mo, hi = (_positive(v, k, f.get(k), 1e6) for k in ("price_min", "price_modal", "price_max"))
        if lo is not None and mo is not None and lo > mo:
            v.fail("ordering:min_exceeds_modal")
        if mo is not None and hi is not None and mo > hi:
            v.fail("ordering:modal_exceeds_max")
        v.values.update(price_date=d.isoformat() if d else None, price_min=lo, price_modal=mo,
                        price_max=hi, arrivals_tonnes=_positive(v, "arrivals", f.get("arrivals"), 1e7),
                        market=f.get("market"), variety=f.get("variety"))

    elif record_type == "weather":
        v.values["district_code"] = _resolve_district(f.get("district"), v, allow_state=False)
        d = parse_date(f.get("date"))
        if d is None:
            v.fail("required_field_missing:date")
        p = f.get("precipitation_mm")
        if p is not None and p < 0:
            v.fail("negative:precipitation_mm")
        rh = f.get("rel_humidity_pct")
        if rh is not None and not 0 <= rh <= 100:
            v.fail("out_of_range:rel_humidity_pct")
        for k in ("temp_max_c", "temp_min_c"):
            t = f.get(k)
            if t is not None and not -10 <= t <= 55:
                v.fail(f"out_of_range:{k}")
        if f.get("temp_max_c") is not None and f.get("temp_min_c") is not None \
                and f["temp_min_c"] > f["temp_max_c"]:
            v.fail("ordering:tmin_exceeds_tmax")
        v.values.update(observation_date=d.isoformat() if d else None, precipitation_mm=p,
                        temp_max_c=f.get("temp_max_c"), temp_min_c=f.get("temp_min_c"),
                        rel_humidity_pct=rh, latitude=f.get("latitude"), longitude=f.get("longitude"))
    else:
        v.fail(f"unknown_record_type:{record_type}")
    return v
