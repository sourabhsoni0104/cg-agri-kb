"""Ask the knowledge base a question.

    python -m src.query.ask "Which district had the largest estimated paddy procurement in KMS 2024-25?"
    python -m src.query.ask --list                         # what can be asked
    python -m src.query.ask --demo                         # the ten benchmark questions, one after another
    python -m src.query.ask "..." --json                   # machine readable
    python -m src.query.ask "..." --model                  # let the model route unclear questions
    python -m src.query.ask "..." --db db/snapshots/agri_v3.db
"""

from __future__ import annotations

import argparse
import json

import yaml

from src import settings
from src.query.agent import INTENTS, ask


def show(a, as_json=False) -> None:
    if as_json:
        print(json.dumps(a.as_dict(), ensure_ascii=False, indent=2, default=str))
        return
    print(f"\nQ: {a.question}")
    print(f"   intent {a.intent} ({a.kind}, decided by {a.decided_by}), {a.sql_file} {a.params}")
    print(f"A: {a.text}")
    for s in a.sources[:5]:
        print(f"   source: {s['document']}, page {s['page']}")
    print(f"   [{a.seconds:.2f} s]")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?")
    ap.add_argument("--db", default=str(settings.DB_DIR / "snapshots" / "agri_v3.db"))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--demo", action="store_true", help="run the evaluation questions")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--model", action="store_true", help="route unclear questions with the model")
    ap.add_argument("--adapter", default=None)
    args = ap.parse_args(argv)
    if args.list:
        for i in INTENTS:
            print(f"{i.id:26s} {i.kind:16s} {i.description}")
        return
    model = None
    if args.model:
        from src.llm.model import ExtractionModel
        model = ExtractionModel(None, args.adapter)
    if args.demo:
        qs = yaml.safe_load((settings.ROOT / "evaluation" / "queries.yaml").read_text(encoding="utf-8"))
        for q in qs["queries"]:
            show(ask(q["question"], args.db, model), args.json)
        return
    if not args.question:
        ap.error("give a question, or --list / --demo")
    show(ask(args.question, args.db, model), args.json)


if __name__ == "__main__":
    main()
