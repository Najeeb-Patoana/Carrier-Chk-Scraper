from __future__ import annotations

import asyncio
import email.utils
import random
from datetime import datetime, timezone
from typing import Any

import httpx

from .config import (
    API_BASE_URL,
    MAX_RETRIES,
    REQUEST_TIMEOUT,
    RETRY_BASE_SECONDS,
    RETRY_MAX_SECONDS,
    USER_AGENT,
)
from .normalizer import normalize_carrier


class CarrierAPIError(Exception):
    def __init__(self, message: str, *, kind: str = "api_error", status_code: int | None = None,
                 retryable: bool = False):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code
        self.retryable = retryable


class RateLimitError(CarrierAPIError):
    def __init__(self, message: str, *, status_code: int = 429):
        super().__init__(message, kind="rate_limited", status_code=status_code, retryable=True)


class CarrierClient:
    def __init__(self):
        self._client: httpx.AsyncClient | None = None

    async def start(self):
        if self._client is None:
            timeout = httpx.Timeout(REQUEST_TIMEOUT, connect=min(10.0, REQUEST_TIMEOUT))
            limits = httpx.Limits(max_connections=2, max_keepalive_connections=1, keepalive_expiry=30)
            self._client = httpx.AsyncClient(
                timeout=timeout,
                limits=limits,
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                follow_redirects=True,
            )

    async def close(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                parsed = email.utils.parsedate_to_datetime(value)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    @staticmethod
    def _backoff(attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            base = min(retry_after, RETRY_MAX_SECONDS)
        else:
            base = min(RETRY_BASE_SECONDS * (2 ** attempt), RETRY_MAX_SECONDS)
        # Positive jitter only: never retry earlier than the server's requested delay.
        jitter = random.uniform(0.0, min(5.0, max(1.0, base * 0.15)))
        return min(RETRY_MAX_SECONDS + 5.0, base + jitter)

    async def lookup(self, mc_number: str) -> dict[str, Any]:
        if self._client is None:
            await self.start()
        assert self._client is not None
        mc = str(mc_number).strip().upper().removeprefix("MC").strip()
        if not mc.isdigit():
            raise CarrierAPIError("MC number must contain digits only", kind="invalid_mc")

        params = {"type": "mc", "value": mc}
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await self._client.get(API_BASE_URL, params=params)

                if response.status_code == 404:
                    return {"mc_number": mc, "lookup_status": "not_found", "source": "carrierchk.com"}

                if response.status_code == 429:
                    if attempt < MAX_RETRIES:
                        wait = self._backoff(attempt, self._retry_after(response))
                        await asyncio.sleep(wait)
                        continue
                    raise RateLimitError(
                        f"CarrierCHK rate limit persisted after {MAX_RETRIES} retries (HTTP 429)"
                    )

                if response.status_code in (401, 403):
                    raise CarrierAPIError(
                        f"CarrierCHK rejected the request (HTTP {response.status_code})",
                        kind="access_restricted", status_code=response.status_code,
                    )

                if response.status_code >= 500:
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(self._backoff(attempt, None))
                        continue
                    raise CarrierAPIError(
                        f"CarrierCHK server error (HTTP {response.status_code})",
                        kind="server_error", status_code=response.status_code, retryable=True,
                    )

                if response.status_code >= 400:
                    raise CarrierAPIError(
                        f"CarrierCHK returned HTTP {response.status_code}",
                        kind="http_error", status_code=response.status_code,
                    )

                content_type = response.headers.get("content-type", "").lower()
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise CarrierAPIError(
                        f"CarrierCHK returned non-JSON content (HTTP {response.status_code}; {content_type or 'unknown content type'})",
                        kind="unexpected_response", status_code=response.status_code,
                    ) from exc

                if not isinstance(payload, dict):
                    raise CarrierAPIError("CarrierCHK returned an unexpected JSON structure", kind="unexpected_response", status_code=response.status_code)

                carrier = payload.get("carrier")
                if not isinstance(carrier, dict) or not carrier:
                    message = payload.get("message") or payload.get("error")
                    # Only treat an explicit no-record response as not_found.
                    text = str(message or "").lower()
                    if any(term in text for term in ("not found", "no record", "no carrier", "does not exist")):
                        return {"mc_number": mc, "lookup_status": "not_found", "message": str(message), "source": "carrierchk.com"}
                    raise CarrierAPIError(
                        str(message or "CarrierCHK response did not contain a carrier record"),
                        kind="unexpected_response", status_code=response.status_code,
                    )

                try:
                    result = normalize_carrier(payload, mc)
                except Exception as exc:
                    raise CarrierAPIError(
                        f"Normalization failed: {type(exc).__name__}: {exc}",
                        kind="normalization_error", status_code=response.status_code,
                    ) from exc
                return result

            except RateLimitError:
                raise
            except CarrierAPIError:
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(self._backoff(attempt, None))
                    continue
                raise CarrierAPIError(
                    f"CarrierCHK network request failed after {MAX_RETRIES} retries: {type(exc).__name__}",
                    kind="network_error", retryable=True,
                ) from exc
            except httpx.HTTPError as exc:
                raise CarrierAPIError(
                    f"CarrierCHK HTTP client error: {type(exc).__name__}", kind="http_error"
                ) from exc

        raise CarrierAPIError(f"CarrierCHK request failed: {last_error or 'unknown error'}", kind="api_error")
