from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = Path(os.getenv("CARRIER_OUTPUT_DIR", str(PROJECT_ROOT / "output"))).expanduser()
API_BASE_URL = os.getenv("CARRIERCHK_API_URL", "https://carrierchk.com/api/carrier")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "25"))
DEFAULT_REQUEST_DELAY = float(os.getenv("REQUEST_DELAY_SECONDS", "3.0"))
MAX_JOB_SIZE = int(os.getenv("MAX_JOB_SIZE", "5000"))
# Backwards-compatible alias used by older code/UI.
MAX_BATCH_SIZE = MAX_JOB_SIZE
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "5"))
RETRY_BASE_SECONDS = float(os.getenv("RETRY_BASE_SECONDS", "30"))
RETRY_MAX_SECONDS = float(os.getenv("RETRY_MAX_SECONDS", "300"))
PROGRESS_SAVE_EVERY = max(1, int(os.getenv("PROGRESS_SAVE_EVERY", "5")))
RESULTS_SAVE_EVERY = max(1, int(os.getenv("RESULTS_SAVE_EVERY", "25")))
USER_AGENT = os.getenv(
    "CARRIER_USER_AGENT",
    "CarrierLookupCRM/1.0 (API client; contact administrator)",
)
