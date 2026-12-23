"""Knowledge base access: schema setup, dimension seeding and provenance aware writes.

Only the loader agent writes fact rows, and only through `insert_fact`, so
every row passes through the same natural key deduplication and carries the
same provenance block. Nothing here decides whether a row is valid; that is
the validator agent's job and it happens before a row reaches this module.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import uuid
from datetime import datetime, timezone
from typing import Any

import yaml

from src import settings
from src.normalisation import commodities as cm
from src.normalisation.districts import default as districts

FACT_TABLES = ("procurement", "prices", "storage", "advisories", "weather_observation")

# State-wide figures (the MSP, the statewide procurement estimate) belong to
# no district. They get one explicit state level location rather than being
# attached to Raipur or dropped.
STATE_CODE = "CG-ALL"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path=None) -> sqlite3.Connection:
    con = sqlite3.connect(str(path or settings.DEFAULT_DB))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(path=None, *, reset: bool = False) -> sqlite3.Connection:
    """Create the schema if absent and seed the dimension tables. Idempotent."""
    p = path or settings.DEFAULT_DB
    if reset and str(p) != ":memory:":
        import pathlib
        pathlib.Path(p).unlink(missing_ok=True)
    con = connect(p)
    exists = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source'").fetchone()
    if not exists:
        con.executescript(settings.SCHEMA_SQL.read_text(encoding="utf-8"))
    seed_dimensions(con)
    return con


def seed_dimensions(con: sqlite3.Connection) -> None:
    reg = yaml.safe_load(settings.SOURCES_YAML.read_text(encoding="utf-8"))
    for s in reg["sources"]:
        con.execute(
            """INSERT INTO source (source_key, source_name, base_url, modality, licence,
                                   update_frequency, status)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(source_key) DO UPDATE SET
                 source_name=excluded.source_name, base_url=excluded.base_url,
                 modality=excluded.modality, licence=excluded.licence,
                 status=excluded.status""",
            (s["id"], s["name"], s.get("base_url"), s["modality"], s["licence"],
             s.get("update_frequency"), s.get("status")))

    con.execute("""INSERT OR IGNORE INTO location (district_code, district_name, district_name_hi)
                   VALUES (?,?,?)""", (STATE_CODE, "Chhattisgarh (state level)", "छत्तीसगढ़ (राज्य स्तर)"))
    for d in districts()._by_code.values():
        con.execute(
            """INSERT OR IGNORE INTO location (district_code, district_name, district_name_hi,
                                               predecessor_district_code)
               VALUES (?,?,?,?)""",
            (d.code, d.name, d.name_hi, d.predecessor_code))

    for c in cm.COMMODITIES:
        con.execute(
            """INSERT INTO commodity (commodity_key, commodity_name, commodity_name_hi,
                                      commodity_group, reporting_unit, unit_to_quintal_factor)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(commodity_key) DO NOTHING""",
            (c.key, c.name, c.name_hi, c.group, c.reporting_unit,
             cm.UNIT_TO_QUINTAL.get(c.reporting_unit)))
        cid = con.execute("SELECT commodity_id FROM commodity WHERE commodity_key=?",
                          (c.key,)).fetchone()[0]
        for a in {c.key, c.name, c.name_hi, *c.aliases}:
            con.execute("INSERT OR IGNORE INTO commodity_alias (commodity_id, alias) VALUES (?,?)",
                        (cid, a))
    con.commit()


# ------------------------------------------------------------------ lookups

def source_id(con, source_key: str) -> int:
    row = con.execute("SELECT source_id FROM source WHERE source_key=?", (source_key,)).fetchone()
    if row is None:
        raise KeyError(f"source {source_key!r} is not in config/sources.yaml")
    return row[0]


def commodity_id(con, commodity_key: str) -> int:
    return con.execute("SELECT commodity_id FROM commodity WHERE commodity_key=?",
                       (commodity_key,)).fetchone()[0]


def location_id(con, district_code: str, place_name: str | None = None,
                place_type: str | None = None, lat: float | None = None,
                lon: float | None = None) -> int:
    row = con.execute(
        """SELECT location_id FROM location WHERE district_code=?
             AND IFNULL(place_name,'')=IFNULL(?,'') AND IFNULL(place_type,'')=IFNULL(?,'')""",
        (district_code, place_name, place_type)).fetchone()
    if row:
        return row[0]
    if district_code == STATE_CODE:
        raise ValueError("state level rows use the seeded state location, not a place")
    d = districts()._by_code[district_code]
    cur = con.execute(
        """INSERT INTO location (district_code, district_name, district_name_hi, place_name,
                                 place_type, latitude, longitude, predecessor_district_code)
           VALUES (?,?,?,?,?,?,?,?)""",
        (d.code, d.name, d.name_hi, place_name, place_type, lat, lon, d.predecessor_code))
    return cur.lastrowid


# ------------------------------------------------------------------ runs

def _git_commit() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"],
                                       cwd=settings.ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def start_run(con, trigger: str, model_name: str | None = None,
              adapter_path: str | None = None) -> str:
    run_id = str(uuid.uuid4())
    con.execute(
        """INSERT INTO extraction_run (run_id, started_at, trigger, git_commit, model_name,
                                       adapter_path) VALUES (?,?,?,?,?,?)""",
        (run_id, now(), trigger, _git_commit(), model_name, adapter_path))
    con.commit()
    return run_id


def finish_run(con, run_id: str, *, attempted: int, completed: int,
               manual_interventions: int, status: str = "completed") -> None:
    con.execute(
        """UPDATE extraction_run SET finished_at=?, inputs_attempted=?, inputs_completed=?,
               manual_interventions=?, status=? WHERE run_id=?""",
        (now(), attempted, completed, manual_interventions, status, run_id))
    con.commit()


def record_steps(con, run_id: str, document_id: int | None, steps: list[dict]) -> None:
    for i, s in enumerate(steps):
        con.execute(
            """INSERT INTO agent_step (run_id, document_id, seq, agent, step_type, name,
                                       decided_by, payload_json, duration_ms)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (run_id, document_id, i, s["agent"], s["step_type"], s["name"],
             s.get("decided_by"), json.dumps(s.get("payload"), ensure_ascii=False, default=str),
             s.get("duration_ms")))


# ------------------------------------------------------------------ documents

def upsert_document(con, manifest_row: dict, routed_modality: str | None = None,
                    extraction_confidence: str = "medium") -> int:
    row = con.execute("SELECT document_id FROM document WHERE sha256=?",
                      (manifest_row["sha256"],)).fetchone()
    if row:
        if routed_modality:
            con.execute("UPDATE document SET routed_modality=?, extraction_confidence=? "
                        "WHERE document_id=?", (routed_modality, extraction_confidence, row[0]))
        return row[0]
    cur = con.execute(
        """INSERT INTO document (source_id, manifest_doc_id, document_name, document_url,
                                 file_path, sha256, page_count, routed_modality, language,
                                 collected_on, extraction_confidence)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (source_id(con, manifest_row["source_id"]), manifest_row["doc_id"],
         manifest_row.get("title") or manifest_row["file"].split("/")[-1],
         manifest_row["url"], manifest_row["file"], manifest_row["sha256"],
         int(manifest_row["pages"]) if str(manifest_row.get("pages") or "").isdigit() else None,
         routed_modality, manifest_row.get("language") or None,
         manifest_row["collected_on"], extraction_confidence))
    return cur.lastrowid


# ------------------------------------------------------------------ facts

def insert_fact(con, table: str, row: dict[str, Any]) -> bool:
    """Insert one fact row. Returns False when the natural key already exists,
    which is a duplicate, not an error: re-running a document is idempotent."""
    if table not in FACT_TABLES:
        raise ValueError(f"not a fact table: {table}")
    cols = list(row)
    try:
        con.execute(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            [row[c] for c in cols])
        return True
    except sqlite3.IntegrityError as e:
        if "UNIQUE constraint failed" in str(e) and "natural_key" in str(e):
            return False
        raise


def quarantine(con, target_table: str, payload: dict, reasons: list[str], *,
               document_id: int | None, page_number: int | None, run_id: str,
               agent: str) -> None:
    con.execute(
        """INSERT INTO quarantine (target_table, payload_json, failure_reason, document_id,
                                   page_number, extraction_run_id, agent)
           VALUES (?,?,?,?,?,?,?)""",
        (target_table, json.dumps(payload, ensure_ascii=False, default=str),
         ";".join(reasons), document_id, page_number, run_id, agent))
