-- Knowledge base schema: Intelligent Agriculture Information System, Chhattisgarh
--
-- Version 2. The changes since version 1 and the
-- reason for each are in db/migrations/002_provenance.sql.
-- This file is always the full current schema.
--
-- Shape: four fact tables (procurement, prices, storage, advisories) plus one
-- confound table (weather_observation) over two dimensions (location,
-- commodity), a provenance chain (source -> document -> fact row, with the
-- page/table/row on the fact row itself) and a run chain (extraction_run ->
-- agent_step) recording which agent produced every row in which run.

PRAGMA foreign_keys = ON;

-- ============================================================ PROVENANCE

CREATE TABLE source (
    source_id         INTEGER PRIMARY KEY,
    source_key        TEXT NOT NULL UNIQUE,   -- matches an id in config/sources.yaml
    source_name       TEXT NOT NULL,
    organisation      TEXT,
    base_url          TEXT,
    modality          TEXT NOT NULL CHECK (modality IN
                        ('api_csv','html_table','digital_pdf','scanned_pdf_ocr','voice_audio')),
    licence           TEXT NOT NULL CHECK (licence IN
                        ('ogl_india','official_unstated','third_party')),
    update_frequency  TEXT,
    status            TEXT                    -- verified | needs_verification
);

-- One row per collected artifact (file or API response), keyed by content hash
-- so a re-download of identical bytes is recognised rather than duplicated.
-- Page level location lives on the fact rows, not here: one document yields
-- rows from many pages.
CREATE TABLE document (
    document_id            INTEGER PRIMARY KEY,
    source_id              INTEGER NOT NULL REFERENCES source(source_id),
    manifest_doc_id        TEXT NOT NULL UNIQUE,  -- data/manifest.csv doc_id
    document_name          TEXT NOT NULL,
    document_url           TEXT NOT NULL,
    file_path              TEXT,                  -- under data/raw/
    sha256                 TEXT NOT NULL UNIQUE,
    page_count             INTEGER,
    routed_modality        TEXT CHECK (routed_modality IN
                             ('api_csv','html_table','digital_pdf','scanned_pdf_ocr','voice_audio')),
    language               TEXT CHECK (language IN ('en','hi','mixed')),
    collected_on           DATE NOT NULL,
    extraction_confidence  TEXT NOT NULL DEFAULT 'medium'
                             CHECK (extraction_confidence IN ('high','medium','low'))
);

-- ============================================================ RUNS

-- One row per orchestrator invocation. The automation metrics reported in
-- the evaluation (completed / attempted, manual interventions, retries) are
-- computed from this table and agent_step, not written by hand.
CREATE TABLE extraction_run (
    run_id               TEXT PRIMARY KEY,         -- uuid4
    started_at           TIMESTAMP NOT NULL,
    finished_at          TIMESTAMP,
    trigger              TEXT NOT NULL,            -- cli | eval | demo
    git_commit           TEXT,
    model_name           TEXT,
    adapter_path         TEXT,                     -- NULL for the baseline
    inputs_attempted     INTEGER NOT NULL DEFAULT 0,
    inputs_completed     INTEGER NOT NULL DEFAULT 0,
    manual_interventions INTEGER NOT NULL DEFAULT 0,
    status               TEXT NOT NULL DEFAULT 'running'
                           CHECK (status IN ('running','completed','failed'))
);

-- Execution trace: every agent decision, tool call and tool result. This is
-- what the trajectory evaluators read and what the demo shows.
CREATE TABLE agent_step (
    step_id       INTEGER PRIMARY KEY,
    run_id        TEXT NOT NULL REFERENCES extraction_run(run_id),
    document_id   INTEGER REFERENCES document(document_id),
    seq           INTEGER NOT NULL,                -- order within the document
    agent         TEXT NOT NULL,
    step_type     TEXT NOT NULL CHECK (step_type IN
                    ('decision','tool_call','tool_result','output','error','retry')),
    name          TEXT NOT NULL,                   -- decision name or tool name
    decided_by    TEXT CHECK (decided_by IN ('rule','model','human')),
    payload_json  TEXT,
    duration_ms   INTEGER,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_agent_step_run ON agent_step(run_id, document_id, seq);

-- ============================================================ DIMENSIONS

CREATE TABLE location (
    location_id                INTEGER PRIMARY KEY,
    state                      TEXT NOT NULL DEFAULT 'Chhattisgarh',
    district_code              TEXT NOT NULL,
    district_name              TEXT NOT NULL,
    district_name_hi           TEXT,
    block                      TEXT,
    place_name                 TEXT,              -- NULL for a district level row
    place_type                 TEXT CHECK (place_type IN
                                 ('mandi','sub_mandi','purchase_centre','godown','society',
                                  'weather_point')),
    latitude                   REAL,
    longitude                  REAL,
    predecessor_district_code  TEXT   -- maps 2012/2020/2022 districts onto their parent
);
-- One location per (district, place, type). Expression index so NULL places
-- (district level rows) are still unique.
CREATE UNIQUE INDEX uq_location ON location(
    district_code, IFNULL(place_name,''), IFNULL(place_type,''));

CREATE TABLE commodity (
    commodity_id            INTEGER PRIMARY KEY,
    commodity_key           TEXT NOT NULL UNIQUE,     -- src/normalisation/commodities.py key
    commodity_name          TEXT NOT NULL UNIQUE,
    commodity_name_hi       TEXT,
    commodity_group         TEXT CHECK (commodity_group IN
                              ('cereal','pulse','oilseed','vegetable','minor_forest_produce')),
    reporting_unit          TEXT,
    unit_to_quintal_factor  REAL
);

CREATE TABLE commodity_alias (
    alias_id      INTEGER PRIMARY KEY,
    commodity_id  INTEGER NOT NULL REFERENCES commodity(commodity_id),
    alias         TEXT NOT NULL,
    UNIQUE (alias)
);

-- ============================================================ FACTS
--
-- Every fact table carries the same provenance block:
--   source_id, document_id        which source and artifact
--   page_number, table_index,     where inside the artifact. page/table/row
--   row_index, record_ref         for documents, record_ref for API rows
--   evidence_text                 the source span the value was read from
--   extraction_run_id, agent,     who produced the row, in which run, how
--   extraction_method, confidence
--   natural_key                   deduplication key, UNIQUE
--
-- Values are stored as published (value + unit as written). Converted columns
-- (quantity_mt, capacity_mt) are filled only where a conversion exists, so the
-- original stays auditable and a missing conversion is NULL, never a guess.

CREATE TABLE procurement (
    procurement_id             INTEGER PRIMARY KEY,
    location_id                INTEGER NOT NULL REFERENCES location(location_id),
    commodity_id               INTEGER NOT NULL REFERENCES commodity(commodity_id),
    kms_year                   TEXT NOT NULL,      -- e.g. 2024-25
    quantity_kind              TEXT NOT NULL DEFAULT 'actual'
                                 CHECK (quantity_kind IN ('actual','estimated','target','policy')),
    season_start_date          DATE,
    season_end_date            DATE,
    quantity_value             REAL,
    quantity_unit              TEXT,
    quantity_mt                REAL,
    declared_rate              REAL,
    declared_rate_unit         TEXT,               -- per_quintal | per_standard_bag
    declared_rate_per_quintal  REAL,               -- filled only when unit is per quintal
    variety                    TEXT,               -- e.g. common, grade_a
    centre_count               INTEGER,
    farmer_count               INTEGER,            -- aggregate only, never identities
    source_id                  INTEGER NOT NULL REFERENCES source(source_id),
    document_id                INTEGER REFERENCES document(document_id),
    page_number                INTEGER,
    table_index                INTEGER,
    row_index                  INTEGER,
    record_ref                 TEXT,
    evidence_text              TEXT,
    extraction_run_id          TEXT NOT NULL REFERENCES extraction_run(run_id),
    agent                      TEXT NOT NULL,
    extraction_method          TEXT NOT NULL CHECK (extraction_method IN ('api','rule','model')),
    confidence                 TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    natural_key                TEXT NOT NULL UNIQUE,
    CHECK (quantity_value IS NULL OR quantity_value >= 0),
    CHECK (declared_rate  IS NULL OR declared_rate  >  0)
);

CREATE TABLE prices (
    price_id           INTEGER PRIMARY KEY,
    location_id        INTEGER NOT NULL REFERENCES location(location_id),
    commodity_id       INTEGER NOT NULL REFERENCES commodity(commodity_id),
    variety            TEXT,
    price_date         DATE NOT NULL,
    arrivals_tonnes    REAL,
    price_min          REAL,
    price_max          REAL,
    price_modal        REAL,
    price_unit         TEXT NOT NULL DEFAULT 'INR/quintal',
    source_id          INTEGER NOT NULL REFERENCES source(source_id),
    document_id        INTEGER REFERENCES document(document_id),
    page_number        INTEGER,
    table_index        INTEGER,
    row_index          INTEGER,
    record_ref         TEXT,
    evidence_text      TEXT,
    extraction_run_id  TEXT NOT NULL REFERENCES extraction_run(run_id),
    agent              TEXT NOT NULL,
    extraction_method  TEXT NOT NULL CHECK (extraction_method IN ('api','rule','model')),
    confidence         TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    natural_key        TEXT NOT NULL UNIQUE,
    CHECK (price_min IS NULL OR price_modal IS NULL OR price_min <= price_modal),
    CHECK (price_modal IS NULL OR price_max IS NULL OR price_modal <= price_max)
);
CREATE INDEX idx_prices_date ON prices(price_date);

CREATE TABLE storage (
    storage_id         INTEGER PRIMARY KEY,
    location_id        INTEGER NOT NULL REFERENCES location(location_id),
    facility_name      TEXT,
    agency_type        TEXT CHECK (agency_type IN
                         ('state_warehousing','central_warehousing','fci','private_registered',
                          'mfp_federation','cooperative')),
    capacity_value     REAL,
    capacity_unit      TEXT,             -- metric_tonne | standard_bag | ...
    capacity_mt        REAL,             -- NULL where the unit has no mass conversion
    reference_year     TEXT,             -- year the listing states, e.g. 2025-26
    snapshot_date      DATE NOT NULL,    -- our collection date
    source_id          INTEGER NOT NULL REFERENCES source(source_id),
    document_id        INTEGER REFERENCES document(document_id),
    page_number        INTEGER,
    table_index        INTEGER,
    row_index          INTEGER,
    record_ref         TEXT,
    evidence_text      TEXT,
    extraction_run_id  TEXT NOT NULL REFERENCES extraction_run(run_id),
    agent              TEXT NOT NULL,
    extraction_method  TEXT NOT NULL CHECK (extraction_method IN ('api','rule','model')),
    confidence         TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    natural_key        TEXT NOT NULL UNIQUE,
    CHECK (capacity_value IS NULL OR capacity_value > 0)
);

CREATE TABLE advisories (
    advisory_id        INTEGER PRIMARY KEY,
    location_id        INTEGER NOT NULL REFERENCES location(location_id),
    commodity_id       INTEGER REFERENCES commodity(commodity_id),   -- nullable
    issue_date         DATE NOT NULL,
    valid_until        DATE,
    advisory_type      TEXT CHECK (advisory_type IN
                         ('weather','pest','irrigation','sowing','harvest','departmental',
                          'nutrient','marketing')),
    language           TEXT,
    summary_text       TEXT,
    source_id          INTEGER NOT NULL REFERENCES source(source_id),
    document_id        INTEGER REFERENCES document(document_id),
    page_number        INTEGER,
    table_index        INTEGER,
    row_index          INTEGER,
    record_ref         TEXT,
    evidence_text      TEXT,
    extraction_run_id  TEXT NOT NULL REFERENCES extraction_run(run_id),
    agent              TEXT NOT NULL,
    extraction_method  TEXT NOT NULL CHECK (extraction_method IN ('api','rule','model')),
    confidence         TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    natural_key        TEXT NOT NULL UNIQUE
);
CREATE INDEX idx_advisories_date ON advisories(issue_date);

-- Weather is a confound control: it plausibly drives both advisory issuance
-- and price movement. Point series (NASA POWER grid cell, IMD station) are
-- attached to a weather_point location inside a district.
CREATE TABLE weather_observation (
    observation_id     INTEGER PRIMARY KEY,
    location_id        INTEGER NOT NULL REFERENCES location(location_id),
    observation_date   DATE NOT NULL,
    precipitation_mm   REAL,
    temp_max_c         REAL,
    temp_min_c         REAL,
    rel_humidity_pct   REAL,
    source_id          INTEGER NOT NULL REFERENCES source(source_id),
    document_id        INTEGER REFERENCES document(document_id),
    record_ref         TEXT,
    extraction_run_id  TEXT NOT NULL REFERENCES extraction_run(run_id),
    agent              TEXT NOT NULL,
    extraction_method  TEXT NOT NULL CHECK (extraction_method IN ('api','rule','model')),
    confidence         TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
    natural_key        TEXT NOT NULL UNIQUE,
    CHECK (precipitation_mm IS NULL OR precipitation_mm >= 0),
    CHECK (rel_humidity_pct IS NULL OR rel_humidity_pct BETWEEN 0 AND 100)
);
CREATE INDEX idx_weather_date ON weather_observation(observation_date);

-- Optional extension. Built only if the Sentinel-2 indicator work proceeds.
CREATE TABLE remote_sensing (
    rs_id             INTEGER PRIMARY KEY,
    location_id       INTEGER NOT NULL REFERENCES location(location_id),
    commodity_id      INTEGER REFERENCES commodity(commodity_id),
    observation_date  DATE NOT NULL,
    ndvi_mean         REAL,
    ndvi_stddev       REAL,
    ndre_mean         REAL,
    evi_mean          REAL,
    cloud_fraction    REAL,
    source_id         INTEGER NOT NULL REFERENCES source(source_id)
);

-- ============================================================ QUARANTINE
-- Rows that fail validation are not discarded. The failure rate is a
-- reportable metric in the evaluation.

CREATE TABLE quarantine (
    quarantine_id      INTEGER PRIMARY KEY,
    target_table       TEXT NOT NULL,
    payload_json       TEXT NOT NULL,
    failure_reason     TEXT NOT NULL,
    document_id        INTEGER REFERENCES document(document_id),
    page_number        INTEGER,
    extraction_run_id  TEXT REFERENCES extraction_run(run_id),
    agent              TEXT,
    created_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
