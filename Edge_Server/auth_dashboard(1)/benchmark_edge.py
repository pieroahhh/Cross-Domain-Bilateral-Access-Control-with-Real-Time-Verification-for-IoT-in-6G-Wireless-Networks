"""
Edge-server authentication benchmark.

This script writes benchmark CSV files only. Use plot_edge.py to generate
figures from the latest CSVs.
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

RUNS = int(os.environ.get("EDGE_RUNS", "500"))
ATTR_COUNTS = [1, 2, 5, 10, 20, 40, 80, 160, 300, 500, 1000, 2000]
BENCHMARK_TYPE = "real_primitive_microbenchmark"
PRIMITIVE_LIBRARY = "cryptography"
SCHEME_MODEL = "primitive_count_model"
SCHEME_OPERATION_SOURCES = {
    "ref20_ssl": "real ECDH + SHA-256 + hash-based ZKP proxy",
    "ref22_ts_mabe": "real ECDSA verify + SHA-256; not full TS-MABE",
    "ref33_bccg": "real ECDSA verify + real ECDH + SHA-256; not full BCCG",
    "our_scheme": "hash-based ZKP proxy + ECDSA-based TEE-attestation proxy + SHA-256/Merkle proxy",
}
PRIMITIVE_SOURCES = {
    "ecdsa_verify": "cryptography SECP256R1 ECDSA verify",
    "ecdh_exchange": "cryptography SECP256R1 ECDH",
    "sha256": "hashlib SHA-256",
    "zkp_gen_verify": "hash-based proxy, not full ZKP",
    "tee_attestation": "ECDSA verification proxy, not hardware TEE attestation",
    "hkdf_sha256": "cryptography HKDF-SHA256",
    "bc_merkle_verify": "hash-based Merkle verification proxy, not blockchain RPC",
}


def metric(values):
    ordered = sorted(values)
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    p95_index = max(0, min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1))
    return {
        "mean": float(mean),
        "std": float(variance ** 0.5),
        "min": float(min(values)),
        "max": float(max(values)),
        "p95": float(ordered[p95_index]),
    }


def bench(fn, runs=RUNS):
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    return metric(times)


def generate_key_material():
    pool = [ec.generate_private_key(ec.SECP256R1()) for _ in range(120)]
    messages = [os.urandom(64) for _ in range(120)]
    signatures = [
        pool[index].sign(messages[index], ec.ECDSA(hashes.SHA256()))
        for index in range(120)
    ]
    return pool, messages, signatures


def measure_primitives(pool, messages, signatures):
    return {
        "ecdsa_verify": bench(
            lambda: pool[0].public_key().verify(
                signatures[0], messages[0], ec.ECDSA(hashes.SHA256())
            )
        ),
        "ecdh_exchange": bench(
            lambda: pool[0].exchange(ECDH(), pool[1].public_key())
        ),
        "sha256": bench(lambda: hashlib.sha256(os.urandom(64)).digest()),
        "zkp_gen_verify": bench(
            lambda: (
                lambda secret, randomizer: (
                    lambda commitment, challenge: (
                        hashlib.sha256(secret + randomizer).digest() == commitment
                        and hashlib.sha256(commitment).digest() == challenge
                    )
                )(
                    hashlib.sha256(secret + randomizer).digest(),
                    hashlib.sha256(
                        hashlib.sha256(secret + randomizer).digest()
                    ).digest(),
                )
            )(os.urandom(32), os.urandom(32))
        ),
        "tee_attestation": bench(
            lambda: pool[10].public_key().verify(
                signatures[10], messages[10], ec.ECDSA(hashes.SHA256())
            )
        ),
        "hkdf_sha256": bench(
            lambda: HKDF(hashes.SHA256(), 32, None, None).derive(os.urandom(32))
        ),
        "bc_merkle_verify": bench(
            lambda: hashlib.sha256(
                hashlib.sha256(os.urandom(64)).digest() + os.urandom(32)
            ).digest()
        ),
    }


def auth_scheme_20(num_attrs, pool):
    start = time.perf_counter()
    secret, randomizer = os.urandom(32), os.urandom(32)
    commitment = hashlib.sha256(secret + randomizer).digest()
    challenge = hashlib.sha256(commitment).digest()
    hashlib.sha256(secret + challenge).digest()
    hashlib.sha256(secret + randomizer).digest()
    for index in range(num_attrs):
        pool[index % 60].exchange(ECDH(), pool[(index + 1) % 60].public_key())
    aggregate = hashlib.sha256()
    for _ in range(num_attrs):
        aggregate.update(os.urandom(64))
    aggregate.digest()
    return (time.perf_counter() - start) * 1000


def auth_scheme_22(num_attrs, pool, messages, signatures):
    start = time.perf_counter()
    for index in range(num_attrs):
        pool[index % 60].public_key().verify(
            signatures[index % 60],
            messages[index % 60],
            ec.ECDSA(hashes.SHA256()),
        )
    hashlib.sha256(os.urandom(64)).digest()
    return (time.perf_counter() - start) * 1000


def auth_scheme_33(num_attrs, pool, messages, signatures):
    start = time.perf_counter()
    for index in range(num_attrs):
        pool[index % 60].public_key().verify(
            signatures[index % 60],
            messages[index % 60],
            ec.ECDSA(hashes.SHA256()),
        )
        pool[(index + 1) % 60].public_key().verify(
            signatures[(index + 1) % 60],
            messages[(index + 1) % 60],
            ec.ECDSA(hashes.SHA256()),
        )
        pool[index % 60].exchange(ECDH(), pool[(index + 2) % 60].public_key())
        hashlib.sha256(os.urandom(64)).digest()
    return (time.perf_counter() - start) * 1000


def auth_ours(num_attrs, pool, messages, signatures):
    del num_attrs
    start = time.perf_counter()
    secret, randomizer = os.urandom(32), os.urandom(32)
    commitment = hashlib.sha256(secret + randomizer).digest()
    hashlib.sha256(commitment).digest()
    hashlib.sha256(secret + randomizer).digest()
    report = os.urandom(128)
    signature = pool[10].sign(report, ec.ECDSA(hashes.SHA256()))
    pool[10].public_key().verify(signature, report, ec.ECDSA(hashes.SHA256()))
    pool[0].public_key().verify(
        signatures[0], messages[0], ec.ECDSA(hashes.SHA256())
    )
    hashlib.sha256(os.urandom(64)).digest()
    leaf = hashlib.sha256(os.urandom(64)).digest()
    hashlib.sha256(leaf + os.urandom(32)).digest()
    return (time.perf_counter() - start) * 1000


def measure_schemes(pool, messages, signatures):
    rows = []
    for num_attrs in ATTR_COUNTS:
        scheme_values = {
            "ref20_ssl": [
                auth_scheme_20(num_attrs, pool)
                for _ in range(RUNS)
            ],
            "ref22_ts_mabe": [
                auth_scheme_22(num_attrs, pool, messages, signatures)
                for _ in range(RUNS)
            ],
            "ref33_bccg": [
                auth_scheme_33(num_attrs, pool, messages, signatures)
                for _ in range(RUNS)
            ],
            "our_scheme": [
                auth_ours(num_attrs, pool, messages, signatures)
                for _ in range(RUNS)
            ],
        }
        row = {"num_attributes": num_attrs, "runs": RUNS}
        for scheme, values in scheme_values.items():
            stats = metric(values)
            for stat_name, stat_value in stats.items():
                row[f"{scheme}_{stat_name}"] = stat_value
        rows.append(row)
    return rows


def write_csv(rows, prefix):
    RESULTS_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = RESULTS_DIR / f"{prefix}_{timestamp}.csv"
    metadata = {
        "benchmark_type": BENCHMARK_TYPE,
        "primitive_library": PRIMITIVE_LIBRARY,
        "scheme_model": SCHEME_MODEL,
        "scheme_operation_sources": json.dumps(
            SCHEME_OPERATION_SOURCES, sort_keys=True
        ),
        "primitive_sources": json.dumps(PRIMITIVE_SOURCES, sort_keys=True),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "N/A",
        "python_version": sys.version.split()[0],
    }
    enriched_rows = [{**row, **metadata} for row in rows]
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=enriched_rows[0].keys())
        writer.writeheader()
        writer.writerows(enriched_rows)
    print(f"[+] Saved: {output_path}")
    return output_path


def main():
    print("=" * 70)
    print("Edge-server authentication benchmark")
    print(f"Runs per data point: {RUNS}")
    print("=" * 70)
    print("Generating key material...")
    pool, messages, signatures = generate_key_material()

    print("Measuring primitives...")
    primitives = measure_primitives(pool, messages, signatures)
    primitive_rows = [
        {"primitive": primitive_name, **stats}
        for primitive_name, stats in primitives.items()
    ]
    write_csv(primitive_rows, "edge_primitives")

    print("Measuring schemes...")
    scheme_rows = measure_schemes(pool, messages, signatures)
    write_csv(scheme_rows, "edge_auth")


if __name__ == "__main__":
    main()
