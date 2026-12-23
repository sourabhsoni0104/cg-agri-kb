"""Field comparators and record alignment for real-document evaluation.

A page can hold several records (two MSP varieties, three rates), and the
model may return them in any order or split one into two. Before field
metrics are counted, each ground truth record is paired with the predicted
record that agrees with it on the most fields; leftover predictions count
as invented records (false positives on every populated field) and leftover
ground truth records as missed ones.

Equality is per field type, because exact string match would score
"दन्तेवाड़ा" against "दंतेवाड़ा", or "metric tonne" against "metric_tonne",
as wrong when the pipeline treats them as the same value:

  district, districts   resolved to district codes (set equality for lists)
  commodity             canonical commodity key, else folded text
  variety, units        canonical forms from src/validation/candidates.py
  dates                 parsed dates
  summary_text          rapidfuzz token_set_ratio >= 60 (free text)
"""

from __future__ import annotations

from rapidfuzz import fuzz

from evaluation.metrics import values_equal
from src.normalisation import commodities as cm
from src.normalisation.districts import default as districts
from src.validation.candidates import canonical_unit, canonical_variety, parse_date

SUMMARY_THRESHOLD = 60.0


def _dcode(x):
    d, _, _ = districts().resolve_fuzzy(str(x))
    return d.code if d else " ".join(str(x).split()).casefold()


def eq_district(p, t) -> bool:
    return _dcode(p) == _dcode(t)


def eq_districts(p, t) -> bool:
    ps = p if isinstance(p, list) else [x for x in str(p).replace("،", ",").split(",") if x.strip()]
    ts = t if isinstance(t, list) else [t]
    return {_dcode(x) for x in ps} == {_dcode(x) for x in ts}


def eq_commodity(p, t) -> bool:
    cp, ct = cm.resolve(str(p)), cm.resolve(str(t))
    if cp and ct:
        return cp.key == ct.key
    return values_equal(p, t)


def eq_variety(p, t) -> bool:
    return canonical_variety(p) == canonical_variety(t)


def eq_unit(p, t) -> bool:
    cp, ct = canonical_unit(p), canonical_unit(t)
    return (cp or str(p).strip().casefold()) == (ct or str(t).strip().casefold())


def eq_date(p, t) -> bool:
    dp, dt = parse_date(p), parse_date(t)
    return dp is not None and dp == dt


def eq_summary(p, t) -> bool:
    return fuzz.token_set_ratio(str(p), str(t)) >= SUMMARY_THRESHOLD


COMPARATORS = {
    "district": eq_district, "districts": eq_districts, "commodity": eq_commodity,
    "variety": eq_variety, "quantity_unit": eq_unit, "rate_unit": eq_unit,
    "capacity_unit": eq_unit, "season_start_date": eq_date, "season_end_date": eq_date,
    "issue_date": eq_date, "valid_until": eq_date, "price_date": eq_date,
    "summary_text": eq_summary,
}


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == []


def field_equal(f: str, p, t) -> bool:
    if _blank(p) and _blank(t):
        return True
    if _blank(p) or _blank(t):
        return False
    return COMPARATORS.get(f, values_equal)(p, t)


def align(preds: list[dict], truths: list[dict], fields: list[str]) -> tuple[list[tuple], list[dict], list[dict]]:
    """Greedy best-agreement pairing. Returns (pairs, unmatched_preds, unmatched_truths)."""
    preds = [p for p in preds if isinstance(p, dict)]
    scores = []
    for i, t in enumerate(truths):
        for j, p in enumerate(preds):
            agree = sum(field_equal(f, p.get(f), t.get(f)) for f in fields
                        if not (_blank(p.get(f)) and _blank(t.get(f))))
            scores.append((agree, i, j))
    used_t, used_p, pairs = set(), set(), []
    for agree, i, j in sorted(scores, reverse=True):
        if i in used_t or j in used_p or agree == 0:
            continue
        used_t.add(i)
        used_p.add(j)
        pairs.append((preds[j], truths[i]))
    return (pairs, [p for j, p in enumerate(preds) if j not in used_p],
            [t for i, t in enumerate(truths) if i not in used_t])
