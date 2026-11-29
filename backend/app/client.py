import asyncio
import httpx
from .config import API_BASE_URL, REQUEST_TIMEOUT, MAX_RETRIES, USER_AGENT
from .normalizer import normalize_carrier


class CarrierAPIError(Exception):
    pass


class CarrierClient:
    def __init__(self):
        self.timeout = httpx.Timeout(REQUEST_TIMEOUT)
        self.headers = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }

    async def lookup(self, mc_number: str) -> dict:
        params = {"type": "mc", "value": str(mc_number)}
        last_error = None

        async with httpx.AsyncClient(
            timeout=self.timeout,
            headers=self.headers,
            follow_redirects=True,
        ) as client:
            for attempt in range(MAX_RETRIES + 1):
                try:
                    response = await client.get(API_BASE_URL, params=params)

                    if response.status_code == 404:
                        return {
                            "mc_number": str(mc_number),
                            "lookup_status": "not_found",
                            "source": "carrierchk.com",
                        }

                    if response.status_code == 429:
                        if attempt < MAX_RETRIES:
                            await asyncio.sleep(min(2 ** attempt * 2, 30))
                            continue
                        raise CarrierAPIError("Rate limited by CarrierCHK (HTTP 429)")

                    response.raise_for_status()

                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise CarrierAPIError("API response was not valid JSON") from exc

                    if not isinstance(payload, dict):
                        raise CarrierAPIError("Unexpected API response format")

                    carrier = payload.get("carrier")
                    if not isinstance(carrier, dict) or not carrier:
                        # Some API responses may return an error/message instead.
                        message = payload.get("message") or payload.get("error")
                        return {
                            "mc_number": str(mc_number),
                            "lookup_status": "not_found",
                            "message": message or "No carrier record returned",
                            "source": "carrierchk.com",
                        }

                    return normalize_carrier(payload, str(mc_number))

                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = exc
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(min(2 ** attempt, 15))
                        continue
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    if status >= 500 and attempt < MAX_RETRIES:
                        await asyncio.sleep(min(2 ** attempt, 15))
                        continue
                    raise CarrierAPIError(f"CarrierCHK returned HTTP {status}") from exc

        raise CarrierAPIError(f"Request failed after retries: {last_error}")
