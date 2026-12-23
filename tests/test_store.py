import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.kb import store


def _db():
    return store.init_db(":memory:")


def test_seed_loads_all_sources_districts_and_commodities():
    con = _db()
    assert con.execute("SELECT COUNT(*) FROM source").fetchone()[0] >= 30
    assert con.execute("SELECT COUNT(*) FROM location").fetchone()[0] == 34   # 33 districts + state level
    assert con.execute("SELECT COUNT(*) FROM commodity").fetchone()[0] == 4


def test_seed_is_idempotent():
    con = _db()
    store.seed_dimensions(con)
    assert con.execute("SELECT COUNT(*) FROM location").fetchone()[0] == 34   # 33 districts + state level


def test_location_reused_for_same_place():
    con = _db()
    a = store.location_id(con, "CG-BIJ", "Bhairamgarh", "godown")
    b = store.location_id(con, "CG-BIJ", "Bhairamgarh", "godown")
    assert a == b


def test_duplicate_natural_key_is_ignored_not_raised():
    con = _db()
    run = store.start_run(con, "test")
    row = dict(location_id=store.location_id(con, "CG-RAI"),
               commodity_id=store.commodity_id(con, "paddy"), price_date="2026-01-10",
               price_modal=2300.0, source_id=store.source_id(con, "agmarknet"),
               extraction_run_id=run, agent="test", extraction_method="api",
               confidence="high", natural_key="k1")
    assert store.insert_fact(con, "prices", row) is True
    assert store.insert_fact(con, "prices", row) is False
    assert con.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 1
