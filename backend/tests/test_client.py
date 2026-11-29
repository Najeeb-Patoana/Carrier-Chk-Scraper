"""Upstream client behaviour: retries, classification, never bypassing limits."""

from __future__ import annotations

import httpx
import pytest

from app.client import CarrierAPIError, RateLimitError

from helpers import carrier_payload


def ok(mc: str) -> httpx.Response:
    return httpx.Response(200, json=carrier_payload(mc))


@pytest.mark.asyncio
async def test_successful_lookup_normalizes(make_client):
    client = make_client({"123456": ok("123456")})
    result = await client.lookup("MC123456")
    assert result["lookup_status"] == "success"
    assert result["mc_number"] == "123456"
    assert result["company"]["legal_name"] == "TEST CARRIER LLC"


@pytest.mark.asyncio
async def test_404_is_not_found(make_client):
    client = make_client({"999999": httpx.Response(404)})
    result = await client.lookup("999999")
    assert result["lookup_status"] == "not_found"


@pytest.mark.asyncio
async def test_invalid_mc_rejected_without_network_call(make_client):
    client = make_client({})
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("MC-abc")
    assert excinfo.value.kind == "invalid_mc"


@pytest.mark.asyncio
async def test_429_retries_then_succeeds_and_honours_retry_after(make_client):
    client = make_client(
        {"123456": [httpx.Response(429, headers={"Retry-After": "7"}), ok("123456")]},
        max_retries=2,
    )
    result = await client.lookup("123456")
    assert result["lookup_status"] == "success"
    # Never retried earlier than the server asked for.
    assert client.sleeps and client.sleeps[0] >= 7.0


@pytest.mark.asyncio
async def test_persistent_429_raises_rate_limit_after_bounded_retries(make_client):
    client = make_client({"123456": httpx.Response(429)}, max_retries=2)
    with pytest.raises(RateLimitError):
        await client.lookup("123456")
    # Exactly max_retries sleeps: bounded, no aggressive looping.
    assert len(client.sleeps) == 2


@pytest.mark.asyncio
async def test_retry_after_longer_than_max_stops_instead_of_retrying_early(make_client, monkeypatch):
    import app.client as client_module

    monkeypatch.setattr(client_module, "RETRY_MAX_SECONDS", 5.0)
    client = make_client(
        {"123456": httpx.Response(429, headers={"Retry-After": "600"})}, max_retries=5
    )
    with pytest.raises(RateLimitError) as excinfo:
        await client.lookup("123456")
    # Never retried before the server's requested delay had elapsed.
    assert client.sleeps == []
    assert excinfo.value.retry_after == 600


@pytest.mark.asyncio
async def test_retry_after_http_date_is_parsed(make_client):
    client = make_client(
        {
            "123456": [
                httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}),
                ok("123456"),
            ]
        },
        max_retries=1,
    )
    # A date in the past yields a zero wait rather than a crash.
    await client.lookup("123456")
    assert client.sleeps and client.sleeps[0] >= 0


@pytest.mark.asyncio
async def test_403_is_access_restricted_and_not_retried(make_client):
    client = make_client({"123456": httpx.Response(403)}, max_retries=3)
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "access_restricted"
    assert client.sleeps == []


@pytest.mark.asyncio
async def test_500_retried_then_reported(make_client):
    client = make_client({"123456": httpx.Response(500)}, max_retries=2)
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "server_error"
    assert len(client.sleeps) == 2


@pytest.mark.asyncio
async def test_timeout_is_retried_then_reported(make_client):
    def boom(request):
        raise httpx.ReadTimeout("timed out", request=request)

    client = make_client({"123456": boom}, max_retries=2)
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "network_error"
    assert excinfo.value.retryable is True


@pytest.mark.asyncio
async def test_connection_error_is_reported(make_client):
    def boom(request):
        raise httpx.ConnectError("no route", request=request)

    client = make_client({"123456": boom}, max_retries=0)
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "network_error"


@pytest.mark.asyncio
async def test_non_json_html_response_is_unexpected_response(make_client):
    client = make_client(
        {"123456": httpx.Response(200, text="<html>blocked</html>",
                                  headers={"content-type": "text/html"})}
    )
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "unexpected_response"


@pytest.mark.asyncio
async def test_json_without_carrier_is_unexpected_response(make_client):
    client = make_client({"123456": httpx.Response(200, json={"foo": "bar"})})
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "unexpected_response"


@pytest.mark.asyncio
async def test_explicit_not_found_message_maps_to_not_found(make_client):
    client = make_client(
        {"123456": httpx.Response(200, json={"message": "Carrier not found"})}
    )
    result = await client.lookup("123456")
    assert result["lookup_status"] == "not_found"


@pytest.mark.asyncio
async def test_json_array_payload_is_rejected(make_client):
    client = make_client({"123456": httpx.Response(200, json=[1, 2, 3])})
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "unexpected_response"


@pytest.mark.asyncio
async def test_normalization_failure_is_classified(make_client, monkeypatch):
    import app.client as client_module

    def explode(*args, **kwargs):
        raise KeyError("missing field")

    monkeypatch.setattr(client_module, "normalize_carrier", explode)
    client = make_client({"123456": ok("123456")})
    with pytest.raises(CarrierAPIError) as excinfo:
        await client.lookup("123456")
    assert excinfo.value.kind == "normalization_error"


@pytest.mark.asyncio
async def test_error_messages_are_operator_friendly(make_client):
    client = make_client({"123456": httpx.Response(429)}, max_retries=0)
    with pytest.raises(RateLimitError) as excinfo:
        await client.lookup("123456")
    assert "rate-limit" in excinfo.value.user_message.lower()
    assert "Traceback" not in excinfo.value.user_message
