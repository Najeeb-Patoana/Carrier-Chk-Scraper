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
