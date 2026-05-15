"""Small demo for keygen, encryption, authorization, key wrap, and decrypt."""

import argparse
import base64
import hashlib
import json
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import ECDH
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from nacl import bindings, utils


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = ROOT_DIR / "demo_result" / "functional"

ROLE_SPECIALTIES = {
    "authorized_researcher": "research",
    "cardiology_specialist": "cardiology",
    "emergency_physician": "emergency",
    "visiting_consultant": "general",
}


def b64encode(data):
    return base64.b64encode(data).decode("ascii")


def b64decode(data):
    return base64.b64decode(data.encode("ascii"))


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def public_key_pem(public_key):
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")


def load_public_key(pem_text):
    return serialization.load_pem_public_key(pem_text.encode("ascii"))


def canonical_json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def derive_wrap_key(private_key, peer_public_key, info):
    shared_secret = private_key.exchange(ECDH(), peer_public_key)
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=info,
    ).derive(shared_secret)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")


def generate_demo_keys():
    return {
        "device_key": ec.generate_private_key(ec.SECP256R1()),
        "edge_key": ec.generate_private_key(ec.SECP256R1()),
        "receiver_key": ec.generate_private_key(ec.SECP256R1()),
        "data_key": os.urandom(32),
    }


def encrypt_iot_data(input_bytes, device_key, data_key, policy):
    payload_nonce = utils.random(bindings.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES)
    ciphertext = bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
        input_bytes,
        canonical_json_bytes(policy),
        payload_nonce,
        data_key,
    )

    request = {
        "ciphertext_sha256": sha256_hex(ciphertext),
        "input_sha256": sha256_hex(input_bytes),
        "policy": policy,
        "request_time": datetime.now().isoformat(timespec="seconds"),
        "workflow": "iot_encrypt_request",
    }
    signature = device_key.sign(canonical_json_bytes(request), ec.ECDSA(hashes.SHA256()))
    return data_key, {
        "ciphertext": b64encode(ciphertext),
        "device_public_key_pem": public_key_pem(device_key.public_key()),
        "payload_nonce": b64encode(payload_nonce),
        "request": request,
        "request_signature": b64encode(signature),
    }


def evaluate_policy(policy, requester_context):
    allowed_domains = policy.get("allowed_domains")
    allowed_roles = policy.get("allowed_roles")
    allowed_domain = policy.get("allowed_domain")
    allowed_role = policy.get("allowed_role")
    required_specialty = policy.get("required_specialty")

    requester_domain = requester_context.get("requester_domain")
    requester_role = requester_context.get("requester_role")
    requester_specialty = requester_context.get("requester_specialty")
    if not requester_specialty and requester_role:
        requester_specialty = ROLE_SPECIALTIES.get(requester_role)

    reasons = []
    if allowed_domains and requester_domain not in allowed_domains:
        reasons.append("requester domain is not in the allowed domain set")
    elif allowed_domain and requester_domain != allowed_domain:
        reasons.append("requester domain does not match the allowed domain")

    if allowed_roles and requester_role not in allowed_roles:
        reasons.append("requester role is not in the allowed role set")
    elif allowed_role and requester_role != allowed_role:
        reasons.append("requester role does not match the allowed role")

    if required_specialty and requester_specialty not in (required_specialty, "research"):
        reasons.append("requester specialty does not satisfy the required specialty")

    return {
        "authorized": not reasons,
        "decision": "allow" if not reasons else "deny",
        "reasons": reasons or ["request satisfies simplified bilateral policy"],
    }


def edge_authorize(ciphertext_package, edge_key, requester_context=None):
    device_public_key = load_public_key(ciphertext_package["device_public_key_pem"])
    request = ciphertext_package["request"]
    signature = b64decode(ciphertext_package["request_signature"])
    device_public_key.verify(signature, canonical_json_bytes(request), ec.ECDSA(hashes.SHA256()))

    decision = {
        "authorized": True,
        "decision": "allow",
        "reasons": ["request signature verified; no requester context supplied"],
    }
    if requester_context is not None:
        decision = evaluate_policy(request["policy"], requester_context)

    authorization = {
        "authorized": decision["authorized"],
        "ciphertext_sha256": request["ciphertext_sha256"],
        "decision": decision["decision"],
        "policy": request["policy"],
        "decision_reasons": decision["reasons"],
        "requester_context": requester_context,
        "verified_request_signature": True,
        "workflow": "edge_authorization",
    }
    auth_signature = edge_key.sign(
        canonical_json_bytes(authorization),
        ec.ECDSA(hashes.SHA256()),
    )
    return {
        "authorization": authorization,
        "authorization_signature": b64encode(auth_signature),
        "edge_public_key_pem": public_key_pem(edge_key.public_key()),
    }


def cross_domain_wrap_data_key(data_key, authorization_package, receiver_public_key):
    edge_public_key = load_public_key(authorization_package["edge_public_key_pem"])
    authorization = authorization_package["authorization"]
    auth_signature = b64decode(authorization_package["authorization_signature"])
    edge_public_key.verify(
        auth_signature,
        canonical_json_bytes(authorization),
        ec.ECDSA(hashes.SHA256()),
    )

    if not authorization.get("authorized"):
        raise ValueError("Authorization decision denied access")

    proxy_ephemeral_key = ec.generate_private_key(ec.SECP256R1())
    wrap_key = derive_wrap_key(
        proxy_ephemeral_key,
        receiver_public_key,
        b"demo-cross-domain-key-wrap",
    )
    wrap_nonce = utils.random(bindings.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES)
    aad = canonical_json_bytes(authorization)
    wrapped_key = bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
        data_key,
        aad,
        wrap_nonce,
        wrap_key,
    )

    return {
        "authorization": authorization,
        "proxy_ephemeral_public_key_pem": public_key_pem(proxy_ephemeral_key.public_key()),
        "wrap_nonce": b64encode(wrap_nonce),
        "wrapped_data_key": b64encode(wrapped_key),
        "wrap_source": "ecdh_hkdf_xchacha20poly1305_demo_pre_like_key_wrap",
    }


def receiver_decrypt(ciphertext_package, wrapped_key_package, receiver_key):
    proxy_public_key = load_public_key(wrapped_key_package["proxy_ephemeral_public_key_pem"])
    wrap_key = derive_wrap_key(
        receiver_key,
        proxy_public_key,
        b"demo-cross-domain-key-wrap",
    )
    authorization = wrapped_key_package["authorization"]
    data_key = bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
        b64decode(wrapped_key_package["wrapped_data_key"]),
        canonical_json_bytes(authorization),
        b64decode(wrapped_key_package["wrap_nonce"]),
        wrap_key,
    )
    return bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
        b64decode(ciphertext_package["ciphertext"]),
        canonical_json_bytes(authorization["policy"]),
        b64decode(ciphertext_package["payload_nonce"]),
        data_key,
    )


def run_demo(input_path, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    input_bytes = input_path.read_bytes()

    timings = {}
    phase_rows = []
    policy = {
        "allowed_domain": "domain_b",
        "allowed_role": "authorized_researcher",
        "policy_size_l": 5,
    }

    start = time.perf_counter()
    keys = generate_demo_keys()
    timings["keygen_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "phase": "Key Generation",
            "operation": "Generate device, edge, receiver, and data keys",
            "time_ms": timings["keygen_ms"],
            "real_or_proxy": "real cryptography",
        }
    )

    start = time.perf_counter()
    data_key, ciphertext_package = encrypt_iot_data(
        input_bytes,
        keys["device_key"],
        keys["data_key"],
        policy,
    )
    timings["encryption_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "phase": "Encryption",
            "operation": "Encrypt input with XChaCha20-Poly1305 and sign request with ECDSA",
            "time_ms": timings["encryption_ms"],
            "real_or_proxy": "real cryptography",
        }
    )

    start = time.perf_counter()
    authorization_package = edge_authorize(ciphertext_package, keys["edge_key"])
    timings["edge_authorization_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "phase": "Edge Authorization",
            "operation": "Verify device signature and sign authorization decision",
            "time_ms": timings["edge_authorization_ms"],
            "real_or_proxy": "real cryptography",
        }
    )

    start = time.perf_counter()
    wrapped_key_package = cross_domain_wrap_data_key(
        data_key,
        authorization_package,
        keys["receiver_key"].public_key(),
    )
    timings["cross_domain_wrap_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "phase": "Cross-Domain Key Wrap",
            "operation": "Wrap data key for receiver using ECDH, HKDF, and XChaCha20-Poly1305",
            "time_ms": timings["cross_domain_wrap_ms"],
            "real_or_proxy": "PRE-like real primitive demo",
        }
    )

    start = time.perf_counter()
    decrypted_bytes = receiver_decrypt(
        ciphertext_package,
        wrapped_key_package,
        keys["receiver_key"],
    )
    timings["decryption_ms"] = (time.perf_counter() - start) * 1000
    phase_rows.append(
        {
            "phase": "Decryption",
            "operation": "Unwrap data key and decrypt recovered output with XChaCha20-Poly1305",
            "time_ms": timings["decryption_ms"],
            "real_or_proxy": "real cryptography",
        }
    )

    if decrypted_bytes != input_bytes:
        raise RuntimeError("Demo failed: decrypted output does not match input")

    output_file = output_dir / "decrypted_output.bin"
    output_file.write_bytes(decrypted_bytes)

    write_json(output_dir / "ciphertext_package.json", ciphertext_package)
    write_json(output_dir / "authorization_package.json", authorization_package)
    write_json(output_dir / "wrapped_key_package.json", wrapped_key_package)

    audit_record = {
        "demo_type": "functional_proposed_data_flow",
        "input_file": str(input_path),
        "input_sha256": sha256_hex(input_bytes),
        "decrypted_output_file": str(output_file),
        "decrypted_output_sha256": sha256_hex(decrypted_bytes),
        "match": True,
        "phase_table": phase_rows,
        "operation_sources": {
            "key_generation": "SECP256R1_ECC_keys_and_256bit_symmetric_data_key_real_cryptography",
            "payload_encryption": "XChaCha20Poly1305_real_cryptography",
            "device_request_signature": "ECDSA_SECP256R1_real_cryptography",
            "edge_authorization_signature": "ECDSA_SECP256R1_real_cryptography",
            "cross_domain_key_wrap": "ECDH_HKDF_XChaCha20Poly1305_real_cryptography",
            "audit_record": "local_json_record_not_blockchain_consensus",
        },
        "limitations": [
            "Not a full CP-ABE implementation",
            "Not a full PRE protocol implementation",
            "Not hardware TEE attestation",
            "Not a deployed blockchain consensus demo",
        ],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "N/A",
        "python_version": sys.version.split()[0],
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "timings_ms": timings,
    }
    write_json(output_dir / "audit_record.json", audit_record)
    return audit_record


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run a functional encryption/access-flow demo for a given input file."
    )
    parser.add_argument(
        "--input",
        default=str(ROOT_DIR / "demo_inputs" / "sample_data.txt"),
        help="Input file to encrypt and recover",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Directory for demo artifacts",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    input_path = Path(args.input)
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    audit_record = run_demo(input_path, Path(args.output_dir))
    print("=" * 72)
    print("Functional proposed data-flow demo completed")
    print("=" * 72)
    print(f"Input file: {audit_record['input_file']}")
    print(f"Output file: {audit_record['decrypted_output_file']}")
    print(f"Input SHA-256: {audit_record['input_sha256']}")
    print(f"Output SHA-256: {audit_record['decrypted_output_sha256']}")
    print(f"Recovered output matches input: {audit_record['match']}")
    print("\nPhase table:")
    print(f"{'Phase':<24} {'Time (ms)':>12}  Operation")
    print("-" * 72)
    for row in audit_record["phase_table"]:
        print(f"{row['phase']:<24} {row['time_ms']:>12.3f}  {row['operation']}")
    print()
    print("Artifacts:")
    print(f"  {Path(args.output_dir) / 'ciphertext_package.json'}")
    print(f"  {Path(args.output_dir) / 'authorization_package.json'}")
    print(f"  {Path(args.output_dir) / 'wrapped_key_package.json'}")
    print(f"  {Path(args.output_dir) / 'audit_record.json'}")


if __name__ == "__main__":
    main()
