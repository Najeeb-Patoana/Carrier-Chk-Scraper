"""Shared fixtures.

Tests never touch the live CarrierCHK API: every upstream call is served by an
`httpx.MockTransport`, and every test gets its own temporary output directory.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Isolate the output directory before any application module reads its config.
_TMP_OUTPUT = tempfile.mkdtemp(prefix="carrier-tests-")
os.environ["CARRIER_OUTPUT_DIR"] = _TMP_OUTPUT
os.environ.setdefault("REQUEST_DELAY_SECONDS", "0")
os.environ.setdefault("MAX_RETRIES", "2")
os.environ.setdefault("RETRY_BASE_SECONDS", "0.01")
os.environ.setdefault("RETRY_MAX_SECONDS", "3600")
os.environ.setdefault("LOG_LEVEL", "CRITICAL")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app import job_store  # noqa: E402
from app.client import CarrierClient  # noqa: E402


@pytest.fixture()
def output_dir(tmp_path, monkeypatch) -> Path:
    """Point the store at a fresh directory for this test."""
    monkeypatch.setattr(job_store, "OUTPUT_DIR", tmp_path)
    job_store._summary_cache.clear()
    return tmp_path


class RecordingClient(CarrierClient):
    """CarrierClient wired to an in-memory transport, with recorded sleeps."""

    def __init__(self, routes, *, max_retries: int = 1):
        self.routes = routes
        self.sleeps: list[float] = []
        super().__init__(
            transport=httpx.MockTransport(self._handler),
            base_url="https://carrierchk.test/api/carrier",
            max_retries=max_retries,
            sleep=self._sleep,
        )

    async def _sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def _handler(self, request: httpx.Request) -> httpx.Response:
        mc = request.url.params.get("value")
        route = self.routes.get(mc)
        if route is None:
            return httpx.Response(404)
        if isinstance(route, list):
            # A list of responses is consumed in order, then the last repeats.
            index = self._calls.get(mc, 0)
            self._calls[mc] = index + 1
            return route[min(index, len(route) - 1)]
        if callable(route):
            return route(request)
        return route

    _calls: dict[str, int] = {}


@pytest.fixture()
def make_client(output_dir):
    """Every client is paired with a fresh output directory."""

    def build(routes, *, max_retries: int = 1):
        client = RecordingClient(routes, max_retries=max_retries)
        client._calls = {}
        return client

    return build
