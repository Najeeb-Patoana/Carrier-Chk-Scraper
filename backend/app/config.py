
from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent

OUTPUT_DIR = Path(
    os.getenv("CARRIER_OUTPUT_DIR", str(PROJECT_ROOT / "output"))
)

API_BASE_URL = os.getenv(
    "CARRIERCHK_API_URL",
    "https://carrierchk.com/api/carrier"
)

REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "25"))
DEFAULT_REQUEST_DELAY = float(
    os.getenv("REQUEST_DELAY_SECONDS", "1.0")
)

# Maximum MC numbers allowed in one job (inclusive).
MAX_JOB_SIZE = 5000

# Backwards compatibility with existing imports.
MAX_BATCH_SIZE = MAX_JOB_SIZE

MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

USER_AGENT = os.getenv(
    "CARRIER_USER_AGENT",
    "CarrierLookupCRM/1.0 (API client; contact administrator)"
)
