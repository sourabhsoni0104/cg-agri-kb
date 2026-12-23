"""Paths and environment, in one place so no module hard codes a location."""

from __future__ import annotations

import os
import pathlib

# Verify TLS against the operating system's trust store, not only certifi.
# Some government sites (desagri.gov.in) serve an incomplete certificate
# chain that the OS can complete and certifi cannot. Verification stays on.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover
    pass

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_dotenv(path: pathlib.Path) -> None:
    """KEY=VALUE lines from .env into the environment, without overriding
    variables already set. No dependency: the file format is that simple.
    .env is gitignored; .env.example lists the names."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v:
            os.environ.setdefault(k, v)


_load_dotenv(ROOT / ".env")

CONFIG_DIR = ROOT / "config"
SOURCES_YAML = CONFIG_DIR / "sources.yaml"
FETCH_PLAN_YAML = CONFIG_DIR / "fetch_plan.yaml"
SELECTORS_YAML = CONFIG_DIR / "selectors.yaml"

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MANIFEST_CSV = DATA_DIR / "manifest.csv"
TESSDATA_DIR = DATA_DIR / "tessdata"

DB_DIR = ROOT / "db"
SCHEMA_SQL = DB_DIR / "schema.sql"
DEFAULT_DB = ROOT / os.environ.get("AGRI_DB", "agri.db")

RUNS_DIR = ROOT / "runs"
PROMPT_FILE = ROOT / "models" / "configs" / "extraction_prompt.txt"

USER_AGENT = "Mozilla/5.0 (CG-Agri-KB-Research-Crawler; +https://github.com/sourabhsoni0104/cg-agri-kb)"

# Tesseract reads its language models from here. The Hindi model is not part
# of the system package; scripts/setup.sh downloads it.
if TESSDATA_DIR.exists():
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA_DIR))

# Default extraction model. Llama 3.2 3B Instruct: Hindi is an officially
# supported language and the Llama 3.2 Community License permits fine tuning
# and redistribution of adapters with attribution. 4 bit MLX weights so the
# QLoRA adapter trains on the same quantised base it is evaluated on.
DEFAULT_MODEL = os.environ.get("AGRI_MODEL", "mlx-community/Llama-3.2-3B-Instruct-4bit")


def data_gov_in_key() -> str | None:
    """Personal OGD key. The public sample key is rate limited to the point of
    being unusable, which is recorded as an automation barrier."""
    return os.environ.get("DATA_GOV_IN_API_KEY")


def rel(path) -> str:
    """Path relative to the repository root when inside it (no absolute paths
    in generated files)."""
    p = pathlib.Path(path).resolve()
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(path)
