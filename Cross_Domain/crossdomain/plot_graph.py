import argparse
import csv
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
VENV_PYTHON = ROOT_DIR / ".venv" / "bin" / "python"
if (
    VENV_PYTHON.exists()
    and os.environ.get("CROSSDOMAIN_SKIP_VENV_REEXEC") != "1"
    and Path(sys.executable) != VENV_PYTHON
):
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib-cache")

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as ticker
    from matplotlib import rcParams
except ImportError:
    matplotlib = None
    plt = None
    ticker = None
    rcParams = None

from audit_plot_data_sources import PlotDataAuditError, audit_rows


RESULTS_DIR = ROOT_DIR / "benchmark_results"
PLOT_CONFIGS = [
    {
        "csv_pattern": "cross_domain_system_with_blockchain_*.csv",
        "output_file": "system_blockchain_comparison.pdf",
        "title": "Cross-Domain Phase",
        "description": (
            "System comparison follows Table IV blockchain inclusion: Ours, [19], "
            "and [20] include T_BC; [22] and [33] follow their listed formulas "
            "without T_BC."
        ),
        "zoom_ylim": (0, 90),
    },
]

SCHEME_STYLES = {
    "Ours": ("#d62728", "o", "-", 2.0),
    "Scheme [19]": ("#2ca02c", "s", "--", 2.0),
    "Scheme [20]": ("#1f77b4", "^", "-.", 2.0),
    "Scheme [22]": ("#ff7f0e", "D", ":", 2.0),
    "Scheme [33]": ("#9467bd", "v", "--", 2.0),
}
SCHEME_COLUMNS = list(SCHEME_STYLES.keys())
METRIC_COLUMNS = [
    "T_PRE",
    "T_PRE_std",
    "T_PRE_p50",
    "T_PRE_p95",
    "T_BC",
    "T_BC_std",
    "T_BC_p50",
    "T_BC_p95",
    "T_PRE_source",
    "T_BC_source",
    "model_primitive_iterations",
    "model_pairing_iterations",
    "model_primitive_costs",
    "model_primitive_sources",
    "unavailable_primitives",
    "skipped_schemes",
    "blockchain_inclusion_policy",
    "timestamp",
    "platform",
    "machine",
    "processor",
    "python_version",
    "node_version",
    "npm_version",
    "pre_iterations",
    "pre_trials",
    "blockchain_iterations",
    "blockchain_trials",
    "BC_policy_write",
    "BC_authorization_write",
    "BC_policy_read",
    "BC_authorization_read",
    "BC_audit_write",
    "BC_access_workflow",
    "BC_access_workflow_p50",
    "BC_access_workflow_p95",
    "BC_contract_deploy",
    "BC_iterations",
    "BC_backend",
    "cost_model",
    "repeat_batch_id",
    "repeat_run_index",
    "repeat_total_runs",
]


def configure_plot_style():
    if plt is None:
        print("[!] matplotlib not installed. Install with:")
        print("    pip install matplotlib")
        sys.exit(1)
    rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            "font.size": 11,
            "axes.titlesize": 12,
            "axes.labelsize": 11,
            "xtick.labelsize": 10,
            "ytick.labelsize": 10,
            "legend.fontsize": 9.5,
            "legend.framealpha": 0.92,
            "legend.edgecolor": "#cccccc",
            "figure.dpi": 150,
            "savefig.dpi": 300,
            "savefig.bbox": "tight",
            "axes.grid": True,
            "grid.linestyle": "--",
            "grid.linewidth": 0.55,
            "grid.alpha": 0.55,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def latest_csv_path(csv_pattern, results_dir=RESULTS_DIR):
    csv_files = sorted(
        results_dir.glob(csv_pattern),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not csv_files:
        raise FileNotFoundError(
            f"No benchmark CSV matching {csv_pattern} found in {results_dir}. "
            "Run benchmark_pre.py first."
        )
    return csv_files[0]


def parse_rows(csv_path):
    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        rows = list(csv.DictReader(csv_file))
    if not rows:
        raise ValueError(f"Empty benchmark CSV: {csv_path}")
    for row in rows:
        for column, value in list(row.items()):
            try:
                row[column] = float(value)
            except (TypeError, ValueError):
                row[column] = value
    return rows


def load_latest_data(csv_pattern, results_dir=RESULTS_DIR):
    csv_path = latest_csv_path(csv_pattern, results_dir)
    rows = parse_rows(csv_path)
    audit_rows(rows, csv_path)
    return csv_path, rows


def latest_repeat_batch_paths(csv_pattern, results_dir):
    csv_paths = sorted(results_dir.glob(csv_pattern))
    if not csv_paths:
        raise FileNotFoundError(
            f"No benchmark CSV matching {csv_pattern} found in {results_dir}."
        )
    batches = {}
    unbatched = []
    for csv_path in csv_paths:
        rows = parse_rows(csv_path)
        batch_id = rows[0].get("repeat_batch_id")
        if isinstance(batch_id, str) and batch_id:
            batches.setdefault(batch_id, []).append(csv_path)
        else:
            unbatched.append(csv_path)

    if not batches:
        for csv_path in sorted(
            unbatched,
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        ):
            rows = parse_rows(csv_path)
            try:
                audit_rows(rows, csv_path)
            except PlotDataAuditError:
                continue
            return [csv_path]
        raise PlotDataAuditError(
            f"No auditable CSV matching {csv_pattern} found in {results_dir}."
        )

    complete_batches = {}
    for batch_id, paths in batches.items():
        rows = parse_rows(paths[0])
        repeat_total = rows[0].get("repeat_total_runs")
        if isinstance(repeat_total, (int, float)) and len(paths) < int(repeat_total):
            continue
        complete_batches[batch_id] = paths

    candidate_batches = complete_batches or batches
    latest_batch_id = max(candidate_batches)
    latest_paths = sorted(candidate_batches[latest_batch_id])
    for csv_path in latest_paths:
        audit_rows(parse_rows(csv_path), csv_path)
    return latest_paths


def aggregate_data(csv_pattern, results_dir, latest_batch=False):
    if latest_batch:
        csv_paths = latest_repeat_batch_paths(csv_pattern, results_dir)
    else:
        csv_paths = sorted(results_dir.glob(csv_pattern))
        if not csv_paths:
            raise FileNotFoundError(
                f"No benchmark CSV matching {csv_pattern} found in {results_dir}."
            )
    grouped = {}
    first_row = None
    for csv_path in csv_paths:
        for row in parse_rows(csv_path):
            audit_rows([row], csv_path)
            if first_row is None:
                first_row = dict(row)
            l_value = row.get("l")
            if l_value is None:
                continue
            grouped.setdefault(l_value, {})
            for column, value in row.items():
                if isinstance(value, (int, float)) and column != "l":
                    grouped[l_value].setdefault(column, []).append(value)

    rows = []
    for l_value in sorted(grouped):
        out = {"l": l_value}
        for column, values in grouped[l_value].items():
            mean = sum(values) / len(values)
            variance = sum((value - mean) ** 2 for value in values) / len(values)
            out[column] = mean
            if column in SCHEME_COLUMNS:
                out[f"{column}_std"] = variance ** 0.5
                out[f"{column}_runs"] = len(values)
        if first_row:
            for column in METRIC_COLUMNS:
                if column not in out and column in first_row:
                    out[column] = first_row[column]
        rows.append(out)
    return csv_paths, rows


def _column(rows, column):
    return [row[column] for row in rows]


def draw_plot(config, rows, output_file, log_scale=False, zoom_ylim=None, aggregate=False):
    l_values = _column(rows, "l")
    fig, ax = plt.subplots(figsize=(7.2, 4.8))

    scheme_columns = [scheme for scheme in SCHEME_COLUMNS if scheme in rows[0]]
    for scheme in scheme_columns:
        color, marker, linestyle, linewidth = SCHEME_STYLES[scheme]
        ax.plot(
            l_values,
            _column(rows, scheme),
            color=color,
            marker=marker,
            linestyle=linestyle,
            linewidth=linewidth,
            markersize=6,
            markerfacecolor="white" if scheme != "Ours" else color,
            markeredgewidth=1.6,
            label=scheme,
            zorder=3,
        )
        std_column = f"{scheme}_std"
        if aggregate and scheme != "Scheme [22]" and std_column in rows[0]:
            means = _column(rows, scheme)
            stds = _column(rows, std_column)
            lower = [max(0, mean - std) for mean, std in zip(means, stds)]
            upper = [mean + std for mean, std in zip(means, stds)]
            ax.fill_between(l_values, lower, upper, color=color, alpha=0.10, linewidth=0)

    ax.set_xlabel("Access Policy Size ($l$)", labelpad=6)
    ax.set_ylabel("Computational Cost (ms)", labelpad=6)
    title = config["title"]
    ax.set_title(title, pad=10)
    ax.set_xticks(l_values)
    ax.xaxis.set_minor_locator(ticker.AutoMinorLocator(2))
    ax.yaxis.set_minor_locator(ticker.AutoMinorLocator(2))
    ax.tick_params(which="minor", length=3, width=0.6)
    ax.set_xlim(l_values[0] - 1, l_values[-1] + 1)
    if log_scale:
        ax.set_yscale("log")
        ax.set_ylabel("Computational Cost (ms, log scale)", labelpad=6)
    elif zoom_ylim:
        ax.set_ylim(*zoom_ylim)
        ax.set_title(f"{title} - Low-Cost Zoom", pad=10)
    else:
        ax.set_ylim(bottom=0)
    ax.legend(
        loc="upper left",
        ncol=1,
        title="Scheme",
        title_fontsize=9,
        handlelength=2.8,
        borderpad=0.7,
    )

    plt.tight_layout()
    fig.savefig(output_file)
    png_file = output_file.with_suffix(".png")
    fig.savefig(png_file)
    plt.close(fig)
    print(f"Saved {output_file} and {png_file}\n")


def plot_data(config, csv_path, rows, aggregate=False):
    print("=" * 62)
    if aggregate:
        print(f"Plotting aggregate benchmark result: {csv_path}")
    else:
        print(f"Plotting latest benchmark CSV: {csv_path}")
    print("=" * 62)
    scheme_columns = [column for column in SCHEME_COLUMNS if column in rows[0]]
    print("l " + " ".join(f"{column:>12}" for column in scheme_columns))
    for row in rows:
        values = " ".join(f"{row[column]:>12.3f}" for column in scheme_columns)
        print(f"{int(row['l']):>2} {values}")
    if any(column in rows[0] for column in METRIC_COLUMNS):
        metrics = rows[0]
        print("\nCost model metrics:")
        for column in METRIC_COLUMNS:
            value = metrics.get(column)
            if value is None:
                continue
            if isinstance(value, str):
                print(f"  {column}: {value}")
            else:
                print(f"  {column}: {value:.3f}")
    print("=" * 62)

    output_name = config["output_file"]
    if aggregate:
        output_path = Path(output_name)
        output_name = f"{output_path.stem}_aggregate{output_path.suffix}"
    output_file = ROOT_DIR / output_name
    draw_plot(config, rows, output_file, aggregate=aggregate)

    log_output = output_file.with_name(f"{output_file.stem}_log{output_file.suffix}")
    draw_plot(config, rows, log_output, log_scale=True, aggregate=aggregate)

    zoom_output = output_file.with_name(f"{output_file.stem}_zoom{output_file.suffix}")
    draw_plot(
        config, rows, zoom_output,
        zoom_ylim=config.get("zoom_ylim"), aggregate=aggregate
    )

    print(config["description"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--aggregate",
        action="store_true",
        default=True,
        help="Average the latest repeat batch of matching cross-domain CSVs",
    )
    parser.add_argument(
        "--latest",
        action="store_false",
        dest="aggregate",
        help="Plot only the latest matching CSV without averaging repeats",
    )
    parser.add_argument(
        "--all-runs",
        action="store_true",
        help="With --aggregate, average all matching CSVs instead of only the latest repeat batch",
    )
    parser.add_argument(
        "--results-dir",
        default=str(RESULTS_DIR),
        help="Directory containing cross-domain CSV files",
    )
    args = parser.parse_args()
    results_dir = Path(args.results_dir)
    for config in PLOT_CONFIGS:
        try:
            if args.aggregate:
                csv_paths, df = aggregate_data(
                    config["csv_pattern"],
                    results_dir,
                    latest_batch=not args.all_runs,
                )
                configure_plot_style()
                plot_data(
                    config,
                    f"{len(csv_paths)} repeat file(s) in {results_dir}",
                    df,
                    aggregate=True,
                )
            else:
                csv_path, df = load_latest_data(config["csv_pattern"], results_dir)
                configure_plot_style()
                plot_data(config, csv_path, df)
        except PlotDataAuditError as exc:
            print(f"[!] Refusing to plot non-auditable data.\n{exc}")
            sys.exit(1)


if __name__ == "__main__":
    main()
