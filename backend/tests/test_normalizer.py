import unittest

from app.normalizer import normalize_carrier


class ClassificationTests(unittest.TestCase):
    def test_historical_broker_not_active(self):
        payload = {
            "carrier": {
                "mc_number": "658954",
                "dot_number": "2243147",
                "legal_name": "RAYMOND ADGER",
                "status_code": "A",
                "authority": [{"common_stat": "N", "contract_stat": "N", "broker_stat": "I"}],
                "insurance": [],
                "pendingIns": [],
                "authHist": [{
                    "mod_col_1": "PROPERTY BROKER",
                    "original_action_desc": "GRANTED",
                    "disp_action_desc": "REVOKED",
                    "disp_decided_date": "03/31/2009",
                }],
                "revorders": [{
                    "type_license": "BROKER",
                    "order2_type_desc": "INVOLUNTARY REVOCATION",
                    "order2_effective_date": "03/31/2009",
                }],
            },
            "extra": {},
        }
        result = normalize_carrier(payload, "658954")
        role = result["business_classification"]
        self.assertEqual(role["display_category"], "historical_broker")
        self.assertEqual(role["display_label"], "Historical Broker — Inactive Authority")
        self.assertEqual(role["current_roles"], [])
        self.assertEqual(role["historical_roles"], ["broker"])
        self.assertTrue(role["is_broker"])
        self.assertFalse(role["is_current_broker"])
        self.assertEqual(result["insurance"]["status"], "no_filing_records_returned")

    def test_historical_carrier_not_active(self):
        payload = {
            "carrier": {
                "mc_number": "658944",
                "dot_number": "1684430",
                "legal_name": "TILTONS TOWING LLC",
                "status_code": "I",
                "authority": [{"common_stat": "I", "contract_stat": "N", "broker_stat": "N"}],
                "insurance": [],
                "pendingIns": [],
                "authHist": [{
                    "mod_col_1": "MOTOR PROPERTY COMMON CARRIER",
                    "original_action_desc": "GRANTED",
                    "disp_action_desc": "REVOKED",
                    "disp_decided_date": "06/19/2018",
                }],
                "revorders": [{
                    "type_license": "COMMON",
                    "order2_type_desc": "INVOLUNTARY REVOCATION",
                    "order2_effective_date": "06/19/2018",
                }],
            },
            "extra": {},
        }
        result = normalize_carrier(payload, "658944")
        role = result["business_classification"]
        self.assertEqual(role["display_category"], "historical_carrier")
        self.assertEqual(role["display_label"], "Historical Carrier — Inactive Authority")
        self.assertEqual(role["current_roles"], [])
        self.assertEqual(role["historical_roles"], ["carrier"])
        self.assertTrue(role["is_carrier"])
        self.assertFalse(role["is_current_carrier"])

    def test_current_dual_authority(self):
        payload = {
            "carrier": {
                "mc_number": "123456",
                "authority": [{"common_stat": "A", "contract_stat": "N", "broker_stat": "A"}],
                "insurance": [],
                "pendingIns": [],
            },
            "extra": {},
        }
        role = normalize_carrier(payload, "123456")["business_classification"]
        self.assertEqual(role["display_category"], "both")
        self.assertEqual(role["display_label"], "Carrier & Broker")
        self.assertEqual(role["current_roles"], ["carrier", "broker"])

    def test_pending_authority_is_not_active(self):
        payload = {
            "carrier": {
                "mc_number": "123456",
                "authority": [{"common_stat": "N", "contract_stat": "N", "broker_stat": "N", "broker_app_pend": "Y"}],
                "insurance": [],
                "pendingIns": [],
            },
            "extra": {},
        }
        role = normalize_carrier(payload, "123456")["business_classification"]
        self.assertEqual(role["pending_roles"], ["broker"])
        self.assertEqual(role["current_roles"], [])
        self.assertEqual(role["display_category"], "pending_broker")


if __name__ == "__main__":
    unittest.main()


class InsuranceSemanticsTests(unittest.TestCase):
    """Insurance presence/absence must never be over-interpreted."""

    def test_empty_insurance_array_is_not_proof_of_no_coverage(self):
        payload = {"carrier": {"mc_number": "1", "insurance": [], "pendingIns": []}, "extra": {}}
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["insurance"]["status"], "no_filing_records_returned")
        self.assertIn("not automatically proof", result["insurance"]["verification_note"])

    def test_returned_filing_requires_review(self):
        payload = {
            "carrier": {"mc_number": "1", "insurance": [{"insurer": "X"}]},
            "extra": {},
        }
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["insurance"]["status"], "filings_returned_review_required")

    def test_missing_insurance_data_is_unknown_not_uninsured(self):
        payload = {"carrier": {"mc_number": "1"}, "extra": {}}
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["insurance"]["status"], "unknown")


class RegistrationIndependenceTests(unittest.TestCase):
    def test_active_registration_does_not_create_authority(self):
        payload = {
            "carrier": {
                "mc_number": "1",
                "status_code": "A",
                "authority": [{"common_stat": "N", "contract_stat": "N", "broker_stat": "N"}],
            },
            "extra": {},
        }
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["company"]["registration_status"], "active")
        self.assertEqual(result["business_classification"]["current_roles"], [])
        self.assertEqual(result["business_classification"]["display_category"], "unclassified")

    def test_inactive_registration_with_active_authority_still_carrier(self):
        payload = {
            "carrier": {
                "mc_number": "1",
                "status_code": "I",
                "authority": [{"common_stat": "A", "contract_stat": "N", "broker_stat": "N"}],
            },
            "extra": {},
        }
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["company"]["registration_status"], "inactive")
        self.assertEqual(result["business_classification"]["display_category"], "carrier")


class NormalizerRobustnessTests(unittest.TestCase):
    def test_missing_carrier_object_raises(self):
        with self.assertRaises(ValueError):
            normalize_carrier({}, "1")
        with self.assertRaises(ValueError):
            normalize_carrier({"carrier": None}, "1")

    def test_non_dict_authority_rows_are_ignored(self):
        payload = {
            "carrier": {"mc_number": "1", "authority": ["junk", 5, None]},
            "extra": {"insurance": "not-a-list"},
        }
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["authority"]["records"], [])

    def test_numeric_fields_coerced_safely(self):
        payload = {
            "carrier": {"mc_number": "1", "total_drivers": "not-a-number", "power_units": "12"},
            "extra": {},
        }
        result = normalize_carrier(payload, "1")
        self.assertIsNone(result["fleet"]["drivers"])
        self.assertEqual(result["fleet"]["power_units"], 12)

    def test_compact_dates_normalized(self):
        payload = {"carrier": {"mc_number": "1", "add_date": "20200115"}, "extra": {}}
        result = normalize_carrier(payload, "1")
        self.assertEqual(result["dates"]["registered_since"], "2020-01-15")
