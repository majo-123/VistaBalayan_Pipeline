"""Batch CSV extraction for the VistaBalayan ETL pipeline."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from .database import DEFAULT_TABLES, SupabaseRestClient


# Structural extraction contract. Extraction validates structure only; it does not
# clean business values or perform transformation.
EXTRACTION_CONTRACT = {
    "establishments": {"primary_key": "id", "required_columns": ("id", "name", "type", "status")},
    "visitor_reports": {"primary_key": "id", "required_columns": ("id", "establishment_id", "report_date", "status")},
    "accommodation_reports": {"primary_key": "id", "required_columns": ("id", "establishment_id", "report_date", "status")},
    "room_occupancy_details": {"primary_key": "id", "required_columns": ("id", "accommodation_report_id")},
}


def increase_csv_field_limit() -> None:
    """Allow very large Supabase text/JSON/image fields in CSV operations."""

    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 10


increase_csv_field_limit()


class BatchClient(Protocol):
    config: Any

    def fetch_rows(
        self,
        table: str,
        offset: int = 0,
        limit: int | None = None,
        window_column: str | None = None,
        window_start: str | None = None,
        window_end: str | None = None,
    ) -> list[dict[str, Any]]:
        ...


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_identifier(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(name).strip())
    if not safe or safe[0].isdigit():
        safe = f"_{safe}"
    return safe.lower()


def normalize_rows(rows: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, str]]]:
    """Normalize row keys/values so CSV exports are consistent."""

    columns: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row.keys():
            column = normalize_identifier(key)
            if column not in seen:
                seen.add(column)
                columns.append(column)

    normalized_rows: list[dict[str, str]] = []
    for row in rows:
        normalized: dict[str, str] = {}
        for key, value in row.items():
            column = normalize_identifier(key)
            if value is None:
                normalized[column] = ""
            elif isinstance(value, (dict, list)):
                normalized[column] = json.dumps(value, ensure_ascii=False, sort_keys=True)
            else:
                normalized[column] = str(value)
        normalized_rows.append(normalized)
    return columns, normalized_rows


def write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def validate_extracted_rows(table: str, columns: list[str], rows: list[dict[str, str]], strict_uuid: bool = False) -> dict[str, Any]:
    """Validate structural extraction criteria before accepting a CSV handover.

    Required extraction fields have a zero-tolerance completeness rule: a row
    with a blank required value cannot be accepted as a complete handover.
    Optional source fields remain outside this structural gate and are handled
    by transformation rules.
    """
    contract = EXTRACTION_CONTRACT.get(table, {})
    required = tuple(contract.get("required_columns", ()))
    missing_columns = [column for column in required if column not in columns]
    missing_required_values = {
        column: sum(1 for row in rows if not str(row.get(column, "") or "").strip())
        for column in required
        if column in columns and any(not str(row.get(column, "") or "").strip() for row in rows)
    }
    primary_key = contract.get("primary_key")
    keys = [str(row.get(primary_key, "")).strip() for row in rows] if primary_key else []
    blank_keys = sum(1 for key in keys if not key)
    duplicates = len(keys) - len({key for key in keys if key})
    invalid_uuid_count = 0
    if strict_uuid:
        for key in keys:
            try:
                uuid.UUID(key)
            except (ValueError, AttributeError):
                invalid_uuid_count += 1
    issues: list[dict[str, Any]] = []
    if not rows:
        issues.append({"check": "empty_extract", "details": "No records were returned for the requested window", "severity": "WARNING"})
    if missing_columns:
        issues.append({"check": "required_columns", "details": missing_columns, "severity": "FAIL"})
    if blank_keys:
        issues.append({"check": "primary_key_presence", "details": blank_keys, "severity": "FAIL"})
    if missing_required_values:
        issues.append({"check": "required_value_completeness", "details": missing_required_values, "severity": "FAIL"})
    if duplicates:
        issues.append({"check": "primary_key_uniqueness", "details": duplicates, "severity": "FAIL"})
    if invalid_uuid_count:
        issues.append({"check": "primary_key_uuid_format", "details": invalid_uuid_count, "severity": "FAIL"})
    return {
        "required_columns": list(required),
        "missing_columns": missing_columns,
        "missing_required_values": missing_required_values,
        "primary_key": primary_key,
        "blank_primary_key_count": blank_keys,
        "duplicate_primary_key_count": duplicates,
        "invalid_uuid_count": invalid_uuid_count,
        "validation_result": "FAIL" if any(item["severity"] == "FAIL" for item in issues) else ("WARNING" if issues else "PASS"),
        "validation_issues": issues,
    }


def export_table_to_csv(
    client: BatchClient,
    table: str,
    output_dir: Path,
    batch_size: int | None = None,
    window_column: str | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    strict_uuid: bool = False,
) -> dict[str, Any]:
    """Extract one Supabase table in batches and save it as a CSV file."""

    started_at = utc_now()
    effective_batch_size = batch_size or int(getattr(client.config, "batch_size", 1000))
    offset = 0
    raw_rows: list[dict[str, Any]] = []
    batches = 0

    while True:
        try:
            batch = client.fetch_rows(
                table,
                offset=offset,
                limit=effective_batch_size,
                window_column=window_column,
                window_start=window_start,
                window_end=window_end,
            )
        except TypeError:
            # Preserve compatibility with small test clients and older adapters.
            batch = client.fetch_rows(table, offset=offset, limit=effective_batch_size)
        if not batch:
            break
        raw_rows.extend(batch)
        batches += 1
        if len(batch) < effective_batch_size:
            break
        offset += effective_batch_size

    columns, rows = normalize_rows(raw_rows)
    if not raw_rows and table in EXTRACTION_CONTRACT:
        # A genuinely empty source is a reviewable warning, not a fabricated
        # missing-schema failure: retain the known contract header in the CSV.
        columns = list(EXTRACTION_CONTRACT[table]["required_columns"])
    validation = validate_extracted_rows(table, columns, rows, strict_uuid=strict_uuid)
    output_path = output_dir / f"{table}.csv"
    write_csv(output_path, columns, rows)
    return {
        "table": table,
        "status": validation["validation_result"],
        "extraction_start_ts": started_at,
        "extraction_end_ts": utc_now(),
        "records_read": len(raw_rows),
        "output_csv": str(output_path),
        "output_sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        "records_extracted": len(rows),
        "records_rejected": validation["blank_primary_key_count"] + validation["duplicate_primary_key_count"],
        "columns": columns,
        "batches": batches,
        "extraction_window": {
            "column": window_column,
            "start": window_start,
            "end": window_end,
        },
        **validation,
    }


def export_all_tables(
    client: SupabaseRestClient,
    output_dir: Path = Path("pipeline/raw"),
    tables: tuple[str, ...] = DEFAULT_TABLES,
    batch_size: int | None = None,
    log_dir: Path = Path("documentation/logs"),
    window_column: str | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    strict_uuid: bool = False,
    window_starts: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Extract all Stage 1 source tables from Supabase into local CSV files."""

    log_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "run_started_at": utc_now(),
        "output_dir": str(output_dir),
        "tables": {},
        "issues": [],
    }
    for table in tables:
        try:
            table_window_start = (window_starts or {}).get(table, window_start)
            table_result = export_table_to_csv(
                client,
                table,
                output_dir,
                batch_size,
                window_column,
                table_window_start,
                window_end,
                strict_uuid,
            )
            result["tables"][table] = table_result
            if table_result["status"] != "PASS":
                result["issues"].extend(table_result.get("validation_issues", []))
        except Exception as exc:  # noqa: BLE001 - keep extracting other tables and log exact failure.
            result["tables"][table] = {
                "table": table,
                "status": "FAIL",
                "error_code": "EXTRACT_EXCEPTION",
                "error_message": str(exc),
                "extraction_start_ts": utc_now(),
                "extraction_end_ts": utc_now(),
                "records_read": 0,
                "records_extracted": 0,
                "records_rejected": 0,
            }
            result["issues"].append({"severity": "FAIL", "table": table, "details": str(exc)})

    result["run_finished_at"] = utc_now()
    has_failures = any(issue.get("severity") == "FAIL" for issue in result["issues"])
    result["overall_status"] = "FAIL" if has_failures else ("WARNING" if result["issues"] else "PASS")
    result["acceptance_decision"] = {"PASS": "APPROVED", "WARNING": "MANUAL_REVIEW", "FAIL": "REJECTED"}[result["overall_status"]]
    result["acceptance_owner"] = "Extraction pipeline; MANUAL_REVIEW requires an authorized data-quality reviewer"
    log_file = log_dir / f"csv_extraction_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    log_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
    result["log_path"] = str(log_file)
    return result
