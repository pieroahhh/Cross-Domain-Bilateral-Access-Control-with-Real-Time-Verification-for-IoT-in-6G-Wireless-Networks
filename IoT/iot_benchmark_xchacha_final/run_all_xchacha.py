"""Master runner for the XChaCha-enabled IoT benchmark suite."""

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT_DIR / "benchmark_results"
FINAL_RUNS_DIR = ROOT_DIR / "final_runs"

BENCHMARKS = [
    ("bench_01_setup.py", "Phase 1: System Setup"),
    ("bench_02_keygen.py", "Phase 2: Key Generation"),
    ("bench_03_encryption_xchacha.py", "Phase 3: XChaCha Encryption"),
    ("bench_04_decryption.py", "Phase 4: Decryption"),
]


def read_positive_int_env(var_name, default_value):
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


def run_phase(script, name):
    script_path = ROOT_DIR / script
    print(f"\n{'#' * 90}")
    print(f"#  {name}")
    print(f"#  Script: {script_path}")
    print(f"{'#' * 90}\n")
    result = subprocess.run([sys.executable, str(script_path)], cwd=ROOT_DIR)
    if result.returncode != 0:
        print(f"\n[!] {script} failed with exit code {result.returncode}")
        sys.exit(result.returncode)
    print(f"\n[+] {name} complete")


def copy_new_csvs(marker_path, run_dir, aggregate_dir):
    csv_paths = sorted(
        path for path in RESULTS_DIR.glob("benchmark_*.csv")
        if path.stat().st_mtime > marker_path.stat().st_mtime
    )
    if not csv_paths:
        print("[!] No new benchmark CSV files found for this repeat.")
        return

    for csv_path in csv_paths:
        shutil.copy2(csv_path, run_dir / csv_path.name)
        shutil.copy2(csv_path, aggregate_dir / csv_path.name)
    print(f"[+] Archived {len(csv_paths)} CSV files into {run_dir}")


def run_aggregate_plots(aggregate_dir):
    print(f"\n{'#' * 90}")
    print("#  Generating aggregate plots")
    print(f"#  Aggregate CSV dir: {aggregate_dir}")
    print(f"{'#' * 90}\n")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT_DIR / "plot_results_xchacha.py"),
            "--aggregate",
            "--results-dir",
            str(aggregate_dir),
        ],
        cwd=ROOT_DIR,
    )
    if result.returncode != 0:
        print(f"\n[!] plot_results_xchacha.py failed with exit code {result.returncode}")
        sys.exit(result.returncode)


def run_individual_plots(run_dir):
    print(f"\n{'#' * 90}")
    print("#  Generating individual plots")
    print(f"#  Run CSV dir: {run_dir}")
    print(f"{'#' * 90}\n")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT_DIR / "plot_results_xchacha.py"),
            "--results-dir",
            str(run_dir),
            "--output-dir",
            str(run_dir),
        ],
        cwd=ROOT_DIR,
    )
    if result.returncode != 0:
        print(f"\n[!] plot_results_xchacha.py failed with exit code {result.returncode}")
        sys.exit(result.returncode)


def main():
    repeats = read_positive_int_env("BENCH_REPEATS", 3)
    session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = FINAL_RUNS_DIR / f"session_{session_id}"
    aggregate_dir = session_dir / "aggregate"
    aggregate_dir.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(exist_ok=True)

    print("#" * 90)
    print("#  6G CROSS-DOMAIN BILATERAL ACCESS CONTROL — XCHA-CHA IOT BENCHMARK")
    print(f"#  Running all phases {repeats} time(s)")
    print(f"#  Session archive: {session_dir}")
    print("#" * 90)
    print()

    start = time.time()
    for repeat_index in range(1, repeats + 1):
        run_dir = session_dir / f"run_{repeat_index}"
        run_dir.mkdir(parents=True, exist_ok=True)
        marker_path = run_dir / "start.marker"
        marker_path.touch()

        print(f"\n{'#' * 90}")
        print(f"#  REPEAT {repeat_index} / {repeats}")
        print(f"{'#' * 90}\n")

        for script, name in BENCHMARKS:
            run_phase(script, name)

        copy_new_csvs(marker_path, run_dir, aggregate_dir)
        run_individual_plots(run_dir)

    run_aggregate_plots(aggregate_dir)

    elapsed = time.time() - start
    print(f"\n{'#' * 90}")
    print(f"#  ALL BENCHMARKS COMPLETE in {elapsed:.1f} seconds")
    print(f"{'#' * 90}")
    print(f"\nCSV outputs are in: {ROOT_DIR / 'benchmark_results'}")
    print(f"Run archive is in: {session_dir}")
    print("Each run folder also contains its own non-aggregate plots:")
    print("  run_N/plot_01_setup.png/.pdf")
    print("  run_N/plot_02_keygen.png/.pdf")
    print("  run_N/plot_03_encryption_xchacha.png/.pdf")
    print("  run_N/plot_04_decryption.png/.pdf")
    print("Aggregate plots written in this folder:")
    print("  plot_01_setup_aggregate.png/.pdf")
    print("  plot_02_keygen_aggregate.png/.pdf")
    print("  plot_03_encryption_xchacha_aggregate.png/.pdf")
    print("  plot_04_decryption_aggregate.png/.pdf")


if __name__ == "__main__":
    main()
