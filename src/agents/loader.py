"""Loader agent: accepted rows -> fact tables, rejected rows -> quarantine.

The only writer of fact rows. Every row gets the full provenance block
(source, document, page/table/row or record ref, evidence span, run, agent,
method, confidence) and a natural key. A natural key collision with the
same values is a duplicate and is skipped; with different values it is a
conflict and goes to quarantine, so two disagreeing figures for the same
fact are never silently resolved in favour of whichever loaded first.
"""

from __future__ import annotations

import hashlib
import json

from src.agents.base import Trace
from src.kb import store

AGENT = "loader"

_CONF_RANK = {"high": 2, "medium": 1, "low": 0}


def _h(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:10]


def _prov(c: dict, source_id: int, document_id: int, run_id: str) -> dict:
    conf = c.get("confidence", "medium")
    if c.get("validation", {}).get("warnings"):
        conf = min(conf, "medium", key=_CONF_RANK.get)
    if c.get("subtotal_flag"):
        conf = "low"
    return {"source_id": source_id, "document_id": document_id,
            "extraction_run_id": run_id, "agent": c["agent"],
            "extraction_method": c.get("method", "rule"), "confidence": conf}


def _rows_for(c: dict, con, source_key: str, prov: dict) -> list[tuple[str, dict]]:
    v, rt = c["values"], c["record_type"]
    loc = {k: c.get(k) for k in ("page_number", "table_index", "row_index", "record_ref")}
    ev = (c.get("evidence_text") or "")[:600]
    out = []
    if rt == "procurement":
        lid = store.location_id(con, v["district_code"])
        measure = "rate" if v["declared_rate"] is not None else "qty" if v["quantity_value"] is not None else "centres"
        key = "|".join(map(str, [source_key, v["district_code"], v["commodity_key"], v["kms_year"],
                                 v["quantity_kind"], v["variety"], measure]))
        out.append(("procurement", {
            "location_id": lid, "commodity_id": store.commodity_id(con, v["commodity_key"]),
            **{k: v[k] for k in ("kms_year", "quantity_kind", "season_start_date", "season_end_date",
                                 "quantity_value", "quantity_unit", "quantity_mt", "declared_rate",
                                 "declared_rate_unit", "declared_rate_per_quintal", "variety",
                                 "centre_count")},
            **loc, "evidence_text": ev, **prov, "natural_key": key}))
    elif rt == "storage":
        lid = store.location_id(con, v["district_code"], v.get("place_name"), "godown")
        key = "|".join(map(str, [source_key, v["district_code"], v.get("facility_name"),
                                 v.get("place_name"), v.get("reference_year"), c.get("record_ref")]))
        out.append(("storage", {
            "location_id": lid, "facility_name": v.get("facility_name"),
            "agency_type": v.get("agency_type"), "capacity_value": v["capacity_value"],
            "capacity_unit": v["capacity_unit"], "capacity_mt": v["capacity_mt"],
            "reference_year": v.get("reference_year"), "snapshot_date": c["snapshot_date"],
            **loc, "evidence_text": ev, **prov, "natural_key": key}))
    elif rt == "advisories":
        cid = store.commodity_id(con, v["commodity_key"]) if v.get("commodity_key") else None
        for code in v["district_codes"]:
            lid = store.location_id(con, code)
            key = "|".join(map(str, [source_key, code, v["issue_date"], v.get("commodity_key"),
                                     v.get("advisory_type"), _h(v["summary_text"])]))
            out.append(("advisories", {
                "location_id": lid, "commodity_id": cid, "issue_date": v["issue_date"],
                "valid_until": v.get("valid_until"), "advisory_type": v.get("advisory_type"),
                "language": c.get("language"), "summary_text": v["summary_text"],
                **loc, "evidence_text": ev, **prov, "natural_key": key}))
    elif rt == "prices":
        lid = store.location_id(con, v["district_code"], v.get("market"), "mandi")
        key = "|".join(map(str, [source_key, v["district_code"], v.get("market"), v["commodity_key"],
                                 v.get("variety"), v["price_date"]]))
        out.append(("prices", {
            "location_id": lid, "commodity_id": store.commodity_id(con, v["commodity_key"]),
            "variety": v.get("variety"), "price_date": v["price_date"],
            "arrivals_tonnes": v.get("arrivals_tonnes"), "price_min": v["price_min"],
            "price_max": v["price_max"], "price_modal": v["price_modal"],
            **loc, "evidence_text": ev, **prov, "natural_key": key}))
    elif rt == "weather":
        lid = store.location_id(con, v["district_code"], f"POWER {v['latitude']},{v['longitude']}",
                                "weather_point", v.get("latitude"), v.get("longitude"))
        key = "|".join(map(str, [source_key, v["district_code"], v.get("latitude"), v.get("longitude"),
                                 v["observation_date"]]))
        prov = {k: prov[k] for k in prov}
        out.append(("weather_observation", {
            "location_id": lid, "observation_date": v["observation_date"],
            "precipitation_mm": v["precipitation_mm"], "temp_max_c": v["temp_max_c"],
            "temp_min_c": v["temp_min_c"], "rel_humidity_pct": v["rel_humidity_pct"],
            "record_ref": c.get("record_ref"), **prov, "natural_key": key}))
    return out


_COMPARE = {"procurement": ["quantity_value", "declared_rate", "centre_count", "season_start_date",
                            "season_end_date"],
            "storage": ["capacity_value"], "prices": ["price_modal", "price_min", "price_max"],
            "advisories": ["summary_text"],
            "weather_observation": ["precipitation_mm", "temp_max_c", "temp_min_c"]}


def run(con, run_id: str, manifest_row: dict, routed_modality: str | None, accepted: list[dict],
        quarantined: list[dict], trace: Trace, document_confidence: str = "medium",
        language: str | None = None) -> dict:
    with trace.tool(AGENT, "kb.upsert_document", doc_id=manifest_row["doc_id"]) as res:
        doc_id = store.upsert_document(con, dict(manifest_row, language=language or
                                                 manifest_row.get("language") or None),
                                       routed_modality, document_confidence)
        res.update(document_id=doc_id)
    src_key = manifest_row["source_id"]
    sid = store.source_id(con, src_key)
    inserted, duplicates, conflicts = {}, 0, 0
    with trace.tool(AGENT, "kb.insert_facts", candidates=len(accepted)) as res:
        for c in accepted:
            c.setdefault("snapshot_date", manifest_row["collected_on"])
            c.setdefault("language", language)
            for table, row in _rows_for(c, con, src_key, _prov(c, sid, doc_id, run_id)):
                if store.insert_fact(con, table, row):
                    inserted[table] = inserted.get(table, 0) + 1
                    continue
                old = con.execute(f"SELECT * FROM {table} WHERE natural_key=?",
                                  (row["natural_key"],)).fetchone()
                diff = {k: (old[k], row.get(k)) for k in _COMPARE[table]
                        if k in row and old[k] != row.get(k)}
                if diff:
                    conflicts += 1
                    store.quarantine(con, table, row, [f"conflict_with_existing:{json.dumps(diff, ensure_ascii=False, default=str)}"],
                                     document_id=doc_id, page_number=c.get("page_number"),
                                     run_id=run_id, agent=AGENT)
                else:
                    duplicates += 1
        for c in quarantined:
            store.quarantine(con, c["record_type"], {"fields": c["fields"],
                                                     "evidence_text": (c.get("evidence_text") or "")[:300],
                                                     "row_index": c.get("row_index")},
                             c["validation"]["reasons"], document_id=doc_id,
                             page_number=c.get("page_number"), run_id=run_id, agent=c["agent"])
        con.commit()
        res.update(inserted=inserted, duplicates=duplicates, conflicts=conflicts,
                   quarantined=len(quarantined))
    return {"document_id": doc_id, "inserted": inserted, "duplicates": duplicates,
            "conflicts": conflicts, "quarantined": len(quarantined) + conflicts}
