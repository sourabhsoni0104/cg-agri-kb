"""Fallback for questions no catalogue query answers: the model writes one
SELECT statement, code checks and runs it on a READ-ONLY connection.

Guardrails: only a single SELECT / WITH statement is accepted; the database is
opened with mode=ro so nothing can be written even if a statement slipped
through; on an SQL error the model gets one retry with the error message; the
generated SQL is always shown with the answer so a person can judge it. The
catalogue (src/query/agent.py) stays the first choice because its SQL is
reviewed and versioned.
"""

from __future__ import annotations

import re
import sqlite3

SCHEMA_HINT = """Tables (SQLite). Every fact row has: source_id, document_id, page_number, row_index,
record_ref, evidence_text, extraction_run_id, agent, extraction_method, confidence.
- location(location_id, district_code 'CG-RAI'.., district_name (English), district_name_hi, place_name,
  place_type ('godown','weather_point',...), latitude, longitude, predecessor_district_code)
  district_code 'CG-ALL' = state level.
- commodity(commodity_id, commodity_key 'paddy'|'maize'|'chana'|'tendu', commodity_name)
- procurement(location_id, commodity_id, kms_year '2024-25', quantity_kind 'estimated'|'actual'|'policy'|'target',
  quantity_value, quantity_unit, quantity_mt, declared_rate, declared_rate_per_quintal, variety 'common'|'grade_a',
  centre_count, season_start_date, season_end_date)
- storage(location_id, facility_name, agency_type, capacity_value, capacity_unit 'standard_bag'|'metric_tonne',
  capacity_mt, reference_year)
- advisories(location_id, commodity_id, issue_date, advisory_type, summary_text, language)
- weather_observation(location_id, observation_date, precipitation_mm, temp_max_c, temp_min_c, rel_humidity_pct)
- prices(location_id, commodity_id, price_date, price_min, price_modal, price_max, arrivals_tonnes)
- document(document_id, source_id, manifest_doc_id, document_name, document_url, page_count, collected_on)
- source(source_id, source_key, source_name, modality, licence)
- quarantine(quarantine_id, target_table, payload_json, failure_reason, document_id, page_number, agent)
Join facts to location with USING(location_id) and to commodity with USING(commodity_id)."""

EXAMPLE = """Question: total estimated paddy procurement in KMS 2024-25 for Raipur division districts Raipur and Mahasamund
SQL: SELECT l.district_name, pr.quantity_mt FROM procurement pr JOIN location l USING(location_id)
JOIN commodity c USING(commodity_id) WHERE c.commodity_key='paddy' AND pr.quantity_kind='estimated'
AND pr.kms_year='2024-25' AND l.district_name IN ('Raipur','Mahasamund')"""

_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|vacuum)\b", re.I)


def clean_sql(text: str) -> str | None:
    t = (text or "").strip()
    m = re.search(r"```(?:sql)?\s*(.+?)```", t, re.S | re.I)
    if m:
        t = m.group(1)
    m = re.search(r"\b(with|select)\b.+", t, re.S | re.I)
    if not m:
        return None
    sql = m.group(0).strip().rstrip(";").strip()
    if ";" in sql or _FORBIDDEN.search(sql):
        return None
    return sql


def readonly(db: str) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def generate(question: str, model, error: str | None = None, previous: str | None = None) -> str | None:
    prompt = ("Write ONE SQLite SELECT statement that answers the question from this database. Return "
              "only the SQL, no explanation.\n\n" + SCHEMA_HINT + "\n\nExample:\n" + EXAMPLE +
              f"\n\nQuestion: {question}\nSQL:")
    if error:
        prompt += f"\n(Your previous SQL `{previous}` failed with: {error}. Fix it.)\nSQL:"
    g = model.chat(prompt, max_tokens=300)
    return clean_sql(g.text)


def answer(question: str, db: str, model, limit: int = 50) -> dict:
    sql = generate(question, model)
    tries = []
    for attempt in range(2):
        if not sql:
            tries.append({"sql": None, "error": "no valid single SELECT statement produced"})
            break
        try:
            con = readonly(db)
            rows = [dict(r) for r in con.execute(sql).fetchmany(limit)]
            con.close()
            return {"sql": sql, "rows": rows, "attempts": tries + [{"sql": sql, "error": None}]}
        except sqlite3.Error as e:
            tries.append({"sql": sql, "error": str(e)})
            if attempt == 0:
                sql = generate(question, model, str(e), sql)
    return {"sql": sql, "rows": [], "attempts": tries}
