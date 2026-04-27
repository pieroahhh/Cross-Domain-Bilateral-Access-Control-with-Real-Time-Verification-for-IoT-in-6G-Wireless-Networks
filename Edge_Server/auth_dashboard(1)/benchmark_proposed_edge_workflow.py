"""
Proposed edge-server authentication workflow benchmark.

This is a standalone prototype-feasibility measurement for the proposed edge
workflow. It is not a baseline comparison.
"""

import csv
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import ECDH
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


ROOT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT_DIR / "benchmark_results"
RUNS = int(os.environ.get("EDGE_WORKFLOW_RUNS", "500"))


def metric(values):
    ordered = sorted(values)
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    p95_index = max(0, min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1))
    return {
        "mean_ms": mean,
        "std_ms": variance ** 0.5,
        "min_ms": min(values),
        "max_ms": max(values),
        "p95_ms": ordered[p95_index],
    }


def merkle_root(leaves):
    nodes = [hashlib.sha256(leaf).digest() for leaf in leaves]
    while len(nodes) > 1:
        next_nodes = []
        for index in range(0, len(nodes), 2):
            left = nodes[index]
            right = nodes[index + 1] if index + 1 < len(nodes) else left
            next_nodes.append(hashlib.sha256(left + right).digest())
        nodes = next_nodes
    return nodes[0]


def proposed_edge_workflow(material):
    request = os.urandom(96)
    request_sig = material["device_key"].sign(request, ec.ECDSA(hashes.SHA256()))
    material["device_key"].public_key().verify(
        request_sig, request, ec.ECDSA(hashes.SHA256())
    )

    report = hashlib.sha256(request + b"tee-report").digest()
    report_sig = material["tee_key"].sign(report, ec.ECDSA(hashes.SHA256()))
    material["tee_key"].public_key().verify(
        report_sig, report, ec.ECDSA(hashes.SHA256())
    )

    secret = os.urandom(32)
    commitment = hashlib.sha256(secret + request).digest()
    challenge = hashlib.sha256(commitment + report).digest()
    if hashlib.sha256(secret + request).digest() != commitment or not challenge:
        raise ValueError("Edge proof check failed")

    shared_secret = material["edge_key"].exchange(ECDH(), material["requester_key"].public_key())
    session_key = HKDF(
        hashes.SHA256(),
        32,
        None,
        b"proposed-edge-auth-session",
    ).derive(shared_secret)

    root = merkle_root([request, report, commitment, challenge, session_key])
    policy_hash = hashlib.sha256(root + b"policy-allow").digest()
    if policy_hash == b"":
        raise ValueError("Policy check failed")


def write_csv(row):
    RESULTS_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = RESULTS_DIR / f"proposed_edge_workflow_{timestamp}.csv"
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
    print(f"[+] Saved: {output_path}")
    return output_path


def main():
    material = {
        "device_key": ec.generate_private_key(ec.SECP256R1()),
        "tee_key": ec.generate_private_key(ec.SECP256R1()),
        "edge_key": ec.generate_private_key(ec.SECP256R1()),
        "requester_key": ec.generate_private_key(ec.SECP256R1()),
    }
    timings = []
    for _ in range(RUNS):
        start = time.perf_counter()
        proposed_edge_workflow(material)
        timings.append((time.perf_counter() - start) * 1000)

    row = {
        "workflow": "proposed_edge_authentication",
        "result_type": "proposed_prototype_workflow",
        "runs": RUNS,
        "operation_sources": json.dumps(
            {
                "request_signature": "cryptography_secp256r1_ecdsa_verify",
                "tee_attestation": "ecdsa_report_proxy_not_hardware_tee",
                "proof_check": "hash_commitment_check_proxy",
                "session_derivation": "ecdh_hkdf_sha256",
                "policy_check": "sha256_merkle_policy_proxy",
            },
            sort_keys=True,
        ),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "N/A",
        "python_version": sys.version.split()[0],
        **metric(timings),
    }
    print(json.dumps(row, indent=2))
    write_csv(row)


if __name__ == "__main__":
    main()
