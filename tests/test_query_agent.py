"""Query agent: routing of the benchmark questions and paraphrases, parameter
extraction, and an end-to-end answer on a tiny in-memory knowledge base."""

import pathlib
import sqlite3
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src import settings
from src.query.agent import ask, date_window, district_in, kms_years, route


def test_every_gate_question_routes_to_its_query():
    qs = yaml.safe_load((settings.ROOT / "evaluation" / "queries.yaml").read_text(encoding="utf-8"))
    for q in qs["queries"]:
        assert route(q["question"])[0] == q["intent"], q["id"]


def test_paraphrases_and_hindi():
    assert route("किस जिले में खरीफ विपणन वर्ष 2024-25 में सबसे अधिक धान उपार्जन का अनुमान है?")[0] == "district_estimate_rank"
    assert route("Which source and page did the Bemetara figure for KMS 2023-24 come from?")[0] == "procurement_provenance"
    assert route("Where does the 2183 per quintal MSP come from?")[0] == "rate_provenance"
    assert route("Compare rainfall in 2023 and 2024 by district")[0] == "rainfall_change"


def test_parameters():
    assert kms_years("in KMS 2024-25 and 2023–24") == ["2024-25", "2023-24"]
    assert kms_years("season 2024") == ["2024-25"]
    assert district_in("the Bemetara estimate") == "CG-BEM"
    assert district_in("बेमेतरा जिले का अनुमान") == "CG-BEM"
    assert date_window("rain in the 2024 kharif season") == ("2024-06-01", "2024-10-31")


def test_answer_cites_document_and_page(tmp_path):
    db = tmp_path / "kb.db"
    con = sqlite3.connect(db)
    con.executescript((settings.DB_DIR / "schema.sql").read_text(encoding="utf-8"))
    con.executescript("""
      INSERT INTO source VALUES (1,'cg_fcs_procurement_policy','FCS','FCS','x','scanned_pdf_ocr','official_unstated',NULL,'verified');
      INSERT INTO document (document_id, source_id, manifest_doc_id, document_name, document_url, sha256, collected_on)
             VALUES (1,1,'d1','KMS 2024-25 paddy policy','http://x',  'abc','2026-11-24');
      INSERT INTO extraction_run (run_id, started_at, trigger) VALUES ('r1','2026-11-24','test');
      INSERT INTO commodity (commodity_id, commodity_key, commodity_name) VALUES (1,'paddy','Paddy');
      INSERT INTO location (location_id, district_code, district_name) VALUES (1,'CG-MAH','Mahasamund'), (2,'CG-BEM','Bemetara');
      INSERT INTO procurement (location_id, commodity_id, kms_year, quantity_kind, quantity_value, quantity_unit,
             quantity_mt, source_id, document_id, page_number, row_index, extraction_run_id, agent,
             extraction_method, confidence, natural_key)
      VALUES (1,1,'2024-25','estimated',1245963,'metric_tonne',1245963,1,1,28,5,'r1','ocr','rule','medium','k1'),
             (2,1,'2024-25','estimated',1031939,'metric_tonne',1031939,1,1,27,19,'r1','ocr','rule','medium','k2');
    """)
    con.commit()
    a = ask("Which district had the largest estimated paddy procurement in KMS 2024-25?", str(db))
    assert a.rows[0]["district_name"] == "Mahasamund"
    assert a.sources[0] == {"document": "KMS 2024-25 paddy policy", "page": 28}
    p = ask("Which document and page did the Mahasamund estimate for KMS 2024-25 come from?", str(db))
    assert "page 28" in p.text
