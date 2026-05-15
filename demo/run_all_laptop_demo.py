



"""Run a quick laptop demo for all experiment parts."""

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent
ROOT_DIR = DEMO_DIR.parent
IOT_DIR = ROOT_DIR / "IoT" / "iot_benchmark_v.4.2_raspi"
EDGE_DIR = ROOT_DIR / "Edge_Server" / "auth_dashboard(1)"
CROSS_DOMAIN_DIR = ROOT_DIR / "Cross_Domain" / "crossdomain"
DEMO_RESULT_DIR = DEMO_DIR / "demo_result"


def run_step(name, command, cwd, env=None, optional=False):
    print("\n" + "=" * 80)
    print(name)
    print("=" * 80)
    print(f"cwd: {cwd}")
    print("cmd: " + " ".join(command))
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    result = subprocess.run(command, cwd=cwd, env=merged_env)
    if result.returncode != 0:
        message = f"{name} failed with exit code {result.returncode}"
        if optional:
            print(f"[!] {message}; continuing because this step is optional.")
            return
        raise SystemExit(message)


def copy_new_files(source_dir, destination_dir, marker_time, patterns):
    destination_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for pattern in patterns:
        for path in source_dir.glob(pattern):
            if path.is_file() and path.stat().st_mtime >= marker_time:
                target = destination_dir / path.name
                shutil.copy2(path, target)
                copied.append(target)
    return copied


def edge_plot_python():
    local_plot_python = EDGE_DIR / ".venv_plot" / "bin" / "python"
    if local_plot_python.exists():
        return str(local_plot_python)
    return sys.executable


def main():
    run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S")
    run_result_dir = DEMO_RESULT_DIR / run_id
    functional_dir = run_result_dir / "functional"
    iot_dir = run_result_dir / "iot"
    edge_dir = run_result_dir / "edge"
    cross_domain_dir = run_result_dir / "cross_domain"

    print("=" * 80)
    print("One-Laptop Live Demo")
    print("=" * 80)
    print(
        "This runs reduced-size smoke demos for speed. "
        "Use the full benchmark commands for final paper results."
    )

    run_step(
        "Demo 1: Functional Proposed Data-Flow",
        [
            sys.executable,
            "demo_workflow.py",
            "--output-dir",
            str(functional_dir),
        ],
        DEMO_DIR,
    )

    iot_marker = time.time()
    run_step(
        "Demo 2: IoT Smoke Benchmark",
        [sys.executable, "run_all.py"],
        IOT_DIR,
        env={
            "BENCH_BACKEND": "hybrid",
            "BENCH_ITERATIONS": "10",
            "BENCH_REPEATS": "1",
            "BENCH_ATTR_COUNTS": "1,2,5,10,20,40,80,160,300,500,1000",
        },
    )
    copy_new_files(
        IOT_DIR / "benchmark_results",
        iot_dir / "csv",
        iot_marker,
        ["benchmark_*.csv"],
    )
    copy_new_files(
        IOT_DIR,
        iot_dir / "plots",
        iot_marker,
        ["plot_*.png", "plot_*.pdf"],
    )

    edge_marker = time.time()
    run_step(
        "Demo 3: Edge Authentication Smoke Benchmark",
        [sys.executable, "benchmark_edge.py"],
        EDGE_DIR,
        env={"EDGE_RUNS": "5"},
    )
    run_step(
        "Demo 3b: Edge Plot Smoke",
        [edge_plot_python(), "plot_edge.py", "--latest-single"],
        EDGE_DIR,
        optional=True,
    )
    copy_new_files(
        EDGE_DIR / "benchmark_results",
        edge_dir / "csv",
        edge_marker,
        ["edge_auth_*.csv", "edge_primitives_*.csv"],
    )
    copy_new_files(
        EDGE_DIR,
        edge_dir / "plots",
        edge_marker,
        ["plot_edge_*.png", "plot_edge_*.pdf"],
    )

    cross_env = {
        "PRE_ITERATIONS": "10",
        "PRE_TRIALS": "1",
        "BLOCKCHAIN_ITERATIONS": "3",
        "BLOCKCHAIN_TRIALS": "1",
        "MODEL_PRIMITIVE_ITERATIONS": "10",
        "MODEL_PAIRING_ITERATIONS": "2",
        "CROSS_DOMAIN_RUNS": "1",
    }
    cross_marker = time.time()
    run_step(
        "Demo 4: Cross-Domain Smoke Benchmark",
        [sys.executable, "benchmark_pre.py"],
        CROSS_DOMAIN_DIR,
        env=cross_env,
    )
    run_step(
        "Demo 4b: Cross-Domain Plot Smoke",
        [sys.executable, "plot_graph.py", "--latest"],
        CROSS_DOMAIN_DIR,
        optional=True,
    )
    copy_new_files(
        CROSS_DOMAIN_DIR / "benchmark_results",
        cross_domain_dir / "csv",
        cross_marker,
        ["cross_domain_*.csv"],
    )
    copy_new_files(
        CROSS_DOMAIN_DIR,
        cross_domain_dir / "plots",
        cross_marker,
        ["system_blockchain_comparison*.png", "system_blockchain_comparison*.pdf"],
    )

    print("\n" + "=" * 80)
    print("One-laptop demo completed")
    print("=" * 80)
    print(f"Central demo result folder: {run_result_dir}")
    print("Subfolders:")
    print(f"  Functional:   {functional_dir}")
    print(f"  IoT:          {iot_dir}")
    print(f"  Edge:         {edge_dir}")
    print(f"  Cross-Domain: {cross_domain_dir}")
    print(
        "Note: the IoT step above is only a laptop smoke demo. "
        "For final results, run IoT on Raspberry Pi OS Lite 64-bit."
    )


if __name__ == "__main__":
    main()
