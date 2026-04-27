"""
Proposed cross-domain prototype workflow benchmark.

This script measures the proposed PRE-like proxy workload and, when available,
the local Ganache access workflow. It is a prototype feasibility result,
separate from formula-based reference-scheme comparison.
"""

import csv
import json
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

from benchmark_pre import (
    BLOCKCHAIN_ITERATIONS,
    OUTPUT_DIR,
    PRE_ITERATIONS,
    measure_blockchain_cost,
    measure_proxy_pre_like_cost,
)


RUNS = int(os.environ.get("CROSS_DOMAIN_WORKFLOW_RUNS", "5"))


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


def write_csv(row):
    OUTPUT_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = OUTPUT_DIR / f"proposed_cross_domain_workflow_{timestamp}.csv"
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
    print(f"[+] Saved: {output_path}")
    return output_path


def main():
    pre_values = []
    blockchain_values = []
    workflow_values = []
    blockchain_source = None
    blockchain_details = {}

    for _ in range(RUNS):
        start = time.perf_counter()
        t_pre = measure_proxy_pre_like_cost(PRE_ITERATIONS)
        t_bc, blockchain_source, blockchain_details = measure_blockchain_cost(
            BLOCKCHAIN_ITERATIONS
        )
        workflow_values.append((time.perf_counter() - start) * 1000)
        pre_values.append(t_pre)
        blockchain_values.append(t_bc)

    row = {
        "workflow": "proposed_cross_domain_access",
        "result_type": "proposed_prototype_workflow",
        "runs": RUNS,
        "pre_iterations": PRE_ITERATIONS,
        "blockchain_iterations": BLOCKCHAIN_ITERATIONS,
        "T_PRE_mean_ms": sum(pre_values) / len(pre_values),
        "T_BC_mean_ms": sum(blockchain_values) / len(blockchain_values),
        "T_BC_source": blockchain_source,
        "blockchain_details": json.dumps(blockchain_details, sort_keys=True),
        "operation_sources": json.dumps(
            {
                "pre_like_proxy": "ecdsa_verify_ecdh_hkdf_aesgcm",
                "blockchain": "local_ganache_policy_auth_audit"
                if not str(blockchain_source).startswith("fixed_")
                else "fixed_fallback_not_final_result",
            },
            sort_keys=True,
        ),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "N/A",
        "python_version": sys.version.split()[0],
        **metric(workflow_values),
    }
    print(json.dumps(row, indent=2))
    write_csv(row)


if __name__ == "__main__":
    main()
