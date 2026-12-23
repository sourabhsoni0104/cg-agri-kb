import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.agents import collector


def test_every_plan_item_names_a_registered_source():
    plan = collector.load_plan()
    reg = collector.load_registry()
    assert all(it["source_id"] in reg for it in plan["items"])


def test_plan_never_declares_modality():
    # The router decides modality from the artifact; a declared modality in the
    # plan would let a source-keyed shortcut creep in.
    assert all("modality" not in it for it in collector.load_plan()["items"])


def test_gated_items_are_marked_manual():
    items = {it["id"]: it for it in collector.load_plan()["items"]}
    assert items["agmarknet_cg_paddy_export"]["kind"] == "manual"


def test_missing_manual_file_reports_pending_not_failure():
    agent = collector.CollectorAgent(min_interval=0)
    item = {"id": "x", "source_id": "agmarknet", "kind": "manual",
            "file": "data/raw/agmarknet/manual/does_not_exist.csv"}
    c = agent.collect(item, {})
    assert c.status == "manual_pending" and c.manual


def test_suffix_inferred_from_content_type_when_url_has_none():
    assert collector._suffix_for("https://x.gov.in/BranchOffice", "text/html; charset=utf-8") == ".html"
    assert collector._suffix_for("https://x.gov.in/a.pdf", "") == ".pdf"
