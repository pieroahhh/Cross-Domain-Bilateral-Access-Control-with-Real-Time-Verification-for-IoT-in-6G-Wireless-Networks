
import csv
import json
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

from bench_backends import create_backend


ROOT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT_DIR / "benchmark_results"


def _read_positive_int_env(var_name, default_value):
    """Read a positive integer from the environment or fall back safely."""
    raw_value = os.environ.get(var_name)
    if raw_value is None:
        return default_value
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"Environment variable {var_name} must be an integer, got: {raw_value!r}"
        ) from exc
    if value <= 0:
        raise ValueError(
            f"Environment variable {var_name} must be greater than zero, got: {value}"
        )
    return value


def _read_attribute_counts_env(var_name, default_value):
    raw_value = os.environ.get(var_name)
    if raw_value is None:
        return default_value
    values = []
    for raw_item in raw_value.split(","):
        raw_item = raw_item.strip()
        if not raw_item:
            continue
        try:
            value = int(raw_item)
        except ValueError as exc:
            raise ValueError(
                f"Environment variable {var_name} must contain integers, "
                f"got: {raw_value!r}"
            ) from exc
        if value <= 0:
            raise ValueError(
                f"Environment variable {var_name} values must be greater "
                f"than zero, got: {value}"
            )
        values.append(value)
    if not values:
        raise ValueError(
            f"Environment variable {var_name} must contain at least one "
            "positive integer."
        )
    return values


# GLOBAL CONFIGURATION

ITERATIONS = _read_positive_int_env("BENCH_ITERATIONS", 10)
SMALL_DATA_SIZE = 1024
ATTRIBUTE_COUNTS = _read_attribute_counts_env(
    "BENCH_ATTR_COUNTS",
    [1, 2, 5, 10, 20, 40, 80, 160, 300, 500, 1000, 2000],
)

BENCHMARK_BACKEND_NAME = os.environ.get("BENCH_BACKEND", "hybrid")
BENCHMARK_BACKEND = create_backend(BENCHMARK_BACKEND_NAME)


# TIMING UTILITY

def measure(func, iterations=ITERATIONS):
    """Run a function N times and return average time in milliseconds."""
    times = []
    for _ in range(iterations):
        start = time.perf_counter()
        func()
        end = time.perf_counter()
        times.append((end - start) * 1000)
    avg = sum(times) / len(times)
    return round(avg, 4)


def measure_with_std(func, iterations=ITERATIONS):
    """Run a function N times and return (avg_ms, stdev_ms)."""
    times = []
    for _ in range(iterations):
        start = time.perf_counter()
        func()
        end = time.perf_counter()
        times.append((end - start) * 1000)
    avg = sum(times) / len(times)
    var = sum((t - avg) ** 2 for t in times) / len(times)
    std = var ** 0.5
    return round(avg, 4), round(std, 4)


def measure_supported(func, iterations=ITERATIONS):
    try:
        return measure(func, iterations=iterations)
    except NotImplementedError:
        return None


# PRIMITIVE BACKEND ACCESS

def get_backend():
    return BENCHMARK_BACKEND


def simulate_rlwe_operation():
    return BENCHMARK_BACKEND.rlwe_operation()


def simulate_pairing_operation():
    return BENCHMARK_BACKEND.pairing_operation()


def simulate_ecc_point_mult():
    return BENCHMARK_BACKEND.ecc_point_mult()


def simulate_tee_abe_call(num_attrs):
    return BENCHMARK_BACKEND.tee_abe_call(num_attrs)


def simulate_group_exponentiation():
    return BENCHMARK_BACKEND.group_exponentiation()


def simulate_hash_check():
    return BENCHMARK_BACKEND.hash_check()


def run_operation_profile(profile, backend=None):
    active_backend = backend or BENCHMARK_BACKEND
    for operation_name, count in profile.items():
        operation = getattr(active_backend, operation_name)
        if operation_name == "tee_abe_call":
            operation(count)
            continue
        for _ in range(count):
            operation()


def format_metric(value, width=10):
    if value is None:
        return f"{'N/A':>{width}}"
    return f"{value:>{width}.4f}"


# SYSTEM INFO

def print_system_info(title):
    timestamp = datetime.now()
    print("=" * 90)
    print(title)
    print("=" * 90)
    print(f"Platform:     {platform.platform()}")
    print(f"Machine:      {platform.machine()}")
    print(f"Processor:    {platform.processor()}")
    print(f"Python:       {sys.version.split()[0]}")
    print(f"Timestamp:    {timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Iterations:   {ITERATIONS}")
    print(f"Attr counts:  {ATTRIBUTE_COUNTS}")
    print(f"Backend:      {BENCHMARK_BACKEND.name}")
    if getattr(BENCHMARK_BACKEND, "operation_sources", None):
        print("Backend ops:")
        for operation, source in BENCHMARK_BACKEND.operation_sources.items():
            print(f"  - {operation}: {source}")
    print("=" * 90)


def save_results(results, phase_name, results_dir=None):
    """Save results to timestamped CSV."""
    output_dir = Path(results_dir) if results_dir is not None else RESULTS_DIR
    output_dir.mkdir(exist_ok=True)
    operation_sources = getattr(BENCHMARK_BACKEND, "operation_sources", {})
    fallback_summary = BENCHMARK_BACKEND.fallback_summary()
    enriched_results = []
    for row in results:
        enriched_row = dict(row)
        enriched_row["benchmark_backend"] = BENCHMARK_BACKEND.name
        enriched_row["backend_operation_sources"] = json.dumps(
            operation_sources, sort_keys=True
        )
        enriched_row["backend_fallbacks"] = fallback_summary
        enriched_results.append(enriched_row)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    machine = platform.machine().replace(" ", "_")
    filename = f"benchmark_{phase_name}_{machine}_{timestamp}.csv"
    output_path = output_dir / filename
    with output_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=enriched_results[0].keys())
        writer.writeheader()
        writer.writerows(enriched_results)
    print(f"\n[+] Results saved: {output_path}")
    if fallback_summary:
        print(f"[!] Backend fallbacks used: {fallback_summary}")
    return str(output_path)
