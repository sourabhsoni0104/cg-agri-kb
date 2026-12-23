"""Validator agent: candidates -> accepted rows or quarantine, plus table checks.

Deterministic. Every agent's candidates pass the same `validate_candidate`,
and subtotal checks from tables lower the confidence of the rows in a block
whose stated total disagrees with its rows (the values are kept as published;
the disagreement is the source's, and is reported).
"""

from __future__ import annotations

import re

from src.agents.base import Trace
from src.validation.candidates import validate_candidate

AGENT = "validator"


def date_fragment(value, evidence: str | None) -> bool:
    """True when a quantity is a piece of a date in its own evidence span:
    "dl 1.08.2017 wherein" yielded a 1.08 tonne paddy estimate for 2017-18
    (v2 snapshot). A number immediately followed by .YYYY, or written
    as DD.MM inside a date, is a date, not a measure."""
    if value is None or not evidence or isinstance(value, bool):
        return False
    for s in {f"{value:g}", f"{value:.2f}"}:
        if re.search(r"(?<![\d.])" + re.escape(s) + r"[./-](?:19|20)\d{2}(?!\d)", evidence):
            return True
    return False


def run(candidates: list[dict], checks: list[dict], trace: Trace, hints: dict | None = None) -> dict:
    accepted, rejected = [], []
    reasons: dict[str, int] = {}
    # Rows inside a block whose stated subtotal disagrees with its rows.
    by_table: dict[tuple, list[dict]] = {}
    for k in checks:
        by_table.setdefault((k.get("page_number"), k.get("table_index")), []).append(k)
    for key, ks in by_table.items():
        prev = -1
        for k in sorted(ks, key=lambda x: x["row_index"]):
            if k["ok"] is False:
                for c in candidates:
                    if (c.get("page_number"), c.get("table_index")) == key and \
                            prev < (c.get("row_index") or -1) < k["row_index"]:
                        c["subtotal_flag"] = True
            prev = k["row_index"]
    for c in candidates:
        # Only a table that HAS a district column makes an empty district an
        # OCR loss; an MSP table has no district and is state level by design.
        h = dict(hints or {}, from_table=bool(c.get("district_column")))
        v = validate_candidate(c["record_type"], c["fields"], hints=h)
        for f, cell in (c.get("uncertain_cells") or {}).items():
            v.fail(f"uncertain_digits:{f}:{cell.replace('⁇', '')}")
        if c["record_type"] == "procurement" and \
                date_fragment(c["fields"].get("quantity"), c.get("evidence_text")):
            v.fail("value_is_date_fragment:quantity")
        c = dict(c, validation={"ok": v.ok, "reasons": v.reasons, "notes": v.notes,
                                "warnings": v.warnings})
        if v.ok:
            accepted.append(dict(c, values=v.values))
        else:
            rejected.append(c)
            for r in v.reasons:
                k = r.split(":")[0] + (":" + r.split(":")[1] if r.startswith(("required", "district")) else "")
                reasons[k] = reasons.get(k, 0) + 1
    mismatches = [k for k in checks if k.get("ok") is False]
    trace.decision(AGENT, "validate", accepted=len(accepted), quarantined=len(rejected),
                   reasons=reasons, subtotal_checks=len(checks), subtotal_mismatches=len(mismatches))
    for m in mismatches:
        trace.decision(AGENT, "subtotal_mismatch", page=m.get("page_number"),
                       row_index=m["row_index"], stated=m["stated_total"], computed=m["sum_of_rows"],
                       action="values kept as published; block flagged")
    return {"accepted": accepted, "quarantined": rejected, "subtotal_mismatches": mismatches}
