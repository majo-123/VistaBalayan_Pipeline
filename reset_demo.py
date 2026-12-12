"""Preview or remove only generated outputs from the documented local demo paths.

Never touches .env, datasets/, source schema, or tracked historical documentation.
Stop the dashboard before --apply so SQLite files are not held open on Windows.
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TABLES = ("establishments", "visitor_reports", "accommodation_reports", "room_occupancy_details")
TRANSFORM_FILES = (
    *(f"{table}_transformed.csv" for table in TABLES),
    "visitor_reports_enriched.csv", "accommodation_reports_enriched.csv",
    "monthly_visitors.csv", "monthly_occupancy.csv", "dim_establishments.csv",
    "fact_visitor_reports.csv", "fact_accommodation_reports.csv",
    "transformation_quarantine.csv", "transformation_quarantine.sqlite", "handover.json",
)
DATABASES = (
    "pipeline/processed/vistabalayan_staging.sqlite",
    "pipeline/processed/fixture-staging-absent.sqlite",
)
REPORTING_TARGET = "pipeline/loaded/vistabalayan_reporting.sqlite"


def candidates(include_reporting_target: bool = False) -> list[Path]:
    paths: set[Path] = set()
    for table in TABLES:
        paths.add(ROOT / "pipeline/raw" / f"{table}.csv")
    for database in (*DATABASES, *((REPORTING_TARGET,) if include_reporting_target else ())):
        base = ROOT / database
        paths.update((base, Path(str(base) + "-wal"), Path(str(base) + "-shm"), Path(str(base) + "-journal")))
    for output in (ROOT / "pipeline/transformed", ROOT / "pipeline/transformed/failed-demo"):
        paths.update(output / name for name in TRANSFORM_FILES)
    for directory, patterns in (
        ("documentation/logs", ("csv_extraction_*.json", "extraction_run_*.json", "metadata_validation_*.json", "stage1-handover.md")),
        ("documentation/transformation/logs", ("transformation_TRN_*.json",)),
        ("pipeline/load_logs", ("LOAD_*.json",)),
    ):
        folder = ROOT / directory
        for pattern in patterns:
            paths.update(folder.glob(pattern))
    return sorted(path for path in paths if path.is_file() and not path.is_symlink())


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview/reset generated ETL demo outputs (never fixtures or .env)")
    parser.add_argument("--apply", action="store_true", help="Delete the listed files after review; default is preview only")
    parser.add_argument("--include-reporting-target", action="store_true",
                        help="Also include the published reporting SQLite database; back it up and stop the dashboard/scheduler first")
    args = parser.parse_args()
    files = candidates(include_reporting_target=args.include_reporting_target)
    if not files:
        print("No recognized generated demo files found.")
        return 0
    print("DELETE" if args.apply else "PREVIEW ONLY — no deletion")
    for path in files:
        print(path.relative_to(ROOT))
    if args.apply:
        for path in files:
            path.unlink()
        print("Removed listed generated files. Fixtures, .env, and tracked handovers were not touched.")
    else:
        print("Back up any run evidence you need and stop the dashboard before --apply. The published reporting target is protected unless --include-reporting-target is explicitly supplied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
