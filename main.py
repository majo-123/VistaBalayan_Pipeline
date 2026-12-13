#!/usr/bin/env python3
"""Main entry point for the VistaBalayan ETL pipeline.

Stage 1 workflow:
1. Test the Supabase connection.
2. Extract the four source tables in batches and save CSV files.
3. Build the local SQLite staging database from those CSV files.
4. Validate record counts, columns, and relationships.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from pipeline.database import DEFAULT_TABLES, create_client
from pipeline.extract import export_all_tables
from pipeline.staging import run as build_sqlite
from pipeline.validate import validate_sqlite
from pipeline.transform import run as transform_stage
from pipeline.load import load as load_stage
from pipeline.extraction_state import load_watermark, save_watermark
from pipeline.source_schema import validate_source_contract
from pipeline.retention import apply_retention
from pipeline.console_report import read_back_target, render_pipeline_result, render_member_tests, run_member_tests


def command_test_connection(args: argparse.Namespace) -> dict:
    client = create_client(args.env)
    return client.test_connection(args.table)


def command_extract_csv(args: argparse.Namespace) -> dict:
    client = create_client(args.env)
    tables = tuple(args.tables) if args.tables else DEFAULT_TABLES
    window_starts = {}
    window_start = args.window_start
    if args.watermark_file and args.window_column:
        window_starts = {table: load_watermark(args.watermark_file, table, args.window_column) for table in tables}
        if not window_start:
            window_start = None
    result = export_all_tables(
        client=client,
        output_dir=args.output_dir,
        tables=tables,
        batch_size=args.batch_size,
        log_dir=args.log_dir,
        window_column=args.window_column,
        window_start=window_start,
        window_end=args.window_end,
        strict_uuid=args.strict_uuid,
        window_starts=window_starts,
    )
    if args.source_schema and args.source_constraints:
        contract = validate_source_contract(args.output_dir, args.source_schema, args.source_constraints)
        result["source_contract"] = contract
        if contract["status"] != "PASS":
            result["overall_status"] = "FAIL"
            result.setdefault("issues", []).extend(contract["issues"])
            result["acceptance_decision"] = "REJECTED"
    result["pipeline_run_id"] = "EXT_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if result["overall_status"] == "PASS" and args.watermark_file and args.window_column and args.window_end:
        for table in tables:
            save_watermark(args.watermark_file, table, args.window_column, args.window_end, result["pipeline_run_id"])
        result["watermark_state"] = str(args.watermark_file)
    # The persisted decision, not a staging-only CSV check, is the gate for
    # any later standalone command. Persist post-contract status and lineage.
    Path(result["log_path"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def command_build_sqlite(args: argparse.Namespace) -> dict:
    return build_sqlite(args.config, raw_dir=args.raw_dir, sqlite_output=args.sqlite_output,
                        log_dir=args.log_dir, extraction_log=args.extraction_log)


def command_validate(args: argparse.Namespace) -> dict:
    return validate_sqlite(args.config, sqlite_path=args.sqlite_output, log_dir=args.log_dir)


def command_transform(args: argparse.Namespace) -> dict:
    return transform_stage(
        sqlite_path=args.sqlite_output,
        raw_dir=args.raw_dir,
        output_dir=args.transform_output,
        log_dir=args.log_dir,
        run_id=args.run_id,
        parent_run_id=args.parent_run_id,
        stage1_results=args.stage1_results,
    )


def command_load(args: argparse.Namespace) -> dict:
    return load_stage(args.input_dir, args.handover, args.target, args.log_dir, args.run_id)


def command_validate_source_schema(args: argparse.Namespace) -> dict:
    return validate_source_contract(args.raw_dir, args.schema, args.constraints)


def command_retention(args: argparse.Namespace) -> dict:
    return apply_retention(root=args.root, retention_days=args.retention_days, apply=args.apply, archive_dir=args.archive_dir, policy_path=args.policy, operator=args.operator)


def command_all(args: argparse.Namespace) -> dict:
    def progress(stage: str, outcome: dict | None = None) -> None:
        if getattr(args, "detailed", False):
            if outcome is None:
                print(f"RUNNING: {stage}", flush=True)
            else:
                status = outcome.get("overall_status", outcome.get("status", "NOT REPORTED"))
                decision = outcome.get("acceptance_decision")
                print(f"COMPLETED: {stage} | status={status}" + (f" | decision={decision}" if decision else ""), flush=True)

    progress("Extraction")
    client = create_client(args.env)
    tables = tuple(args.tables) if args.tables else DEFAULT_TABLES
    extraction = export_all_tables(
        client=client,
        output_dir=args.raw_dir,
        tables=tables,
        batch_size=args.batch_size,
        log_dir=args.log_dir,
        window_column=args.window_column,
        window_start=args.window_start,
        window_end=args.window_end,
    )
    extraction["pipeline_run_id"] = "EXT_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if args.source_schema and args.source_constraints:
        contract = validate_source_contract(args.raw_dir, args.source_schema, args.source_constraints)
        extraction["source_contract"] = contract
        if contract["status"] != "PASS":
            extraction["overall_status"] = "FAIL"
            extraction.setdefault("issues", []).extend(contract["issues"])
            extraction["acceptance_decision"] = "REJECTED"
    Path(extraction["log_path"]).write_text(json.dumps(extraction, indent=2), encoding="utf-8")
    progress("Extraction", extraction)
    if extraction["acceptance_decision"] != "APPROVED":
        return {"overall_status": "FAIL", "stage": "extract_csv", "extraction": extraction}
    progress("Staging")
    sqlite_result = build_sqlite(args.config, raw_dir=args.raw_dir, sqlite_output=args.sqlite_output,
                                 log_dir=args.log_dir, extraction_log=Path(extraction["log_path"]))
    progress("Staging", sqlite_result)
    if sqlite_result["overall_status"] != "PASS":
        return {"overall_status": "FAIL", "stage": "build_sqlite", "extraction": extraction, "sqlite": sqlite_result}
    progress("Staging validation")
    validation = validate_sqlite(args.config, sqlite_path=args.sqlite_output, log_dir=args.log_dir)
    progress("Staging validation", validation)
    if validation["overall_status"] != "PASS":
        return {"overall_status": "FAIL", "stage": "validate", "extraction": extraction, "sqlite": sqlite_result, "validation": validation}
    handover = Path(sqlite_result["handover_path"])
    progress("Transformation")
    transformation = transform_stage(
        sqlite_path=args.sqlite_output,
        raw_dir=args.raw_dir,
        output_dir=args.transform_output,
        log_dir=args.log_dir,
        parent_run_id=extraction["pipeline_run_id"],
        stage1_results=handover,
    )
    progress("Transformation", transformation)
    if transformation.get("overall_status") != "PASS":
        return {"overall_status": "FAIL", "stage": "transform", "extraction": extraction, "sqlite": sqlite_result, "validation": validation, "transformation": transformation}
    progress("Loading")
    load_result = load_stage(args.transform_output, args.transform_output / "handover.json", args.load_target, args.load_log_dir)
    progress("Loading", load_result)
    return {
        "overall_status": "PASS" if load_result.get("status") == "SUCCESS" else "FAIL",
        "stage": "complete",
        "extraction": extraction,
        "sqlite": sqlite_result,
        "validation": validation,
        "transformation": transformation,
        "load": load_result,
    }


def add_common_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=Path("pipeline/pipeline_config.json"), type=Path)
    parser.add_argument("--raw-dir", default=Path("pipeline/raw"), type=Path)
    parser.add_argument("--sqlite-output", "--sqlite-path", dest="sqlite_output", default=Path("pipeline/processed/vistabalayan_staging.sqlite"), type=Path)
    parser.add_argument("--log-dir", default=Path("documentation/logs"), type=Path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VistaBalayan ETL pipeline")
    subparsers = parser.add_subparsers(dest="command", required=True)

    test_parser = subparsers.add_parser("test-connection", help="Test Supabase/PostgREST connection")
    test_parser.add_argument("--env", default=Path(".env"), type=Path)
    test_parser.add_argument("--table", default="establishments")
    test_parser.set_defaults(func=command_test_connection)

    extract_parser = subparsers.add_parser("extract-csv", help="Extract Supabase tables to pipeline/raw CSV files")
    extract_parser.add_argument("--env", default=Path(".env"), type=Path)
    extract_parser.add_argument("--output-dir", default=Path("pipeline/raw"), type=Path)
    extract_parser.add_argument("--log-dir", default=Path("documentation/logs"), type=Path)
    extract_parser.add_argument("--batch-size", type=int)
    extract_parser.add_argument("--window-column", help="Source date/timestamp column for incremental extraction")
    extract_parser.add_argument("--window-start", help="Inclusive extraction-window value")
    extract_parser.add_argument("--window-end", help="Exclusive extraction-window value")
    extract_parser.add_argument("--watermark-file", type=Path, help="JSON state file for the last successful window")
    extract_parser.add_argument("--strict-uuid", action="store_true", help="Reject non-UUID primary keys in the live source")
    extract_parser.add_argument("--source-schema", type=Path, help="Verified PostgreSQL schema CSV for post-extraction validation")
    extract_parser.add_argument("--source-constraints", type=Path, help="Verified PostgreSQL constraints CSV for post-extraction validation")
    extract_parser.add_argument("--tables", nargs="*")
    extract_parser.set_defaults(func=command_extract_csv)

    sqlite_parser = subparsers.add_parser("build-sqlite", help="Build SQLite staging DB from pipeline/raw CSV files")
    add_common_paths(sqlite_parser)
    sqlite_parser.add_argument("--extraction-log", required=True, type=Path,
                               help="Final APPROVED extract-csv JSON log for these CSV files")
    sqlite_parser.set_defaults(func=command_build_sqlite)

    validate_parser = subparsers.add_parser("validate", help="Validate SQLite metadata and relationships")
    add_common_paths(validate_parser)
    validate_parser.set_defaults(func=command_validate)

    transform_parser = subparsers.add_parser("transform", help="Transform the local Stage 1 handover")
    add_common_paths(transform_parser)
    transform_parser.add_argument("--transform-output", "--output-dir", dest="transform_output", default=Path("pipeline/transformed"), type=Path)
    transform_parser.add_argument("--run-id")
    transform_parser.add_argument("--parent-run-id", required=True, help="Actual Stage 1 extraction run ID")
    transform_parser.add_argument("--stage1-results", required=True, type=Path, help="Explicit Stage 1 handover path; protected documentation is never used implicitly")
    transform_parser.set_defaults(log_dir=Path("documentation/transformation/logs"), func=command_transform)

    load_parser = subparsers.add_parser("load", help="Load an approved transformed handover")
    load_parser.add_argument("--input-dir", default=Path("pipeline/transformed"), type=Path)
    load_parser.add_argument("--handover", default=Path("pipeline/transformed/handover.json"), type=Path)
    load_parser.add_argument("--target", default=Path("pipeline/loaded/vistabalayan_reporting.sqlite"), type=Path)
    load_parser.add_argument("--log-dir", default=Path("pipeline/load_logs"), type=Path)
    load_parser.add_argument("--run-id")
    load_parser.set_defaults(func=command_load)

    schema_parser = subparsers.add_parser("validate-source-schema", help="Validate extracted CSVs against the PostgreSQL schema snapshot")
    schema_parser.add_argument("--raw-dir", default=Path("pipeline/raw"), type=Path)
    schema_parser.add_argument("--schema", default=Path("documentation/source_schema.csv"), type=Path)
    schema_parser.add_argument("--constraints", default=Path("documentation/source_constraints.csv"), type=Path)
    schema_parser.set_defaults(func=command_validate_source_schema)

    retention_parser = subparsers.add_parser("retention", help="Preview or apply controlled retention cleanup")
    retention_parser.add_argument("--root", default=Path("."), type=Path)
    retention_parser.add_argument("--retention-days", type=int)
    retention_parser.add_argument("--policy", default=Path("documentation/load/retention-policy.json"), type=Path)
    retention_parser.add_argument("--archive-dir", type=Path)
    retention_parser.add_argument("--operator")
    retention_parser.add_argument("--apply", action="store_true", help="Archive and delete expired artifacts")
    retention_parser.set_defaults(func=command_retention)

    all_parser = subparsers.add_parser("all", help="Run extract/build/validate/transform/load pipeline")
    all_parser.add_argument("--env", default=Path(".env"), type=Path)
    all_parser.add_argument("--batch-size", type=int)
    all_parser.add_argument("--window-column", help="Source date/timestamp column for incremental extraction")
    all_parser.add_argument("--window-start", help="Inclusive extraction-window value")
    all_parser.add_argument("--window-end", help="Exclusive extraction-window value")
    all_parser.add_argument("--tables", nargs="*")
    all_parser.add_argument("--transform-output", default=Path("pipeline/transformed"), type=Path)
    all_parser.add_argument("--load-target", default=Path("pipeline/loaded/vistabalayan_reporting.sqlite"), type=Path)
    all_parser.add_argument("--load-log-dir", default=Path("pipeline/load_logs"), type=Path)
    all_parser.add_argument("--source-schema", type=Path)
    all_parser.add_argument("--source-constraints", type=Path)
    all_parser.add_argument("--detailed", action="store_true", help="Print sanitized stage-by-stage results instead of JSON")
    all_parser.add_argument("--run-tests", action="store_true", help="After a successful detailed run, execute the local three-member SQA suite")
    add_common_paths(all_parser)
    all_parser.set_defaults(func=command_all)

    tests_parser = subparsers.add_parser("unit-tests", help="Show per-case local SQA results without running ETL")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "unit-tests":
        tests = run_member_tests(Path(__file__).resolve().parent / "test")
        print(render_member_tests(tests))
        return 0 if tests["success"] else 1
    if args.command == "all" and args.run_tests and not args.detailed:
        parser.error("--run-tests requires --detailed so test results remain separate from JSON output")
    result = args.func(args)
    if args.command == "all" and args.detailed:
        readback = None
        if result.get("load", {}).get("status") == "SUCCESS":
            readback = read_back_target(args.load_target, result.get("transformation", {}).get("batch_id", ""), result["load"])
        print(render_pipeline_result(result, source_mode="LIVE SOURCE (configured .env)", target=args.load_target, readback=readback))
        if args.run_tests:
            if result.get("overall_status") == "PASS" and readback is not None and readback["status"] == "PASS":
                tests = run_member_tests(Path(__file__).resolve().parent / "test")
                print(render_member_tests(tests))
                if not tests["success"]:
                    return 1
            else:
                print("UNIT TESTS: NOT RUN (pipeline did not complete and pass target read-back).")
        if readback is not None and readback["status"] != "PASS":
            print("FINAL VERIFICATION STATUS: FAIL (loaded target did not reconcile).")
            return 1
        return 0 if result.get("overall_status") == "PASS" else 1
    print(json.dumps(result, indent=2))
    return 0 if result.get("overall_status", result.get("status")) in {"PASS", "SUCCESS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
