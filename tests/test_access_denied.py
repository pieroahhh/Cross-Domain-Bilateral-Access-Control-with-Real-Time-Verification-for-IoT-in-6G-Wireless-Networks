import importlib.util
import tempfile
import unittest
from pathlib import Path

from demo.demo_workflow import (
    canonical_json_bytes,
    cross_domain_wrap_data_key,
    edge_authorize,
    encrypt_iot_data,
    generate_demo_keys,
)


class AccessDeniedTests(unittest.TestCase):
    def test_edge_authorize_denies_unauthorized_requester(self):
        keys = generate_demo_keys()
        policy = {
            "allowed_domains": ["Hospital_B"],
            "allowed_roles": ["cardiology_specialist"],
            "required_specialty": "cardiology",
            "policy_size_l": 5,
        }
        _, ciphertext_package = encrypt_iot_data(
            canonical_json_bytes({"patient_id": "PT-6G-001"}),
            keys["device_key"],
            keys["data_key"],
            policy,
        )

        authorization_package = edge_authorize(
            ciphertext_package,
            keys["edge_key"],
            {
                "requester_domain": "Research_Center_B",
                "requester_role": "visiting_consultant",
            },
        )

        self.assertFalse(authorization_package["authorization"]["authorized"])
        self.assertEqual("deny", authorization_package["authorization"]["decision"])
        self.assertTrue(authorization_package["authorization"]["decision_reasons"])

    def test_wrap_fails_when_authorization_is_denied(self):
        keys = generate_demo_keys()
        policy = {
            "allowed_domains": ["Hospital_B"],
            "allowed_roles": ["cardiology_specialist"],
            "required_specialty": "cardiology",
            "policy_size_l": 5,
        }
        data_key, ciphertext_package = encrypt_iot_data(
            canonical_json_bytes({"patient_id": "PT-6G-001"}),
            keys["device_key"],
            keys["data_key"],
            policy,
        )

        authorization_package = edge_authorize(
            ciphertext_package,
            keys["edge_key"],
            {
                "requester_domain": "Research_Center_B",
                "requester_role": "visiting_consultant",
            },
        )

        with self.assertRaisesRegex(ValueError, "denied access"):
            cross_domain_wrap_data_key(
                data_key,
                authorization_package,
                keys["receiver_key"].public_key(),
            )

    def test_demo_v3_records_denied_run_for_unauthorized_requester(self):
        spec = importlib.util.spec_from_file_location(
            "patient_demo_server_v3",
            Path("Demo_v.3/patient_demo_server.py"),
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            module.RESULTS_DIR = tmp_path / "results"
            module.DB_PATH = tmp_path / "demo_v3.db"
            module.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            module.init_db(module.DB_PATH)

            result = module.run_patient_demo(
                "cardiology",
                requester_name="Unauth User",
                requester_domain="Research_Center_B",
                requester_role="visiting_consultant",
            )

        self.assertFalse(result["authorization_package"]["authorization"]["authorized"])
        self.assertEqual("deny", result["authorization_package"]["authorization"]["decision"])
        self.assertEqual("deny", result["database"]["authorization_decision"])
        self.assertFalse(result["database"]["authorized"])
        self.assertEqual("denied", result["phase_rows"][3]["status"])
        self.assertEqual("skipped", result["phase_rows"][4]["status"])
        self.assertIsNone(result["recovered_record"])


if __name__ == "__main__":
    unittest.main()
