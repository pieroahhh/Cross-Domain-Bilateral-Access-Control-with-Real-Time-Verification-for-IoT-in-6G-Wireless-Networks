"""Demo v3: database-backed, blockchain-audited, step-by-step patient demo."""

from __future__ import annotations

import copy
import hashlib
import html
import json
import re
import sys
import time
import uuid
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from demo_workflow import (  # noqa: E402
    canonical_json_bytes,
    cross_domain_wrap_data_key,
    edge_authorize,
    encrypt_iot_data,
    generate_demo_keys,
    public_key_pem,
    receiver_decrypt,
    sha256_hex,
    write_json,
)

from blockchain_bridge import execute_blockchain_audit  # noqa: E402
from persistence import connect_db, get_run, init_db, insert_run, list_recent_runs  # noqa: E402


RESULTS_DIR = APP_DIR / "results"
DB_PATH = APP_DIR / "demo_v3.db"
HOST = "127.0.0.1"
PORT = 8030
SCENARIO_CONFIG_PATH = APP_DIR / "scenarios.json"

# Edit demo/scenarios.json to add or change the built-in scenario library.


def make_requester_profile(
    label,
    requester_name,
    requester_domain,
    requester_role,
    expected_outcome,
    recommended_case,
):
    return {
        "label": label,
        "requester_name": requester_name,
        "requester_domain": requester_domain,
        "requester_role": requester_role,
        "expected_outcome": expected_outcome,
        "recommended_case": recommended_case,
    }


def normalize_key(value):
    key = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return key or f"demo_{uuid.uuid4().hex[:6]}"


def load_scenario_configuration():
    config = json.loads(SCENARIO_CONFIG_PATH.read_text(encoding="utf-8"))
    return {
        "roles": config["roles"],
        "role_labels": {
            key: value["label"] for key, value in config["roles"].items()
        },
        "domain_options": config["domain_options"],
        "patient_cases": config["patient_cases"],
        "requester_profiles": config["requester_profiles"],
    }


SCENARIO_CONFIG = load_scenario_configuration()
ROLE_CATALOG = SCENARIO_CONFIG["roles"]
ROLE_LABELS = SCENARIO_CONFIG["role_labels"]
DOMAIN_OPTIONS = SCENARIO_CONFIG["domain_options"]
PATIENT_CASES = SCENARIO_CONFIG["patient_cases"]
REQUESTER_PROFILES = SCENARIO_CONFIG["requester_profiles"]


def add_demo_role_and_profile(
    role_key,
    role_label,
    specialty,
    profile_key,
    profile_label,
    requester_name,
    requester_domain,
    requester_role,
    recommended_case,
    expected_outcome,
    authorize_for_case,
):
    ROLE_CATALOG[role_key] = {
        "label": role_label,
        "specialty": specialty,
    }
    ROLE_LABELS[role_key] = role_label
    REQUESTER_PROFILES[profile_key] = make_requester_profile(
        label=profile_label,
        requester_name=requester_name,
        requester_domain=requester_domain,
        requester_role=requester_role,
        expected_outcome=expected_outcome,
        recommended_case=recommended_case,
    )
    if authorize_for_case:
        case = PATIENT_CASES[recommended_case]
        if requester_role not in case["allowed_requester_roles"]:
            case["allowed_requester_roles"].append(requester_role)
        if requester_domain not in case["allowed_requester_domains"]:
            case["allowed_requester_domains"].append(requester_domain)

BUILTIN_PATIENT_CASES = copy.deepcopy(PATIENT_CASES)
BUILTIN_REQUESTER_PROFILES = copy.deepcopy(REQUESTER_PROFILES)


def option_html(value, label, selected_value):
    selected = " selected" if value == selected_value else ""
    return f'<option value="{html.escape(value)}"{selected}>{html.escape(label)}</option>'


def format_json_block(value):
    return html.escape(json.dumps(value, indent=2, sort_keys=True))


def summarize_text(value, limit=88):
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def short_hash(value):
    if not value:
        return "n/a"
    return value[:12]


def sha256_of_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_of_file(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def merkle_root(hashes):
    # We use a small Merkle tree over artifact hashes so the demo can show
    # an integrity anchor that is closer to the paper's "verifiable retrieval"
    # story without implementing a full proof-carrying retrieval protocol.
    if not hashes:
        return sha256_of_text("empty")
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        next_level = []
        for index in range(0, len(level), 2):
            next_level.append(sha256_of_text(level[index] + level[index + 1]))
        level = next_level
    return level[0]


def build_patient_record(case_key, requester_name, requester_domain, requester_role):
    base = PATIENT_CASES[case_key]
    return {
        "patient_profile": {
            "patient_name": base["patient_name"],
            "patient_id": base["patient_id"],
            "age": base["age"],
            "gender": base["gender"],
            "home_domain": base["domain"],
            "ward": base["ward"],
        },
        "iot_capture": {
            "device_id": base["device_id"],
            "captured_at": datetime.now().isoformat(timespec="seconds"),
            "record_summary": base["record_summary"],
            "vitals": base["vitals"],
            "diagnosis": base["diagnosis"],
            "allergies": base["allergies"],
            "medications": base["medications"],
        },
        "cross_domain_request": {
            "requester_name": requester_name,
            "requester_domain": requester_domain,
            "requester_role": requester_role,
            "required_specialty": base["required_specialty"],
            "purpose": "Specialist review of remote patient telemetry",
        },
    }


def build_domain_views(patient_record):
    patient = patient_record["patient_profile"]
    capture = patient_record["iot_capture"]
    request = patient_record["cross_domain_request"]
    source_domain = patient["home_domain"]
    target_domain = request["requester_domain"]
    return {
        "domain_a": {
            "label": "Domain A",
            "domain_name": source_domain,
            "role": "Data owner and edge authorization side",
            "actors": [
                f"Patient record owner: {patient['patient_name']}",
                f"IoT device: {capture['device_id']}",
                "Local edge node: signs authorization decision",
            ],
            "responsibilities": [
                "Capture patient telemetry",
                "Encrypt payload and sign request metadata",
                "Evaluate cross-domain request against simplified policy",
            ],
        },
        "domain_b": {
            "label": "Domain B",
            "domain_name": target_domain,
            "role": "External requester and receiver side",
            "actors": [
                f"Requester: {request['requester_name']}",
                f"Role: {ROLE_LABELS.get(request['requester_role'], request['requester_role'])}",
                f"Required specialty: {request['required_specialty']}",
            ],
            "responsibilities": [
                "Submit cross-domain access request",
                "Receive transformed key package after approval",
                "Decrypt recovered record if authorization succeeds",
            ],
        },
        "bridge": {
            "label": "Cross-domain bridge",
            "role": "Audit and delegation boundary",
            "responsibilities": [
                "Record policy and authorization hashes",
                "Apply PRE-like key wrapping for the approved receiver",
                "Persist evidence in SQLite and local blockchain receipts",
            ],
        },
    }


def build_workflow_story(patient_record, authorization_package, match, blockchain_status):
    request = patient_record["cross_domain_request"]
    patient = patient_record["patient_profile"]
    capture = patient_record["iot_capture"]
    return [
        {
            "domain": "Domain A",
            "title": "IoT device uploads signed telemetry to the data owner",
            "status": "trusted device path",
            "summary": (
                f"{capture['device_id']} sends newly captured telemetry into "
                f"{patient['home_domain']} for protected handling under patient "
                f"{patient['patient_id']}."
            ),
        },
        {
            "domain": "Domain A",
            "title": "Owner-side edge authenticates the device source",
            "status": "signature verified",
            "summary": (
                "The owner-side edge verifies the IoT device signature before the "
                "record is admitted into the protected Domain A workflow."
            ),
        },
        {
            "domain": "Domain B",
            "title": "Remote specialist submits the request",
            "status": "simulated request context",
            "summary": (
                f"{request['requester_name']} from {request['requester_domain']} requests "
                f"{request['required_specialty']} access for patient {patient['patient_id']}."
            ),
        },
        {
            "domain": "Domain A",
            "title": "Local hospital packages sensitive telemetry",
            "status": "real cryptography",
            "summary": (
                f"{capture['device_id']} encrypts the record inside {patient['home_domain']} "
                "and signs the metadata for verification."
            ),
        },
        {
            "domain": "Domain A",
            "title": "Edge node evaluates bilateral access",
            "status": authorization_package["authorization"]["decision"],
            "summary": (
                "The edge verifies the signed request and issues a simplified allow or deny "
                "decision for the external requester."
            ),
        },
        {
            "domain": "Bridge",
            "title": "Cross-domain transfer package is prepared",
            "status": (
                "PRE-like transform"
                if authorization_package["authorization"]["authorized"]
                else "transfer blocked"
            ),
            "summary": (
                "The data key is wrapped for the approved receiver and the decision is "
                f"anchored with blockchain status {blockchain_status}."
                if authorization_package["authorization"]["authorized"]
                else "The bridge does not produce a wrapped key package because the "
                "authorization decision denied access."
            ),
        },
        {
            "domain": "Domain B",
            "title": "External domain attempts final access",
            "status": (
                "success"
                if match
                else "blocked"
                if not authorization_package["authorization"]["authorized"]
                else "failed"
            ),
            "summary": (
                "The remote requester unwraps the delivered key material and verifies that "
                "the recovered record matches the source payload."
                if authorization_package["authorization"]["authorized"]
                else "The remote requester is blocked before decryption because the policy "
                "evaluation denied the cross-domain request."
            ),
        },
    ]


def build_lifecycle_rows(patient_record, authorization_package, match, blockchain_status):
    # This normalized lifecycle table lets us explain the run as a state machine
    # across Domain B, Domain A, the bridge, and the receiver rather than only
    # as low-level crypto phases.
    request = patient_record["cross_domain_request"]
    authorized = authorization_package["authorization"]["authorized"]
    return [
        {
            "event_order": 1,
            "stage_name": "iot_ingested",
            "actor_domain": patient_record["patient_profile"]["home_domain"],
            "actor_label": patient_record["iot_capture"]["device_id"],
            "state": "uploaded",
            "notes_json": json.dumps(
                {
                    "captured_at": patient_record["iot_capture"]["captured_at"],
                    "record_summary": patient_record["iot_capture"]["record_summary"],
                },
                sort_keys=True,
            ),
        },
        {
            "event_order": 2,
            "stage_name": "device_authenticated",
            "actor_domain": patient_record["patient_profile"]["home_domain"],
            "actor_label": "Domain A edge verifier",
            "state": "verified",
            "notes_json": json.dumps(
                {
                    "verified_request_signature": authorization_package["authorization"][
                        "verified_request_signature"
                    ],
                },
                sort_keys=True,
            ),
        },
        {
            "event_order": 3,
            "stage_name": "request_submitted",
            "actor_domain": request["requester_domain"],
            "actor_label": request["requester_name"],
            "state": "submitted",
            "notes_json": json.dumps(
                {
                    "requester_role": request["requester_role"],
                    "required_specialty": request["required_specialty"],
                },
                sort_keys=True,
            ),
        },
        {
            "event_order": 4,
            "stage_name": "authorization_decision",
            "actor_domain": patient_record["patient_profile"]["home_domain"],
            "actor_label": "Domain A policy engine",
            "state": authorization_package["authorization"]["decision"],
            "notes_json": json.dumps(
                {
                    "decision_reasons": authorization_package["authorization"].get(
                        "decision_reasons", []
                    )
                },
                sort_keys=True,
            ),
        },
        {
            "event_order": 5,
            "stage_name": "cross_domain_transfer",
            "actor_domain": "bridge",
            "actor_label": "PRE-like bridge",
            "state": "transformed" if authorized else "blocked",
            "notes_json": json.dumps(
                {
                    "blockchain_status": blockchain_status,
                    "authorized": authorized,
                },
                sort_keys=True,
            ),
        },
        {
            "event_order": 6,
            "stage_name": "receiver_access",
            "actor_domain": request["requester_domain"],
            "actor_label": "Domain B receiver",
            "state": "decrypted" if match else "blocked" if not authorized else "failed",
            "notes_json": json.dumps(
                {
                    "match_original_input": match,
                    "authorized": authorized,
                },
                sort_keys=True,
            ),
        },
    ]


def build_tee_snapshot(policy, authorization_package):
    authorization = authorization_package["authorization"]
    # This is a presentation-oriented TEE boundary snapshot. It makes explicit
    # which operations are conceptually protected inside the MEC/TEE layer even
    # though the prototype uses a labeled proxy boundary instead of hardware SGX.
    return {
        "enclave_label": "Domain_A_MEC_TEE_proxy_boundary",
        "attestation_mode": "proxy_attestation_not_hardware_tee",
        "protected_operations_json": json.dumps(
            [
                "verify_device_signature",
                "evaluate_policy_predicates",
                "sign_authorization_decision",
                "prepare_receiver_bound_key_transform",
            ],
            sort_keys=True,
        ),
        "protected_inputs_json": json.dumps(
            {
                "policy_hash": short_hash(sha256_of_text(json.dumps(policy, sort_keys=True))),
                "requester_domain": authorization.get("requester_context", {}).get(
                    "requester_domain"
                ),
                "requester_role": authorization.get("requester_context", {}).get(
                    "requester_role"
                ),
            },
            sort_keys=True,
        ),
        "protected_outputs_json": json.dumps(
            {
                "decision": authorization["decision"],
                "authorized": authorization["authorized"],
                "decision_reasons": authorization.get("decision_reasons", []),
            },
            sort_keys=True,
        ),
        "plaintext_exposed": False,
    }


def build_owner_ingestion_summary(
    patient_record,
    key_material,
    ciphertext_package,
    authorization_package,
):
    capture = patient_record["iot_capture"]
    request = ciphertext_package["request"]
    return {
        "device_id": capture["device_id"],
        "captured_at": capture["captured_at"],
        "home_domain": patient_record["patient_profile"]["home_domain"],
        "record_summary": capture["record_summary"],
        "device_key_fingerprint": short_hash(
            sha256_of_text(key_material["device_public_key_pem"])
        ),
        "ciphertext_sha256": request["ciphertext_sha256"],
        "request_signature_prefix": ciphertext_package["request_signature"][:24],
        "payload_nonce_b64": ciphertext_package["payload_nonce"],
        "verified_by_owner_edge": authorization_package["authorization"][
            "verified_request_signature"
        ],
        "owner_admission_state": "accepted_into_domain_a",
    }


def save_json(path: Path, value):
    write_json(path, value)
    return {
        "artifact_name": path.name,
        "file_path": str(path),
        "sha256": sha256_of_file(path),
        "category": "json",
    }


def upsert_artifact_row(artifact_rows, artifact_row):
    # `audit_record.json` is written twice: once before integrity/lifecycle
    # enrichment and once after. Updating the artifact list in place keeps the
    # final hash list consistent with what actually remains on disk.
    for index, row in enumerate(artifact_rows):
        if row["artifact_name"] == artifact_row["artifact_name"]:
            artifact_rows[index] = artifact_row
            return
    artifact_rows.append(artifact_row)


def build_blockchain_payload(input_sha, policy, authorization_package, phase_rows):
    resource_id = "0x" + input_sha
    policy_hash = "0x" + sha256_of_text(json.dumps(policy, sort_keys=True))
    authorization_hash = "0x" + sha256_of_text(
        json.dumps(authorization_package["authorization"], sort_keys=True)
    )
    phases = []
    for row in phase_rows:
        phase_proof = {
            "phase_name": row["phase_name"],
            "time_ms": row["time_ms"],
            "status": row["status"],
            "summary": row["detail"]["output_summary"],
        }
        phases.append(
            {
                "phase_index": row["phase_order"],
                "phase_name": row["phase_name"],
                "phase_hash": "0x"
                + sha256_of_text(json.dumps(phase_proof, sort_keys=True)),
            }
        )
    return {
        "resource_id": resource_id,
        "policy_hash": policy_hash,
        "authorization_hash": authorization_hash,
        "phases": phases,
    }


def run_patient_demo(case_key, requester_name, requester_domain, requester_role, policy_case=None):
    created_at = datetime.now().isoformat(timespec="seconds")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_uuid = f"run_{stamp}_{uuid.uuid4().hex[:8]}"
    run_dir = RESULTS_DIR / run_uuid
    run_dir.mkdir(parents=True, exist_ok=True)

    patient_record = build_patient_record(
        case_key,
        requester_name=requester_name,
        requester_domain=requester_domain,
        requester_role=requester_role,
    )
    patient_bytes = canonical_json_bytes(patient_record)
    patient_input_path = run_dir / "patient_record.json"
    patient_input_path.write_text(
        json.dumps(patient_record, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    policy_source = policy_case or PATIENT_CASES[case_key]
    policy = {
        "allowed_domains": policy_source["allowed_requester_domains"],
        "allowed_roles": policy_source["allowed_requester_roles"],
        "required_specialty": policy_source["required_specialty"],
        "data_classification": "sensitive_medical_record",
        "policy_size_l": 5,
    }
    # The policy is now case-driven instead of requester-driven, so the demo
    # can produce real allow/deny outcomes for authorized versus unauthorized ARs.

    phase_rows = []
    timings = {}

    start = time.perf_counter()
    keys = generate_demo_keys()
    timings["key_generation_ms"] = (time.perf_counter() - start) * 1000
    key_material = {
        "device_public_key_pem": public_key_pem(keys["device_key"].public_key()),
        "edge_public_key_pem": public_key_pem(keys["edge_key"].public_key()),
        "receiver_public_key_pem": public_key_pem(keys["receiver_key"].public_key()),
    }
    phase_rows.append(
        {
            "run_uuid": run_uuid,
            "phase_order": 1,
            "phase_name": "1. Key Generation",
            "operation": "Generate device, edge, receiver, and 256-bit symmetric data keys",
            "time_ms": timings["key_generation_ms"],
            "real_or_proxy": "real cryptography",
            "status": "success",
            "detail": {
                "input_summary": {"source": "demo workflow bootstrap"},
                "output_summary": {
                    "device_key_fingerprint": short_hash(
                        sha256_of_text(key_material["device_public_key_pem"])
                    ),
                    "edge_key_fingerprint": short_hash(
                        sha256_of_text(key_material["edge_public_key_pem"])
                    ),
                    "receiver_key_fingerprint": short_hash(
                        sha256_of_text(key_material["receiver_public_key_pem"])
                    ),
                },
            },
        }
    )

    start = time.perf_counter()
    data_key, ciphertext_package = encrypt_iot_data(
        patient_bytes,
        keys["device_key"],
        keys["data_key"],
        policy,
    )
    timings["encryption_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "run_uuid": run_uuid,
            "phase_order": 2,
            "phase_name": "2. IoT Encryption",
            "operation": "Encrypt patient payload with XChaCha20-Poly1305 and sign request metadata with ECDSA",
            "time_ms": timings["encryption_ms"],
            "real_or_proxy": "real cryptography",
            "status": "success",
            "detail": {
                "input_summary": {
                    "patient_payload_sha256": sha256_hex(patient_bytes),
                    "policy_hash": short_hash(sha256_of_text(json.dumps(policy, sort_keys=True))),
                },
                "output_summary": {
                    "ciphertext_sha256": ciphertext_package["request"]["ciphertext_sha256"],
                    "payload_nonce_b64": ciphertext_package["payload_nonce"],
                    "signature_prefix": ciphertext_package["request_signature"][:24],
                },
            },
        }
    )

    start = time.perf_counter()
    authorization_package = edge_authorize(
        ciphertext_package,
        keys["edge_key"],
        {
            "requester_name": requester_name,
            "requester_domain": requester_domain,
            "requester_role": requester_role,
            "requester_specialty": ROLE_CATALOG.get(requester_role, {}).get("specialty"),
        },
    )
    # The edge decision is still simplified compared with the paper, but it is
    # now an actual policy evaluation step rather than an unconditional allow.
    timings["edge_authorization_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "run_uuid": run_uuid,
            "phase_order": 3,
            "phase_name": "3. Edge Authorization",
            "operation": "Verify device request and sign an authorization decision",
            "time_ms": timings["edge_authorization_ms"],
            "real_or_proxy": "real cryptography with simplified policy logic",
            "status": "success",
            "detail": {
                "input_summary": {
                    "requester_domain": requester_domain,
                    "requester_role": requester_role,
                    "required_specialty": policy["required_specialty"],
                },
                "output_summary": {
                    "decision": authorization_package["authorization"]["decision"],
                    "decision_reasons": authorization_package["authorization"][
                        "decision_reasons"
                    ],
                    "verified_request_signature": authorization_package["authorization"][
                        "verified_request_signature"
                    ],
                    "edge_signature_prefix": authorization_package["authorization_signature"][
                        :24
                    ],
                },
            },
        }
    )

    wrapped_key_package = {
        "authorization": authorization_package["authorization"],
        "wrap_source": "not_generated_due_to_denied_policy",
        "error": "Authorization decision denied access",
    }
    recovered_bytes = b""
    recovered_record = None
    match = False

    if authorization_package["authorization"]["authorized"]:
        # Allowed flow: generate a receiver-bound wrapped key package and let
        # Domain B perform the unwrap and final decryption locally.
        start = time.perf_counter()
        wrapped_key_package = cross_domain_wrap_data_key(
            data_key,
            authorization_package,
            keys["receiver_key"].public_key(),
        )
        timings["cross_domain_wrap_ms"] = (time.perf_counter() - start) * 1000
        phase_rows.append(
            {
                "run_uuid": run_uuid,
                "phase_order": 4,
                "phase_name": "4. Cross-Domain Transform",
                "operation": "Wrap the data key for the remote specialist using ECDH, HKDF, and XChaCha20-Poly1305",
                "time_ms": timings["cross_domain_wrap_ms"],
                "real_or_proxy": "PRE-like real primitive demo",
                "status": "success",
                "detail": {
                    "input_summary": {
                        "authorization_hash": short_hash(
                            sha256_of_text(
                                json.dumps(
                                    authorization_package["authorization"],
                                    sort_keys=True,
                                )
                            )
                        )
                    },
                    "output_summary": {
                        "wrapped_key_hash": short_hash(
                            sha256_of_text(wrapped_key_package["wrapped_data_key"])
                        ),
                        "proxy_ephemeral_key_fingerprint": short_hash(
                            sha256_of_text(wrapped_key_package["proxy_ephemeral_public_key_pem"])
                        ),
                        "wrap_source": wrapped_key_package["wrap_source"],
                    },
                },
            }
        )

        start = time.perf_counter()
        recovered_bytes = receiver_decrypt(
            ciphertext_package,
            wrapped_key_package,
            keys["receiver_key"],
        )
        timings["decryption_ms"] = (time.perf_counter() - start) * 1000
        recovered_record = json.loads(recovered_bytes.decode("utf-8"))
        match = recovered_record == patient_record
        phase_rows.append(
            {
                "run_uuid": run_uuid,
                "phase_order": 5,
                "phase_name": "5. Receiver Decryption",
                "operation": "Unwrap the data key and decrypt the patient record",
                "time_ms": timings["decryption_ms"],
                "real_or_proxy": "real cryptography",
                "status": "success" if match else "failed",
                "detail": {
                    "input_summary": {
                        "wrapped_key_hash": short_hash(
                            sha256_of_text(wrapped_key_package["wrapped_data_key"])
                        ),
                        "ciphertext_sha256": ciphertext_package["request"]["ciphertext_sha256"],
                    },
                    "output_summary": {
                        "recovered_sha256": sha256_hex(recovered_bytes),
                        "match_original_input": match,
                    },
                },
            }
        )
    else:
        # Denied flow: keep the ciphertext as-is, refuse to generate wrapped key
        # material, and record the receiver step as blocked/skipped for the UI.
        timings["cross_domain_wrap_ms"] = 0.0
        timings["decryption_ms"] = 0.0
        phase_rows.append(
            {
                "run_uuid": run_uuid,
                "phase_order": 4,
                "phase_name": "4. Cross-Domain Transform",
                "operation": "Wrap the data key for the remote specialist using ECDH, HKDF, and XChaCha20-Poly1305",
                "time_ms": 0.0,
                "real_or_proxy": "PRE-like real primitive demo",
                "status": "denied",
                "detail": {
                    "input_summary": {
                        "authorization_hash": short_hash(
                            sha256_of_text(
                                json.dumps(
                                    authorization_package["authorization"],
                                    sort_keys=True,
                                )
                            )
                        )
                    },
                    "output_summary": {
                        "wrap_source": wrapped_key_package["wrap_source"],
                        "error": wrapped_key_package["error"],
                    },
                },
            }
        )
        phase_rows.append(
            {
                "run_uuid": run_uuid,
                "phase_order": 5,
                "phase_name": "5. Receiver Decryption",
                "operation": "Unwrap the data key and decrypt the patient record",
                "time_ms": 0.0,
                "real_or_proxy": "real cryptography",
                "status": "skipped",
                "detail": {
                    "input_summary": {
                        "ciphertext_sha256": ciphertext_package["request"]["ciphertext_sha256"],
                        "reason": "authorization denied before key transform",
                    },
                    "output_summary": {
                        "recovered_sha256": "n/a",
                        "match_original_input": False,
                    },
                },
            }
        )

    blockchain_payload = build_blockchain_payload(
        sha256_hex(patient_bytes),
        policy,
        authorization_package,
        phase_rows,
    )
    try:
        blockchain_result = execute_blockchain_audit(blockchain_payload, run_dir)
        blockchain_status = "recorded"
        blockchain_error = None
        tx_map = {row["phase_name"]: row for row in blockchain_result["phase_logs"]}
        for phase_row in phase_rows:
            tx_row = tx_map.get(phase_row["phase_name"])
            if tx_row:
                phase_row["blockchain_tx_hash"] = tx_row["tx_hash"]
                phase_row["blockchain_block_number"] = tx_row["block_number"]
                phase_row["blockchain_gas_used"] = tx_row["gas_used"]
    except Exception as exc:  # pragma: no cover - graceful fallback for missing runtime pieces
        blockchain_result = {
            "status": "error",
            "backend": "embedded_ganache",
            "error": str(exc),
        }
        blockchain_status = "failed"
        blockchain_error = str(exc)

    audit_record = {
        "demo_type": "patient_ui_end_to_end_demo_v3",
        "timestamp": created_at,
        "run_uuid": run_uuid,
        "patient_case": case_key,
        "input_file": str(patient_input_path),
        "input_sha256": sha256_hex(patient_bytes),
        "decrypted_output_sha256": sha256_hex(recovered_bytes) if recovered_bytes else "n/a",
        "match": match,
        "phase_table": [
            {
                "phase": row["phase_name"],
                "operation": row["operation"],
                "time_ms": row["time_ms"],
                "real_or_proxy": row["real_or_proxy"],
            }
            for row in phase_rows
        ],
        "policy": policy,
        "request_context": patient_record["cross_domain_request"],
        "operation_sources": {
            "key_generation": "SECP256R1_ECC_keys_and_256bit_symmetric_data_key_real_cryptography",
            "payload_encryption": "XChaCha20Poly1305_real_cryptography",
            "device_request_signature": "ECDSA_SECP256R1_real_cryptography",
            "edge_authorization_signature": "ECDSA_SECP256R1_real_cryptography",
            "cross_domain_key_wrap": "ECDH_HKDF_XChaCha20Poly1305_real_cryptography",
            "audit_record": "sqlite_plus_embedded_ganache_audit_trail",
        },
        "limitations": [
            "Requester identity and patient data are still simulated for presentation purposes",
            "Edge policy decision remains simplified rather than full SSI/VC/ZKP verification",
            "Cross-domain transform is PRE-like key wrapping, not a full PRE implementation",
            "Blockchain stores hashes and audit events, not plaintext medical data",
            "This is not a hardware TEE attestation demo",
        ],
        "timings_ms": timings,
        "blockchain_status": blockchain_status,
    }
    owner_ingestion = build_owner_ingestion_summary(
        patient_record,
        key_material,
        ciphertext_package,
        authorization_package,
    )
    audit_record["owner_ingestion"] = owner_ingestion
    domain_views = build_domain_views(patient_record)
    workflow_story = build_workflow_story(
        patient_record,
        authorization_package,
        match,
        blockchain_status,
    )

    artifact_rows = [
        {
            "artifact_name": "patient_record.json",
            "file_path": str(patient_input_path),
            "sha256": sha256_of_file(patient_input_path),
            "category": "json",
        }
    ]
    artifact_rows.append(save_json(run_dir / "ciphertext_package.json", ciphertext_package))
    artifact_rows.append(save_json(run_dir / "authorization_package.json", authorization_package))
    artifact_rows.append(save_json(run_dir / "wrapped_key_package.json", wrapped_key_package))
    artifact_rows.append(save_json(run_dir / "audit_record.json", audit_record))
    artifact_rows.append(save_json(run_dir / "key_material_summary.json", key_material))
    artifact_rows.append(save_json(run_dir / "recovered_patient_record.json", recovered_record))
    artifact_rows.append(save_json(run_dir / "blockchain_result.json", blockchain_result))

    phase_rows_for_db = []
    for row in phase_rows:
        phase_rows_for_db.append(
            {
                **row,
                "detail_json": json.dumps(row["detail"], sort_keys=True),
            }
        )

    policy_hash = sha256_of_text(json.dumps(policy, sort_keys=True))
    authorization_hash = sha256_of_text(
        json.dumps(authorization_package["authorization"], sort_keys=True)
    )
    source_domain = patient_record["patient_profile"]["home_domain"]
    target_domain = patient_record["cross_domain_request"]["requester_domain"]
    patient_row = {
        "patient_id": patient_record["patient_profile"]["patient_id"],
        "patient_name": patient_record["patient_profile"]["patient_name"],
        "age": patient_record["patient_profile"]["age"],
        "gender": patient_record["patient_profile"]["gender"],
        "home_domain": patient_record["patient_profile"]["home_domain"],
        "ward": patient_record["patient_profile"]["ward"],
        "device_id": patient_record["iot_capture"]["device_id"],
        "diagnosis": patient_record["iot_capture"]["diagnosis"],
        "record_summary": patient_record["iot_capture"]["record_summary"],
        "vitals_json": json.dumps(patient_record["iot_capture"]["vitals"], sort_keys=True),
        "medications_json": json.dumps(patient_record["iot_capture"]["medications"], sort_keys=True),
        "allergies_json": json.dumps(patient_record["iot_capture"]["allergies"], sort_keys=True),
    }
    request_row = {
        "requester_name": requester_name,
        "requester_domain": requester_domain,
        "requester_role": requester_role,
        "required_specialty": patient_record["cross_domain_request"]["required_specialty"],
        "purpose": patient_record["cross_domain_request"]["purpose"],
        "authorized": authorization_package["authorization"]["authorized"],
        "authorization_decision": authorization_package["authorization"]["decision"],
        "decision_reasons_json": json.dumps(
            authorization_package["authorization"].get("decision_reasons", []),
            sort_keys=True,
        ),
    }
    policy_row = {
        "required_specialty": policy["required_specialty"],
        "data_classification": policy["data_classification"],
        "policy_size_l": policy["policy_size_l"],
        "allowed_domains_json": json.dumps(policy.get("allowed_domains", []), sort_keys=True),
        "allowed_roles_json": json.dumps(policy.get("allowed_roles", []), sort_keys=True),
        "policy_hash": policy_hash,
        "authorization_hash": authorization_hash,
        "verified_request_signature": authorization_package["authorization"][
            "verified_request_signature"
        ],
    }
    lifecycle_rows = build_lifecycle_rows(
        patient_record,
        authorization_package,
        match,
        blockchain_status,
    )
    tee_row = build_tee_snapshot(policy, authorization_package)
    audit_record["lifecycle_states"] = [
        {
            "stage_name": row["stage_name"],
            "state": row["state"],
            "actor_domain": row["actor_domain"],
        }
        for row in lifecycle_rows
    ]
    audit_record["tee_summary"] = {
        "enclave_label": tee_row["enclave_label"],
        "attestation_mode": tee_row["attestation_mode"],
        "plaintext_exposed": tee_row["plaintext_exposed"],
    }
    upsert_artifact_row(artifact_rows, save_json(run_dir / "audit_record.json", audit_record))
    artifact_hashes = [
        row["sha256"] for row in artifact_rows if row["artifact_name"] != "audit_record.json"
    ]
    # Excluding `audit_record.json` from the Merkle scope avoids a self-reference:
    # the audit file contains the Merkle root, so including its own hash would
    # force an infinite rewrite loop.
    integrity_row = {
        "merkle_root": merkle_root(artifact_hashes),
        "artifact_count": len(artifact_hashes),
        "ciphertext_sha256": ciphertext_package["request"]["ciphertext_sha256"],
        "authorization_hash": authorization_hash,
        "policy_hash": policy_hash,
        "artifact_hashes_json": json.dumps(artifact_hashes, sort_keys=True),
    }
    audit_record["integrity"] = {
        "artifact_merkle_root": integrity_row["merkle_root"],
        "artifact_count": integrity_row["artifact_count"],
        "merkle_scope": "all_artifacts_except_audit_record_json",
    }
    upsert_artifact_row(artifact_rows, save_json(run_dir / "audit_record.json", audit_record))

    run_row = {
        "run_uuid": run_uuid,
        "created_at": created_at,
        "case_key": case_key,
        "source_domain": source_domain,
        "target_domain": target_domain,
        "requester_name": requester_name,
        "requester_domain": requester_domain,
        "requester_role": requester_role,
        "authorization_decision": authorization_package["authorization"]["decision"],
        "authorized": authorization_package["authorization"]["authorized"],
        "policy_hash": policy_hash,
        "authorization_hash": authorization_hash,
        "receiver_key_fingerprint": short_hash(key_material["receiver_public_key_pem"]),
        "stored_phase_count": len(phase_rows),
        "stored_artifact_count": len(artifact_rows),
        "run_dir": str(run_dir),
        "input_sha256": sha256_hex(patient_bytes),
        "output_sha256": sha256_hex(recovered_bytes) if recovered_bytes else "ACCESS_DENIED",
        "matched": match,
        "blockchain_status": blockchain_status,
        "blockchain_backend": blockchain_result.get("backend"),
        "blockchain_chain_id": str(blockchain_result.get("chain_id", "")) or None,
        "blockchain_contract_address": blockchain_result.get("contract_address"),
        "blockchain_error": blockchain_error,
    }

    with connect_db(DB_PATH) as connection:
        insert_run(
            connection,
            run_row,
            phase_rows_for_db,
            artifact_rows,
            patient_row=patient_row,
            request_row=request_row,
            policy_row=policy_row,
            lifecycle_rows=lifecycle_rows,
            integrity_row=integrity_row,
            tee_row=tee_row,
        )

    result_bundle = {
        "run_uuid": run_uuid,
        "created_at": created_at,
        "run_dir": str(run_dir),
        "patient_record": patient_record,
        "recovered_record": recovered_record,
        "ciphertext_package": ciphertext_package,
        "authorization_package": authorization_package,
        "wrapped_key_package": wrapped_key_package,
        "audit_record": audit_record,
        "owner_ingestion": owner_ingestion,
        "domains": domain_views,
        "workflow_story": workflow_story,
        "key_material": key_material,
        "blockchain_result": blockchain_result,
        "phase_rows": phase_rows,
        "artifacts": artifact_rows,
        "database": {
            "db_path": str(DB_PATH),
            "run_uuid": run_uuid,
            "source_domain": source_domain,
            "target_domain": target_domain,
            "authorization_decision": authorization_package["authorization"]["decision"],
            "authorized": authorization_package["authorization"]["authorized"],
            "policy_hash": policy_hash,
            "authorization_hash": authorization_hash,
            "stored_phase_count": len(phase_rows),
            "stored_artifact_count": len(artifact_rows),
            "stored_patient_snapshot": True,
            "stored_request_context": True,
            "stored_policy_snapshot": True,
            "stored_lifecycle_events": len(lifecycle_rows),
            "stored_integrity_snapshot": True,
            "stored_tee_snapshot": True,
            "artifact_merkle_root": integrity_row["merkle_root"],
        },
    }
    save_json(run_dir / "result_bundle.json", result_bundle)
    return result_bundle


def render_home_page():
    with connect_db(DB_PATH) as connection:
        recent_runs = list_recent_runs(connection)

    recent_total = len(recent_runs)
    recent_allowed = sum(1 for row in recent_runs if row["authorization_decision"] == "allow")
    recent_denied = sum(1 for row in recent_runs if row["authorization_decision"] == "deny")
    recent_recorded = sum(1 for row in recent_runs if row["blockchain_status"] == "recorded")

    def run_badge(value, tone):
        return (
            f'<span class="status-badge status-{tone}">{html.escape(value or "n/a")}</span>'
        )

    recent_rows = "".join(
        f"""
        <tr>
          <td><a href="/runs/{html.escape(row['run_uuid'])}">{html.escape(row['run_uuid'])}</a></td>
          <td>{html.escape(row['created_at'])}</td>
          <td>{html.escape(row['case_key'])}</td>
          <td>{html.escape((row['source_domain'] or 'n/a'))} → {html.escape((row['target_domain'] or row['requester_domain'] or 'n/a'))}</td>
          <td>{html.escape(row['requester_name'])}</td>
          <td>{run_badge(row['authorization_decision'] or 'n/a', 'good' if row['authorization_decision'] == 'allow' else 'warn' if row['authorization_decision'] == 'deny' else 'neutral')}</td>
          <td>{run_badge('match' if row['matched'] else 'mismatch', 'good' if row['matched'] else 'warn')}</td>
          <td>{run_badge(row['blockchain_status'], 'good' if row['blockchain_status'] == 'recorded' else 'neutral')}</td>
        </tr>
        """
        for row in recent_runs
    )
    if not recent_rows:
        recent_rows = '<tr><td colspan="8">No runs yet.</td></tr>'

    case_options = "".join(
        option_html(key, f"{value['patient_name']} ({key.title()})", "cardiology")
        for key, value in PATIENT_CASES.items()
    )
    role_options = "".join(
        option_html(key, label, "cardiology_specialist") for key, label in ROLE_LABELS.items()
    )
    domain_options = "".join(
        option_html(value, value.replace("_", " "), "University_Medical_Network")
        for value in DOMAIN_OPTIONS
    )
    requester_profile_options = "".join(
        option_html(
            key,
            f"{value['label']} [{value['recommended_case']}] ({value['expected_outcome']})",
            "cardiology_allowed",
        )
        for key, value in REQUESTER_PROFILES.items()
    )
    requester_profile_options += option_html("__custom__", "Custom edited values", "__custom__")
    requester_profiles_json = html.escape(json.dumps(REQUESTER_PROFILES, sort_keys=True))
    scenario_library_markup = []
    for case_key, case_value in PATIENT_CASES.items():
        case_profiles = [
            (profile_key, profile_value)
            for profile_key, profile_value in REQUESTER_PROFILES.items()
            if profile_value["recommended_case"] == case_key
        ]
        case_profiles.sort(key=lambda item: (item[1]["expected_outcome"], item[1]["label"]))
        scenario_cards = []
        for profile_key, profile_value in case_profiles:
            outcome = profile_value["expected_outcome"]
            outcome_tone = "good" if outcome == "allow" else "warn"
            scenario_cards.append(
                f"""
                <article class="scenario-card">
                  <div class="scenario-top">
                    <strong>{html.escape(profile_value['label'])}</strong>
                    {run_badge(outcome, outcome_tone)}
                  </div>
                  <p class="scenario-copy">{html.escape(case_value['record_summary'])}</p>
                  <div class="scenario-meta">
                    <span><strong>Requester:</strong> {html.escape(profile_value['requester_name'])}</span>
                    <span><strong>Domain:</strong> {html.escape(profile_value['requester_domain'])}</span>
                    <span><strong>Role:</strong> {html.escape(ROLE_LABELS.get(profile_value['requester_role'], profile_value['requester_role']))}</span>
                    <span><strong>Required specialty:</strong> {html.escape(case_value['required_specialty'])}</span>
                  </div>
                  <button type="button" class="scenario-button" data-profile-key="{html.escape(profile_key)}">Use This Scenario</button>
                </article>
                """
            )

        scenario_library_markup.append(
            f"""
            <section class="scenario-group">
              <div class="scenario-group-head">
                <div>
                  <h3>{html.escape(case_value['patient_name'])} <span class="scenario-case-key">({html.escape(case_key)})</span></h3>
                  <p>{html.escape(case_value['diagnosis'])}</p>
                </div>
                <div class="scenario-group-meta">
                  <span><strong>Home domain:</strong> {html.escape(case_value['domain'])}</span>
                  <span><strong>Device:</strong> {html.escape(case_value['device_id'])}</span>
                </div>
              </div>
              <div class="scenario-grid">
                {''.join(scenario_cards) if scenario_cards else '<div class="scenario-empty">No requester presets configured for this case yet.</div>'}
              </div>
            </section>
            """
        )

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Demo v3</title>
    <style>
      :root {{
        --bg: #efe7da;
        --paper: #fffaf3;
        --ink: #17232b;
        --muted: #63717a;
        --accent: #0f5c6e;
        --accent-2: #c06b2c;
        --line: #d8c7b2;
        --good: #2c7a62;
        --soft: #f7efe3;
        --shadow: rgba(73, 57, 40, 0.1);
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        font-family: Georgia, "Times New Roman", serif;
        background:
          radial-gradient(circle at top left, rgba(192,107,44,0.16), transparent 24rem),
          radial-gradient(circle at bottom right, rgba(15,92,110,0.08), transparent 22rem),
          linear-gradient(180deg, #f8f2e9 0%, var(--bg) 100%);
        color: var(--ink);
      }}
      .shell {{
        max-width: 1180px;
        margin: 0 auto;
        padding: 2rem 1.25rem 3rem;
      }}
      .hero {{
        display: grid;
        grid-template-columns: 1.25fr 1fr;
        gap: 1.25rem;
        margin-bottom: 1.25rem;
      }}
      .card {{
        background: rgba(255,250,243,0.96);
        border: 1px solid var(--line);
        border-radius: 24px;
        box-shadow: 0 18px 40px var(--shadow);
        padding: 1.3rem;
      }}
      h1, h2, h3 {{ margin: 0 0 0.65rem; }}
      h1 {{ font-size: 2.2rem; line-height: 1.06; }}
      h2 {{ font-size: 1.35rem; }}
      p {{ line-height: 1.58; margin: 0.25rem 0 0; }}
      .eyebrow {{
        font-size: 0.82rem;
        letter-spacing: 0.16em;
        text-transform: uppercase;
        color: var(--accent);
      }}
      .hero-copy {{
        max-width: 42rem;
      }}
      .hero-copy p {{
        font-size: 1.02rem;
      }}
      .hero-badges {{
        display: flex;
        flex-wrap: wrap;
        gap: 0.65rem;
        margin-top: 1rem;
      }}
      .stat-strip {{
        display: grid;
        gap: 0.75rem;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        margin-top: 1.2rem;
      }}
      .stat-card {{
        padding: 0.95rem 1rem;
        border-radius: 18px;
        background: linear-gradient(180deg, rgba(255,255,255,0.8), rgba(247,239,227,0.9));
        border: 1px solid #ead9c3;
      }}
      .stat-card strong {{
        display: block;
        font-size: 1.35rem;
        color: var(--accent);
      }}
      .stat-card span {{
        color: var(--muted);
        font-size: 0.88rem;
      }}
      .grid {{
        display: grid;
        gap: 1rem;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      }}
      label {{
        display: block;
        font-size: 0.92rem;
        margin-bottom: 0.35rem;
        color: var(--muted);
      }}
      input, select {{
        width: 100%;
        padding: 0.8rem 0.9rem;
        border-radius: 14px;
        border: 1px solid #c6b499;
        background: white;
        font: inherit;
        color: var(--ink);
      }}
      input:focus, select:focus {{
        outline: 2px solid rgba(15,92,110,0.18);
        border-color: var(--accent);
      }}
      button {{
        border: 0;
        border-radius: 999px;
        background: linear-gradient(135deg, var(--accent), #0a9396);
        color: white;
        padding: 0.95rem 1.4rem;
        font: inherit;
        cursor: pointer;
        font-weight: 700;
        box-shadow: 0 10px 24px rgba(10, 147, 150, 0.24);
      }}
      button:hover {{ filter: brightness(1.03); }}
      .button-row {{
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 0.8rem;
        margin-top: 1.2rem;
        padding-top: 1rem;
        border-top: 1px solid #eadbc8;
      }}
      .button-note {{
        color: var(--muted);
        font-size: 0.9rem;
      }}
      table {{
        width: 100%;
        border-collapse: collapse;
      }}
      th, td {{
        text-align: left;
        padding: 0.8rem 0.55rem;
        border-bottom: 1px solid #eadbc8;
        font-size: 0.95rem;
        vertical-align: top;
      }}
      th {{
        color: var(--muted);
        font-size: 0.82rem;
        letter-spacing: 0.08em;
        text-transform: uppercase;
      }}
      .pill {{
        display: inline-block;
        background: #e7f1ef;
        color: var(--good);
        border-radius: 999px;
        padding: 0.4rem 0.78rem;
        font-size: 0.85rem;
      }}
      .mini-grid {{
        display: grid;
        gap: 0.75rem;
        grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
        margin-top: 1rem;
      }}
      .mini-card {{
        padding: 0.9rem 1rem;
        border-radius: 18px;
        background: var(--soft);
        border: 1px solid #ead9c3;
      }}
      .mini-card strong {{
        display: block;
        margin-bottom: 0.2rem;
      }}
      .hint {{
        margin-top: 0.45rem;
        color: var(--muted);
        font-size: 0.88rem;
      }}
      .form-stack {{
        display: grid;
        gap: 1rem;
      }}
      .form-panel {{
        border: 1px solid #eadbc8;
        border-radius: 20px;
        background: linear-gradient(180deg, rgba(255,255,255,0.72), rgba(247,239,227,0.75));
        padding: 1rem;
      }}
      .panel-title {{
        display: flex;
        align-items: baseline;
        gap: 0.6rem;
        margin-bottom: 0.8rem;
      }}
      .panel-index {{
        color: var(--accent);
        font-size: 0.82rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
      }}
      .section-copy {{
        color: var(--muted);
        margin-bottom: 0.8rem;
      }}
      .scope-grid {{
        display: grid;
        gap: 1rem;
        grid-template-columns: 1fr 1fr;
      }}
      .scope-box {{
        padding: 1rem;
        border-radius: 18px;
        border: 1px solid #ead9c3;
        background: linear-gradient(180deg, rgba(255,255,255,0.78), rgba(247,239,227,0.86));
      }}
      .scope-box h3 {{
        margin-bottom: 0.55rem;
      }}
      .scope-box ul {{
        margin: 0;
        padding-left: 1.1rem;
      }}
      .recent-wrap {{
        overflow-x: auto;
      }}
      .status-badge {{
        display: inline-block;
        border-radius: 999px;
        padding: 0.28rem 0.62rem;
        font-size: 0.82rem;
        border: 1px solid transparent;
        white-space: nowrap;
      }}
      .status-good {{
        background: #e7f1ef;
        color: var(--good);
        border-color: #bfd9d0;
      }}
      .status-warn {{
        background: #f8eadb;
        color: var(--accent-2);
        border-color: #ebcfb0;
      }}
      .status-neutral {{
        background: #f1ece3;
        color: var(--muted);
        border-color: #e1d3be;
      }}
      .table-note {{
        margin-top: 0.75rem;
        color: var(--muted);
        font-size: 0.88rem;
      }}
      .scenario-group + .scenario-group {{
        margin-top: 1rem;
        padding-top: 1rem;
        border-top: 1px solid #eadbc8;
      }}
      .scenario-group-head {{
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        align-items: start;
        margin-bottom: 0.9rem;
      }}
      .scenario-case-key {{
        color: var(--muted);
        font-size: 0.92rem;
      }}
      .scenario-group-meta {{
        display: grid;
        gap: 0.3rem;
        min-width: 220px;
        color: var(--muted);
        font-size: 0.9rem;
      }}
      .scenario-grid {{
        display: grid;
        gap: 0.9rem;
        grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      }}
      .scenario-card {{
        padding: 1rem;
        border-radius: 18px;
        border: 1px solid #ead9c3;
        background: linear-gradient(180deg, rgba(255,255,255,0.76), rgba(247,239,227,0.84));
      }}
      .scenario-top {{
        display: flex;
        justify-content: space-between;
        gap: 0.8rem;
        align-items: start;
      }}
      .scenario-copy {{
        margin-top: 0.6rem;
        color: var(--muted);
        font-size: 0.93rem;
      }}
      .scenario-meta {{
        display: grid;
        gap: 0.3rem;
        margin-top: 0.7rem;
        font-size: 0.9rem;
      }}
      .scenario-button {{
        margin-top: 0.9rem;
        width: 100%;
        padding: 0.8rem 1rem;
      }}
      .scenario-empty {{
        color: var(--muted);
        padding: 0.9rem 0;
      }}
      @media (max-width: 860px) {{
        .hero {{ grid-template-columns: 1fr; }}
        h1 {{ font-size: 1.9rem; }}
        .stat-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        .scenario-group-head {{ flex-direction: column; }}
        .scope-grid {{ grid-template-columns: 1fr; }}
      }}
    </style>
  </head>
  <body>
    <div class="shell">
      <section class="hero">
        <div class="card">
          <div class="eyebrow">Demo v3</div>
          <div class="hero-copy">
            <h1>Cross-Domain Access Control Demo</h1>
            <p>
              This demo shows a simple Domain A to Domain B data-sharing flow with
              authorization, secure transfer, and result tracking.
            </p>
          </div>
          <div class="hero-badges">
            <div class="pill">Domain A owner side</div>
            <div class="pill">Domain B requester side</div>
            <div class="pill">Clear allow or deny result</div>
          </div>
          <div class="stat-strip">
            <div class="stat-card">
              <strong>{recent_total}</strong>
              <span>Total recorded runs</span>
            </div>
            <div class="stat-card">
              <strong>{recent_allowed}</strong>
              <span>Allowed decisions</span>
            </div>
            <div class="stat-card">
              <strong>{recent_denied}</strong>
              <span>Denied decisions</span>
            </div>
            <div class="stat-card">
              <strong>{recent_recorded}</strong>
              <span>Blockchain-recorded runs</span>
            </div>
          </div>
          <div class="mini-grid">
            <div class="mini-card">
              <strong>1. Choose a preset</strong>
              Use an authorized or unauthorized requester.
            </div>
            <div class="mini-card">
              <strong>2. Run the demo</strong>
              The form auto-fills the matching patient case.
            </div>
            <div class="mini-card">
              <strong>3. Review the result</strong>
              Open the run page to see each step clearly.
            </div>
          </div>
        </div>
        <form class="card" method="post" action="/run-demo">
          <h2>Start Demo Run</h2>
          <p class="section-copy">Choose a preset to autofill the form, then edit any field you want before running the demo.</p>
          <div class="form-stack">
            <section class="form-panel">
              <div class="panel-title">
                <div class="panel-index">Step 1</div>
                <h3>Select a requester preset</h3>
              </div>
              <label for="requester_profile">Requester preset</label>
              <select id="requester_profile" name="requester_profile">{requester_profile_options}</select>
              <div class="hint">Selecting a preset fills the case, name, domain, and role fields. You can adjust them before running.</div>
            </section>
            <section class="form-panel">
              <div class="panel-title">
                <div class="panel-index">Step 2</div>
                <h3>Adjust the run details</h3>
              </div>
              <div class="grid">
                <div>
                  <label for="case_key">Patient case</label>
                  <select id="case_key" name="case_key">{case_options}</select>
                </div>
                <div>
                  <label for="requester_name">Requester name</label>
                  <input id="requester_name" name="requester_name" value="Dr. Kanya Remote" required>
                </div>
                <div>
                  <label for="requester_domain">Requester domain</label>
                  <select id="requester_domain" name="requester_domain">{domain_options}</select>
                </div>
                <div>
                  <label for="requester_role">Requester role</label>
                  <select id="requester_role" name="requester_role">{role_options}</select>
                </div>
              </div>
            </section>
          </div>
          <div class="button-row">
            <div class="button-note">The run will use the values currently shown in the form.</div>
            <button type="submit">Run Demo v3</button>
          </div>
        </form>
      </section>

      <section class="card">
        <h2>Demo Flow</h2>
        <p class="section-copy">The page below will walk through these steps after each run.</p>
        <div class="mini-grid">
          <div class="mini-card"><strong>1. Request</strong> Domain B sends a request for access.</div>
          <div class="mini-card"><strong>2. Protect</strong> Domain A prepares and protects the patient data.</div>
          <div class="mini-card"><strong>3. Decide</strong> The edge checks policy and returns allow or deny.</div>
          <div class="mini-card"><strong>4. Transfer</strong> If allowed, the bridge prepares receiver-bound package data.</div>
          <div class="mini-card"><strong>5. Result</strong> Domain B decrypts if approved, or is blocked if denied.</div>
          <div class="mini-card"><strong>6. Record</strong> The run is saved so you can review it later.</div>
        </div>
      </section>

      <section class="card" style="margin-top: 1rem;">
        <h2>Real vs Simulated</h2>
        <p class="section-copy">This keeps the one-laptop demo aligned with the paper while making the prototype scope explicit.</p>
        <div class="scope-grid">
          <div class="scope-box">
            <h3>Real in this demo</h3>
            <ul>
              <li>XChaCha20-Poly1305 payload encryption</li>
              <li>ECDSA request and authorization signatures</li>
              <li>ECDH + HKDF + XChaCha20-Poly1305 key wrapping</li>
              <li>SQLite run persistence and artifact tracking</li>
              <li>Local Ganache + Solidity blockchain audit</li>
            </ul>
          </div>
          <div class="scope-box">
            <h3>Simplified or simulated</h3>
            <ul>
              <li>Requester identity and patient identity environment</li>
              <li>SSI / VC / ZKP verification logic</li>
              <li>Hardware TEE execution and attestation</li>
              <li>Two deployed domains across real infrastructure</li>
              <li>Full CP-ABE / PRE / query-bound disclosure stack</li>
            </ul>
          </div>
        </div>
      </section>

      <section class="card" style="margin-top: 1rem;">
        <h2>Scenario Library</h2>
        <p class="section-copy">Browse built-in scenarios by patient case and load one directly into the form.</p>
        {''.join(scenario_library_markup)}
      </section>

      <section class="card" style="margin-top: 1rem;">
        <h2>Recent runs</h2>
        <p class="section-copy">Open any previous run to show its full timeline and result page.</p>
        <div class="recent-wrap">
          <table>
            <thead>
              <tr>
                <th>Run</th>
                <th>Created</th>
                <th>Case</th>
                <th>Route</th>
                <th>Requester</th>
                <th>Decision</th>
                <th>Result</th>
                <th>Blockchain</th>
              </tr>
            </thead>
            <tbody>{recent_rows}</tbody>
          </table>
        </div>
        <div class="table-note">Recent runs now highlight decision, outcome, and blockchain status for faster review.</div>
      </section>

    </div>
    <script>
      const requesterProfiles = JSON.parse("{requester_profiles_json}");
      const profileSelect = document.getElementById("requester_profile");
      const caseKey = document.getElementById("case_key");
      const requesterName = document.getElementById("requester_name");
      const requesterDomain = document.getElementById("requester_domain");
      const requesterRole = document.getElementById("requester_role");
      const builtInProfileKeys = new Set(Object.keys(requesterProfiles));
      const scenarioButtons = document.querySelectorAll("[data-profile-key]");

      function applyRequesterProfile() {{
        const profile = requesterProfiles[profileSelect.value];
        if (!profile) return;
        caseKey.value = profile.recommended_case;
        requesterName.value = profile.requester_name;
        requesterDomain.value = profile.requester_domain;
        requesterRole.value = profile.requester_role;
      }}

      function markCustomIfEdited() {{
        if (builtInProfileKeys.has(profileSelect.value)) {{
          profileSelect.value = "__custom__";
        }}
      }}

      profileSelect.addEventListener("change", applyRequesterProfile);
      caseKey.addEventListener("change", markCustomIfEdited);
      requesterName.addEventListener("input", markCustomIfEdited);
      requesterDomain.addEventListener("change", markCustomIfEdited);
      requesterRole.addEventListener("change", markCustomIfEdited);
      scenarioButtons.forEach((button) => {{
        button.addEventListener("click", () => {{
          profileSelect.value = button.dataset.profileKey;
          applyRequesterProfile();
          profileSelect.scrollIntoView({{ behavior: "smooth", block: "center" }});
        }});
      }});
      applyRequesterProfile();
    </script>
  </body>
</html>"""


def render_run_page(result):
    audit = result["audit_record"]
    phases = result["phase_rows"]
    blockchain = result["blockchain_result"]
    domains = result["domains"]
    workflow_story = result["workflow_story"]
    owner_ingestion = result["owner_ingestion"]
    decision = result["authorization_package"]["authorization"]["decision"]
    decision_reasons = result["authorization_package"]["authorization"].get(
        "decision_reasons", []
    )
    authorized = result["authorization_package"]["authorization"]["authorized"]
    match_state = "match" if audit["match"] else "mismatch"
    decryption_state = "decrypted" if authorized and audit["match"] else "blocked"
    evidence_state = "recorded" if audit["blockchain_status"] == "recorded" else "partial"
    decision_tone = "good" if decision == "allow" else "warn"
    decryption_tone = "good" if decryption_state == "decrypted" else "warn"
    evidence_tone = "good" if evidence_state == "recorded" else "neutral"
    match_tone = "good" if match_state == "match" else "warn"
    decision_reason_markup = "".join(
        f"<li>{html.escape(reason)}</li>" for reason in decision_reasons
    ) or "<li>No decision reasons recorded.</li>"
    blockchain_setup_rows = ""
    if blockchain.get("status") == "ok":
        setup = blockchain["setup_transactions"]
        blockchain_setup_rows = f"""
        <li>Policy stored: tx {html.escape(setup['policy_store']['tx_hash'])[:18]}... in block {setup['policy_store']['block_number']}</li>
        <li>Authorization stored: tx {html.escape(setup['authorization_set']['tx_hash'])[:18]}... in block {setup['authorization_set']['block_number']}</li>
        """
    else:
        blockchain_setup_rows = f"<li>Blockchain audit unavailable: {html.escape(blockchain.get('error', 'unknown error'))}</li>"

    phase_cards = []
    for row in phases:
        tx_markup = ""
        if row.get("blockchain_tx_hash"):
            tx_markup = f"""
            <div class="meta-row">
              <span>Blockchain tx</span>
              <strong>{html.escape(row['blockchain_tx_hash'])}</strong>
            </div>
            <div class="meta-row">
              <span>Block / gas</span>
              <strong>{row['blockchain_block_number']} / {html.escape(str(row['blockchain_gas_used']))}</strong>
            </div>
            """
        else:
            tx_markup = """
            <div class="meta-row">
              <span>Blockchain tx</span>
              <strong>Not recorded</strong>
            </div>
            """
        phase_cards.append(
            f"""
            <article class="phase-card">
              <div class="phase-head">
                <div>
                  <div class="phase-index">{html.escape(row['phase_name'])}</div>
                  <h3>{html.escape(row['operation'])}</h3>
                </div>
                <div class="time-chip">{row['time_ms']:.3f} ms</div>
              </div>
              <div class="meta-row"><span>Execution type</span><strong>{html.escape(row['real_or_proxy'])}</strong></div>
              <div class="meta-row"><span>Status</span><strong>{html.escape(row['status'])}</strong></div>
              {tx_markup}
              <div class="io-grid">
                <div>
                  <h4>Input summary</h4>
                  <pre>{format_json_block(row['detail']['input_summary'])}</pre>
                </div>
                <div>
                  <h4>Output summary</h4>
                  <pre>{format_json_block(row['detail']['output_summary'])}</pre>
                </div>
              </div>
            </article>
            """
        )

    artifacts_markup = "".join(
        f"<li>{html.escape(item['artifact_name'])}: {html.escape(item['sha256'])[:18]}...<br><code>{html.escape(item['file_path'])}</code></li>"
        for item in result["artifacts"]
    )
    domain_markup = []
    for key in ("domain_a", "bridge", "domain_b"):
        block = domains[key]
        actor_markup = "".join(f"<li>{html.escape(item)}</li>" for item in block.get("actors", []))
        responsibility_markup = "".join(
            f"<li>{html.escape(item)}</li>" for item in block["responsibilities"]
        )
        actor_section = f"<h3>Actors</h3><ul>{actor_markup}</ul>" if actor_markup else ""
        domain_markup.append(
            f"""
            <article class="summary-box">
              <span class="k">{html.escape(block['label'])}</span>
              <div class="v">{html.escape(block.get('domain_name', block['role']))}</div>
              <p>{html.escape(block['role'])}</p>
              {actor_section}
              <h3>Responsibilities</h3>
              <ul>{responsibility_markup}</ul>
            </article>
            """
        )

    workflow_markup = "".join(
        f"""
        <article class="phase-card">
          <div class="phase-head">
            <div>
              <div class="phase-index">{html.escape(item['domain'])}</div>
              <h3>{html.escape(item['title'])}</h3>
            </div>
            <div class="time-chip">{html.escape(item['status'])}</div>
          </div>
          <p>{html.escape(item['summary'])}</p>
        </article>
        """
        for item in workflow_story
    )

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{html.escape(result['run_uuid'])}</title>
    <style>
      :root {{
        --bg: #f1ede6;
        --panel: #fffaf3;
        --ink: #172026;
        --muted: #61707a;
        --line: #d5cab7;
        --accent: #004e64;
        --accent-2: #b85c38;
        --good: #2f7f6b;
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        font-family: Georgia, "Times New Roman", serif;
        color: var(--ink);
        background:
          radial-gradient(circle at top right, rgba(0,78,100,0.13), transparent 22rem),
          linear-gradient(180deg, #fbf7f0 0%, var(--bg) 100%);
      }}
      .shell {{
        max-width: 1240px;
        margin: 0 auto;
        padding: 1.5rem 1.25rem 3rem;
      }}
      a {{ color: var(--accent); }}
      .topbar {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 1rem;
        margin-bottom: 1rem;
      }}
      .hero, .panel, .phase-card {{
        background: rgba(255,250,243,0.96);
        border: 1px solid var(--line);
        border-radius: 24px;
        box-shadow: 0 18px 42px rgba(92, 74, 56, 0.08);
      }}
      .hero {{
        padding: 1.35rem;
        margin-bottom: 1rem;
      }}
      .summary-grid, .strip-grid, .io-grid {{
        display: grid;
        gap: 1rem;
      }}
      .summary-grid {{
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        margin-top: 1rem;
      }}
      .strip-grid {{
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      }}
      .panel {{
        padding: 1.1rem 1.2rem;
        margin-bottom: 1rem;
      }}
      .summary-box {{
        padding: 1rem;
        border-radius: 18px;
        background: #fff;
        border: 1px solid #e7dccd;
      }}
      .summary-box .k {{
        display: block;
        color: var(--muted);
        font-size: 0.86rem;
        margin-bottom: 0.25rem;
      }}
      .summary-box .v {{
        font-size: 1.04rem;
      }}
      .hash-box code {{
        display: block;
        margin-top: 0.4rem;
        padding: 0.7rem 0.8rem;
        border-radius: 14px;
        background: #f8f4ed;
        border: 1px solid #eadfce;
        font-size: 0.84rem;
        line-height: 1.45;
        white-space: pre-wrap;
        word-break: break-all;
      }}
      .hero-summary {{
        display: grid;
        gap: 1rem;
        grid-template-columns: 1.2fr 1fr;
        margin-top: 1rem;
      }}
      .hero-main {{
        padding: 1rem;
        border-radius: 20px;
        background: linear-gradient(180deg, rgba(255,255,255,0.84), rgba(244,238,229,0.88));
        border: 1px solid #e7dccd;
      }}
      .decision-row {{
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.7rem;
        margin-top: 0.4rem;
      }}
      .status-badge {{
        display: inline-block;
        border-radius: 999px;
        padding: 0.3rem 0.7rem;
        font-size: 0.83rem;
        border: 1px solid transparent;
        white-space: nowrap;
      }}
      .status-good {{
        background: #e7f1ef;
        color: var(--good);
        border-color: #bfd9d0;
      }}
      .status-warn {{
        background: #f8eadb;
        color: var(--accent-2);
        border-color: #ebcfb0;
      }}
      .status-neutral {{
        background: #f1ece3;
        color: var(--muted);
        border-color: #e1d3be;
      }}
      .reason-list {{
        margin-top: 0.85rem;
        padding-left: 1.1rem;
        color: var(--ink);
      }}
      .hero-note {{
        color: var(--muted);
        font-size: 0.93rem;
        margin-top: 0.7rem;
      }}
      .phase-card {{
        padding: 1.15rem;
        margin-bottom: 1rem;
      }}
      .phase-head {{
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        align-items: start;
      }}
      .phase-index {{
        color: var(--accent);
        text-transform: uppercase;
        letter-spacing: 0.14em;
        font-size: 0.78rem;
      }}
      .time-chip {{
        background: #e3eef2;
        color: var(--accent);
        border-radius: 999px;
        padding: 0.45rem 0.8rem;
        white-space: nowrap;
      }}
      .meta-row {{
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        border-top: 1px solid #eee3d5;
        padding: 0.6rem 0;
      }}
      .meta-row span {{ color: var(--muted); }}
      .io-grid {{
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        margin-top: 0.75rem;
      }}
      pre {{
        margin: 0;
        white-space: pre-wrap;
        word-break: break-word;
        background: #f8f4ed;
        border-radius: 18px;
        padding: 0.95rem;
        border: 1px solid #eadfce;
        font-size: 0.88rem;
      }}
      ul {{
        margin: 0;
        padding-left: 1.1rem;
      }}
      code {{
        font-family: "Courier New", monospace;
      }}
      @media (max-width: 720px) {{
        .phase-head, .meta-row, .topbar, .hero-summary {{
          flex-direction: column;
          align-items: start;
        }}
      }}
      @media (max-width: 900px) {{
        .hero-summary {{
          grid-template-columns: 1fr;
        }}
      }}
    </style>
  </head>
  <body>
    <div class="shell">
      <div class="topbar">
        <a href="/">Back to Demo v3 home</a>
        <div>Run ID: <strong>{html.escape(result['run_uuid'])}</strong></div>
      </div>

      <section class="hero">
        <h1>Simulated bilateral run from Domain A to Domain B</h1>
        <p>
          This run shows a patient-data owner in Domain A serving an external requester
          in Domain B through a simplified bilateral access-control workflow.
        </p>
        <div class="hero-summary">
          <div class="hero-main">
            <div class="phase-index">Run Outcome</div>
            <h2>{html.escape(audit['request_context']['requester_name'])} requesting {html.escape(audit['patient_case'])}</h2>
            <div class="decision-row">
              <span class="status-badge status-{decision_tone}">Decision: {html.escape(decision)}</span>
              <span class="status-badge status-{decryption_tone}">Decryption: {html.escape(decryption_state)}</span>
              <span class="status-badge status-{evidence_tone}">Evidence: {html.escape(evidence_state)}</span>
              <span class="status-badge status-{match_tone}">Output: {html.escape(match_state)}</span>
            </div>
            <ul class="reason-list">{decision_reason_markup}</ul>
            <p class="hero-note">Requester role: {html.escape(audit['request_context']['requester_role'])} from {html.escape(audit['request_context']['requester_domain'])}. Domain A policy requires {html.escape(result['patient_record']['cross_domain_request']['required_specialty'])} access for this case.</p>
          </div>
          <div class="summary-grid">
            <div class="summary-box"><span class="k">Patient case</span><span class="v">{html.escape(audit['patient_case'])}</span></div>
            <div class="summary-box"><span class="k">Requester</span><span class="v">{html.escape(audit['request_context']['requester_name'])}</span></div>
            <div class="summary-box"><span class="k">Domain A</span><span class="v">{html.escape(domains['domain_a']['domain_name'])}</span></div>
            <div class="summary-box"><span class="k">Domain B</span><span class="v">{html.escape(domains['domain_b']['domain_name'])}</span></div>
            <div class="summary-box hash-box"><span class="k">Input SHA-256</span><code>{html.escape(audit['input_sha256'])}</code></div>
            <div class="summary-box hash-box"><span class="k">Recovered SHA-256</span><code>{html.escape(audit['decrypted_output_sha256'])}</code></div>
          </div>
        </div>
      </section>

      <section class="panel strip-grid">
        <div>
          <h2>Owner-Side IoT Ingestion</h2>
          <p>This section shows how Domain A receives and authenticates the IoT record before any external requester is considered.</p>
          <ul>
            <li>Device ID: <code>{html.escape(owner_ingestion['device_id'])}</code></li>
            <li>Captured at: {html.escape(owner_ingestion['captured_at'])}</li>
            <li>Home domain: {html.escape(owner_ingestion['home_domain'])}</li>
            <li>Owner admission state: {html.escape(owner_ingestion['owner_admission_state'])}</li>
            <li>Device key fingerprint: <code>{html.escape(owner_ingestion['device_key_fingerprint'])}</code></li>
            <li>Device signature verified by edge: {owner_ingestion['verified_by_owner_edge']}</li>
            <li>Ciphertext SHA-256: <code>{html.escape(owner_ingestion['ciphertext_sha256'])}</code></li>
          </ul>
        </div>
        <div>
          <h2>Why This Result Happened</h2>
          <p>This simulation presents two administrative domains plus a bridge boundary. The final outcome depends on whether the requester satisfies the current case policy and specialty requirement.</p>
          <ul>
            <li>Authorization decision: {html.escape(decision)} / authorized={authorized}</li>
            <li>Blockchain status: {html.escape(audit['blockchain_status'])}</li>
            <li>Output integrity: {html.escape(match_state)}</li>
            <li>Recovered payload: {html.escape('available' if decryption_state == 'decrypted' else 'not delivered')}</li>
          </ul>
        </div>
        <div>
          <h2>Persistence View</h2>
          <ul>
            <li>SQLite file: <code>{html.escape(result['database']['db_path'])}</code></li>
            <li>Route: {html.escape(result['database']['source_domain'])} → {html.escape(result['database']['target_domain'])}</li>
            <li>Decision: {html.escape(result['database']['authorization_decision'])} / authorized={result['database']['authorized']}</li>
            <li>Policy hash: <code>{html.escape(result['database']['policy_hash'])}</code></li>
            <li>Authorization hash: <code>{html.escape(result['database']['authorization_hash'])}</code></li>
            <li>Stored phases: {result['database']['stored_phase_count']}</li>
            <li>Stored artifacts: {result['database']['stored_artifact_count']}</li>
            <li>Patient snapshot table: {result['database']['stored_patient_snapshot']}</li>
            <li>Request context table: {result['database']['stored_request_context']}</li>
            <li>Policy snapshot table: {result['database']['stored_policy_snapshot']}</li>
            <li>Lifecycle events stored: {result['database']['stored_lifecycle_events']}</li>
            <li>Integrity snapshot table: {result['database']['stored_integrity_snapshot']}</li>
            <li>TEE snapshot table: {result['database']['stored_tee_snapshot']}</li>
            <li>Artifact Merkle root: <code>{html.escape(result['database']['artifact_merkle_root'])}</code></li>
            <li>Run directory: <code>{html.escape(result['run_dir'])}</code></li>
          </ul>
        </div>
        <div>
          <h2>Blockchain Setup</h2>
          <ul>
            <li>Backend: {html.escape(blockchain.get('backend', 'n/a'))}</li>
            <li>Contract: <code>{html.escape(blockchain.get('contract_address', 'n/a'))}</code></li>
            <li>Chain ID: {html.escape(str(blockchain.get('chain_id', 'n/a')))}</li>
            {blockchain_setup_rows}
          </ul>
        </div>
        <div>
          <h2>Evidence Bundle</h2>
          <ul>{artifacts_markup}</ul>
        </div>
      </section>

      <section class="panel">
        <h2>Domain A / Domain B mapping</h2>
        <div class="summary-grid">
          {''.join(domain_markup)}
        </div>
      </section>

      <section class="panel">
        <h2>Main workflow story</h2>
        <p>These cards frame the run as a bilateral cross-domain exchange even though the underlying services are still simulated inside one prototype server.</p>
      </section>

      {workflow_markup}

      <section class="panel">
        <h2>Process timeline</h2>
        <p>Each stage below shows the actual runtime, the key evidence generated in that stage, and any blockchain receipt linked to it.</p>
      </section>

      {''.join(phase_cards)}

      <section class="panel strip-grid">
        <div>
          <h2>Policy</h2>
          <pre>{format_json_block(audit['policy'])}</pre>
        </div>
        <div>
          <h2>Request context</h2>
          <pre>{format_json_block(audit['request_context'])}</pre>
        </div>
        <div>
          <h2>Owner ingestion evidence</h2>
          <pre>{format_json_block(owner_ingestion)}</pre>
        </div>
      </section>
    </div>
  </body>
</html>"""


class DemoHandler(BaseHTTPRequestHandler):
    def _send_html(self, body, status=HTTPStatus.OK):
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_html(render_home_page())
            return
        if parsed.path.startswith("/runs/"):
            run_uuid = parsed.path.rsplit("/", 1)[-1]
            with connect_db(DB_PATH) as connection:
                row = get_run(connection, run_uuid)
            if not row:
                self._send_html("<h1>Run not found</h1>", HTTPStatus.NOT_FOUND)
                return
            result_path = Path(row["run_dir"]) / "result_bundle.json"
            if not result_path.exists():
                self._send_html("<h1>Run bundle missing</h1>", HTTPStatus.NOT_FOUND)
                return
            result = json.loads(result_path.read_text(encoding="utf-8"))
            self._send_html(render_run_page(result))
            return
        self._send_html("<h1>Not found</h1>", HTTPStatus.NOT_FOUND)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/add-demo-role":
            length = int(self.headers.get("Content-Length", "0"))
            form = parse_qs(self.rfile.read(length).decode("utf-8"))
            case_key = form.get("case_key", ["cardiology"])[0]
            if case_key not in PATIENT_CASES:
                self._send_html("<h1>Invalid patient case</h1>", HTTPStatus.BAD_REQUEST)
                return

            use_custom_role = "use_custom_role" in form
            existing_role_key = form.get("existing_role_key", ["cardiology_specialist"])[0]
            role_key = normalize_key(form.get("role_key", [""])[0])
            role_label = form.get("role_label", [""])[0].strip()
            specialty = form.get("specialty", ["general"])[0].strip() or "general"
            profile_label = form.get("profile_label", [""])[0].strip()
            requester_name = form.get("requester_name", [""])[0].strip()
            requester_domain = form.get("requester_domain", [DOMAIN_OPTIONS[0]])[0]
            expected_outcome = form.get("expected_outcome", ["allow"])[0]
            authorize_for_case = "authorize_for_case" in form

            if not use_custom_role:
                if existing_role_key not in ROLE_CATALOG:
                    self._send_html("<h1>Invalid role selection</h1>", HTTPStatus.BAD_REQUEST)
                    return
                role_key = existing_role_key
                role_label = ROLE_CATALOG[existing_role_key]["label"]
                specialty = ROLE_CATALOG[existing_role_key]["specialty"]

            if not role_label or not profile_label or not requester_name:
                self._send_html("<h1>Missing role or requester information</h1>", HTTPStatus.BAD_REQUEST)
                return

            profile_key = normalize_key(profile_label)
            add_demo_role_and_profile(
                role_key=role_key,
                role_label=role_label,
                specialty=specialty,
                profile_key=profile_key,
                profile_label=profile_label,
                requester_name=requester_name,
                requester_domain=requester_domain,
                requester_role=role_key,
                recommended_case=case_key,
                expected_outcome=expected_outcome,
                authorize_for_case=authorize_for_case,
            )
            self._send_html(render_home_page(), HTTPStatus.CREATED)
            return

        if parsed.path != "/run-demo":
            self._send_html("<h1>Not found</h1>", HTTPStatus.NOT_FOUND)
            return

        length = int(self.headers.get("Content-Length", "0"))
        form = parse_qs(self.rfile.read(length).decode("utf-8"))
        requester_profile_key = form.get("requester_profile", ["cardiology_allowed"])[0]

        if requester_profile_key in BUILTIN_REQUESTER_PROFILES:
            profile = BUILTIN_REQUESTER_PROFILES[requester_profile_key]
            case_key = profile["recommended_case"]
            requester_name = profile["requester_name"]
            requester_domain = profile["requester_domain"]
            requester_role = profile["requester_role"]
            policy_case = BUILTIN_PATIENT_CASES[case_key]
        else:
            case_key = form.get("case_key", ["cardiology"])[0]
            requester_name = form.get("requester_name", ["Dr. Kanya Remote"])[0].strip()
            requester_domain = form.get("requester_domain", [DOMAIN_OPTIONS[-1]])[0]
            requester_role = form.get("requester_role", ["cardiology_specialist"])[0]
            policy_case = None

        if case_key not in PATIENT_CASES:
            self._send_html("<h1>Invalid patient case</h1>", HTTPStatus.BAD_REQUEST)
            return

        result = run_patient_demo(
            case_key,
            requester_name=requester_name or "Dr. Kanya Remote",
            requester_domain=requester_domain,
            requester_role=requester_role,
            policy_case=policy_case,
        )
        self._send_html(render_run_page(result), HTTPStatus.CREATED)


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    init_db(DB_PATH)
    server = ThreadingHTTPServer((HOST, PORT), DemoHandler)
    print(f"Demo v3 available at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Demo v3.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
