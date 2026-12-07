"""Runtime configuration, read from environment variables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ESG_DATA_DIR", BASE_DIR / "storage"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = Path(os.getenv("ESG_DB_PATH", DATA_DIR / "esg.db"))
FACTORS_DIR = BASE_DIR / "data" / "factors"
FRAMEWORKS_DIR = BASE_DIR / "data" / "frameworks"

# Optional LLM (Anthropic Messages API). Without a key the platform runs in
# deterministic mode and every LLM call is simply not made (and not counted).
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.getenv("ESG_LLM_MODEL", "claude-sonnet-4-5")
LLM_PRICE_IN_PER_MTOK = float(os.getenv("ESG_LLM_PRICE_IN", "3.0"))
LLM_PRICE_OUT_PER_MTOK = float(os.getenv("ESG_LLM_PRICE_OUT", "15.0"))

# Web research
USER_AGENT = os.getenv("ESG_USER_AGENT", "ESG-Intelligence-Bot/1.0 (+research; respects robots.txt)")
WEB_RATE_LIMIT_SECONDS = float(os.getenv("ESG_WEB_RATE_LIMIT", "1.5"))
WEB_MAX_PAGES = int(os.getenv("ESG_WEB_MAX_PAGES", "5"))
SEARCH_ENDPOINT = os.getenv("ESG_SEARCH_ENDPOINT", "https://html.duckduckgo.com/html/")

# Auth: if set, every /api call (except /api/health) needs header X-API-Key.
API_KEY = os.getenv("ESG_API_KEY", "")

# Retrieval / mapping
AUTOFILL_MIN_SCORE = float(os.getenv("ESG_AUTOFILL_MIN_SCORE", "0.30"))
MAX_AGENT_RETRIES = int(os.getenv("ESG_MAX_RETRIES", "2"))

for d in (DATA_DIR, UPLOAD_DIR):
    d.mkdir(parents=True, exist_ok=True)
