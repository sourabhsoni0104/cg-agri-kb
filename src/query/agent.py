"""Query agent: a question in English or Hindi -> one of the knowledge base
queries -> an answer with the source document and page behind it.

Division of labour (the same rule as the extraction agents):
  - the model, when it is used at all, only CHOOSES which query answers the
    question, from a closed list; it never writes SQL and never states a number
  - code extracts the parameters (season, district, dates, rate) from the
    question with the same normalisers the pipeline uses, runs the versioned
    SQL in db/queries/, and writes the answer from the returned rows
  - every answer carries its provenance: document, page, row, confidence

Routing is by rule first (keyword patterns per intent, English and Hindi); the
model is consulted only when no intent scores clearly, and the decision is
recorded as `decided_by` in the result.
"""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date

from src import settings
from src.normalisation.districts import default as districts

QDIR = settings.DB_DIR / "queries"


# ------------------------------------------------------------------ parameters

_KMS = re.compile(r"(20\d\d)\s*[-–/]\s*(\d{2,4})")
_YEAR = re.compile(r"\b(20\d\d)\b")
_NUM = re.compile(r"\b(\d{3,7})(?:\.\d+)?\b")


def kms_years(q: str) -> list[str]:
    out = []
    for m in _KMS.finditer(q):
        y1, y2 = int(m.group(1)), int(m.group(2)[-2:])
        if (y1 + 1) % 100 == y2:
            out.append(f"{y1}-{y2:02d}")
    if not out:
        # "KMS 2024" / "season 2024" names the season that starts that year.
        for m in re.finditer(r"(?:kms|season|marketing year|खरीफ विपणन वर्ष|विपणन वर्ष)\s*(20\d\d)", q, re.I):
            y = int(m.group(1))
            out.append(f"{y}-{(y + 1) % 100:02d}")
    return out


def plain_years(q: str) -> list[str]:
    spans = [m.span() for m in _KMS.finditer(q)]
    return [m.group(1) for m in _YEAR.finditer(q)
            if not any(a <= m.start() < b for a, b in spans)]


def district_in(q: str) -> str | None:
    """The district a question names (English, Hindi, alias), longest match first."""
    D = districts()
    fold = q.casefold()
    best = None
    for variant, code in sorted(D._variants, key=lambda v: -len(v[0])):
        v = variant.casefold()
        if len(v) >= 4 and re.search(rf"(?<![\wऀ-ॿ]){re.escape(v)}(?![\wऀ-ॿ])", fold):
            if code.startswith("CG-") and code != "CG-ALL":
                best = code
                break
    return best


def wants_smallest(q: str) -> bool:
    return bool(re.search(r"\b(smallest|lowest|least|minimum|bottom|fewest)\b|सबसे कम|न्यूनतम", q, re.I))


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5}


def top_n(q: str, default: int = 5) -> int:
    for w, n in _WORDS.items():
        if re.search(rf"(?<![\w\u0900-\u097f]){w}(?![\w\u0900-\u097f])\s+(districts?|जिल)", q, re.I) or \
                re.search(rf"\b(top|first|bottom|last)\s+{w}\b", q, re.I):
            return n
    m = re.search(r"\b(?:top|first|bottom|last)\s+(\d{1,2})\b|(\d{1,2})\s+(?:districts|जिल)", q, re.I)
    if m:
        return int(m.group(1) or m.group(2))
    if re.search(r"\bwhich district\b|किस जिले|कौन सा जिला", q, re.I):
        return 1
    return default


def date_window(q: str) -> tuple[str, str] | None:
    iso = re.findall(r"(20\d\d-\d\d-\d\d)", q)
    if len(iso) >= 2:
        return iso[0], iso[1]
    if re.search(r"kharif|monsoon|खरीफ|मानसून", q, re.I) and not re.search(r"marketing|kms|विपणन", q, re.I):
        ys = plain_years(q) or [y[:4] for y in kms_years(q)]
        if ys:
            return f"{ys[0]}-06-01", f"{ys[0]}-10-31"
    ks = kms_years(q)
    if ks and re.search(r"procurement (?:window|season|period)|kms|खरीदी|उपार्जन", q, re.I):
        y = int(ks[0][:4])
        return f"{y}-11-01", f"{y + 1}-01-31"
    return None


# ------------------------------------------------------------------ intents

@dataclass
class Intent:
    id: str
    sql: str
    kind: str                     # spatial | temporal | provenance | audit
    description: str
    patterns: list[str]
    params: callable
    answer: callable
    requires: list[str] = field(default_factory=list)


def _fmt(x, nd=0):
    if x is None:
        return "n/a"
    return f"{x:,.{nd}f}"


def _src(rows, doc="document_name", page="page_number"):
    seen = []
    for r in rows:
        k = (r.get(doc), r.get(page))
        if k[0] and k not in seen:
            seen.append(k)
    return [{"document": d, "page": p} for d, p in seen]


def _p_rank(q):
    ys = kms_years(q)
    return {"kms_year": ys[0] if ys else "2024-25", "descending": 0 if wants_smallest(q) else 1}, \
        {"limit": top_n(q)}


def _a_rank(rows, p, extra):
    n = extra["limit"]
    top = rows[:n]
    if not top:
        return f"No district estimates are loaded for KMS {p['kms_year']}.", []
    word = "smallest" if p["descending"] == 0 else "largest"
    parts = [f"{r['district_name']} {_fmt(r['estimate_tonnes'])} t" for r in top]
    head = (f"{top[0]['district_name']} has the {word} estimated paddy procurement in KMS "
            f"{p['kms_year']}: {_fmt(top[0]['estimate_tonnes'])} tonnes" if n == 1 else
            f"The {n} districts with the {word} estimated paddy procurement in KMS {p['kms_year']}: "
            + "; ".join(parts))
    return head + f" ({len(rows)} districts loaded).", top


def _p_rain(q):
    w = date_window(q) or ("2024-06-01", "2024-10-31")
    return {"start_date": w[0], "end_date": w[1]}, {"limit": top_n(q), "smallest": wants_smallest(q)}


def _a_rain(rows, p, extra):
    if not rows:
        return f"No complete weather series between {p['start_date']} and {p['end_date']}.", []
    rows = list(reversed(rows)) if extra["smallest"] else rows
    top = rows[:extra["limit"]]
    word = "least" if extra["smallest"] else "most"
    return (f"Between {p['start_date']} and {p['end_date']}, " +
            ("; ".join(f"{r['district_name']} {_fmt(r['rain_mm'], 1)} mm" for r in top)) +
            f" ({word} rain first, {len(rows)} district headquarters, NASA POWER).", top)


def _p_storage(q):
    ys = kms_years(q)
    return {"kms_year": ys[0] if ys else "2024-25"}, {"limit": top_n(q, 8)}


def _a_storage(rows, p, extra):
    none = [r["district_name"] for r in rows if not r["swc_branches"]]
    top = rows[:extra["limit"]]
    return (f"KMS {p['kms_year']} estimate vs listed storage, largest estimates first: " +
            "; ".join(f"{r['district_name']} {_fmt(r['est_procurement_t'])} t, "
                      f"{r['swc_branches']} CGSWC branches" for r in top) +
            (f". Districts with an estimate but no CGSWC branch resolved: {', '.join(none)}." if none else "."),
            top)


def _p_msp(q):
    return {}, {"years": kms_years(q), "maize": bool(re.search(r"maize|मक्का", q, re.I))}


def _a_msp(rows, p, extra):
    want = "Maize" if extra["maize"] else "Paddy"
    rs = [r for r in rows if r["commodity_name"] == want and (want == "Maize" or r["variety"] == "common")]
    if extra["years"]:
        rs = [r for r in rs if r["kms_year"] in extra["years"]] or rs
    if not rs:
        return "No support price is loaded for that commodity.", []
    txt = "; ".join(f"KMS {r['kms_year']}: Rs {_fmt(r['msp_rs_per_quintal'])}/quintal" for r in rs)
    if len(rs) >= 2:
        a, b = rs[0]["msp_rs_per_quintal"], rs[-1]["msp_rs_per_quintal"]
        txt += f" (change {_fmt(b - a)} Rs, {100 * (b - a) / a:+.1f}%)"
    return f"MSP for {want.lower()}{' (common)' if want == 'Paddy' else ''}: {txt}.", rs


def _p_state(q):
    return {}, {"years": kms_years(q)}


def _a_state(rows, p, extra):
    rs = [r for r in rows if not extra["years"] or r["kms_year"] in extra["years"]] or rows
    if not rs:
        return "No district estimates are loaded.", []
    txt = "; ".join(f"KMS {r['kms_year']}: {_fmt(r['district_sum_t'])} t over {r['districts']} districts"
                    for r in rs)
    if len(rs) >= 2 and rs[0]["district_sum_t"]:
        a, b = rs[0]["district_sum_t"], rs[-1]["district_sum_t"]
        txt += f" (change {_fmt(b - a)} t, {100 * (b - a) / a:+.1f}%)"
    return f"Statewide estimated paddy procurement (sum of district estimates): {txt}.", rs


def _p_change(q):
    ys = kms_years(q)
    a, b = (ys + ["2023-24", "2024-25"])[:2] if len(ys) != 1 else ("2023-24", ys[0])
    return {"from_year": min(a, b), "to_year": max(a, b)}, \
        {"limit": top_n(q, 5), "smallest": wants_smallest(q) or bool(re.search(r"decline|fell|drop|घट", q, re.I)),
         "pct": bool(re.search(r"percent|%|प्रतिशत|relative", q, re.I))}


def _a_change(rows, p, extra):
    if not rows:
        return f"Estimates for both {p['from_year']} and {p['to_year']} are needed.", []
    key = "change_pct" if extra["pct"] else "change_t"
    rows = sorted(rows, key=lambda r: r[key], reverse=not extra["smallest"])
    top = rows[:extra["limit"]]
    unit = lambda r: f"{r['change_pct']:+.1f}%" if extra["pct"] else f"{r['change_t']:+,.0f} t"
    word = "smallest increase or largest fall" if extra["smallest"] else "largest increase"
    return (f"Districts with the {word} in estimated paddy procurement, KMS {p['from_year']} to "
            f"{p['to_year']}: " + "; ".join(f"{r['district_name']} {unit(r)} ({_fmt(r['from_t'])} -> "
                                              f"{_fmt(r['to_t'])} t)" for r in top) +
            f" ({len(rows)} districts in both seasons).", top)


def _p_adv(q):
    return {"district_code": district_in(q) or ""}, {}


def _a_adv(rows, p, extra):
    if not rows:
        return "No advisory has weather observations for the week before it.", []
    latest = rows[0]["issue_date"]
    rs = [r for r in rows if r["issue_date"] == latest]
    return (f"Advisories issued {latest}: " + "; ".join(
        f"{r['district_name']} ({r['advisory_type']}): {_fmt(r['rain_7d_mm'], 1)} mm rain and mean "
        f"maximum {_fmt(r['mean_tmax_7d_c'], 1)} C in the 7 days to the issue date" for r in rs[:6]) + ".", rs)


def _p_prov(q):
    ys = kms_years(q)
    return {"district_code": district_in(q) or "CG-MAH", "kms_year": ys[0] if ys else "2024-25",
            "quantity_kind": "estimated"}, {}


def _a_prov(rows, p, extra):
    if not rows:
        return "No such figure is loaded.", []
    r = rows[0]
    return (f"{r['district_name']} KMS {r['kms_year']}: {_fmt(r['value'])} {r['unit']}. Source: "
            f"{r['source_name']}, document \"{r['document_name']}\" ({r['document_url']}), "
            f"page {r['page_number']}, table row {r['row_index']} ({r['record_ref']}). Evidence: "
            f"\"{(r['evidence_text'] or '')[:140]}\". Read by the {r['agent']} agent "
            f"({r['extraction_method']}), confidence {r['confidence']}, run {r['run_id'][:8]}, "
            f"collected {r['collected_on']}.", rows[:1])


def _p_store_prov(q):
    return {"district_code": district_in(q) or "CG-BIJ"}, {}


def _a_store_prov(rows, p, extra):
    if not rows:
        return "No godown capacity is loaded for that district.", []
    r = rows[0]
    return (f"{r['facility_name']} ({r['place_name'] or r['district_name']}), capacity "
            f"{_fmt(r['capacity_value'])} {r['capacity_unit']} ({r['reference_year']}). Source: "
            f"\"{r['document_name']}\", page {r['page_number']}, table row {r['row_index']} "
            f"({r['record_ref']}); read by the {r['agent']} agent, confidence {r['confidence']}.", rows)


def _p_rate_prov(q):
    nums = [int(n) for n in _NUM.findall(q) if 1000 <= int(n) <= 5000]
    ys = kms_years(q)
    return {"rate": float(nums[0]) if nums else 2300.0, "kms_year": ys[0] if ys else "2024-25"}, {}


def _a_rate_prov(rows, p, extra):
    if not rows:
        return f"No support price of Rs {_fmt(p['rate'])} is loaded for KMS {p['kms_year']}.", []
    r = rows[0]
    return (f"Rs {_fmt(r['declared_rate_per_quintal'])}/quintal is the KMS {r['kms_year']} support price "
            f"for {r['commodity_name'].lower()} ({r['variety'] or 'all'}). Source: \"{r['document_name']}\", "
            f"page {r['page_number']}. Evidence: \"{(r['evidence_text'] or '')[:100]}\". Extracted by the "
            f"{r['agent']} agent with the {r['extraction_method']} ({r['adapter_path'] or 'base model'}), "
            f"confidence {r['confidence']}.", rows)


def _p_rain_change(q):
    ys = plain_years(q) or ["2023", "2024"]
    a, b = (ys + ["2024"])[:2] if len(ys) >= 2 else ("2023", ys[0] if ys[0] != "2023" else "2024")
    return {"year_a": min(a, b), "year_b": max(a, b)}, {"limit": top_n(q, 5)}


def _a_rain_change(rows, p, extra):
    if not rows:
        return "Kharif weather is needed for both years.", []
    top = rows[:extra["limit"]]
    wet = rows[-1]
    return (f"Kharif (June-October) rainfall {p['year_a']} to {p['year_b']}, largest falls first: " +
            "; ".join(f"{r['district_name']} {r['change_pct']:+.1f}% ({_fmt(r['rain_a_mm'])} -> "
                      f"{_fmt(r['rain_b_mm'])} mm)" for r in top) +
            f". Largest rise: {wet['district_name']} {wet['change_pct']:+.1f}%.", top)


def _p_none(q):
    return {}, {}


def _a_audit(rows, p, extra):
    return f"{len(rows)} groups; see the table.", rows


def _p_price(q):
    return {"commodity": "maize" if re.search(r"maize|मक्का", q, re.I) else
            "chana" if re.search(r"chana|gram|चना", q, re.I) else "paddy"}, {}


def _a_price(rows, p, extra):
    if not rows:
        return ("No mandi prices are loaded (the price sources need a data.gov.in key; Agmarknet "
                "requires a CAPTCHA). The query runs as soon as prices are collected.", [])
    below = [r for r in rows if (r["gap_rs_per_quintal"] or 0) < 0]
    return (f"{len(rows)} district-weeks of {p['commodity']} prices; {len(below)} below the MSP.", rows[:10])




_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                         "august", "september", "october", "november", "december"], 1)}


def day_window(q: str) -> tuple[str, str] | None:
    """One date, two dates, or a month and year in the question."""
    iso = re.findall(r"(20\d\d-\d\d-\d\d)", q)
    if len(iso) == 1:
        return iso[0], iso[0]
    if len(iso) >= 2:
        return iso[0], iso[1]
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](20\d\d)", q)
    if m:
        d = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        return d, d
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(20\d\d)\b", q, re.I)
    if m:
        import calendar
        y, mo = int(m.group(2)), _MONTHS[m.group(1).lower()]
        return f"{y}-{mo:02d}-01", f"{y}-{mo:02d}-{calendar.monthrange(y, mo)[1]:02d}"
    return None


def _p_doc(q):
    m = re.search(r"\b(adhoc_[\w\-]+|[a-z]+_[a-z0-9_]+@[0-9a-f]{8}|[a-z]+_[a-z0-9_]{6,})\b", q)
    return {"doc": m.group(1) if m else ""}, {}


def _a_doc(rows, p, extra):
    if not rows:
        return "Nothing was loaded from that document (see its quarantine rows: python -m src.demo show).", []
    from collections import Counter
    by = Counter(r["fact"] for r in rows)
    pages = sorted({r["page_number"] for r in rows if r["page_number"]})
    return (f"\"{rows[0]['document_name']}\": {len(rows)} rows loaded (" +
            ", ".join(f"{k} {v}" for k, v in by.items()) + f") from pages {pages[:12]}"
            f"{'…' if len(pages) > 12 else ''}.", rows)


def _p_district(q):
    return {"district_code": district_in(q) or "CG-RAI"}, {}


def _a_profile(rows, p, extra):
    if not rows:
        return f"Nothing is loaded for {p['district_code']}.", []
    return ("; ".join(f"{r['fact']}: {r['value']}" for r in rows) + ".", rows)


def _a_storage_d(rows, p, extra):
    if not rows:
        return f"No storage facility is loaded for {p['district_code']}.", []
    from collections import Counter
    by = Counter(r["source_key"] for r in rows)
    bags = sum(r["capacity_value"] or 0 for r in rows if r["capacity_unit"] == "standard_bag")
    return (f"{rows[0]['district_name']}: {len(rows)} facilities (" + ", ".join(f"{k} {v}" for k, v in by.items())
            + f"); CGMFP godown capacity {bags:,.0f} standard bags.", rows)


def _p_adv_d(q):
    return {"district_code": district_in(q) or ""}, {}


def _a_adv_d(rows, p, extra):
    if not rows:
        return "No advisory is loaded for that district.", []
    return (f"{len(rows)} advisories; latest {rows[0]['issue_date']} ({rows[0]['district_name']}, "
            f"{rows[0]['advisory_type']}): {rows[0]['summary_text'][:160]}", rows[:12])


def _p_wx(q):
    w = day_window(q) or date_window(q) or ("2024-11-01", "2024-11-07")
    return {"district_code": district_in(q) or "CG-RAI", "start_date": w[0], "end_date": w[1]}, {}


def _a_wx(rows, p, extra):
    if not rows:
        return f"No weather observation for {p['district_code']} between {p['start_date']} and {p['end_date']}.", []
    rain = sum(r["precipitation_mm"] or 0 for r in rows)
    tmax = max(r["temp_max_c"] for r in rows if r["temp_max_c"] is not None)
    return (f"{rows[0]['district_name']}, {p['start_date']} to {p['end_date']} ({len(rows)} days): rain "
            f"{rain:.1f} mm, highest maximum {tmax:.1f} C (NASA POWER).", rows[:31])

INTENTS: list[Intent] = [
    Intent("district_estimate_rank", "q01_district_estimate_rank.sql", "spatial",
           "Rank districts by estimated paddy procurement in a season (largest or smallest).",
           [r"^(?=.*\b(estimates?|procurement|procure|paddy)\b).*\bdistricts?\b.*\b(highest|largest|most|top|smallest|lowest|least|rank)",
            r"(highest|largest|top|smallest|lowest)\b.*\b(estimates?|procurement|procure)",
            r"सबसे (अधिक|ज्यादा|कम).*(उपार्जन|खरीदी)"], _p_rank, _a_rank),
    Intent("rainfall_by_district", "q02_rainfall_by_district.sql", "spatial",
           "Total rainfall per district over a period (kharif season, procurement window, dates).",
           [r"\b(rain|rainfall|precipitation|wettest|driest)\b", r"वर्षा|बारिश"], _p_rain, _a_rain),
    Intent("storage_vs_procurement", "q03_storage_vs_procurement.sql", "spatial",
           "Storage listed per district (warehouses, godowns) beside estimated procurement.",
           [r"\b(storage|warehouses?|godowns?|capacity)\b.*\b(procure|estimates?|paddy)",
            r"\b(procure|procurement|estimates?)\b.*\b(storage|warehouses?|godowns?|branch(es)?)",
            r"भंडारण|गोदाम"], _p_storage, _a_storage),
    Intent("msp_by_season", "q04_msp_by_season.sql", "temporal",
           "Minimum support price by season and how it changed.",
           [r"\b(msp|minimum support price|support price)\b(?!.*\b(come|source|page|document)\b)",
            r"समर्थन मूल्य"], _p_msp, _a_msp),
    Intent("statewide_estimate", "q05_statewide_estimate_by_season.sql", "temporal",
           "Statewide estimated paddy procurement per season and its change.",
           [r"\b(statewide|state[- ]level|total|whole state|chhattisgarh)\b.*\b(estimate|procurement|target)",
            r"राज्य.*(उपार्जन|लक्ष्य)"], _p_state, _a_state),
    Intent("district_estimate_change", "q06_district_estimate_change.sql", "temporal",
           "Change in each district's estimated procurement between two seasons.",
           [r"\b(grew|growth|increase|increased|rose|change|changed|decline|fell)\b.*\b(district|estimate|procurement)",
            r"\bdistricts?\b.*\b(grew|increase|change|decline)"], _p_change, _a_change),
    Intent("weather_before_advisory", "q07_weather_before_advisory.sql", "temporal",
           "Weather in the week before each agromet advisory.",
           [r"\b(rain|rainfall|weather|heat|temperature|week before)\b.*\badvisor(y|ies)\b",
            r"\badvisor(y|ies)\b.*\b(rain|rainfall|weather|heat|temperature|week before)\b",
            r"(वर्षा|मौसम).*(परामर्श|सलाह)"], _p_adv, _a_adv),
    Intent("procurement_provenance", "q08_procurement_provenance.sql", "provenance",
           "Which source, document and page a district procurement figure came from.",
           [r"\b(which|what) (source|document|page)\b.*\b(estimate|procurement|figure|number)",
            r"\b(come|came) from\b.*\b(estimate|procurement)", r"\b(estimate|procurement)\b.*\b(come|came) from\b",
            r"\bprovenance\b", r"स्रोत|पृष्ठ"], _p_prov, _a_prov),
    Intent("storage_provenance", "q09_storage_provenance.sql", "provenance",
           "Which document, page and row a godown capacity came from.",
           [r"\b(godown|warehouse|capacity)\b.*\b(come|came from|source|page|document)",
            r"\b(source|page|document)\b.*\b(godown|capacity)"], _p_store_prov, _a_store_prov),
    Intent("rate_provenance", "q10_rate_provenance.sql", "provenance",
           "Which document and page a support price figure came from.",
           [r"(\b(msp|support price|rupees|rate)\b|\brs\.?\s*\d|₹\s*\d|\d+\s*(per|/)\s*quintal).*\b(come|came from|source|page|document)",
            r"\b(where|which)\b.*\b(msp|support price)\b.*\b(from|source|page)"], _p_rate_prov, _a_rate_prov),
    Intent("rainfall_change", "q11_rainfall_change_by_district.sql", "spatio-temporal",
           "Kharif rainfall per district in two years and the change.",
           [r"^(?=.*20\d\d\D+20\d\d)(?=.*\b(rain|rainfall|monsoon)\b).*\b(change|changed|compare|vs|versus|between)\b"],
           _p_rain_change, _a_rain_change),
    Intent("confidence_audit", "q12_confidence_audit.sql", "audit",
           "Rows by confidence, extraction method and source.",
           [r"\bconfidence\b", r"\b(ocr|model) rows\b"], _p_none, _a_audit),
    Intent("quarantine_rate", "q13_quarantine_rate.sql", "audit",
           "Validation failures (quarantined rows) by source and reason.",
           [r"\bquarantin", r"\b(rejected|failed validation|validation failures?)\b"], _p_none, _a_audit),
    Intent("price_vs_msp", "q14_modal_price_vs_msp.sql", "temporal",
           "Weekly mandi modal price against the MSP (needs price data).",
           [r"\b(mandi|modal|market) prices?", r"\bprices?\b.*\b(below|above|vs|against)\b.*\bmsp\b",
            r"मंडी भाव"], _p_price, _a_price),
    Intent("document_extract", "q15_document_extract.sql", "provenance",
           "Everything extracted from one document (default: the most recently loaded one).",
           [r"\b(extracted|loaded|ingested|found|pulled|got)\b.*\b(document|pdf|file|upload)",
            r"\b(document|pdf|file|upload)\b.*\b(extracted|loaded|contain|output)",
            r"\b(latest|last|new|uploaded|injected)\s+(document|pdf|file)"], _p_doc, _a_doc),
    Intent("district_profile", "q16_district_profile.sql", "spatial",
           "Everything the knowledge base holds about one district.",
           [r"\b(what do (we|you) know|tell me|everything|profile|summary|all data)\b.*\babout\b",
            r"\b(profile|summary) of\b", r"\bdata (for|on|about)\b"], _p_district, _a_profile),
    Intent("storage_in_district", "q17_storage_in_district.sql", "spatial",
           "Godowns and warehouse branches in one district.",
           [r"\b(godowns?|warehouses?|storage)\b.*\b(in|of|at)\b", r"गोदाम"], _p_district, _a_storage_d),
    Intent("advisories_for_district", "q18_advisories_for_district.sql", "temporal",
           "Advisories issued for one district, newest first.",
           [r"\b(advisor(y|ies)|advice)\b.*\b(for|in|to)\b(?!.*\b(rain|weather|week before)\b)",
            r"^(?!.*\b(rain|weather|week before)\b).*\b(advisor(y|ies)|advice)\b", r"परामर्श|सलाह"],
           _p_adv_d, _a_adv_d),
    Intent("weather_in_district", "q19_weather_in_district.sql", "temporal",
           "Daily weather at one district on a date or over a period.",
           [r"\b(weather|rain|rainfall|temperature)\b.*\b(in|at|for)\b.*\b(on|during|between|in)\b"],
           _p_wx, _a_wx),
]
BY_ID = {i.id: i for i in INTENTS}


# ------------------------------------------------------------------ routing

def score_intents(q: str) -> list[tuple[float, str]]:
    ranked = []
    for it in INTENTS:
        hits = sum(1 for p in it.patterns if re.search(p, q, re.I))
        if hits:
            # Longer, more specific intents (provenance, change) win ties over
            # the generic ones they contain ("estimate").
            ranked.append((hits + 0.1 * (it.kind in ("provenance", "spatio-temporal")) +
                           0.05 * (it.id in ("district_estimate_change", "storage_provenance",
                                             "rate_provenance")) +
                           0.2 * (it.id == "weather_before_advisory"), it.id))
    return sorted(ranked, reverse=True)


def route(q: str, model=None) -> tuple[str | None, str, list]:
    ranked = score_intents(q)
    if ranked and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.05):
        return ranked[0][1], "rule", ranked
    if model is None:
        return (ranked[0][1] if ranked else None), "rule_tie" if ranked else "none", ranked
    menu = "\n".join(f"- {i.id}: {i.description}" for i in INTENTS)
    prompt = ("Choose the one query that answers the question. Return JSON {\"intent\": \"<id>\"} "
              "or {\"intent\": null} if none fits.\nQueries:\n" + menu + "\nQuestion: " + q)
    g = model.chat(prompt, max_tokens=40)
    pick = (g.parsed or {}).get("intent") if isinstance(g.parsed, dict) else None
    return (pick if pick in BY_ID else (ranked[0][1] if ranked else None)), "model", ranked


# ------------------------------------------------------------------ answer

@dataclass
class Answer:
    question: str
    intent: str | None
    kind: str | None
    decided_by: str
    sql_file: str | None
    params: dict
    text: str
    rows: list[dict]
    sources: list[dict]
    seconds: float

    def as_dict(self) -> dict:
        return self.__dict__


def ask(question: str, db: str | None = None, model=None, intent: str | None = None) -> Answer:
    t0 = time.perf_counter()
    decided = "caller" if intent else None
    if intent is None:
        intent, decided, _ = route(question, model)
    if intent is None:
        if model is not None:
            from src.query import text2sql
            r = text2sql.answer(question, db or str(settings.DB_DIR / "snapshots" / "agri_v3.db"), model)
            err = next((a["error"] for a in reversed(r.get("attempts") or []) if a.get("error")), None)
            if err and not r["rows"]:
                return Answer(question, "text_to_sql", "model", "model", None, {"sql": r["sql"]},
                              f"No catalogue query matched and the model's SQL failed twice ({err}). Write the "
                              "SQL yourself: python -m src.demo sql \"SELECT ...\" (python -m src.demo schema "
                              "lists the tables).", [], [], round(time.perf_counter() - t0, 3))
            if r["rows"] or r["sql"]:
                n = len(r["rows"])
                txt = (f"No catalogue query matched; the model wrote the SQL below (read-only, check it). "
                       f"{n} row{'s' if n != 1 else ''}" + (": " + "; ".join(
                           ", ".join(f"{k}={v}" for k, v in list(row.items())[:4]) for row in r["rows"][:5])
                                                            if n else "."))
                return Answer(question, "text_to_sql", "model", "model", None, {"sql": r["sql"]}, txt,
                              r["rows"], _src(r["rows"]), round(time.perf_counter() - t0, 3))
        return Answer(question, None, None, decided, None, {}, "No query in the catalogue answers this "
                      "question. Rephrase, write SQL (python -m src.demo sql \"SELECT ...\"), or use --model "
                      "to let the model write it. `python -m src.query.ask --list` shows what can be asked.",
                      [], [], round(time.perf_counter() - t0, 3))
    it = BY_ID[intent]
    params, extra = it.params(question)
    con = sqlite3.connect(db or str(settings.DB_DIR / "snapshots" / "agri_v3.db"))
    con.row_factory = sqlite3.Row
    sql = (QDIR / it.sql).read_text(encoding="utf-8")
    rows = [dict(r) for r in con.execute(sql, params).fetchall()]
    con.close()
    text, shown = it.answer(rows, params, extra)
    return Answer(question, intent, it.kind, decided, it.sql, params, text, shown,
                  _src(shown), round(time.perf_counter() - t0, 3))
