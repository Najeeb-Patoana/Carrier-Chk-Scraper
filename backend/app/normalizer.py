from __future__ import annotations

from datetime import datetime

CARGO_FIELDS = {
    "crgo_genfreight": "General Freight", "crgo_household": "Household Goods",
    "crgo_metalsheet": "Metal / Coils", "crgo_drybulk": "Dry Bulk",
    "crgo_coldfood": "Fresh / Cold Food", "crgo_beverages": "Beverages",
    "crgo_paperprod": "Paper Products", "crgo_utility": "Utilities",
    "crgo_chem": "Chemicals", "crgo_coalcoke": "Coal / Coke",
    "crgo_construct": "Construction", "crgo_waterwell": "Water Well",
    "crgo_grainfeed": "Grain / Feed", "crgo_livestock": "Livestock",
    "crgo_oilfield": "Oilfield Equipment", "crgo_passengers": "Passengers",
    "crgo_usmail": "U.S. Mail", "crgo_motoveh": "Motor Vehicles",
    "crgo_cargoothr": "Other", "crgo_drivetow": "Driveaway / Towaway",
    "crgo_liqgas": "Liquids / Gases", "crgo_intermodal": "Intermodal Containers",
    "crgo_meat": "Meat", "crgo_garbage": "Garbage / Refuse",
    "crgo_farmsupp": "Farm Supplies", "crgo_logpole": "Logs / Poles",
    "crgo_bldgmat": "Building Materials", "crgo_mobilehome": "Mobile Homes",
    "crgo_machlrg": "Machinery / Large Objects", "crgo_produce": "Fresh Produce",
}
AUTHORITY_CODES = {"A": "active", "I": "inactive", "N": "no_authority"}
REGISTRATION_CODES = {"A": "active", "I": "inactive", "N": "unknown_or_not_active"}


def _first(data: dict, *keys: str, default=None):
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return value
    return default


def _integer(value):
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _date(value):
    if not isinstance(value, str) or not value:
        return value
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:8]}"
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return value


def _code_status(code):
    if code is None or code == "":
        return "unknown"
    return AUTHORITY_CODES.get(str(code).strip().upper(), "unknown")


def _registration_status(code):
    if code is None or code == "":
        return "unknown"
    return REGISTRATION_CODES.get(str(code).strip().upper(), "unknown")


def _as_records(value):
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _records(extra: dict, carrier: dict, key: str) -> list:
    extra_records = _as_records(extra.get(key))
    carrier_records = _as_records(carrier.get(key))
    return extra_records if extra_records else carrier_records


def _aggregate_status(records: list[dict], field: str) -> str:
    statuses = [str(row.get(field, "")).strip().upper() for row in records if row.get(field) not in (None, "")]
    if "A" in statuses:
        return "active"
    if "I" in statuses:
        return "inactive"
    if "N" in statuses:
        return "no_authority"
    return "unknown"


def _is_yes(value) -> bool:
    return str(value).strip().upper() in {"Y", "YES", "TRUE", "1"}


def _role_from_authority_text(value) -> set[str]:
    text = str(value or "").upper().replace("_", " ")
    roles = set()
    if "BROKER" in text:
        roles.add("broker")
    if "COMMON" in text or "CONTRACT" in text or "CARRIER" in text:
        roles.add("carrier")
    return roles


def _historical_role_evidence(auth_history: list[dict], revocation_orders: list[dict]) -> dict:
    evidence = {"carrier": [], "broker": []}
    for row in auth_history:
        roles = _role_from_authority_text(_first(row, "mod_col_1", "type_license", "license_type"))
        original_action = str(row.get("original_action_desc") or "").upper()
        disposition = str(row.get("disp_action_desc") or "").upper()
        granted = original_action in {"GRANTED", "APPROVED", "AUTHORIZED"}
        revoked_after_grant = granted and any(word in disposition for word in ("REVOK", "DISMISS", "SURRENDER"))
        if granted or revoked_after_grant:
            for role in roles:
                evidence[role].append({
                    "source": "authHist",
                    "authority_description": _first(row, "mod_col_1", "type_license", "license_type"),
                    "original_action": row.get("original_action_desc"),
                    "disposition": row.get("disp_action_desc"),
                    "original_date": _date(row.get("orig_served_date")),
                    "disposition_date": _date(_first(row, "disp_decided_date", "disp_served_date")),
                })
    for row in revocation_orders:
        license_type = _first(row, "type_license", "license_type", "mod_col_1")
        roles = _role_from_authority_text(license_type)
        has_revocation = any("REVOK" in str(row.get(field) or "").upper() for field in ("order1_type_desc", "order2_type_desc", "action_desc"))
        if has_revocation:
            for role in roles:
                evidence[role].append({
                    "source": "revorders", "license_type": license_type,
                    "order_type": _first(row, "order2_type_desc", "order1_type_desc", "action_desc"),
                    "served_date": _date(_first(row, "order1_serve_date", "order2_serve_date")),
                    "effective_date": _date(_first(row, "order2_effective_date", "order1_effective_date")),
                })
    return evidence


def _business_classification(authority_records: list[dict], auth_history: list[dict], revocation_orders: list[dict]) -> dict:
    common = _aggregate_status(authority_records, "common_stat")
    contract = _aggregate_status(authority_records, "contract_stat")
    broker = _aggregate_status(authority_records, "broker_stat")
    carrier_active = common == "active" or contract == "active"
    broker_active = broker == "active"
    pending_carrier = any(_is_yes(row.get("common_app_pend")) or _is_yes(row.get("contract_app_pend")) for row in authority_records)
    pending_broker = any(_is_yes(row.get("broker_app_pend")) for row in authority_records)
    history = _historical_role_evidence(auth_history, revocation_orders)
    historical_roles = [role for role in ("carrier", "broker") if history[role]]
    current_roles = (["carrier"] if carrier_active else []) + (["broker"] if broker_active else [])
    pending_roles = (["carrier"] if pending_carrier and not carrier_active else []) + (["broker"] if pending_broker and not broker_active else [])

    if len(current_roles) == 2:
        display_label, display_category = "Carrier & Broker", "both"
    elif current_roles == ["carrier"]:
        display_label, display_category = "Carrier", "carrier"
    elif current_roles == ["broker"]:
        display_label, display_category = "Broker", "broker"
    elif len(pending_roles) == 2:
        display_label, display_category = "Carrier & Broker — Authority Pending", "pending_both"
    elif pending_roles == ["carrier"]:
        display_label, display_category = "Carrier — Authority Pending", "pending_carrier"
    elif pending_roles == ["broker"]:
        display_label, display_category = "Broker — Authority Pending", "pending_broker"
    elif len(historical_roles) == 2:
        display_label, display_category = "Historical Carrier & Broker — No Active Authority", "historical_both"
    elif historical_roles == ["carrier"]:
        state = "inactive" if "inactive" in (common, contract) else "no current authority"
        display_label, display_category = f"Historical Carrier — {state.title()} Authority", "historical_carrier"
    elif historical_roles == ["broker"]:
        state = "inactive" if broker == "inactive" else "no current authority"
        display_label, display_category = f"Historical Broker — {state.title()} Authority", "historical_broker"
    else:
        display_label, display_category = "Unclassified — Verify Authority", "unclassified"

    role_evidence = {"carrier": carrier_active or bool(history["carrier"]), "broker": broker_active or bool(history["broker"])}
    return {
        "display_label": display_label, "display_category": display_category,
        "current_roles": current_roles, "historical_roles": historical_roles,
        "pending_roles": pending_roles, "role_evidence": role_evidence,
        "is_carrier": role_evidence["carrier"], "is_broker": role_evidence["broker"],
        "is_current_carrier": carrier_active, "is_current_broker": broker_active,
        "has_historical_carrier_role": bool(history["carrier"]),
        "has_historical_broker_role": bool(history["broker"]),
        "carrier_authority_active": carrier_active, "broker_authority_active": broker_active,
        "authority_status": {"common": common, "contract": contract, "broker": broker},
        "historical_evidence": history,
        "classification_basis": "current_authority" if current_roles else "pending_authority" if pending_roles else "historical_authority" if historical_roles else "no_supported_role_evidence",
        "classification_note": "Current roles are based on active authority status. Historical roles are based on explicit granted-authority history or revocation records. Registration status and operation class do not determine broker/carrier role.",
    }


def _insurance_summary(carrier: dict, insurance_records: list, pending_insurance: list, records_available: bool) -> dict:
    authority_records = carrier.get("_authority_records") or []
    first_authority = authority_records[0] if authority_records else {}
    if not isinstance(first_authority, dict):
        first_authority = {}
    if insurance_records:
        status, label = "filings_returned_review_required", "Insurance filings returned — review details"
    elif pending_insurance:
        status, label = "pending_filings_only", "Pending insurance filing(s)"
    elif records_available:
        status, label = "no_filing_records_returned", "No insurance filing records returned"
    else:
        status, label = "unknown", "Insurance status unknown"
    return {
        "status": status, "display_label": label,
        "filings": insurance_records, "pending_filings": pending_insurance,
        "indicators": {
            "bipd_file": first_authority.get("bipd_file"),
            "cargo_file": first_authority.get("cargo_file"),
            "bond_file": first_authority.get("bond_file"),
            "bond_required": first_authority.get("bond_req"),
        },
        "verification_note": "A returned filing record is not automatically proof of currently effective coverage. Check insurer, coverage type, effective/cancellation dates, and required limits before marking insurance verified.",
    }


def normalize_carrier(payload: dict, requested_mc: str) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("CarrierCHK returned an invalid response object")
    carrier = payload.get("carrier")
    if not isinstance(carrier, dict) or not carrier:
        raise ValueError("CarrierCHK response does not contain a valid carrier object")
    extra = payload.get("extra")
    if not isinstance(extra, dict):
        extra = {}

    authority_records = _records(extra, carrier, "authority")
    insurance_records = _records(extra, carrier, "insurance")
    pending_insurance = _records(extra, carrier, "pendingIns")
    auth_history = _records(extra, carrier, "authHist")
    revocation_orders = _records(extra, carrier, "revorders")
    classification = _business_classification(authority_records, auth_history, revocation_orders)
    cargo = [label for key, label in CARGO_FIELDS.items() if carrier.get(key) not in (None, "", False, 0)]

    physical = {"street": carrier.get("phy_street"), "city": carrier.get("phy_city"), "state": carrier.get("phy_state"), "zip": carrier.get("phy_zip"), "country": carrier.get("phy_country")}
    mailing = {
        "street": _first(carrier, "mailing_street", "carrier_mailing_street"),
        "city": _first(carrier, "mailing_city", "carrier_mailing_city"),
        "state": _first(carrier, "mailing_state", "carrier_mailing_state"),
        "zip": _first(carrier, "mailing_zip", "carrier_mailing_zip"),
        "country": carrier.get("mailing_country"),
    }
    physical = physical if any(physical.values()) else None
    mailing = mailing if any(mailing.values()) else None

    fleet = {
        "drivers": _integer(_first(carrier, "total_drivers", "driver_total")),
        "cdl_drivers": _integer(carrier.get("total_cdl")),
        "power_units": _integer(_first(carrier, "power_units", "total_power_units", "nbr_power_unit")),
        "tractors": {"owned": _integer(carrier.get("owntract")), "leased": _integer(carrier.get("trmtract"))},
        "trucks": {"owned": _integer(carrier.get("owntruck")), "leased": _integer(carrier.get("trmtruck"))},
        "trailers": {"owned": _integer(carrier.get("owntrail")), "leased": _integer(carrier.get("trmtrail"))},
    }
    insurance_carrier = dict(carrier)
    insurance_carrier["_authority_records"] = authority_records
    insurance_records_available = isinstance(extra.get("insurance"), list) or isinstance(carrier.get("insurance"), list)
    pending_records_available = isinstance(extra.get("pendingIns"), list) or isinstance(carrier.get("pendingIns"), list)

    return {
        "mc_number": str(carrier.get("mc_number") or requested_mc).removeprefix("MC"),
        "dot_number": carrier.get("dot_number"),
        "company": {
            "legal_name": carrier.get("legal_name"), "dba_name": carrier.get("dba_name"),
            "registration_status": _registration_status(_first(carrier, "status_code", "status")),
            "business_organization": carrier.get("business_org_desc"),
        },
        "business_classification": classification,
        "authority": {
            "common": classification["authority_status"]["common"],
            "contract": classification["authority_status"]["contract"],
            "broker": classification["authority_status"]["broker"],
            "records": authority_records, "history": auth_history, "revocation_orders": revocation_orders,
        },
        "insurance": _insurance_summary(insurance_carrier, insurance_records, pending_insurance, insurance_records_available or pending_records_available),
        "fleet": fleet,
        "contact": {
            "officer_1": carrier.get("company_officer_1"), "officer_2": carrier.get("company_officer_2"),
            "officer_3": carrier.get("company_officer_3"), "email": carrier.get("email_address"),
            "phone": _first(carrier, "phone", "telephone", "cell_phone"), "fax": carrier.get("fax"),
            "website": carrier.get("website"),
        },
        "address": {"physical": physical, "mailing": mailing},
        "operations": {
            "class": carrier.get("classdef"),
            "type": {"A": "Interstate", "B": "Intrastate Hazmat", "C": "Intrastate Non-Hazmat"}.get(str(carrier.get("carrier_operation") or "").upper(), carrier.get("carrier_operation")),
            "carrier_operation_code": carrier.get("carrier_operation"),
        },
        "dates": {
            "mcs150": _date(carrier.get("mcs150_date")), "registered_since": _date(carrier.get("add_date")),
            "reported_mileage": _integer(carrier.get("mcs150_mileage")),
            "reported_mileage_year": _integer(carrier.get("mcs150_mileage_year")),
        },
        "cargo": cargo,
        "source_metadata": {
            "source": carrier.get("source") or "carrierchk.com", "source_updated_at": carrier.get("updated_at"),
            "carship": carrier.get("carship"), "fleetsize": carrier.get("fleetsize"),
            "status_code": carrier.get("status_code"), "raw_extra_available": bool(extra),
        },
        "lookup_status": "success", "source": "carrierchk.com",
    }
