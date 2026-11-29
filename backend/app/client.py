from __future__ import annotations

import asyncio
import email.utils
import logging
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

log = logging.getLogger("carrier.client")

# Friendly text shown to operators. Technical detail stays in the logs and in
# the record's `error` field for diagnostics.
USER_MESSAGES = {
    "rate_limited": "CarrierCHK is rate-limiting requests right now.",
    "access_restricted": "CarrierCHK refused the request (access restricted).",
    "server_error": "CarrierCHK returned a server error.",
    "network_error": "Could not reach CarrierCHK (network or timeout).",
    "unexpected_response": "CarrierCHK returned a response this app could not interpret.",
    "normalization_error": "CarrierCHK returned a record that could not be normalized.",
    "invalid_mc": "MC number must contain digits only.",
    "http_error": "CarrierCHK returned an unexpected HTTP status.",
}


class CarrierAPIError(Exception):
    def __init__(
        self,
        message: str,
        *,
        kind: str = "api_error",
        status_code: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after = retry_after

    @property
    def user_message(self) -> str:
        return USER_MESSAGES.get(self.kind, "Carrier lookup failed.")


class RateLimitError(CarrierAPIError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        retry_after: float | None = None,
        retryable: bool = True,
    ):
        super().__init__(
            message,
            kind="rate_limited",
            status_code=status_code,
            retryable=retryable,
            retry_after=retry_after,
        )


class CarrierClient:
    """Thin, well-behaved wrapper around the CarrierCHK carrier endpoint.

    Retries are bounded and always at least as long as any `Retry-After` the
    server asks for. The client never attempts to work around upstream access
    controls; when throttling persists the job is paused instead.
    """

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        base_url: str | None = None,
        max_retries: int | None = None,
        sleep=asyncio.sleep,
    ):
        self._client: httpx.AsyncClient | None = None
        self._transport = transport
        self._base_url = base_url or API_BASE_URL
        self._max_retries = MAX_RETRIES if max_retries is None else max_retries
        self._sleep = sleep

    @property
    def ready(self) -> bool:
        return self._client is not None

    async def start(self):
        if self._client is None:
            timeout = httpx.Timeout(REQUEST_TIMEOUT, connect=min(10.0, REQUEST_TIMEOUT))
            limits = httpx.Limits(max_connections=2, max_keepalive_connections=1, keepalive_expiry=30)
            self._client = httpx.AsyncClient(
                timeout=timeout,
                limits=limits,
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                follow_redirects=False,
                transport=self._transport,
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
        """Delay before the next attempt.

        When the server supplies `Retry-After` we wait at least that long. If it
        asks for longer than RETRY_MAX_SECONDS we give up instead of retrying
        early: retrying sooner than the server asked is exactly the behaviour
        that turns a soft rate limit into a block.
        """
        if retry_after is not None:
            if retry_after > RETRY_MAX_SECONDS:
                raise RateLimitError(
                    f"CarrierCHK asked to wait {retry_after:.0f}s, longer than the "
                    f"configured maximum of {RETRY_MAX_SECONDS:.0f}s",
                    retry_after=retry_after,
                    retryable=False,
                )
            base = retry_after
        else:
            base = min(RETRY_BASE_SECONDS * (2 ** attempt), RETRY_MAX_SECONDS)
        # Positive jitter only: never retry earlier than the server asked for.
        jitter = random.uniform(0.0, min(5.0, max(1.0, base * 0.15)))
        return base + jitter

    async def lookup(self, mc_number: str) -> dict[str, Any]:
        mc = str(mc_number).strip().upper().removeprefix("MC").strip()
        if not mc.isdigit():
            raise CarrierAPIError("MC number must contain digits only", kind="invalid_mc")

        if self._client is None:
            await self.start()
        assert self._client is not None

        params = {"type": "mc", "value": mc}
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                response = await self._client.get(self._base_url, params=params)
                return self._handle_response(response, mc, attempt)
            except RateLimitError as exc:
                if attempt < self._max_retries:
                    wait = self._backoff(attempt, exc.retry_after)
                    log.info(
                        "upstream_backoff",
                        extra={"mc": mc, "attempt": attempt + 1, "wait_s": round(wait, 1),
                               "reason": "rate_limited"},
                    )
                    await self._sleep(wait)
                    continue
                raise
            except CarrierAPIError as exc:
                if exc.retryable and attempt < self._max_retries:
                    wait = self._backoff(attempt, None)
                    log.info(
                        "upstream_backoff",
                        extra={"mc": mc, "attempt": attempt + 1, "wait_s": round(wait, 1),
                               "reason": exc.kind},
                    )
                    await self._sleep(wait)
                    continue
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    wait = self._backoff(attempt, None)
                    log.warning(
                        "upstream_network_error",
                        extra={"mc": mc, "attempt": attempt + 1, "wait_s": round(wait, 1),
                               "error": type(exc).__name__},
                    )
                    await self._sleep(wait)
                    continue
                raise CarrierAPIError(
                    f"CarrierCHK network request failed after {self._max_retries} retries: "
                    f"{type(exc).__name__}",
                    kind="network_error",
                    retryable=True,
                ) from exc
            except httpx.HTTPError as exc:
                raise CarrierAPIError(
                    f"CarrierCHK HTTP client error: {type(exc).__name__}", kind="http_error"
                ) from exc

        raise CarrierAPIError(
            f"CarrierCHK request failed: {last_error or 'unknown error'}", kind="api_error"
        )

    def _handle_response(self, response: httpx.Response, mc: str, attempt: int) -> dict[str, Any]:
        """Classify one HTTP response. Raises for retryable/invalid outcomes."""
        status = response.status_code

        if status == 404:
            return {"mc_number": mc, "lookup_status": "not_found", "source": "carrierchk.com"}

        if status == 429:
            retry_after = self._retry_after(response)
            log.warning(
                "upstream_rate_limited",
                extra={"mc": mc, "attempt": attempt + 1, "retry_after_s": retry_after},
            )
            raise RateLimitError(
                f"CarrierCHK rate limit persisted after {self._max_retries} retries (HTTP 429)",
                retry_after=retry_after,
            )

        if status in (401, 403):
            log.error("upstream_access_restricted", extra={"mc": mc, "status": status})
            raise CarrierAPIError(
                f"CarrierCHK rejected the request (HTTP {status})",
                kind="access_restricted",
                status_code=status,
            )

        if status >= 500:
            log.warning("upstream_server_error", extra={"mc": mc, "status": status,
                                                       "attempt": attempt + 1})
            raise CarrierAPIError(
                f"CarrierCHK server error (HTTP {status})",
                kind="server_error",
                status_code=status,
                retryable=True,
            )

        if status >= 400:
            raise CarrierAPIError(
                f"CarrierCHK returned HTTP {status}", kind="http_error", status_code=status
            )

        content_type = response.headers.get("content-type", "").lower()
        if content_type and "json" not in content_type:
            raise CarrierAPIError(
                f"CarrierCHK returned {content_type or 'an unknown content type'} instead of JSON "
                f"(HTTP {status})",
                kind="unexpected_response",
                status_code=status,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise CarrierAPIError(
                f"CarrierCHK returned non-JSON content (HTTP {status}; "
                f"{content_type or 'unknown content type'})",
                kind="unexpected_response",
                status_code=status,
            ) from exc

        if not isinstance(payload, dict):
            raise CarrierAPIError(
                "CarrierCHK returned an unexpected JSON structure",
                kind="unexpected_response",
                status_code=status,
            )

        carrier = payload.get("carrier")
        if not isinstance(carrier, dict) or not carrier:
            message = payload.get("message") or payload.get("error")
            text = str(message or "").lower()
            if any(term in text for term in ("not found", "no record", "no carrier", "does not exist")):
                return {
                    "mc_number": mc,
                    "lookup_status": "not_found",
                    "message": str(message),
                    "source": "carrierchk.com",
                }
            raise CarrierAPIError(
                str(message or "CarrierCHK response did not contain a carrier record"),
                kind="unexpected_response",
                status_code=status,
            )

        try:
            return normalize_carrier(payload, mc)
        except Exception as exc:  # noqa: BLE001 - normalizer is defensive but never fatal
            log.warning("normalization_failed", extra={"mc": mc, "error": type(exc).__name__})
            raise CarrierAPIError(
                f"Normalization failed: {type(exc).__name__}: {exc}",
                kind="normalization_error",
                status_code=status,
            ) from exc
