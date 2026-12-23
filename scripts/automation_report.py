"""Automation metrics for one run, computed from runs/<run_id>.json and the run's DB rows.

    python -m scripts.automation_report <run_id> --db eval_adapted.db

Prints a Markdown section: inputs completed without manual intervention /
inputs attempted, manual interventions and their purpose, model calls, OCR
pages and cache hits, retries, escalations, duplicates and repeated work,
time per stage.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict

from src import settings

MANUAL_PURPOSE = {
    "agmarknet_cg_paddy_export": "download the Agmarknet report by hand (CAPTCHA protected API)",
    "ogd_mandi_prices_cg": "register for a personal data.gov.in API key",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=None, help="write the report here instead of stdout")
    args = ap.parse_args()
    s = json.loads((settings.RUNS_DIR / f"{args.run_id}.json").read_text())
    con = sqlite3.connect(args.db)
    items = s["items"]
    att = [i for i in items if i["status"] != "already_loaded"]
    auto_ok = [i for i in att if i["status"] in ("loaded", "no_records") and not i["manual"]]
    stage = defaultdict(float)
    for i in items:
        for name, sec in i["timings"]:
            stage[name] += sec
    q = con.execute("SELECT COUNT(*) FROM quarantine WHERE extraction_run_id=?", (args.run_id,)).fetchone()[0]
    rows = sum(con.execute(f"SELECT COUNT(*) FROM {t} WHERE extraction_run_id=?", (args.run_id,)).fetchone()[0]
               for t in ("procurement", "prices", "storage", "advisories", "weather_observation"))
    gate_skips = con.execute("""SELECT COUNT(*) FROM agent_step WHERE run_id=? AND name='gate'
                                AND json_extract(payload_json,'$.record_types')='[]'""",
                             (args.run_id,)).fetchone()[0]
    gate_pass = con.execute("""SELECT COUNT(*) FROM agent_step WHERE run_id=? AND name='gate'
                               AND json_extract(payload_json,'$.record_types')<>'[]'""",
                            (args.run_id,)).fetchone()[0]
    out = [f"### Run `{args.run_id}`", "",
           f"- Model: `{s.get('model')}`; wall time {s['seconds']} s",
           f"- **Inputs completed without manual intervention / attempted: "
           f"{len(auto_ok)} / {len(att)} = {len(auto_ok) / len(att):.2f}**",
           f"- Rows loaded {rows}; rows quarantined {q} "
           f"(quarantine share {q / (rows + q) if rows + q else 0:.3f})",
           f"- Model calls {sum(i['model_calls'] for i in items)}; pages skipped by the rule gate "
           f"(no model call) {gate_skips}, pages sent to the model {gate_pass}",
           f"- OCR pages {sum(i['ocr_pages'] for i in items)}, served from cache "
           f"{sum(i['ocr_cache_hits'] for i in items)}",
           f"- Retries {sum(i['retries'] for i in items)}; escalations to OCR "
           f"{sum(i['escalations'] for i in items)}; duplicate rows skipped "
           f"{sum(i['duplicates'] for i in items)}; conflicts {sum(i['conflicts'] for i in items)}",
           "", "| Stage | seconds |", "|---|---|"]
    out += [f"| {k} | {v:.1f} |" for k, v in sorted(stage.items(), key=lambda kv: -kv[1])]
    out += ["", "| Item | status | agents | rows | quarantined | model calls | OCR pages (cached) | s |",
            "|---|---|---|---|---|---|---|---|"]
    for i in items:
        out.append(f"| {i['item']} | {i['status']} | {','.join(i['agents']) or '-'} | "
                   f"{sum(i['inserted'].values())} | {i['quarantined']} | {i['model_calls']} | "
                   f"{i['ocr_pages']} ({i['ocr_cache_hits']}) | {i['seconds']} |")
    manual = [i for i in items if i["manual"] or i["status"] in ("manual_pending", "failed", "blocked")]
    if manual:
        out += ["", "Manual interventions needed:"]
        out += [f"- `{i['item']}` ({i['status']}): {MANUAL_PURPOSE.get(i['item'], i.get('error') or '')}"
                for i in manual]
    text = "\n".join(out)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
