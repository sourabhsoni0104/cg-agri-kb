"""Query evaluation: the benchmark questions through the query agent, scored
against references taken from the sources (evaluation/queries.yaml).

    python -m evaluation.query_eval [--db db/snapshots/agri_v3.db] [--model]

For each question: did the agent choose the right query (routing), is the
answer correct (first rows equal the reference, numbers within tolerance),
and is the source traced (the cited document and page are the reference's)?
Weather references are recomputed here from the raw NASA POWER API files with
pandas, independently of the structured data agent and of SQL.

Writes evaluation/results/query_eval.json and .md.
"""

from __future__ import annotations

import argparse
import json
import pathlib
from datetime import date, timedelta

import pandas as pd
import yaml

from src import settings
from src.query.agent import ask

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE / "results"


def raw_weather() -> pd.DataFrame:
    frames = [pd.read_csv(p) for p in sorted((settings.RAW_DIR / "nasa_power").glob("*.csv"))]
    if not frames:
        raise SystemExit("the collected corpus is not in data/raw/ (it is a release asset): run `bash scripts/fetch_assets.sh corpus` first")
    df = pd.concat(frames).drop_duplicates(["district", "date"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def latest_issue_date() -> str | None:
    cases = yaml.safe_load((HERE / "agents" / "cases.yaml").read_text(encoding="utf-8"))["cases"]
    imd = next(c for c in cases if c["id"] == "imd")
    dates = [str(b["expected_advisory_issue_date"]) for b in imd.get("issues", {}).values()]
    return max(dates) if dates else None


def raw_expectation(spec: dict, answer_rows: list[dict], wx: pd.DataFrame) -> list[dict]:
    k = spec["kind"]
    if k == "rain_rank":
        w = wx[(wx.date >= spec["start"]) & (wx.date <= spec["end"])]
        s = w.groupby("district").PRECTOTCORR.sum().sort_values(ascending=False).head(spec["n"])
        return [{"district_name": d, "rain_mm": round(v, 1)} for d, v in s.items()]
    if k == "rain_change":
        w = wx[wx.date.dt.month.between(6, 10)]
        t = w.groupby(["district", w.date.dt.year]).PRECTOTCORR.sum().unstack()
        a, b = int(spec["year_a"]), int(spec["year_b"])
        pct = (100 * (t[b] - t[a]) / t[a]).sort_values().head(spec["n"])
        return [{"district_name": d, "change_pct": round(v, 1)} for d, v in pct.items()]
    if k == "rain_before_advisory":
        d = latest_issue_date()
        out = []
        for r in answer_rows:
            if str(r.get("issue_date")) != d:
                continue
            end = pd.Timestamp(d)
            w = wx[(wx.district == r["district_name"]) & (wx.date > end - timedelta(days=7)) & (wx.date <= end)]
            out.append({"issue_date": d, "district_name": r["district_name"],
                        "rain_7d_mm": round(w.PRECTOTCORR.sum(), 1)})
        return out or [{"issue_date": d}]
    raise ValueError(k)


def match_rows(got: list[dict], want: list[dict], tol: float) -> tuple[bool, list[str]]:
    problems = []
    if len(got) < len(want):
        problems.append(f"{len(got)} rows, expected at least {len(want)}")
    for i, w in enumerate(want):
        g = got[i] if i < len(got) else {}
        for f, v in w.items():
            gv = g.get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                ok = isinstance(gv, (int, float)) and abs(gv - v) <= max(tol, 0.051 if isinstance(v, float) else tol)
            else:
                ok = str(gv) == str(v)
            if not ok:
                problems.append(f"row {i + 1} {f}: got {gv!r}, expected {v!r}")
    return not problems, problems


def source_traced(ans, spec: dict | None) -> bool | None:
    if not spec:
        return None
    pages = set(spec.get("pages") or [])
    for s in ans.sources:
        if spec.get("document_contains", "") in (s["document"] or "") and (not pages or s["page"] in pages):
            return True
    for r in ans.rows:
        if r.get("page_number") in pages and spec.get("document_contains", "") in (r.get("document_name") or ""):
            return True
    return False


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(settings.DB_DIR / "snapshots" / "agri_v3.db"))
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--label", default="v3")
    args = ap.parse_args(argv)
    spec = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))
    tol = spec.get("tolerance", 0.5)
    model = None
    if args.model:
        from src.llm.model import ExtractionModel
        model = ExtractionModel(None, None)
    wx = raw_weather()
    results = []
    for q in spec["queries"]:
        a = ask(q["question"], args.db, model)
        exp = q.get("expect") or {}
        want = exp.get("rows")
        if exp.get("rows_from_raw"):
            want = raw_expectation(exp["rows_from_raw"], a.rows, wx)
        correct, problems = match_rows(a.rows, want, tol) if want else (None, [])
        traced = source_traced(a, exp.get("source"))
        results.append({"id": q["id"], "type": q["type"], "extra": bool(q.get("extra")),
                        "question": q["question"], "routed_to": a.intent, "expected_intent": q["intent"],
                        "routing_ok": a.intent == q["intent"], "decided_by": a.decided_by,
                        "correct": correct, "source_traced": traced, "problems": problems,
                        "answer": a.text, "expected": want, "sources": a.sources,
                        "sql_file": a.sql_file, "params": a.params, "seconds": a.seconds,
                        "reference": q.get("reference")})
    core = [r for r in results if not r["extra"]]
    summary = {
        "db": settings.rel(args.db), "date": date.today().isoformat(), "queries": len(core),
        "correct": sum(bool(r["correct"]) and r["routing_ok"] for r in core),
        "routing_ok": sum(r["routing_ok"] for r in core),
        "by_type": {t: f"{sum(bool(r['correct']) for r in core if r['type'] == t)}/"
                       f"{sum(1 for r in core if r['type'] == t)}"
                    for t in sorted({r["type"] for r in core})},
        "provenance_traced": f"{sum(r['source_traced'] is True for r in core if r['type'] == 'provenance')}/"
                             f"{sum(1 for r in core if r['type'] == 'provenance')}",
        "sources_traced_all": f"{sum(r['source_traced'] is True for r in core)}/"
                              f"{sum(r['source_traced'] is not None for r in core)}",
        "extra_routing_ok": f"{sum(r['routing_ok'] for r in results if r['extra'])}/"
                            f"{sum(1 for r in results if r['extra'])}",
        "mean_seconds": round(sum(r["seconds"] for r in core) / len(core), 3),
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"query_eval_{args.label}.json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False, default=str))
    md = [f"# Query evaluation ({args.label})", "",
          f"Database `{settings.rel(args.db)}`, {summary['date']}. **{summary['correct']}/{summary['queries']} correct**; "
          f"routing {summary['routing_ok']}/{summary['queries']}; by type {summary['by_type']}; "
          f"provenance traced to a page {summary['provenance_traced']}; mean {summary['mean_seconds']} s per query.",
          "", "| # | type | question | routed to | correct | source traced | answer |", "|---|---|---|---|---|---|---|"]
    for r in results:
        md.append(f"| {r['id']}{' (extra)' if r['extra'] else ''} | {r['type']} | {r['question']} | "
                  f"{r['routed_to']} ({r['decided_by']}) | "
                  f"{'–' if r['correct'] is None else ('yes' if r['correct'] and r['routing_ok'] else 'no')} | "
                  f"{'–' if r['source_traced'] is None else ('yes' if r['source_traced'] else 'no')} | "
                  f"{r['answer'][:220].replace('|', '/')} |")
    fails = [r for r in results if r["problems"]]
    if fails:
        md += ["", "## Differences", ""] + [f"- {r['id']}: " + "; ".join(r["problems"][:6]) for r in fails]
    (RESULTS / f"query_eval_{args.label}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return summary


if __name__ == "__main__":
    main()
