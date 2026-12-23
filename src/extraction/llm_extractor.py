"""Model based extraction for prose, with the checks that make it auditable.

The model only sees passages that a rule has already judged relevant
(`gate`), and everything it returns passes three checks before it can become
a candidate row:

  contract     exactly the schema keys; enums from records.ENUMS; a missing
               key or an unexpected key is a schema validity failure
  grounding    every number in the record must occur in the passage or in the
               rule-extracted document context; dates must have their day,
               month number or name and year present. An ungrounded value is
               set to null and logged, never kept.
  emptiness    a record with nothing but nulls is dropped

This is what lets precision be reported separately from recall: the model
can still miss things, but it cannot add a number the document does not
contain without it being caught here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from src import settings
from src.extraction import records as R
from src.llm.model import ExtractionModel

# Rule gate: which record types a passage could contain. Deliberately broad;
# its job is to skip pages with nothing to extract, not to classify finely.
GATES: dict[str, re.Pattern] = {
    "procurement": re.compile(r"(समर्थन मूल्य|उपार्जन|खरीदी|क्रय दर|संग्रहण दर|support price|MSP|"
                              r"procure|प्रति क्विंटल|per quintal|मानक बोरा)", re.I),
    "advisories": re.compile(r"(सलाह|परामर्श|advisory|advice|छिड़काव|सिंचाई|बुवाई|कटाई|spray|"
                             r"irrigat|sowing|harvest)", re.I),
    "storage": re.compile(r"(गोदाम|भंडारण क्षमता|भण्डारण क्षमता|warehouse|godown|storage capacity)", re.I),
    "prices": re.compile(r"(मंडी भाव|modal price|मॉडल|arrival|आवक)", re.I),
}
_DIGITS = re.compile(r"\d")
_ADVICE = re.compile(r"(करें|करे\b|करे।|कीजिए|दें|देवें|रखें|अपनाएं|अपनाएँ|अपनाएााँ|लगाएं|लगाएााँ|बचाएं|सुखाएं|"
                     r"न करें|सलाह|परामर्श|सुनिश्चित|should|advis|avoid|recommend|apply|spray|irrigat|"
                     r"take up|harvest(?:ing)? of|keep|ensure|use )", re.I)
MAX_CHARS = 2400

MONTHS = {
    1: ["jan", "जनवरी"], 2: ["feb", "फरवरी"], 3: ["mar", "मार्च"], 4: ["apr", "अप्रैल"],
    5: ["may", "मई"], 6: ["jun", "जून"], 7: ["jul", "जुलाई"], 8: ["aug", "अगस्त"],
    9: ["sep", "सितंबर", "सितम्बर"], 10: ["oct", "अक्टूबर", "अक्तूबर"],
    11: ["nov", "नवंबर", "नवम्बर"], 12: ["dec", "दिसंबर", "दिसम्बर"],
}


# A number next to a unit or currency word. Procurement, storage and price
# passages need one: a policy paragraph about biometric registration mentions
# उपार्जन on every line but contains nothing the schema stores.
_MEASURE = re.compile(
    r"(\d[\d,.]*\s*(?:रु|रूपए|रुपए|रुपये|क्विंटल|क्विन्टल|मे\.?\s?टन|मीट्रिक|मेट्रिक|टन|लाख|"
    r"मानक\s*बोर|quintal|tonne|MT\b|Rs|lakh|per)|(?:रु\.?|रूपए|रुपए|Rs\.?|₹)\s*\d)", re.I)


def gate(text: str, wanted: list[str] | None = None) -> list[str]:
    """Record types worth asking the model for (a rule decision, logged).
    Advisories need advisory vocabulary; the other types also need a number
    attached to a unit: no measure, nothing to store."""
    hits = []
    for rt, pat in GATES.items():
        if wanted and rt not in wanted:
            continue
        if pat.search(text) and (rt == "advisories" or _MEASURE.search(text)):
            hits.append(rt)
    return hits


def chunks(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    paras = [p for p in re.split(r"\n\s*\n|\n(?=\s*(?:\d+(?:\.\d+)*\.?|❖|•)\s)", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > max_chars and cur:
            out.append(cur)
            cur = ""
        cur += p + "\n"
    if cur.strip():
        out.append(cur)
    return out


def _prompt_template() -> str:
    return settings.PROMPT_FILE.read_text(encoding="utf-8")


def build_prompt(record_type: str, text: str, language: str, context: dict) -> str:
    fields = R.SCHEMAS[record_type]["fields"]
    notes = "\n".join(f"- {f}: {R.FIELD_NOTES.get(f, '')}" for f in fields)
    ctx = json.dumps(context, ensure_ascii=False) if context else "none"
    return _prompt_template().format(record_type=record_type, field_notes=notes,
                                     context=ctx, language=language or "unknown", text=text)


# ------------------------------------------------------------------ checks

def _num_tokens(s: str) -> set[str]:
    return {t.replace(",", "").lstrip("0") or "0" for t in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}


def _grounded_number(v, haystack_nums: set[str]) -> bool:
    if isinstance(v, bool):
        return False
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    cands = {repr(f).rstrip("0").rstrip("."), str(int(f)) if f == int(f) else str(f)}
    return bool(cands & haystack_nums)


def _grounded_date(v: str, haystack: str) -> bool:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(v))
    if not m:
        return False
    if str(v) in haystack:          # document context carries ISO dates
        return True
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    if y not in haystack and y[2:] not in haystack:
        return False
    month_ok = any(w in haystack.lower() for w in MONTHS.get(mo, [])) or \
        re.search(rf"\b0?{d}[./-]0?{mo}[./-]", haystack) is not None
    day_ok = re.search(rf"(?<!\d)0?{d}(?!\d)", haystack) is not None
    return month_ok and day_ok


@dataclass
class CheckedRecord:
    fields: dict
    nulled: list[str] = field(default_factory=list)       # ungrounded values removed
    enum_fixed: list[str] = field(default_factory=list)


def check_record(rec: dict, record_type: str, passage: str, context: dict) -> tuple[CheckedRecord | None, list[str]]:
    schema = R.SCHEMAS[record_type]["fields"]
    problems = []
    if not isinstance(rec, dict):
        return None, ["not_an_object"]
    unknown = set(rec) - set(schema)
    missing = [f for f in schema if f not in rec]
    if unknown:
        problems.append(f"unexpected_fields:{sorted(unknown)}")
    if missing:
        problems.append(f"missing_fields:{missing}")
    out = CheckedRecord({f: rec.get(f) for f in schema})
    hay = passage + "\n" + json.dumps(context, ensure_ascii=False)
    hay_nums = _num_tokens(hay)
    for f, v in list(out.fields.items()):
        if v in ("", "null", "None", "N/A", "NA", []):
            out.fields[f] = None
            continue
        if v is None:
            continue
        if f in R.ENUMS and v not in R.ENUMS[f]:
            out.fields[f] = None
            out.enum_fixed.append(f)
        elif f in R.SCHEMAS[record_type]["numeric_fields"]:
            if isinstance(v, str):
                try:
                    v = out.fields[f] = float(v.replace(",", ""))
                except ValueError:
                    pass
            if not _grounded_number(v, hay_nums):
                out.fields[f] = None
                out.nulled.append(f)
        elif f.endswith("_date") or f in ("issue_date", "valid_until"):
            if not _grounded_date(v, hay):
                out.fields[f] = None
                out.nulled.append(f)
        elif f == "kms_year":
            ys = re.findall(r"20\d\d", str(v))
            if not ys or not all(y in hay or y[2:] in hay for y in ys):
                out.fields[f] = None
                out.nulled.append(f)
    if record_type == "advisories":
        # An advisory is advice. A weather observation ("Dry weather prevailed
        # over Chhattisgarh", unseen IMD press release) is not, and was loaded
        # as one for seven districts. Require advice language in the summary.
        summary = str(out.fields.get("summary_text") or "")
        if not _ADVICE.search(summary):
            return None, problems + ["no_advice_language"]
        # Names need grounding too: the model listed districts that occur
        # nowhere in the passage (ग्वालियर, गन्ना). Keep a district only if its
        # folded spelling occurs in the passage or the document context.
        from src.normalisation.districts import _fuzzy_key
        hay_key = _fuzzy_key(hay)
        ds = out.fields.get("districts")
        if isinstance(ds, str):
            ds = [x for x in re.split(r"[,;/]", ds) if x.strip()]
        if isinstance(ds, list):
            kept = [d for d in ds if isinstance(d, str) and _fuzzy_key(d) and _fuzzy_key(d) in hay_key]
            if len(kept) < len(ds):
                out.nulled.append("districts:" + ",".join(str(d) for d in ds if d not in kept)[:80])
            out.fields["districts"] = kept or None
        if out.fields.get("commodity") is not None and not isinstance(out.fields["commodity"], str):
            out.fields["commodity"] = None
            out.enum_fixed.append("commodity")
    if all(v is None for v in out.fields.values()):
        return None, problems + ["all_null"]
    return out, problems


# ------------------------------------------------------------------ extractor

@dataclass
class ExtractionResult:
    record_type: str
    records: list[dict]
    raw_output: str
    schema_valid: bool
    problems: list[str]
    nulled: list[str]
    seconds: float


class LlmExtractor:
    def __init__(self, model: ExtractionModel | None = None):
        self.model = model or ExtractionModel()

    def extract(self, record_type: str, passage: str, language: str = "",
                context: dict | None = None) -> ExtractionResult:
        context = context or {}
        gen = self.model.chat(build_prompt(record_type, passage, language, context))
        parsed = gen.parsed
        problems, nulled, out = [], [], []
        if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
            items = parsed["records"]
            valid = True
        elif isinstance(parsed, list):
            items, valid = parsed, False
            problems.append("bare_list_not_object")
        elif isinstance(parsed, dict):
            items, valid = [parsed], False
            problems.append("single_record_not_wrapped")
        else:
            items, valid = [], False
            problems.append("unparseable_output")
        for it in items:
            chk, probs = check_record(it, record_type, passage, context)
            if any(p.startswith(("missing_fields", "unexpected_fields")) for p in probs):
                valid = False
            problems += probs
            if chk:
                nulled += chk.nulled
                out.append(chk.fields)
        return ExtractionResult(record_type, out, gen.text, valid, problems, nulled, gen.seconds)


def inherit_document_fields(rec: dict, record_type: str, ctx: dict) -> bool:
    """An advisory printed in a dated bulletin is issued on the bulletin's date.
    The model often leaves issue_date empty on long passages; the document
    date found by rule on page 1 fills it. Returns True when filled."""
    if record_type == "advisories" and not rec.get("issue_date") and ctx.get("document_date"):
        rec["issue_date"] = ctx["document_date"]
        return True
    return False


def evidence_for(rec: dict, record_type: str, passage: str, limit: int = 600) -> str:
    """The lines of the passage that carry the record's values, so the
    provenance query shows the sentence a number came from rather than the
    first 600 characters of the page (where the number often is not)."""
    lines = [l for l in passage.splitlines() if l.strip()]
    nums = set()
    for f in R.SCHEMAS[record_type]["numeric_fields"]:
        v = rec.get(f)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            nums.add(str(int(v)) if float(v) == int(v) else str(v))
    for f in ("season_start_date", "season_end_date"):
        if rec.get(f):
            nums.add(str(int(str(rec[f])[8:10])))
    picked = [l for l in lines if any(n in l.replace(",", "") for n in nums)] if nums else []
    if not picked and rec.get("summary_text"):
        words = [w for w in str(rec["summary_text"]).split() if len(w) > 3][:6]
        picked = [l for l in lines if sum(w in l for w in words) >= 2]
    text = "\n".join(picked) if picked else passage
    return text[:limit]
