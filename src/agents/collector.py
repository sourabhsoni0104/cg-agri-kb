"""Collector agent: fetch plan item -> raw file on disk + manifest row.

Deterministic. No model in the loop: deciding *whether* to fetch is a policy
question (robots.txt, rate limits, licence, the fetch plan) and the answers
must be auditable, not sampled.

Decisions it makes, all by rule:
  - skip: identical bytes already collected (sha256 match) and not a refresh item
  - blocked: robots.txt disallows the URL for our user agent
  - manual_pending: a CAPTCHA or login gated item whose file a human has not placed yet
  - retry: transient HTTP failure (timeout, 429, 5xx), exponential backoff, max 3 attempts
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import pathlib
import time
import urllib.parse
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import date

import requests
import yaml

from src import settings
from src.agents.base import Trace

AGENT = "collector"

MANIFEST_FIELDS = ["doc_id", "file", "source_id", "url", "collected_on", "modality",
                   "language", "licence", "commodities", "pages", "sha256", "notes", "title"]

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3


@dataclass
class Collected:
    item_id: str
    status: str                      # collected | unchanged | blocked | manual_pending | failed
    manifest_row: dict | None = None
    manual: bool = False
    attempts: int = 0
    message: str = ""
    trace: list = field(default_factory=list)


def load_registry() -> dict[str, dict]:
    reg = yaml.safe_load(settings.SOURCES_YAML.read_text(encoding="utf-8"))
    return {s["id"]: s for s in reg["sources"]}


def load_plan(path: pathlib.Path | None = None) -> dict:
    plan = yaml.safe_load((path or settings.FETCH_PLAN_YAML).read_text(encoding="utf-8"))
    reg = load_registry()
    for it in plan["items"]:
        if it["source_id"] not in reg:
            raise ValueError(f"fetch plan item {it['id']} names unknown source {it['source_id']}")
    return plan


# ------------------------------------------------------------------ manifest

def read_manifest() -> dict[str, dict]:
    if not settings.MANIFEST_CSV.exists():
        return {}
    with open(settings.MANIFEST_CSV, encoding="utf-8", newline="") as fh:
        return {r["doc_id"]: r for r in csv.DictReader(fh)}


def write_manifest(rows: dict[str, dict]) -> None:
    settings.MANIFEST_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.MANIFEST_CSV, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows.values(), key=lambda r: r["doc_id"]):
            w.writerow(r)


# ------------------------------------------------------------------ politeness

class Politeness:
    """robots.txt cache plus a per host minimum interval between requests."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last: dict[str, float] = {}

    def allowed(self, url: str) -> bool:
        host = urllib.parse.urlsplit(url)
        base = f"{host.scheme}://{host.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = requests.get(base + "/robots.txt", timeout=15,
                                 headers={"User-Agent": settings.USER_AGENT})
                # A missing robots.txt (404) or one served as an HTML error
                # page means no rules were published, so everything is allowed.
                if r.status_code == 200 and "<html" not in r.text[:200].lower():
                    rp.parse(r.text.splitlines())
                else:
                    rp = None
            except requests.RequestException:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(settings.USER_AGENT, url)

    def wait(self, url: str) -> None:
        host = urllib.parse.urlsplit(url).netloc
        dt = time.monotonic() - self._last.get(host, 0.0)
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)
        self._last[host] = time.monotonic()


def _get(url: str, polite: Politeness, trace: Trace, params: dict | None = None) -> tuple[bytes, str, int]:
    last_err = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        polite.wait(url)
        try:
            r = requests.get(url, params=params, timeout=90,
                             headers={"User-Agent": settings.USER_AGENT})
            if r.status_code in RETRYABLE_STATUS:
                last_err = f"HTTP {r.status_code}"
                raise requests.HTTPError(last_err)
            r.raise_for_status()
            return r.content, r.headers.get("content-type", ""), attempt
        except requests.RequestException as e:
            last_err = str(e)
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status is not None and status not in RETRYABLE_STATUS:
                raise
            if attempt < MAX_ATTEMPTS:
                trace.retry(AGENT, "http_get", attempt, last_err)
                time.sleep(2 ** attempt)
    raise RuntimeError(f"gave up after {MAX_ATTEMPTS} attempts: {last_err}")


# ------------------------------------------------------------------ API adapters
# Each adapter turns fetch plan params into one stored artifact. The artifact
# is then routed like any other file, so an API source and a downloaded CSV go
# through the same structured data agent.

def _nasa_power_daily(params: dict, polite: Politeness, trace: Trace) -> tuple[bytes, str, int]:
    """One CSV with a district/lat/lon column per point, so the downstream
    agent sees an ordinary long format table."""
    out = io.StringIO()
    w = None
    attempts = 0
    for pt in _points(params):
        url = "https://power.larc.nasa.gov/api/temporal/daily/point"
        q = {"parameters": ",".join(params["parameters"]), "community": "AG",
             "longitude": pt["lon"], "latitude": pt["lat"], "start": params["start"],
             "end": params["end"], "format": "JSON"}
        body, _, a = _get(url, polite, trace, params=q)
        attempts += a
        js = json.loads(body)
        series = js["properties"]["parameter"]
        days = sorted(next(iter(series.values())).keys())
        if w is None:
            w = csv.writer(out)
            w.writerow(["district", "latitude", "longitude", "date", *params["parameters"]])
        for d in days:
            vals = [series[p].get(d) for p in params["parameters"]]
            # NASA POWER encodes missing as -999. Blank it here so no consumer
            # can mistake the sentinel for a measurement.
            vals = ["" if v is None or v <= -999 else v for v in vals]
            w.writerow([pt["district"], pt["lat"], pt["lon"], f"{d[:4]}-{d[4:6]}-{d[6:]}", *vals])
    return out.getvalue().encode("utf-8"), "text/csv", attempts


def _points(params: dict) -> list[dict]:
    """Point list from the plan, or from a CSV of district headquarters
    (data/geo/district_hq.csv: district_name, latitude, longitude)."""
    if params.get("points"):
        return params["points"]
    with open(settings.ROOT / params["points_file"], encoding="utf-8") as fh:
        return [{"district": r["district_name"], "lat": float(r["latitude"]),
                 "lon": float(r["longitude"])} for r in csv.DictReader(fh)]


def _data_gov_in(params: dict, polite: Politeness, trace: Trace) -> tuple[bytes, str, int]:
    """One CSV from an OGD resource, paged with offset until a short page or
    `max_records`. Every filter in the plan is sent as filters[<field>]."""
    key = settings.data_gov_in_key()
    if not key:
        raise PermissionError("DATA_GOV_IN_API_KEY is not set; the public sample key is "
                              "rate limited. Register at data.gov.in for a personal key.")
    url = f"https://api.data.gov.in/resource/{params['resource']}"
    limit = int(params.get("limit", 500))
    cap = int(params.get("max_records", limit))
    header, rows, attempts, offset = None, [], 0, 0
    while offset < cap:
        q = {"api-key": key, "format": "csv", "limit": limit, "offset": offset}
        for k, v in (params.get("filters") or {}).items():
            q[f"filters[{k}]"] = v
        body, _, a = _get(url, polite, trace, params=q)
        attempts += a
        text = body.decode("utf-8-sig", errors="replace")
        if text.lstrip().startswith("{"):          # JSON error body ("Rate limit exceeded")
            raise RuntimeError(f"data.gov.in: {text.strip()[:200]}")
        lines = text.splitlines()
        if not lines:
            break
        if header is None:
            header = lines[0]
        page = [l for l in lines[1:] if l.strip()]
        rows += page
        if len(page) < limit:
            break
        offset += limit
    trace.decision(AGENT, "ogd_paging", records=len(rows), pages=offset // limit + 1)
    return ("\n".join([header or ""] + rows) + "\n").encode("utf-8"), "text/csv", attempts


API_ADAPTERS = {"nasa_power_daily": (_nasa_power_daily, ".csv"),
                "data_gov_in": (_data_gov_in, ".csv")}


# ------------------------------------------------------------------ agent

def _page_count(path: pathlib.Path) -> str:
    if path.suffix.lower() != ".pdf":
        return ""
    try:
        import pymupdf
        with pymupdf.open(path) as d:
            return str(len(d))
    except Exception:
        return ""


def _suffix_for(url: str, content_type: str) -> str:
    suf = pathlib.Path(urllib.parse.urlsplit(url).path).suffix.lower()
    if suf in {".pdf", ".csv", ".json", ".xlsx", ".xls", ".html", ".htm", ".xml"}:
        return suf
    ct = content_type.lower()
    for k, s in (("pdf", ".pdf"), ("html", ".html"), ("json", ".json"), ("csv", ".csv")):
        if k in ct:
            return s
    return ".bin"


class CollectorAgent:
    name = AGENT

    def __init__(self, min_interval: float | None = None, plan: dict | None = None):
        self.plan = plan or load_plan()
        self.registry = load_registry()
        mi = min_interval if min_interval is not None else \
            self.plan.get("defaults", {}).get("min_interval_seconds", 3)
        self.polite = Politeness(mi)

    def collect(self, item: dict, manifest: dict[str, dict]) -> Collected:
        trace = Trace()
        src = self.registry[item["source_id"]]
        kind = item["kind"]
        trace.decision(AGENT, "select_fetch_method", kind=kind, item=item["id"],
                       source=item["source_id"])

        try:
            if kind == "manual":
                p = settings.ROOT / item["file"]
                if not p.exists():
                    trace.decision(AGENT, "manual_pending", file=item["file"],
                                   reason=item.get("notes", "").strip()[:200])
                    return Collected(item["id"], "manual_pending", manual=True,
                                     message=f"waiting for a human to place {item['file']}",
                                     trace=trace.steps)
                body, ctype, attempts, url = p.read_bytes(), "", 0, src["base_url"]
                trace.decision(AGENT, "manual_file_present", decided_by="human", file=item["file"])
            elif kind == "download":
                url = item["url"]
                if not self.polite.allowed(url):
                    trace.decision(AGENT, "blocked_by_robots", url=url)
                    return Collected(item["id"], "blocked", message="robots.txt disallows",
                                     trace=trace.steps)
                with trace.tool(AGENT, "http_get", url=url) as res:
                    body, ctype, attempts = _get(url, self.polite, trace)
                    res.update(bytes=len(body), content_type=ctype, attempts=attempts)
            elif kind == "api":
                fn, _ = API_ADAPTERS[item["adapter"]]
                url = src["base_url"]
                with trace.tool(AGENT, f"api.{item['adapter']}", **{
                        k: v for k, v in item["params"].items() if k != "points"},
                        points=len(_points(item["params"])) if item["adapter"] == "nasa_power_daily"
                        else 0) as res:
                    body, ctype, attempts = fn(item["params"], self.polite, trace)
                    res.update(bytes=len(body), attempts=attempts)
            else:
                raise ValueError(f"unknown kind {kind}")
        except Exception as e:
            trace.error(AGENT, "fetch_failed", str(e))
            return Collected(item["id"], "failed", message=str(e), trace=trace.steps,
                             manual=kind == "manual")

        sha = hashlib.sha256(body).hexdigest()
        doc_id = f"{item['id']}@{sha[:8]}"
        if kind == "manual":
            path = settings.ROOT / item["file"]
        else:
            suffix = API_ADAPTERS[item["adapter"]][1] if kind == "api" else _suffix_for(url, ctype)
            path = settings.RAW_DIR / item["source_id"] / f"{item['id']}_{sha[:8]}{suffix}"

        if doc_id in manifest and path.exists():
            trace.decision(AGENT, "skip_unchanged", sha256=sha[:16],
                           reason="identical bytes already collected")
            return Collected(item["id"], "unchanged", manifest_row=manifest[doc_id],
                             attempts=attempts, manual=kind == "manual", trace=trace.steps)

        path.parent.mkdir(parents=True, exist_ok=True)
        if kind != "manual":
            path.write_bytes(body)

        row = {
            "doc_id": doc_id,
            "file": str(path.relative_to(settings.ROOT)),
            "source_id": item["source_id"],
            "url": url if kind != "api" else f"{url} {json.dumps(item['params'], ensure_ascii=False)}",
            "collected_on": date.today().isoformat(),
            "modality": src["modality"],      # registry expectation; router records the actual
            "language": item.get("language_hint", ""),
            "licence": src["licence"],
            "commodities": ";".join(item.get("commodities", [])),
            "pages": _page_count(path),
            "sha256": sha,
            "notes": " ".join(str(item.get("notes", "")).split()),
            "title": item.get("title", ""),
        }
        trace.output(AGENT, "manifest_row", doc_id=doc_id, file=row["file"], pages=row["pages"])
        return Collected(item["id"], "collected", manifest_row=row, attempts=attempts,
                         manual=kind == "manual", trace=trace.steps)

    def run(self, only: list[str] | None = None) -> list[Collected]:
        manifest = read_manifest()
        out = []
        for item in self.plan["items"]:
            if only and item["id"] not in only:
                continue
            c = self.collect(item, manifest)
            if c.manifest_row:
                manifest[c.manifest_row["doc_id"]] = c.manifest_row
            out.append(c)
        write_manifest(manifest)
        return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run the collector agent over the fetch plan.")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    for c in CollectorAgent().run(args.only):
        print(f"{c.status:15s} {c.item_id:40s} {c.message[:80]}")
