"""Master runner for repeated edge authentication benchmark runs."""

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


def run_benchmark():
    result = subprocess.run([sys.executable, str(ROOT_DIR / "benchmark_edge.py")], cwd=ROOT_DIR)
    if result.returncode != 0:
        print(f"\n[!] benchmark_edge.py failed with exit code {result.returncode}")
        sys.exit(result.returncode)


def copy_new_csvs(marker_path, run_dir, aggregate_dir):
    csv_paths = sorted(
        path for path in RESULTS_DIR.glob("edge_*.csv")
        if path.stat().st_mtime > marker_path.stat().st_mtime
    )
    if not csv_paths:
        print("[!] No new edge CSV files found for this repeat.")
        return
    for csv_path in csv_paths:
        shutil.copy2(csv_path, run_dir / csv_path.name)
        if csv_path.name.startswith("edge_auth_"):
            shutil.copy2(csv_path, aggregate_dir / csv_path.name)
    print(f"[+] Archived {len(csv_paths)} CSV files into {run_dir}")


def has_matplotlib(python_executable):
    result = subprocess.run(
        [python_executable, "-c", "import matplotlib"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def plot_python_executable():
    if has_matplotlib(sys.executable):
        return sys.executable

    local_python = ROOT_DIR / ".venv_plot" / "bin" / "python"
    if local_python.exists() and has_matplotlib(str(local_python)):
        print(f"[+] Using local plot Python with matplotlib: {local_python}")
        return str(local_python)

    return sys.executable


def run_aggregate_plots(aggregate_dir):
    mpl_config_dir = ROOT_DIR / ".mplconfig"
    mpl_config_dir.mkdir(exist_ok=True)
    env = os.environ.copy()
    env.setdefault("MPLCONFIGDIR", str(mpl_config_dir))

    result = subprocess.run(
        [
            plot_python_executable(),
            str(ROOT_DIR / "plot_edge.py"),
            "--aggregate",
            "--results-dir",
            str(aggregate_dir),
        ],
        cwd=ROOT_DIR,
        env=env,
    )
    if result.returncode != 0:
        print(f"\n[!] plot_edge.py failed with exit code {result.returncode}")
        sys.exit(result.returncode)


def main():
    repeats = read_positive_int_env("EDGE_REPEATS", 3)
    session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = FINAL_RUNS_DIR / f"session_{session_id}"
    aggregate_dir = session_dir / "aggregate"
    aggregate_dir.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(exist_ok=True)

    print("=" * 80)
    print("Edge-server authentication repeated benchmark")
    print(f"Repeats: {repeats}")
    print(f"Session archive: {session_dir}")
    print("=" * 80)

    start = time.time()
    for repeat_index in range(1, repeats + 1):
        run_dir = session_dir / f"run_{repeat_index}"
        run_dir.mkdir(parents=True, exist_ok=True)
        marker_path = run_dir / "start.marker"
        marker_path.touch()

        print("\n" + "#" * 80)
        print(f"# EDGE REPEAT {repeat_index} / {repeats}")
        print("#" * 80)
        run_benchmark()
        copy_new_csvs(marker_path, run_dir, aggregate_dir)

    print("\n" + "#" * 80)
    print("# Generating edge aggregate plots")
    print("#" * 80)
    run_aggregate_plots(aggregate_dir)

    elapsed = time.time() - start
    print("\n" + "=" * 80)
    print(f"Edge benchmark complete in {elapsed:.1f} seconds")
    print(f"Run archive: {session_dir}")
    print("Aggregate plots:")
    print("  plot_edge_auth_mean_aggregate.png/.pdf")
    print("  plot_edge_auth_p95_aggregate.png/.pdf")
    print("=" * 80)


if __name__ == "__main__":
    main()
