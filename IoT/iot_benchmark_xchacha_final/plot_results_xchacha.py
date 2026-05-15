import argparse
import csv
import glob
import math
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
        return None


def try_import_pillow():
    try:
        from PIL import Image, ImageDraw, ImageFont

        return Image, ImageDraw, ImageFont
    except ImportError:
        return None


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
    latest_session = max(session_dirs, key=lambda path: path.name)
    return latest_session / "aggregate"


def latest_session_dir():
    session_dirs = [
        path for path in FINAL_RUNS_DIR.glob("session_*") if path.is_dir()
    ]
    if not session_dirs:
        return None
    return max(session_dirs, key=lambda path: path.name)


def resolve_run_dir(session_dir, run_name):
    run_dir = Path(session_dir) / run_name
    if not run_dir.is_dir():
        raise SystemExit(f"Run directory not found: {run_dir}")
    return run_dir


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


def get_plot_backend():
    plt = try_import_matplotlib()
    if plt is not None:
        return "matplotlib", plt

    pillow = try_import_pillow()
    if pillow is not None:
        print("[!] matplotlib not installed; using Pillow fallback renderer.")
        return "pillow", pillow

    print("[!] No plotting backend available.")
    print("    Install matplotlib or pillow in the active Python environment.")
    sys.exit(1)


def _get_font(image_font, size, bold=False):
    candidates = []
    if bold:
        candidates.extend(
            [
                "DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            ]
        )
    candidates.extend(
        [
            "DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for candidate in candidates:
        try:
            return image_font.truetype(candidate, size=size)
        except OSError:
            continue
    return image_font.load_default()


def _text_size(draw, text, font):
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return right - left, bottom - top


def save_plot_with_pillow(
    data,
    title,
    outfile,
    schemes,
    log_scale=False,
    aggregate=False,
    output_dir=ROOT_DIR,
):
    image_module, image_draw_module, image_font_module = try_import_pillow()
    width, height = 1600, 1000
    margin_left = 120
    margin_right = 220
    margin_top = 110
    margin_bottom = 140
    plot_left = margin_left
    plot_right = width - margin_right
    plot_top = margin_top
    plot_bottom = height - margin_bottom
    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top

    image = image_module.new("RGB", (width, height), "white")
    draw = image_draw_module.Draw(image, "RGBA")

    title_font = _get_font(image_font_module, 34, bold=True)
    label_font = _get_font(image_font_module, 24)
    tick_font = _get_font(image_font_module, 20)
    legend_font = _get_font(image_font_module, 22)

    attr_labels = [int(attr) for attr in data["num_attributes"]]
    x_count = len(attr_labels)
    if x_count == 0:
        print(f"[!] No data points available for {title}")
        return

    numeric_values = []
    for key in schemes:
        if key not in data:
            continue
        numeric_values.extend(float(value) for value in data[key])
        std_key = f"{key}_std"
        if aggregate and std_key in data:
            numeric_values.extend(
                max(0.0, float(mean) - float(std))
                for mean, std in zip(data[key], data[std_key])
            )
            numeric_values.extend(
                float(mean) + float(std)
                for mean, std in zip(data[key], data[std_key])
            )

    if not numeric_values:
        print(f"[!] No numeric series available for {title}")
        return

    min_value = min(numeric_values)
    max_value = max(numeric_values)

    if log_scale:
        positive_values = [value for value in numeric_values if value > 0]
        if not positive_values:
            print(f"[!] Cannot use log scale for {title}: no positive values.")
            return
        min_scale = min(positive_values)
        max_scale = max(positive_values)
    else:
        min_scale = 0.0
        max_scale = max_value * 1.08 if max_value > 0 else 1.0
        if math.isclose(max_scale, min_scale):
            max_scale = min_scale + 1.0

    def scale_y(value):
        value = float(value)
        if log_scale:
            value = max(value, min_scale)
            low = math.log10(min_scale)
            high = math.log10(max_scale)
            if math.isclose(low, high):
                high = low + 1.0
            ratio = (math.log10(value) - low) / (high - low)
        else:
            ratio = (value - min_scale) / (max_scale - min_scale)
        return plot_bottom - ratio * plot_height

    def scale_x(index):
        if x_count == 1:
            return plot_left + plot_width / 2
        return plot_left + (index / (x_count - 1)) * plot_width

    grid_color = (215, 215, 215, 255)
    axis_color = (30, 30, 30, 255)
    draw.rectangle([plot_left, plot_top, plot_right, plot_bottom], outline=axis_color, width=2)

    for tick_index in range(6):
        ratio = tick_index / 5
        y = plot_bottom - ratio * plot_height
        draw.line([(plot_left, y), (plot_right, y)], fill=grid_color, width=1)
        if log_scale:
            low = math.log10(min_scale)
            high = math.log10(max_scale)
            tick_value = 10 ** (low + (high - low) * ratio)
            tick_text = f"{tick_value:.2g}"
        else:
            tick_value = min_scale + (max_scale - min_scale) * ratio
            tick_text = f"{tick_value:.1f}" if max_scale < 10 else f"{tick_value:.0f}"
        text_w, text_h = _text_size(draw, tick_text, tick_font)
        draw.text((plot_left - text_w - 12, y - text_h / 2), tick_text, fill=axis_color, font=tick_font)

    for index, attr in enumerate(attr_labels):
        x = scale_x(index)
        draw.line([(x, plot_top), (x, plot_bottom)], fill=(240, 240, 240, 255), width=1)
        draw.line([(x, plot_bottom), (x, plot_bottom + 8)], fill=axis_color, width=2)
        tick_text = str(attr)
        text_w, text_h = _text_size(draw, tick_text, tick_font)
        draw.text((x - text_w / 2, plot_bottom + 18), tick_text, fill=axis_color, font=tick_font)

    for key in schemes:
        if key not in data:
            continue
        label, color_hex, marker, linestyle = SCHEME_STYLE[key]
        color = tuple(int(color_hex[idx:idx + 2], 16) for idx in (1, 3, 5))
        points = [(scale_x(index), scale_y(value)) for index, value in enumerate(data[key])]

        std_key = f"{key}_std"
        if aggregate and std_key in data:
            upper = [(scale_x(index), scale_y(mean + std)) for index, (mean, std) in enumerate(zip(data[key], data[std_key]))]
            lower = [(scale_x(index), scale_y(max(0, mean - std))) for index, (mean, std) in enumerate(zip(data[key], data[std_key]))]
            draw.polygon(upper + list(reversed(lower)), fill=(*color, 35))

        line_points = points
        if linestyle == "--":
            for start in range(len(line_points) - 1):
                x1, y1 = line_points[start]
                x2, y2 = line_points[start + 1]
                segments = 12
                for segment in range(segments):
                    if segment % 2:
                        continue
                    sx = x1 + (x2 - x1) * segment / segments
                    sy = y1 + (y2 - y1) * segment / segments
                    ex = x1 + (x2 - x1) * (segment + 1) / segments
                    ey = y1 + (y2 - y1) * (segment + 1) / segments
                    draw.line([(sx, sy), (ex, ey)], fill=color, width=4)
        elif linestyle == ":":
            for x, y in points:
                draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=color)
        else:
            draw.line(points, fill=color, width=4)

        for x, y in points:
            if marker == "s":
                draw.rectangle((x - 6, y - 6, x + 6, y + 6), fill="white", outline=color, width=3)
            elif marker == "^":
                draw.polygon([(x, y - 7), (x - 7, y + 6), (x + 7, y + 6)], fill="white", outline=color)
            elif marker == "D":
                draw.polygon([(x, y - 7), (x - 7, y), (x, y + 7), (x + 7, y)], fill="white", outline=color)
            elif marker == "v":
                draw.polygon([(x - 7, y - 6), (x + 7, y - 6), (x, y + 7)], fill="white", outline=color)
            else:
                draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill="white", outline=color, width=3)

    title_w, title_h = _text_size(draw, title, title_font)
    draw.text(((width - title_w) / 2, 28), title, fill=axis_color, font=title_font)

    x_label = "Number of Attributes"
    x_w, x_h = _text_size(draw, x_label, label_font)
    draw.text(((plot_left + plot_right - x_w) / 2, height - 60), x_label, fill=axis_color, font=label_font)

    y_label = "Computation Time (ms)"
    y_text = image_module.new("RGBA", (60, 420), (255, 255, 255, 0))
    y_draw = image_draw_module.Draw(y_text)
    y_w, y_h = _text_size(y_draw, y_label, label_font)
    y_draw.text(((60 - y_w) / 2, (420 - y_h) / 2), y_label, fill=axis_color, font=label_font)
    y_text = y_text.rotate(90, expand=True)
    image.paste(y_text, (24, int((height - y_text.height) / 2)), y_text)

    legend_x = plot_right + 28
    legend_y = plot_top + 10
    for key in schemes:
        if key not in data:
            continue
        label, color_hex, _, _ = SCHEME_STYLE[key]
        color = tuple(int(color_hex[idx:idx + 2], 16) for idx in (1, 3, 5))
        draw.line([(legend_x, legend_y + 14), (legend_x + 36, legend_y + 14)], fill=color, width=4)
        draw.ellipse((legend_x + 12, legend_y + 8, legend_x + 24, legend_y + 20), fill="white", outline=color, width=3)
        draw.text((legend_x + 52, legend_y), label, fill=axis_color, font=legend_font)
        legend_y += 42

    output_path = Path(output_dir) / outfile
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG")
    image.save(output_path.with_suffix(".pdf"), format="PDF", resolution=300.0)
    print(f"[+] Saved: {output_path} (+ .pdf)")


def plot_phase(
    csv_path,
    title,
    outfile,
    schemes,
    log_scale=False,
    rows=None,
    aggregate=False,
    output_dir=ROOT_DIR,
):
    backend_name, backend = get_plot_backend()
    if rows is None:
        data = load_csv(csv_path)
        if not data:
            print(f"[!] Empty CSV: {csv_path}")
            return
    else:
        data = {key: [row[key] for row in rows if key in row] for key in rows[0]}

    if backend_name == "pillow":
        save_plot_with_pillow(
            data,
            title,
            outfile,
            schemes,
            log_scale=log_scale,
            aggregate=aggregate,
            output_dir=output_dir,
        )
        return

    attr_labels = [int(attr) for attr in data["num_attributes"]]
    x = list(range(len(attr_labels)))

    fig, ax = backend.subplots(figsize=(8, 5))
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

    backend.tight_layout()
    output_path = Path(output_dir) / outfile
    output_path.parent.mkdir(parents=True, exist_ok=True)
    backend.savefig(output_path, dpi=300, bbox_inches="tight")
    backend.savefig(output_path.with_suffix(".pdf"), bbox_inches="tight")
    backend.close()
    print(f"[+] Saved: {output_path} (+ .pdf)")


def render_plot_set(
    results_dir,
    output_dir,
    use_aggregate=False,
    log_scale=False,
    include_mode_suffix=True,
):
    suffix = "_aggregate" if use_aggregate and include_mode_suffix else ""
    suffix += "_log" if log_scale else ""

    def plot_one(pattern, title, outfile, schemes):
        if use_aggregate:
            csv_paths, rows = aggregate_csvs(pattern, Path(results_dir), schemes)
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
                    output_dir=output_dir,
                )
            else:
                print(f"[!] No CSV files found for aggregate pattern: {pattern}")
            return

        csv_path = latest_csv(pattern, Path(results_dir))
        if csv_path:
            plot_phase(
                csv_path,
                title,
                outfile,
                schemes,
                log_scale=log_scale,
                output_dir=output_dir,
            )
        else:
            print(f"[!] No CSV found for pattern: {pattern}")

    plot_one("benchmark_setup_*.csv",
             "Setup Phase (Device-side)",
             f"plot_01_setup{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_tsmabe", "ref33_bccg"])

    plot_one("benchmark_keygen_*.csv",
             "Key Generation Phase (Device-side)",
             f"plot_02_keygen{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_tsmabe", "ref33_bccg"])

    plot_one("benchmark_encryption_xchacha_*.csv",
             "Encryption Phase (Device-side, online)",
             f"plot_03_encryption_xchacha{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl"])

    plot_one("benchmark_decryption_*.csv",
             "Decryption Phase (Requester-side)",
             f"plot_04_decryption{suffix}.png",
             ["our_scheme", "ref19_rlwe", "ref20_ssl",
              "ref22_ts_mabe"])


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
    parser.add_argument(
        "--session-dir",
        default=None,
        help="Session directory containing aggregate/ and run_*/ folders",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory to write plot files into",
    )
    parser.add_argument(
        "--all-runs",
        action="store_true",
        help="Plot aggregate plus every run_* directory in the target session",
    )
    parser.add_argument(
        "--run-dir",
        default=None,
        help="Specific run_* directory to plot as an individual run",
    )
    parser.add_argument(
        "--run-name",
        default="run_1",
        help="Run folder name to use with --session-dir, default: run_1",
    )
    parser.add_argument(
        "--latest-session-all",
        action="store_true",
        help="Plot aggregate plus every run_* folder for the latest session",
    )
    args = parser.parse_args()

    log_scale = args.log

    if args.run_dir and args.all_runs:
        raise SystemExit("--run-dir cannot be used together with --all-runs")
    if args.run_dir and args.latest_session_all:
        raise SystemExit("--run-dir cannot be used together with --latest-session-all")
    if args.all_runs and args.latest_session_all:
        raise SystemExit("--all-runs cannot be used together with --latest-session-all")

    if args.run_dir or args.session_dir:
        if args.results_dir:
            raise SystemExit(
                "--results-dir cannot be used together with --run-dir/--session-dir"
            )

        if args.run_dir:
            run_dir = Path(args.run_dir)
        else:
            session_dir = Path(args.session_dir)
            run_dir = resolve_run_dir(session_dir, args.run_name)

        if not run_dir.is_dir():
            raise SystemExit(f"Run directory not found: {run_dir}")

        print(f"Using individual run folder: {run_dir}")
        render_plot_set(
            run_dir,
            args.output_dir or run_dir,
            use_aggregate=False,
            log_scale=log_scale,
        )
    elif args.all_runs or args.latest_session_all:
        if args.results_dir:
            raise SystemExit("--all-runs/--latest-session-all cannot be used together with --results-dir")
        session_dir = Path(args.session_dir) if args.session_dir else latest_session_dir()
        if session_dir is None or not session_dir.is_dir():
            raise SystemExit("No session directory found for --all-runs/--latest-session-all")

        aggregate_dir = session_dir / "aggregate"
        if aggregate_dir.is_dir():
            print(f"Using aggregate result folder: {aggregate_dir}")
            render_plot_set(
                aggregate_dir,
                args.output_dir or aggregate_dir,
                use_aggregate=True,
                log_scale=log_scale,
                include_mode_suffix=True,
            )
        else:
            print(f"[!] Aggregate folder missing in session: {session_dir}")

        run_dirs = sorted(
            path for path in session_dir.glob("run_*") if path.is_dir()
        )
        if not run_dirs:
            print(f"[!] No run_* folders found in session: {session_dir}")
        for run_dir in run_dirs:
            print(f"Using individual run folder: {run_dir}")
            render_plot_set(
                run_dir,
                args.output_dir or run_dir,
                use_aggregate=False,
                log_scale=log_scale,
                include_mode_suffix=False,
            )
    else:
        session_dir = latest_session_dir()
        if session_dir is not None:
            aggregate_dir = session_dir / "aggregate"
            run_dirs = sorted(
                path for path in session_dir.glob("run_*") if path.is_dir()
            )

            if aggregate_dir.is_dir() or run_dirs:
                if aggregate_dir.is_dir():
                    print(f"Using aggregate result folder: {aggregate_dir}")
                    render_plot_set(
                        aggregate_dir,
                        args.output_dir or aggregate_dir,
                        use_aggregate=True,
                        log_scale=log_scale,
                        include_mode_suffix=True,
                    )
                else:
                    print(f"[!] Aggregate folder missing in session: {session_dir}")

                if not run_dirs:
                    print(f"[!] No run_* folders found in session: {session_dir}")
                for run_dir in run_dirs:
                    print(f"Using individual run folder: {run_dir}")
                    render_plot_set(
                        run_dir,
                        args.output_dir or run_dir,
                        use_aggregate=False,
                        log_scale=log_scale,
                        include_mode_suffix=False,
                    )
                print("\nDone. PNG + PDF outputs are ready for your paper.")
                return

        if args.results_dir:
            results_dir = Path(args.results_dir)
            use_aggregate = args.aggregate
        elif args.latest_single:
            results_dir = RESULTS_DIR
            use_aggregate = False
        elif args.aggregate:
            aggregate_dir = latest_aggregate_dir()
            if aggregate_dir is not None:
                results_dir = aggregate_dir
                use_aggregate = True
                print(f"Using latest aggregate result folder: {results_dir}")
            else:
                results_dir = RESULTS_DIR
                use_aggregate = True
                print("No final_runs/session_*/aggregate folder found; using benchmark_results aggregate mode.")
        else:
            session_dir = latest_session_dir()
            default_run_dir = (
                resolve_run_dir(session_dir, "run_1")
                if session_dir is not None
                else None
            )
            if default_run_dir is not None:
                results_dir = default_run_dir
                use_aggregate = False
                print(f"Using latest session run_1 folder: {results_dir}")
            else:
                results_dir = RESULTS_DIR
                use_aggregate = False
                print("No final_runs/session_*/run_1 folder found; using latest single CSVs.")

        default_output_dir = ROOT_DIR
        if not use_aggregate and results_dir.name.startswith("run_"):
            default_output_dir = results_dir

        render_plot_set(
            results_dir,
            args.output_dir or default_output_dir,
            use_aggregate=use_aggregate,
            log_scale=log_scale,
        )

    print("\nDone. PNG + PDF outputs are ready for your paper.")


if __name__ == "__main__":
    main()
