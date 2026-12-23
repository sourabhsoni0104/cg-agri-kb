"""Evaluation figures from the result files (no number typed by hand).

    python -m src.analytics.eval_figures

Reads evaluation/results/{baseline,adapted,adapted_v2}.json (model harness),
agent_eval_v3.json (workflow evaluation), query_eval_v3.json and
writes PNGs to reports/figures/.
"""

from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from src import settings  # noqa: E402
from src.analytics import geo  # noqa: E402

RES = settings.ROOT / "evaluation" / "results"
OUT = settings.ROOT / "reports" / "figures"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": geo.GRID})
MODEL_COLORS = {"Base model": "#9aa5b1", "Adapter v1": geo.ACCENT, "Adapter v2": geo.ACCENT3}


def load(name):
    p = RES / name
    return json.loads(p.read_text()) if p.exists() else None


def fig_adapter():
    runs = {"Base model": load("baseline.json"), "Adapter v1": load("adapted.json"),
            "Adapter v2": load("adapted_v2.json")}
    metrics = [("f1", "Field F1\n(model output)", "model_view"), ("numeric_accuracy", "Numeric\naccuracy", "model_view"),
               ("record_recall", "Records exactly\nright (recall)", "model_view"),
               ("precision", "Precision of\nloaded fields", "validated_view"),
               ("negative_hallucination_rate", "Negative pages with an\ninvented record (lower = better)", "model_view")]
    fig, ax = plt.subplots(figsize=(8.6, 3.4))
    x = np.arange(len(metrics))
    w = 0.26
    for i, (name, r) in enumerate(runs.items()):
        vals = [r[view][m] for m, _, view in metrics]
        bars = ax.bar(x + (i - 1) * w, vals, w, color=MODEL_COLORS[name], label=name)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.015, f"{v:.2f}", ha="center", fontsize=7)
    ax.set_xticks(x, [m[1] for m in metrics])
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("score (n = 17 held-out spans)")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.13))
    ax.grid(axis="y", color=geo.GRID, linewidth=0.6)
    fig.tight_layout()
    fig.savefig(OUT / "fig09_adapter_vs_base.png", dpi=300, facecolor="white")
    plt.close(fig)


def fig_agents(ev):
    rows = ev["per_agent"]
    names = [r["agent"] for r in rows]
    fig, ax = plt.subplots(figsize=(8.6, 3.2))
    y = np.arange(len(rows))
    for i, (k, c) in enumerate((("precision", geo.ACCENT3), ("recall", geo.ACCENT2), ("f1", geo.ACCENT))):
        vals = [r[k] if r[k] is not None else 0 for r in rows]
        ax.barh(y + (i - 1) * 0.26, vals, 0.26, color=c, label=k.upper() if k == "f1" else k)
    for j, r in enumerate(rows):
        ax.text(1.02, j, f"n = {r['n']}", va="center", fontsize=7.5, color=geo.MUTED)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.15)
    ax.set_xlabel("value-level score against references from the source documents")
    ax.legend(frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=8)
    ax.grid(axis="x", color=geo.GRID, linewidth=0.6)
    fig.tight_layout()
    fig.savefig(OUT / "fig10_per_agent.png", dpi=300, facecolor="white")
    plt.close(fig)


def fig_ocr_engines(ev):
    t = ev.get("appendix_tables") or []
    if not t:
        return
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    labels = [r["table"].replace(" appendix 3 (pages", "\nappendix 3 (pp.") for r in t]
    y = np.arange(len(t))
    ax.barh(y + 0.18, [r["v2_correct"] for r in t], 0.34, color="#9aa5b1",
            label="v2: Tesseract grid only")
    ax.barh(y - 0.18, [r["v3_correct"] for r in t], 0.34, color=geo.ACCENT,
            label="v3: + Surya table engine + column total")
    for j, r in enumerate(t):
        ax.text(r["v3_correct"] + 0.4, j - 0.18, f"{r['v3_correct']}/{r['n']}", va="center", fontsize=8)
        ax.text(r["v2_correct"] + 0.4, j + 0.18, f"{r['v2_correct']}/{r['n']}", va="center", fontsize=8,
                color=geo.MUTED)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 38)
    ax.set_xlabel("district estimates loaded and equal to the page image")
    ax.legend(frameon=False, fontsize=7.5, loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2)
    fig.tight_layout()
    fig.savefig(OUT / "fig11_ocr_engines.png", dpi=300, facecolor="white")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fig_adapter()
    ev = load("results_summary.json")
    if ev:
        fig_agents(ev)
        fig_ocr_engines(ev)
    print("figures written to", settings.rel(OUT))


if __name__ == "__main__":
    main()
