import argparse
import csv
import json
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_RESULTS_DIRS = (
    ROOT_DIR / "benchmark_results",
    ROOT_DIR / "smoke_test_results",
)
REQUIRED_PLOTTED_COLUMNS = ("Ours",)
OPTIONAL_SCHEME_COLUMNS = ("Scheme [19]", "Scheme [20]", "Scheme [22]", "Scheme [33]")
REQUIRED_PROVENANCE_COLUMNS = (
    "T_PRE_source",
    "T_BC_source",
    "cost_model",
    "model_primitive_costs",
    "model_primitive_sources",
)
STRICTLY_DISALLOWED_SOURCE_PREFIXES = ("fixed_", "fallback_")
DISALLOWED_SOURCE_MARKERS = (
    "fixed_env",
    "fixed_fallback",
    "fallback_constant",
    "fallback_not_final_result",
    "measured_toy_",
)


class PlotDataAuditError(ValueError):
    """Raised when a plotting CSV contains non-auditable data."""


def _read_rows(csv_path):
    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        rows = list(csv.DictReader(csv_file))
    if not rows:
        raise PlotDataAuditError(f"{csv_path}: empty CSV")
    return rows


def _is_missing(value):
    return value is None or str(value).strip() == ""


def _source_is_disallowed(value):
    text = str(value).strip()
    if text.startswith(STRICTLY_DISALLOWED_SOURCE_PREFIXES):
        return True
    return any(marker in text for marker in DISALLOWED_SOURCE_MARKERS)


def _parse_json_mapping(value, csv_path, column):
    if _is_missing(value):
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise PlotDataAuditError(
            f"{csv_path}: {column} is not valid JSON ({exc})"
        ) from exc
    if not isinstance(parsed, dict):
        raise PlotDataAuditError(f"{csv_path}: {column} must be a JSON object")
    return parsed


def audit_rows(rows, csv_path):
    """Validate that every plotted value has explicit, non-fallback provenance."""
    issues = []
    header = set(rows[0])

    plotted_columns = [
        column for column in REQUIRED_PLOTTED_COLUMNS + OPTIONAL_SCHEME_COLUMNS
        if column in header
    ]
    for column in REQUIRED_PLOTTED_COLUMNS:
        if column not in header:
            issues.append(f"missing plotted column {column!r}")
    for column in REQUIRED_PROVENANCE_COLUMNS:
        if column not in header:
            issues.append(f"missing provenance column {column!r}")

    for row_number, row in enumerate(rows, start=2):
        for column in plotted_columns:
            if column not in row:
                continue
            value = row[column]
            if _is_missing(value):
                issues.append(f"line {row_number}: plotted column {column!r} is blank")
                continue
            try:
                float(value)
            except ValueError:
                issues.append(
                    f"line {row_number}: plotted column {column!r} is not numeric"
                )

        for column in REQUIRED_PROVENANCE_COLUMNS:
            value = row.get(column)
            if _is_missing(value):
                issues.append(f"line {row_number}: provenance column {column!r} is blank")
            elif column.endswith("_source") and _source_is_disallowed(value):
                issues.append(
                    f"line {row_number}: {column} uses non-measured source {value!r}"
                )

        primitive_sources = _parse_json_mapping(
            row.get("model_primitive_sources"), csv_path, "model_primitive_sources"
        )
        for name, source in primitive_sources.items():
            if _is_missing(source):
                issues.append(
                    f"line {row_number}: model primitive {name!r} has blank source"
                )
            elif _source_is_disallowed(source):
                issues.append(
                    f"line {row_number}: model primitive {name!r} uses {source!r}"
                )

        primitive_costs = _parse_json_mapping(
            row.get("model_primitive_costs"), csv_path, "model_primitive_costs"
        )
        for name, value in primitive_costs.items():
            try:
                float(value)
            except (TypeError, ValueError):
                issues.append(
                    f"line {row_number}: model primitive {name!r} cost is not numeric"
                )

        if row.get("T_BC_source", "").startswith("ganache_"):
            for column in ("BC_policy_read", "BC_authorization_read", "BC_audit_write"):
                if _is_missing(row.get(column)):
                    issues.append(
                        f"line {row_number}: measured blockchain source lacks {column}"
                    )

    if issues:
        preview = "\n  - ".join(issues[:12])
        remaining = len(issues) - 12
        suffix = f"\n  - ... {remaining} more issue(s)" if remaining > 0 else ""
        raise PlotDataAuditError(f"{csv_path} failed plot-data audit:\n  - {preview}{suffix}")


def audit_csv(csv_path):
    rows = _read_rows(csv_path)
    audit_rows(rows, csv_path)
    return len(rows)


def find_csvs(results_dirs):
    csv_paths = []
    for results_dir in results_dirs:
        if results_dir.exists():
            csv_paths.extend(sorted(results_dir.glob("cross_domain_*.csv")))
    return csv_paths


def main():
    parser = argparse.ArgumentParser(
        description="Audit plotting CSV inputs for fabricated or fallback values."
    )
    parser.add_argument(
        "csv_paths",
        nargs="*",
        type=Path,
        help="Specific CSV files to audit. Defaults to benchmark/smoke result CSVs.",
    )
    parser.add_argument(
        "--results-dir",
        action="append",
        type=Path,
        help="Directory to scan for CSVs. Can be passed multiple times.",
    )
    args = parser.parse_args()

    csv_paths = args.csv_paths
    if not csv_paths:
        csv_paths = find_csvs(tuple(args.results_dir) if args.results_dir else DEFAULT_RESULTS_DIRS)
    if not csv_paths:
        print("[!] No CSV files found to audit.")
        return 1

    failures = []
    for csv_path in csv_paths:
        try:
            row_count = audit_csv(csv_path)
            print(f"[OK] {csv_path} ({row_count} rows)")
        except PlotDataAuditError as exc:
            failures.append(str(exc))
            print(f"[FAIL] {exc}")

    if failures:
        print(f"\n[!] Plot-data audit failed for {len(failures)} file(s).")
        return 1
    print(f"\n[+] Plot-data audit passed for {len(csv_paths)} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
