"""v3 spatio-temporal analysis: three relationships, maps and an animation.

    python -m src.analytics.run [--db db/snapshots/agri_v3.db] [--out reports/figures]

Relationships (each computed from the knowledge base, every number reported
with its n):
  R1 spatial          Where storage is and where paddy is: division shares of
                      the KMS 2024-25 paddy estimate, CGSWC warehouse branches
                      and CGMFP (forest produce) godown capacity; rank
                      correlation of estimate and branches across districts.
  R2 spatio-temporal  Where the 2023-24 -> 2024-25 rise in the paddy estimate
                      went: change by district and division, mapped.
  R3 temporal         Did the monsoon explain it? Kharif rainfall 2023 vs 2024
                      by district, and its rank correlation with the change in
                      the estimate (weather as the confound control).

Outputs: PNG figures at 300 dpi, an animated GIF of the 2024 monsoon week by
week, and evaluation/results/analysis.json with every number quoted in the
documentation.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict

import matplotlib
import matplotlib.lines

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

from src import settings  # noqa: E402
from src.analytics import geo  # noqa: E402

DIVISIONS = ["Raipur", "Durg", "Bilaspur", "Surguja", "Bastar"]
DIV_COLORS = {"Raipur": "#2f6db5", "Durg": "#1b7f5b", "Bilaspur": "#c99a2e",
              "Surguja": "#7a4fa3", "Bastar": "#c2532b"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": geo.GRID,
                     "axes.labelcolor": geo.INK, "xtick.color": geo.MUTED, "ytick.color": geo.MUTED,
                     "axes.spines.top": False, "axes.spines.right": False})


def q(con, sql, *a):
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute(sql, a).fetchall()]


def estimates(con, year):
    rows = q(con, """SELECT l.district_code c, pr.quantity_mt v FROM procurement pr
                     JOIN location l USING(location_id) JOIN commodity co USING(commodity_id)
                     WHERE pr.quantity_kind='estimated' AND pr.kms_year=? AND co.commodity_key='paddy'
                       AND l.district_code<>'CG-ALL'""", year)
    return {r["c"]: r["v"] for r in rows}


def storage(con):
    swc = q(con, """SELECT l.district_code c, COUNT(*) n FROM storage s JOIN location l USING(location_id)
                    JOIN source so ON so.source_id=s.source_id WHERE so.source_key='cgswc' GROUP BY 1""")
    mfp = q(con, """SELECT l.district_code c, SUM(capacity_value) bags, COUNT(*) n FROM storage s
                    JOIN location l USING(location_id) WHERE capacity_unit='standard_bag' GROUP BY 1""")
    return {r["c"]: r["n"] for r in swc}, {r["c"]: r["bags"] for r in mfp}, {r["c"]: r["n"] for r in mfp}


def rain(con, start, end):
    rows = q(con, """SELECT l.district_code c, SUM(precipitation_mm) mm, COUNT(*) n,
                            SUM(precipitation_mm >= 2.5) rainy
                     FROM weather_observation w JOIN location l USING(location_id)
                     WHERE observation_date BETWEEN ? AND ? GROUP BY 1""", start, end)
    days = (np.datetime64(end) - np.datetime64(start)).astype(int) + 1
    return {r["c"]: r["mm"] for r in rows if r["n"] >= 0.9 * days}, \
        {r["c"]: r["rainy"] for r in rows if r["n"] >= 0.9 * days}


def share_by_division(values: dict[str, float], D) -> dict[str, float]:
    tot = sum(v for v in values.values() if v)
    out = defaultdict(float)
    for c, v in values.items():
        if v and c in D:
            out[D[c].division] += v
    return {k: round(100 * out[k] / tot, 1) if tot else 0.0 for k in DIVISIONS}


def save(fig, path):
    fig.savefig(path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ figures

def fig_study_area(out, D, n_by_kind):
    fig = plt.figure(figsize=(6.4, 7.2))
    ax = fig.add_axes([0.02, 0.08, 0.96, 0.86])
    vals = {}
    for c, d in D.items():
        vals[d.parent] = DIVISIONS.index(d.division)
    cmap = matplotlib.colors.ListedColormap([DIV_COLORS[k] for k in DIVISIONS])
    geo.choropleth(ax, vals, cmap=cmap, norm=matplotlib.colors.BoundaryNorm(np.arange(-0.5, 5.5), 5))
    for p in ax.patches:
        p.set_alpha(0.55)
    geo.hq_points(ax, labels=list(D), label_size=6)
    geo.base_axes(ax, "Chhattisgarh: 33 districts, 5 revenue divisions")
    handles = [matplotlib.patches.Patch(color=DIV_COLORS[k], alpha=0.55, label=f"{k} division") for k in DIVISIONS]
    ax.legend(handles=handles, loc="center right", bbox_to_anchor=(1.0, 0.47), frameon=False, fontsize=8)
    ax.text(80.2, 23.95, "\n".join(n_by_kind), fontsize=7.5, color=geo.INK, va="top")
    geo.india_inset(fig, (0.66, 0.10, 0.30, 0.24))
    geo.footer(fig)
    save(fig, out / "fig01_study_area.png")


def fig_estimate_maps(out, D, e23, e24, chg_pct):
    fig = plt.figure(figsize=(11.5, 6.4))
    ax1 = fig.add_axes([0.0, 0.08, 0.46, 0.84])
    ax2 = fig.add_axes([0.50, 0.08, 0.48, 0.84])
    # Proportional circles, one per district: the five 2022 districts keep
    # their own value instead of inflating their 2021 parent polygon.
    geo.choropleth(ax1, {}, missing="#f1f3f5", edge="white")
    geo.outline(ax1, lw=0.7)
    mx = max(e24.values())
    for c, v in e24.items():
        ax1.scatter([D[c].lon], [D[c].lat], s=900 * v / mx, color=DIV_COLORS[D[c].division], alpha=0.8,
                    edgecolor="white", linewidth=0.6, zorder=4)
    top = sorted(e24, key=e24.get, reverse=True)[:6] + sorted(e24, key=e24.get)[:2]
    geo.hq_points(ax1, sizes={c: 0 for c in D}, labels=top, label_size=7)
    for v in (2e5, 6e5, 12e5):
        ax1.scatter([], [], s=900 * v / mx, color="#9aa5b1", alpha=0.6, edgecolor="white",
                    label=f"{v / 1e5:.0f} lakh t")
    ax1.legend(loc="lower right", frameon=False, fontsize=7.5, labelspacing=1.6, borderpad=1.2,
               title="estimate", title_fontsize=7.5)
    geo.base_axes(ax1, "Estimated paddy procurement, KMS 2024-25 (33 districts)")
    a, b = geo.parent_values(e23), geo.parent_values(e24)
    pc = {k: 100 * (b[k] - a[k]) / a[k] for k in b if k in a and a[k]}
    lim = max(abs(v) for v in pc.values())
    sm2 = geo.choropleth(ax2, pc, cmap="RdBu", norm=matplotlib.colors.TwoSlopeNorm(0, -lim, lim))
    lab = sorted(chg_pct, key=chg_pct.get)[:3] + sorted(chg_pct, key=chg_pct.get)[-3:]
    geo.hq_points(ax2, labels=lab, label_size=7)
    geo.base_axes(ax2, "Change, KMS 2023-24 to 2024-25")
    cb2 = fig.colorbar(sm2, ax=ax2, shrink=0.55, pad=0.0)
    cb2.set_label("% change in estimate (2021 district polygon)", fontsize=8)
    geo.footer(fig, "Source: FCS KMS paddy procurement policies 2023-24 and 2024-25, appendix 3 "
               "(scanned Hindi tables, read by two OCR engines; columns sum to the printed totals). "
               "Circle colour = revenue division. " + geo.ATTRIBUTION)
    save(fig, out / "fig05_estimate_maps.png")


def fig_division_change(out, div_change, div_share_of_rise):
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    y = np.arange(len(DIVISIONS))
    vals = [div_change[d] / 1e5 for d in DIVISIONS]
    ax.barh(y, vals, color=[DIV_COLORS[d] for d in DIVISIONS], height=0.6)
    for i, d in enumerate(DIVISIONS):
        ax.text(vals[i] + 0.1, i, f"+{vals[i]:.1f} lakh t ({div_share_of_rise[d]:.0f}% of the rise)",
                va="center", fontsize=8, color=geo.INK)
    ax.set_yticks(y, [f"{d}" for d in DIVISIONS])
    ax.invert_yaxis()
    ax.set_xlabel("increase in estimated paddy procurement, KMS 2023-24 to 2024-25 (lakh t)")
    ax.set_xlim(0, max(vals) * 1.7)
    ax.grid(axis="x", color=geo.GRID, linewidth=0.6)
    ax.set_title("The 30 lakh t rise went to the plains", loc="left", fontweight="bold", color=geo.INK)
    save(fig, out / "fig06_division_change.png")


def fig_storage(out, D, e24, swc, mfp_bags, shares):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.0), gridspec_kw={"width_ratios": [1.15, 1]})
    for c, v in e24.items():
        a1.scatter(v / 1e5, swc.get(c, 0), color=DIV_COLORS[D[c].division], s=28, edgecolor="white",
                   linewidth=0.5, zorder=3)
        if v > 9e5 or swc.get(c, 0) >= 8:
            a1.annotate(D[c].name, (v / 1e5, swc.get(c, 0)), xytext=(3, 3), textcoords="offset points",
                        fontsize=7)
    a1.set_xlabel("estimated paddy procurement, KMS 2024-25 (lakh t)")
    a1.set_ylabel("CGSWC warehouse branches (resolved)")
    a1.grid(color=geo.GRID, linewidth=0.6)
    a1.set_title("Warehouse branches vs paddy, by district (n = 33)", loc="left", fontweight="bold")
    kinds = ["paddy estimate", "CGSWC branches", "CGMFP godown capacity"]
    x = np.arange(len(kinds))
    left = np.zeros(len(kinds))
    for d in DIVISIONS:
        v = np.array([shares["estimate"][d], shares["swc"][d], shares["mfp"][d]])
        a2.barh(x, v, left=left, color=DIV_COLORS[d], height=0.55, label=d)
        for i in range(len(kinds)):
            if v[i] >= 7:
                a2.text(left[i] + v[i] / 2, i, f"{v[i]:.0f}%", ha="center", va="center", fontsize=7.5,
                        color="white")
        left += v
    a2.set_yticks(x, kinds)
    a2.invert_yaxis()
    a2.set_xlabel("share of the state total (%)")
    a2.legend(ncol=5, fontsize=7, frameon=False, loc="upper center", bbox_to_anchor=(0.45, -0.18))
    a2.set_title("Shares by division", loc="left", fontweight="bold")
    fig.tight_layout()
    save(fig, out / "fig07_storage_vs_procurement.png")


def fig_rain(out, D, r23, r24, chg_rain, chg_est, rho, pval):
    fig = plt.figure(figsize=(12, 5.2))
    vmax = max(max(r23.values()), max(r24.values()))
    for i, (yr, r) in enumerate((("2023", r23), ("2024", r24))):
        ax = fig.add_axes([0.0 + 0.27 * i, 0.08, 0.27, 0.82])
        # Point values: the mean over a polygon's districts.
        pv, cnt = defaultdict(float), defaultdict(int)
        for c, v in r.items():
            pv[D[c].parent] += v
            cnt[D[c].parent] += 1
        sm = geo.choropleth(ax, {k: pv[k] / cnt[k] for k in pv}, cmap="Blues", vmin=600, vmax=vmax)
        geo.hq_points(ax, color=geo.INK)
        geo.base_axes(ax, f"Kharif rainfall {yr} (Jun-Oct)")
    cb = fig.colorbar(sm, ax=fig.axes[:2], shrink=0.5, pad=0.01, location="bottom")
    cb.set_label("mm at the district headquarters' grid cell (NASA POWER)", fontsize=8)
    ax = fig.add_axes([0.60, 0.16, 0.38, 0.72])
    xs = [chg_rain[c] for c in chg_est if c in chg_rain]
    ys = [chg_est[c] for c in chg_est if c in chg_rain]
    cs = [DIV_COLORS[D[c].division] for c in chg_est if c in chg_rain]
    ax.scatter(xs, ys, c=cs, s=26, edgecolor="white", linewidth=0.5)
    ax.axhline(0, color=geo.GRID)
    ax.axvline(0, color=geo.GRID)
    ax.set_xlabel("change in kharif rainfall 2023 to 2024 (%)")
    ax.set_ylabel("change in paddy estimate 2023-24 to 2024-25 (%)")
    ax.set_title(f"Estimate rose most where kharif rain fell: Spearman rho = {rho:.2f} (p = {pval:.2f}, n = {len(xs)})",
                 loc="left", fontweight="bold", fontsize=9)
    ax.grid(color=geo.GRID, linewidth=0.6)
    ax.legend(handles=[matplotlib.lines.Line2D([], [], marker="o", ls="", color=DIV_COLORS[d], label=d)
                       for d in DIVISIONS], frameon=False, fontsize=7, ncol=5, loc="upper center",
              bbox_to_anchor=(0.5, -0.12))
    geo.footer(fig)
    save(fig, out / "fig08_rainfall.png")


def monsoon_gif(con, out, D, year="2024"):
    """Weekly rainfall at the 33 district points, June-October, one frame a week."""
    from PIL import Image
    rows = q(con, f"""SELECT l.district_code c, strftime('%W', observation_date) wk,
                             MIN(observation_date) d0, SUM(precipitation_mm) mm
                      FROM weather_observation w JOIN location l USING(location_id)
                      WHERE observation_date BETWEEN '{year}-06-01' AND '{year}-10-31'
                      GROUP BY 1, 2 ORDER BY 2""")
    weeks = sorted({r["wk"] for r in rows})
    by = defaultdict(dict)
    start = {}
    for r in rows:
        by[r["wk"]][r["c"]] = r["mm"]
        start[r["wk"]] = min(start.get(r["wk"], r["d0"]), r["d0"])
    cum = defaultdict(float)
    frames = []
    vmax = 200
    for wk in weeks:
        for c, v in by[wk].items():
            cum[c] += v
        fig = plt.figure(figsize=(5.2, 6.0), dpi=110)
        ax = fig.add_axes([0.02, 0.06, 0.96, 0.84])
        geo.choropleth(ax, {}, missing="#f3f5f7", edge="#c9d1d9")
        geo.outline(ax, lw=0.8)
        for c, d in D.items():
            v = by[wk].get(c, 0)
            ax.scatter([d.lon], [d.lat], s=8 + 3.2 * min(v, vmax), color=plt.get_cmap("Blues")(0.35 + 0.65 * min(v, vmax) / vmax),
                       edgecolor="white", linewidth=0.4, zorder=4, alpha=0.9)
        geo.base_axes(ax)
        tot = np.mean(list(cum.values()))
        fig.text(0.03, 0.95, f"Monsoon {year}: rain in the week from {start[wk]}", fontsize=10.5,
                 fontweight="bold", color=geo.INK)
        fig.text(0.03, 0.915, f"mean season total so far {tot:,.0f} mm  ·  dot area = weekly rain (33 district HQs)",
                 fontsize=7.5, color=geo.MUTED)
        fig.text(0.03, 0.02, "NASA POWER daily, via the structured data agent. Boundaries: geoBoundaries (ODbL).",
                 fontsize=6, color=geo.MUTED)
        fig.canvas.draw()
        frames.append(Image.fromarray(np.asarray(fig.canvas.buffer_rgba())).convert("P", palette=Image.ADAPTIVE))
        plt.close(fig)
    if frames:
        frames[0].save(out / f"anim_monsoon_{year}.gif", save_all=True, append_images=frames[1:],
                       duration=650, loop=0)
    return len(frames)


# ------------------------------------------------------------------ main

def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(settings.DB_DIR / "snapshots" / "agri_v3.db"))
    ap.add_argument("--out", default=str(settings.ROOT / "reports" / "figures"))
    ap.add_argument("--no-gif", action="store_true")
    args = ap.parse_args(argv)
    import pathlib
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(args.db)
    D = geo.districts()

    e23, e24 = estimates(con, "2023-24"), estimates(con, "2024-25")
    both = sorted(set(e23) & set(e24))
    chg = {c: e24[c] - e23[c] for c in both}
    chg_pct = {c: 100 * chg[c] / e23[c] for c in both}
    swc, mfp_bags, mfp_n = storage(con)

    # R1
    shares = {"estimate": share_by_division(e24, D), "swc": share_by_division(swc, D),
              "mfp": share_by_division(mfp_bags, D)}
    rho1, p1 = spearmanr([e24[c] for c in e24], [swc.get(c, 0) for c in e24])
    per_lakh = {D[c].name: round(1e5 * swc.get(c, 0) / e24[c], 2) for c in e24}
    # R2
    rise = sum(chg.values())
    div_change = defaultdict(float)
    for c, v in chg.items():
        div_change[D[c].division] += v
    div_share = {d: 100 * div_change[d] / rise for d in DIVISIONS}
    div_pct = {}
    for d in DIVISIONS:
        a = sum(e23[c] for c in both if D[c].division == d)
        div_pct[d] = round(100 * div_change[d] / a, 1) if a else None
    declines = sorted([D[c].name for c in both if chg[c] < 0])
    top5 = sorted(both, key=chg.get, reverse=True)[:5]
    # R3
    r23, rd23 = rain(con, "2023-06-01", "2023-10-31")
    r24, rd24 = rain(con, "2024-06-01", "2024-10-31")
    chg_rain = {c: 100 * (r24[c] - r23[c]) / r23[c] for c in r23 if c in r24}
    common = [c for c in both if c in chg_rain]
    rho3, p3 = spearmanr([chg_rain[c] for c in common], [chg_pct[c] for c in common]) if common else (float("nan"),) * 2
    w23, wd23 = rain(con, "2023-11-01", "2024-01-31")
    w24, wd24 = rain(con, "2024-11-01", "2025-01-31")

    res = {
        "db": settings.rel(args.db),
        "n_districts_estimates": {"2023-24": len(e23), "2024-25": len(e24), "both": len(both)},
        "statewide_estimate_t": {"2023-24": sum(e23.values()), "2024-25": sum(e24.values()),
                                 "change_t": rise, "change_pct": round(100 * rise / sum(e23.values()), 1)
                                 if e23 else None},
        "R1_spatial_storage": {
            "division_share_pct": shares, "spearman_estimate_vs_swc_branches": round(rho1, 2),
            "p_value": round(p1, 3), "n": len(e24), "swc_branches_resolved": sum(swc.values()),
            "mfp_godowns": sum(mfp_n.values()), "mfp_capacity_bags": sum(mfp_bags.values()),
            "districts_with_no_swc_branch": sorted(D[c].name for c in e24 if not swc.get(c)),
            "swc_branches_per_lakh_t": per_lakh},
        "R2_spatiotemporal_change": {
            "division_change_t": {d: round(div_change[d]) for d in DIVISIONS},
            "division_share_of_rise_pct": {d: round(div_share[d], 1) for d in DIVISIONS},
            "division_change_pct": div_pct,
            "top5_increase": [{"district": D[c].name, "change_t": round(chg[c]), "from_t": e23[c],
                               "to_t": e24[c], "pct": round(chg_pct[c], 1)} for c in top5],
            "top5_share_of_rise_pct": round(100 * sum(chg[c] for c in top5) / rise, 1) if rise else None,
            "declines": declines, "n": len(both)},
        "R3_rain_confound": {
            "kharif_rain_mean_mm": {"2023": round(np.mean(list(r23.values())), 0) if r23 else None,
                                    "2024": round(np.mean(list(r24.values())), 0) if r24 else None},
            "spearman_rain_change_vs_estimate_change": round(float(rho3), 2),
            "p_value": round(float(p3), 3), "n": len(common),
            "wettest_2024": sorted(((D[c].name, round(v)) for c, v in r24.items()), key=lambda x: -x[1])[:3],
            "procurement_window_rain_mean_mm": {"2023-24": round(np.mean(list(w23.values())), 1) if w23 else None,
                                                "2024-25": round(np.mean(list(w24.values())), 1) if w24 else None},
            "procurement_window_rainy_days_mean": {"2023-24": round(np.mean(list(wd23.values())), 1) if wd23 else None,
                                                   "2024-25": round(np.mean(list(wd24.values())), 1) if wd24 else None}},
    }
    n_kinds = [f"{len(e24)} districts with KMS 2024-25 estimates", f"{len(e23)} with KMS 2023-24 estimates",
               f"{len(r24)} weather points (NASA POWER)", f"{sum(swc.values())} CGSWC branches placed",
               f"{sum(mfp_n.values())} CGMFP godowns"]
    fig_study_area(out, D, n_kinds)
    if e23 and e24:
        fig_estimate_maps(out, D, e23, e24, chg_pct)
        fig_division_change(out, div_change, div_share)
    if e24:
        fig_storage(out, D, e24, swc, mfp_bags, shares)
    if r23 and r24 and common:
        fig_rain(out, D, r23, r24, chg_rain, chg_pct, rho3, p3)
    if not args.no_gif:
        res["gif_frames"] = monsoon_gif(con, out, D)
    (settings.ROOT / "evaluation" / "results" / "analysis.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False, default=float))
    print(json.dumps({k: v for k, v in res.items() if k != "R1_spatial_storage"}, indent=2, default=float))
    return res


if __name__ == "__main__":
    main()
