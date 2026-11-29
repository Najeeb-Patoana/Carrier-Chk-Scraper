"""Fixture builders shared by the test modules."""

from __future__ import annotations


def carrier_payload(mc: str, *, legal_name: str = "TEST CARRIER LLC", **overrides) -> dict:
    carrier = {
        "mc_number": mc,
        "dot_number": "1234567",
        "legal_name": legal_name,
        "status_code": "A",
        "authority": [{"common_stat": "A", "contract_stat": "N", "broker_stat": "N"}],
        "insurance": [],
        "pendingIns": [],
        "authHist": [],
        "revorders": [],
    }
    carrier.update(overrides)
    return {"carrier": carrier, "extra": {}}
