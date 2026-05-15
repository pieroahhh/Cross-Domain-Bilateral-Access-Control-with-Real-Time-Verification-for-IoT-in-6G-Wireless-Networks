import argparse
import csv
import glob
import os
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = ROOT_DIR / "benchmark_results"
FINAL_RUNS_DIR = ROOT_DIR / "final_runs"
DEFAULT_ATTR_COUNTS = [1, 2, 5, 10, 20, 40, 80, 160, 300, 500, 1000, 2000]


def read_attribute_counts_env(var_name, default_value):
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


ATTR_COUNTS = read_attribute_counts_env("BENCH_ATTR_COUNTS", DEFAULT_ATTR_COUNTS)
ATTR_COUNT_ORDER = {attr: index for index, attr in enumerate(ATTR_COUNTS)}


def ordered_attr_rows(rows):
    filtered_rows = [
        row for row in rows if int(row.get("num_attributes", -1)) in ATTR_COUNT_ORDER
    ]
    return sorted(
        filtered_rows,
        key=lambda row: ATTR_COUNT_ORDER[int(row["num_attributes"])],
    )


def try_import_matplotlib():
    try:
        import matplotlib

        matplotlib.use('Agg')  # non-interactive, works headless on Pi
        import matplotlib.pyplot as plt
        return plt
    except ImportError:
        print("[!] matplotlib not installed. Install with:")
        print("    pip install matplotlib")
        sys.exit(1)


def latest_csv(pattern, results_dir=RESULTS_DIR):
    """Return the most recent file matching the glob pattern, or None."""
    files = sorted(glob.glob(str(results_dir / pattern)))
    if not files:
        # Backward compatibility for older CSVs saved before benchmark_results/.
        files = sorted(glob.glob(str(ROOT_DIR / pattern)))
    return files[-1] if files else None


def latest_aggregate_dir():
    session_dirs = [
        path
        for path in FINAL_RUNS_DIR.glob("session_*")
        if path.is_dir() and (path / "aggregate").is_dir()
    ]
    if not session_dirs:
        return None
    latest_session = max(session_dirs, key=lambda path: path.stat().st_mtime)
    return latest_session / "aggregate"


def load_csv(path):
    """Load CSV as dict-of-lists keyed by column name."""
    with open(path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key, value in row.items():
            try:
                row[key] = float(value)
            except ValueError:
                row[key] = value
    rows = ordered_attr_rows(rows)
    if not rows:
        return {}
    cols = {key: [] for key in rows[0].keys()}
    for row in rows:
        for key, value in row.items():
            cols[key].append(value)
    return cols


def load_rows(path):
    with open(path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key, value in list(row.items()):
            try:
                row[key] = float(value)
            except (TypeError, ValueError):
                row[key] = value
    return ordered_attr_rows(rows)


def aggregate_csvs(pattern, results_dir, schemes):
    csv_paths = sorted(results_dir.glob(pattern))
    if not csv_paths:
        return None, []

    grouped = {}
    for csv_path in csv_paths:
        for row in load_rows(csv_path):
            attr = row.get("num_attributes")
            if attr is None:
                continue
            attr = int(attr)
            if attr not in ATTR_COUNT_ORDER:
                continue
            grouped.setdefault(attr, {scheme: [] for scheme in schemes})
            for scheme in schemes:
                value = row.get(scheme)
                if isinstance(value, (int, float)):
                    grouped[attr][scheme].append(value)

    rows = []
    for attr in ATTR_COUNTS:
        if attr not in grouped:
            continue
        out = {"num_attributes": attr}
        for scheme in schemes:
            values = grouped[attr].get(scheme, [])
            if values:
                mean = sum(values) / len(values)
                variance = sum((value - mean) ** 2 for value in values) / len(values)
                out[scheme] = mean
                out[f"{scheme}_std"] = variance ** 0.5
                out[f"{scheme}_runs"] = len(values)
        rows.append(out)
    return csv_paths, rows


# Scheme labels, colors, markers — consistent across all plots
SCHEME_STYLE = {
    "our_scheme": ("Ours", "#d62728", "o", "-"),
    "ref19_rlwe": ("Ref [19]", "#2ca02c", "s", "--"),
    "ref20_ssl": ("Ref [20]", "#1f77b4", "^", "-."),
    "ref22_tsmabe": ("Ref [22]", "#ff7f0e", "D", ":"),
    "ref22_ts_mabe": ("Ref [22]", "#ff7f0e", "D", ":"),
    "ref33_bccg": ("Ref [33]", "#9467bd", "v", "--"),
}


def plot_phase(
    csv_path, title, outfile, schemes, log_scale=False, rows=None, aggregate=False
):
    plt = try_import_matplotlib()
    if rows is None:
        data = load_csv(csv_path)
        if not data:
            print(f"[!] Empty CSV: {csv_path}")
            return
    else:
        data = {key: [row[key] for row in rows if key in row] for key in rows[0]}

    attr_labels = [int(attr) for attr in data["num_attributes"]]
    x = list(range(len(attr_labels)))

    fig, ax = plt.subplots(figsize=(8, 5))
    for key in schemes:
        if key not in data:
            continue
        label, color, marker, linestyle = SCHEME_STYLE[key]
        ax.plot(
            x,
            data[key],
            label=label,
            color=color,
            marker=marker,
            linestyle=linestyle,
            linewidth=2,
            markersize=7,
        )
        std_key = f"{key}_std"
        if aggregate and std_key in data:
            lower = [max(0, mean - std) for mean, std in zip(data[key], data[std_key])]
            upper = [mean + std for mean, std in zip(data[key], data[std_key])]
            ax.fill_between(x, lower, upper, color=color, alpha=0.10, linewidth=0)

    ax.set_xlabel("Number of Attributes", fontsize=12)
    ax.set_ylabel("Computation Time (ms)", fontsize=12)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels([str(attr) for attr in attr_labels], rotation=30, ha="right")
    ax.legend(loc="best", fontsize=11, frameon=True)
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.tick_params(axis="both", labelsize=11)

    if log_scale:
        ax.set_yscale("log")

    plt.tight_layout()
    output_path = ROOT_DIR / outfile
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.savefig(output_path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close()
    print(f"[+] Saved: {output_path} (+ .pdf)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", action="store_true", help="Use log y-axis")
    parser.add_argument(
        "--aggregate",
        action="store_true",
        help="Average all matching CSV files in the results directory",
    )
    parser.add_argument(
        "--results-dir",
        default=None,
        help="Directory containing CSV files to plot",
    )
    parser.add_argument(
        "--latest-single",
        action="store_true",
        help="Plot the latest single CSV from benchmark_results instead of the latest aggregate session",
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
            print(f"Using latest aggregate result folder: {results_dir}")
        else:
            results_dir = RESULTS_DIR
            use_aggregate = args.aggregate
            print("No final_runs/session_*/aggregate folder found; using latest single CSVs.")

    try_import_matplotlib()
    log_scale = args.log
    suffix = "_aggregate" if use_aggregate else ""
    suffix += "_log" if log_scale else ""

    def plot_one(pattern, title, outfile, schemes):
        if use_aggregate:
            csv_paths, rows = aggregate_csvs(pattern, results_dir, schemes)
            if rows:
                print(f"Aggregating {len(csv_paths)} CSV files for {title}")
                plot_phase(
                    None,
                    title,
                    outfile,
                    schemes,
                    log_scale=log_scale,
                    rows=rows,
                    aggregate=True,
                )
            else:
                print(f"[!] No CSV files found for aggregate pattern: {pattern}")
            return

        csv_path = latest_csv(pattern, results_dir)
        if csv_path:
            plot_phase(csv_path, title, outfile, schemes, log_scale=log_scale)
        else:
            print(f"[!] No CSV found for pattern: {pattern}")

    # Phase 1: Setup — all 5 schemes
    plot_one("benchmark_setup_*.csv",
             "Setup Phase (Device-side)",
             f"plot_01_setup{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_tsmabe", "ref33_bccg"])

    # Phase 2: KeyGen — all 5 schemes
    plot_one("benchmark_keygen_*.csv",
             "Key Generation Phase (Device-side)",
             f"plot_02_keygen{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_tsmabe", "ref33_bccg"])

    # Phase 3: Encryption — only 3 schemes (Ours, Ref 19, Ref 20)
    plot_one("benchmark_encryption_xchacha_*.csv",
             "Encryption Phase (Device-side, online)",
             f"plot_03_encryption_xchacha{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl"])

    # Phase 4: Decryption - Ours, Ref 19, Ref 20, Ref 22
    plot_one("benchmark_decryption_*.csv",
             "Decryption Phase (Requester-side)",
             f"plot_04_decryption{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_ts_mabe"])

    print("\nDone. PNG + PDF outputs are ready for your paper.")


if __name__ == "__main__":
    main()
