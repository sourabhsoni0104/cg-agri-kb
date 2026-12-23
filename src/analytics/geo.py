"""District maps of Chhattisgarh drawn from GeoJSON with matplotlib + shapely.

Boundaries (data/geo/, see data/geo/README.md for licences):
  cg_districts_2021.geojson   geoBoundaries IND ADM2 (2021, from the Local
                              Government Directory), ODbL 1.0, 28 polygons
  india_states_2011.geojson   geoBoundaries IND ADM1 (DataMeet / Election
                              Commission), CC BY 2.5 IN, India outline inset
  district_hq.csv             33 district headquarters, division

The five districts created in 2022 have no polygon in the 2021 boundary set.
They are drawn inside their 2021 parent (src/normalisation/districts.csv,
predecessor_district_code) and shown individually as headquarters points, so
no value is ever attached to a boundary it does not belong to.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import PatchCollection  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from shapely.geometry import shape  # noqa: E402

from src import settings  # noqa: E402

GEO = settings.DATA_DIR / "geo"
ATTRIBUTION = ("Boundaries: geoBoundaries IND ADM2 2021 (source: LGD), ODbL; India outline: "
               "geoBoundaries IND ADM1 (DataMeet), CC BY 2.5 IN. Districts created in 2022 lie "
               "within their 2021 parent polygon; dots mark all 33 district headquarters.")

# One palette across every figure of the project.
INK, MUTED, GRID = "#1f2933", "#6b7785", "#d7dde3"
ACCENT, ACCENT2, ACCENT3 = "#1b7f5b", "#c2532b", "#2f6db5"


@dataclass
class District:
    code: str
    name: str
    lat: float
    lon: float
    division: str
    parent: str           # polygon the district is drawn in


def districts() -> dict[str, District]:
    pred = {}
    with open(settings.ROOT / "src" / "normalisation" / "districts.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            pred[r["district_code"]] = r["predecessor_district_code"] or None
    polys = set(polygons())
    out = {}
    with open(GEO / "district_hq.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            c = r["district_code"]
            out[c] = District(c, r["district_name"], float(r["latitude"]), float(r["longitude"]),
                              r["division"], c if c in polys else pred[c])
    return out


_POLY: dict | None = None


def polygons() -> dict:
    global _POLY
    if _POLY is None:
        js = json.loads((GEO / "cg_districts_2021.geojson").read_text(encoding="utf-8"))
        _POLY = {f["properties"]["district_code"]: shape(f["geometry"]) for f in js["features"]}
    return _POLY


def india() -> list:
    js = json.loads((GEO / "india_states_2011.geojson").read_text(encoding="utf-8"))
    return [(f["properties"].get("shapeName"), shape(f["geometry"])) for f in js["features"]]


def _patch(geom, **kw) -> list[PathPatch]:
    geoms = getattr(geom, "geoms", [geom])
    out = []
    for g in geoms:
        verts, codes = [], []
        for ring in [g.exterior, *g.interiors]:
            xy = np.asarray(ring.coords)
            verts += xy.tolist()
            codes += [Path.MOVETO] + [Path.LINETO] * (len(xy) - 2) + [Path.CLOSEPOLY]
        out.append(PathPatch(Path(verts, codes), **kw))
    return out


def parent_values(values: dict[str, float]) -> dict[str, float]:
    """District values summed onto the 2021 polygon each district lies in."""
    d = districts()
    agg: dict[str, float] = {}
    for code, v in values.items():
        if v is None or code not in d:
            continue
        agg[d[code].parent] = agg.get(d[code].parent, 0.0) + v
    return agg


def base_axes(ax, title: str | None = None):
    ax.set_aspect(1 / np.cos(np.radians(21.3)))
    ax.set_xlim(80.15, 84.55)
    ax.set_ylim(17.7, 24.2)
    ax.axis("off")
    if title:
        ax.set_title(title, loc="left", fontsize=12, color=INK, fontweight="bold")


def choropleth(ax, poly_values: dict[str, float], cmap="YlGn", vmin=None, vmax=None,
               norm=None, missing="#eef1f4", edge="white"):
    P = polygons()
    vals = [v for v in poly_values.values() if v is not None] or [0.0, 1.0]
    if norm is None:
        norm = matplotlib.colors.Normalize(vmin if vmin is not None else min(vals),
                                           vmax if vmax is not None else max(vals))
    cm = plt.get_cmap(cmap)
    for code, g in P.items():
        v = poly_values.get(code)
        fc = missing if v is None else cm(norm(v))
        for p in _patch(g, facecolor=fc, edgecolor=edge, linewidth=0.8):
            ax.add_patch(p)
    return matplotlib.cm.ScalarMappable(norm=norm, cmap=cm)


def outline(ax, color=INK, lw=1.0):
    from shapely.ops import unary_union
    # A small buffer closes the slivers left between simplified polygons.
    u = unary_union([g.buffer(0.004) for g in polygons().values()]).buffer(-0.004)
    for p in _patch(u, facecolor="none", edgecolor=color, linewidth=lw):
        ax.add_patch(p)


SHORT = {"CG-MMC": "Mohla-Manpur", "CG-KCG": "Khairagarh", "CG-MCB": "Manendragarh",
         "CG-GPM": "Gaurela-P.-M.", "CG-SBL": "Sarangarh-B.", "CG-JAN": "Janjgir-Champa",
         "CG-BBZ": "Baloda Bazar"}
# Label offsets (points) and alignment where headquarters sit close together.
OFFSET = {"CG-MCB": (-4, -2, "right"), "CG-KOY": (0, 6, "center"), "CG-SRJ": (0, 6, "center"),
          "CG-JAN": (0, -10, "center"), "CG-SKT": (4, -7, "left"), "CG-MUN": (0, 6, "center"),
          "CG-KAB": (-4, 2, "right"), "CG-DUR": (-4, 3, "right"), "CG-RJN": (-4, -8, "right"),
          "CG-RAI": (4, 2, "left"), "CG-MMC": (-4, -2, "right"), "CG-GAR": (4, -8, "left"),
          "CG-DHA": (4, 3, "left"), "CG-BAL": (-4, 3, "right"), "CG-KCG": (-4, 2, "right"),
          "CG-BEM": (4, 3, "left"), "CG-BRP": (-4, 4, "right"), "CG-JAS": (-4, 4, "right")}


def hq_points(ax, sizes: dict[str, float] | None = None, color=INK, labels: list[str] | None = None,
              label_size=6.5, scale=1.0):
    d = districts()
    for code, x in d.items():
        s = (sizes or {}).get(code, 6) * scale
        ax.scatter([x.lon], [x.lat], s=s, color=color, zorder=5, linewidths=0.4, edgecolors="white")
        if labels is not None and code in labels:
            dx, dy, ha = OFFSET.get(code, (3, 2, "left"))
            import matplotlib.patheffects as pe
            ax.annotate(SHORT.get(code, x.name), (x.lon, x.lat), xytext=(dx, dy), textcoords="offset points",
                        fontsize=label_size, color=INK, zorder=6, ha=ha,
                        path_effects=[pe.withStroke(linewidth=2.2, foreground="white")])


def india_inset(fig, rect=(0.68, 0.10, 0.28, 0.26)):
    ax = fig.add_axes(rect)
    for name, g in india():
        hi = (name or "").lower().startswith("chhatt")
        for p in _patch(g, facecolor=ACCENT2 if hi else "#e4e8ec", edgecolor="white", linewidth=0.2):
            ax.add_patch(p)
    ax.set_xlim(67.5, 98)
    ax.set_ylim(6, 37.6)
    ax.set_aspect(1 / np.cos(np.radians(22)))
    ax.axis("off")
    return ax


def footer(fig, text: str = ATTRIBUTION, y=0.01):
    fig.text(0.01, y, text, fontsize=6, color=MUTED, ha="left", va="bottom", wrap=True)
