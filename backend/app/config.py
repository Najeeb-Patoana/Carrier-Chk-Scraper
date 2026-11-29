from pathlib import Path
import os


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


PROJECT_ROOT = Path(__file__).resolve().parent.parent

OUTPUT_DIR = Path(
    os.getenv("CARRIER_OUTPUT_DIR", str(PROJECT_ROOT / "output"))
).expanduser().resolve()

API_BASE_URL = os.getenv("CARRIERCHK_API_URL", "https://carrierchk.com/api/carrier")

# Request behaviour
REQUEST_TIMEOUT = _env_float("REQUEST_TIMEOUT", 25.0)
DEFAULT_REQUEST_DELAY = _env_float("REQUEST_DELAY_SECONDS", 3.0)
MIN_REQUEST_DELAY = _env_float("MIN_REQUEST_DELAY", 0.5)
MAX_REQUEST_DELAY = _env_float("MAX_REQUEST_DELAY", 3600.0)
MAX_JOB_SIZE = _env_int("MAX_JOB_SIZE", 5000)
# Backwards-compatible alias used by older code/UI.
MAX_BATCH_SIZE = MAX_JOB_SIZE
MAX_RETRIES = _env_int("MAX_RETRIES", 5)
RETRY_BASE_SECONDS = _env_float("RETRY_BASE_SECONDS", 30.0)
RETRY_MAX_SECONDS = _env_float("RETRY_MAX_SECONDS", 300.0)

# Persistence frequency
PROGRESS_SAVE_EVERY = max(1, _env_int("PROGRESS_SAVE_EVERY", 5))
RESULTS_SAVE_EVERY = max(1, _env_int("RESULTS_SAVE_EVERY", 50))

USER_AGENT = os.getenv(
    "CARRIER_USER_AGENT",
    "CarrierLookupCRM/1.0 (API client; contact administrator)",
)

# API surface
# Comma-separated list of allowed browser origins. Empty means "no cross-origin
# browser access" (the Vite dev proxy and same-origin deployments still work).
CORS_ORIGINS = tuple(
    origin.strip()
    for origin in os.getenv("CORS_ALLOW_ORIGINS", "").split(",")
    if origin.strip()
)
# Optional shared-secret protection for /api/*. When unset the API is open,
# which is only appropriate on localhost or a trusted private network.
API_TOKEN = os.getenv("CARRIER_API_TOKEN", "").strip()
# Reject very large request bodies before they are parsed.
MAX_REQUEST_BODY_BYTES = _env_int("MAX_REQUEST_BODY_BYTES", 64 * 1024)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_JSON = _env_bool("LOG_JSON", False)

# Number of job summaries cached in memory to avoid re-reading job.json on
# every dashboard poll.
JOB_LIST_CACHE_SIZE = _env_int("JOB_LIST_CACHE_SIZE", 512)
