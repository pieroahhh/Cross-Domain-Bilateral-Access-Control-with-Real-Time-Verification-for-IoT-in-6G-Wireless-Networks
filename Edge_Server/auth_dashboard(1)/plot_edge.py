"""
Plot edge-server authentication benchmark CSVs.
"""

import argparse
import csv
import sys
from pathlib import Path

from benchmark_edge import ATTR_COUNTS


ROOT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT_DIR / "benchmark_results"
FINAL_RUNS_DIR = ROOT_DIR / "final_runs"

SCHEME_STYLE = {
    "our_scheme": ("Ours", "#d62728", "o", "-"),
    "ref20_ssl": ("Ref [20]", "#1f77b4", "^", "-."),
    "ref22_ts_mabe": ("Ref [22]", "#ff7f0e", "D", ":"),
    "ref33_bccg": ("Ref [33]", "#9467bd", "v", "--"),
}


def try_import_matplotlib():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        return plt
    except ImportError:
        print("[!] matplotlib not installed. Install with:")
        print("    pip install matplotlib")
        sys.exit(1)


def latest_csv(pattern, results_dir=RESULTS_DIR):
    files = sorted(results_dir.glob(pattern), key=lambda path: path.stat().st_mtime)
    return files[-1] if files else None


def latest_aggregate_dir():
    session_dirs = [
        path for path in FINAL_RUNS_DIR.glob("session_*")
        if path.is_dir() and (path / "aggregate").is_dir()
    ]
    if not session_dirs:
        return None
    latest_session = max(session_dirs, key=lambda path: path.stat().st_mtime)
    return latest_session / "aggregate"


def load_csv(path):
    with path.open(newline="", encoding="utf-8") as csv_file:
        rows = list(csv.DictReader(csv_file))
    for row in rows:
        for key, value in list(row.items()):
            try:
                row[key] = float(value)
            except (TypeError, ValueError):
                row[key] = value
    return rows


def column(rows, name):
    return [row[name] for row in rows]


def order_rows_by_benchmark_attrs(rows):
    rows_by_attr = {row["num_attributes"]: row for row in rows}
    return [
        rows_by_attr[attr]
        for attr in ATTR_COUNTS
        if attr in rows_by_attr
    ]


def aggregate_csvs(pattern, results_dir):
    csv_paths = sorted(results_dir.glob(pattern))
    if not csv_paths:
        return [], []
    grouped = {}
    for csv_path in csv_paths:
        for row in load_csv(csv_path):
            attr = row.get("num_attributes")
            if attr is None:
                continue
            grouped.setdefault(attr, {})
            for key, value in row.items():
                if isinstance(value, (int, float)) and key != "num_attributes":
                    grouped[attr].setdefault(key, []).append(value)

    rows = []
    for attr in ATTR_COUNTS:
        if attr not in grouped:
            continue
        out = {"num_attributes": attr}
        for key, values in grouped[attr].items():
            mean = sum(values) / len(values)
            variance = sum((value - mean) ** 2 for value in values) / len(values)
            out[key] = mean
            out[f"{key}_std"] = variance ** 0.5
            out[f"{key}_runs"] = len(values)
        rows.append(out)
    return csv_paths, rows


def plot_metric(rows, metric, title, output_name, ylabel, aggregate=False):
    plt = try_import_matplotlib()
    rows = order_rows_by_benchmark_attrs(rows)
    if not rows:
        print("[!] No rows match benchmark attribute counts")
        return
    x_values = column(rows, "num_attributes")

    fig, ax = plt.subplots(figsize=(8, 5))
    for key, (label, color, marker, linestyle) in SCHEME_STYLE.items():
        metric_key = f"{key}_{metric}"
        if metric_key not in rows[0]:
            continue
        ax.plot(
            x_values,
            column(rows, metric_key),
            label=label,
            color=color,
            marker=marker,
            linestyle=linestyle,
            linewidth=2,
            markersize=7,
        )
        std_key = f"{metric_key}_std"
        if aggregate and std_key in rows[0]:
            means = column(rows, metric_key)
            stds = column(rows, std_key)
            lower = [max(0, mean - std) for mean, std in zip(means, stds)]
            upper = [mean + std for mean, std in zip(means, stds)]
            ax.fill_between(x_values, lower, upper, color=color, alpha=0.10, linewidth=0)

    ax.set_xlabel("Number of Attributes", fontsize=12)
    ax.set_ylabel(ylabel, fontsize=12)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_xscale("log", base=10)
    ax.set_xticks(x_values)
    ax.set_xticklabels([str(int(value)) for value in x_values], rotation=30, ha="right")
    ax.legend(loc="best", fontsize=11, frameon=True)
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.grid(True, which="minor", axis="x", linestyle=":", alpha=0.25)
    ax.tick_params(axis="both", labelsize=11)

    plt.tight_layout()
    output_path = ROOT_DIR / output_name
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.savefig(output_path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close()
    print(f"[+] Saved: {output_path} (+ .pdf)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--aggregate",
        action="store_true",
        help="Average all edge_auth CSVs in the results directory",
    )
    parser.add_argument(
        "--results-dir",
        default=None,
        help="Directory containing edge_auth CSV files",
    )
    parser.add_argument(
        "--latest-single",
        action="store_true",
        help="Plot the latest single edge_auth CSV instead of the latest aggregate session",
    )
    args = parser.parse_args()
    if args.results_dir:
        results_dir = Path(args.results_dir)
        use_aggregate = args.aggregate
    elif args.latest_single:
        results_dir = RESULTS_DIR
        use_aggregate = False
    else:
        aggregate_dir = latest_aggregate_dir()
        if aggregate_dir is not None:
            results_dir = aggregate_dir
            use_aggregate = True
            print(f"Using latest edge aggregate result folder: {results_dir}")
        else:
            results_dir = RESULTS_DIR
            use_aggregate = args.aggregate
            print("No final_runs/session_*/aggregate folder found; using latest edge CSV.")

    if use_aggregate:
        csv_paths, rows = aggregate_csvs("edge_auth_*.csv", results_dir)
        if not rows:
            print("[!] No edge auth CSV found for aggregation")
            return
        print(f"Aggregating {len(csv_paths)} edge auth CSV files")
        suffix = "_aggregate"
    else:
        csv_path = latest_csv("edge_auth_*.csv", results_dir)
        if not csv_path:
            print("[!] No edge auth CSV found - run benchmark_edge.py first")
            return
        rows = load_csv(csv_path)
        print(f"Using latest edge CSV: {csv_path}")
        suffix = ""

    if not rows:
        print("[!] Empty edge auth CSV data")
        return

    plot_metric(
        rows,
        "mean",
        "Edge Authentication Phase",
        f"plot_edge_auth_mean{suffix}.png",
        "Computation Time (ms)",
        aggregate=use_aggregate,
    )
    plot_metric(
        rows,
        "p95",
        "Edge Authentication Phase (P95)",
        f"plot_edge_auth_p95{suffix}.png",
        "P95 Latency (ms)",
        aggregate=use_aggregate,
    )


if __name__ == "__main__":
    main()
