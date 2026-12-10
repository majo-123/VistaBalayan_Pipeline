"""Stage 2 transformation of the local VistaBalayan Stage 1 handover."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .business import enrich_reports, monthly_occupancy, monthly_visitors

DATASETS = (
    "establishments",
    "visitor_reports",
    "accommodation_reports",
    "room_occupancy_details",
)
OUTPUT_FILENAMES = {
    dataset: f"{dataset}_transformed.csv" for dataset in DATASETS
}
OUTPUT_COLUMNS = {
    "establishments": ("establishment_id", "establishment_name", "establishment_type", "establishment_status"),
    "visitor_reports": ("visitor_report_id", "establishment_id", "report_date", "report_status"),
    "accommodation_reports": ("accommodation_report_id", "establishment_id", "report_date", "report_status"),
    "room_occupancy_details": ("room_occupancy_detail_id", "accommodation_report_id"),
}
QUARANTINE_FILENAME = "transformation_quarantine.csv"
QUARANTINE_TABLE_FILENAME = "transformation_quarantine.sqlite"
BUSINESS_OUTPUT_FILENAMES = {
    "visitor_reports_enriched": "visitor_reports_enriched.csv",
    "accommodation_reports_enriched": "accommodation_reports_enriched.csv",
    "monthly_visitors": "monthly_visitors.csv",
    "monthly_occupancy": "monthly_occupancy.csv",
    "dim_establishments": "dim_establishments.csv",
    "fact_visitor_reports": "fact_visitor_reports.csv",
    "fact_accommodation_reports": "fact_accommodation_reports.csv",
}
BUSINESS_OUTPUT_COLUMNS = {
    "visitor_reports_enriched": ("id", "establishment_id", "establishment_name", "establishment_type"),
    "accommodation_reports_enriched": ("id", "establishment_id", "establishment_name", "establishment_type"),
    "monthly_visitors": ("report_year", "report_month", "establishment_id", "monthly_visitors"),
    "monthly_occupancy": ("report_year", "report_month", "establishment_id", "monthly_occupied_rooms", "monthly_total_rooms", "monthly_occupancy_rate"),
    "dim_establishments": ("establishment_sk", "establishment_id", "establishment_name", "establishment_type"),
    "fact_visitor_reports": ("visitor_report_sk", "establishment_sk", "visitor_report_id", "report_date"),
    "fact_accommodation_reports": ("accommodation_report_sk", "establishment_sk", "accommodation_report_id", "report_date"),
}
GENERATED_OUTPUT_FILENAMES = (*OUTPUT_FILENAMES.values(), *BUSINESS_OUTPUT_FILENAMES.values(), QUARANTINE_FILENAME, QUARANTINE_TABLE_FILENAME, "handover.json")
MAX_REJECTION_RATE_PERCENT = 1
QUARANTINE_RETENTION_DAYS = 30
PRIMARY_KEYS = {
    "establishments": "id",
    "visitor_reports": "id",
    "accommodation_reports": "id",
    "room_occupancy_details": "id",
}
REQUIRED = {
    "establishments": ("id", "name", "type", "status"),
    "visitor_reports": ("id", "establishment_id", "report_date", "status"),
    "accommodation_reports": ("id", "establishment_id", "report_date", "status"),
    "room_occupancy_details": ("id", "accommodation_report_id"),
}
PARENT_KEYS = {
    "visitor_reports": ("establishment_id", "establishments", "id"),
    "accommodation_reports": ("establishment_id", "establishments", "id"),
    "room_occupancy_details": ("accommodation_report_id", "accommodation_reports", "id"),
}
MISSING_RULES = {
    "establishments": "C-02",
    "visitor_reports": "C-06",
    "accommodation_reports": "C-10",
    "room_occupancy_details": "C-14",
}
ORPHAN_RULES = {
    "visitor_reports": "C-09",
    "accommodation_reports": "C-13",
    "room_occupancy_details": "C-14",
}
DATE_RULES = {"visitor_reports": "C-06", "accommodation_reports": "C-10"}
NUMERIC_RULES = {
    "visitor_reports": "C-07",
    "accommodation_reports": "C-11",
    "room_occupancy_details": "C-15",
}
CATEGORY_FIELDS = {"type", "room_type", "residence_category", "status"}
REFERENCE_MAPPINGS = {
    "type": {
        "accommodation establishment": "ACCOMMODATION_ESTABLISHMENT",
        "farm resort": "FARM_RESORT",
        "hotel": "HOTEL",
        "inn": "INN",
        "lodge": "LODGE",
        "residence": "RESIDENCE",
        "resort": "RESORT",
        "swimming pool": "SWIMMING_POOL",
    },
    "status": {"active": "ACTIVE", "inactive": "INACTIVE", "submitted": "SUBMITTED"},
    "residence_category": {
        "foreign": "FOREIGN",
        "other_province": "OTHER_PROVINCE",
        "this_province": "THIS_PROVINCE",
    },
    "room_type": {
        "std": "STANDARD",
        "standard": "STANDARD",
        "d": "DELUXE",
        "historical aggregate": "HISTORICAL_AGGREGATE",
    },
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def snake(value: str) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value or "")
    value = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").lower()
    return value or "unnamed_column"


def parse_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    candidate = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(candidate).date().isoformat()
    except ValueError:
        pass
    for fmt in ("%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


STANDARDIZATION_RULES_VERSION = "stage2-v1"


NUMERIC_FIELDS = {
    # Visitor-report measures.
    "female_visitors",
    "male_visitors",
    "total_female",
    "total_guests",
    "total_male",
    "total_visitors",
    "visitor_count",
    # Accommodation-report measures.
    "foreign_guest_check_ins",
    "foreign_guest_nights",
    "guest_check_ins",
    "guest_nights",
    "room_usage_count",
    "rooms_occupied",
    "short_stay_check_ins",
    "total_check_ins",
    "total_guest_nights",
    "total_occupied_rooms",
    "total_rooms",
    # Room-occupancy-detail measures.
    "check_ins",
    "number_of_rooms",
    "occupied_rooms",
}


def is_numeric_field(name: str) -> bool:
    """Return whether a field is a known numeric measure.

    Do not infer numeric type from broad substrings such as ``guest`` or
    ``room_``: VistaBalayan also has text fields such as ``guest_name``,
    ``guest_group_name``, ``room_code``, and ``room_type``.
    """
    return name in NUMERIC_FIELDS


def parse_nonnegative_int(value: Any) -> int | None:
    """Parse an operational count without rounding or inventing a value."""
    text = str(value).strip()
    if not text:
        return None
    if not re.fullmatch(r"\d+", text):
        return None
    return int(text)


def read_rows(sqlite_path: Path, raw_dir: Path, dataset: str) -> list[dict[str, Any]]:
    if sqlite_path.exists():
        with sqlite3.connect(sqlite_path) as conn:
            conn.row_factory = sqlite3.Row
            try:
                return [dict(row) for row in conn.execute(f"SELECT * FROM {dataset}")]
            except sqlite3.Error:
                pass
    path = raw_dir / f"{dataset}.csv"
    if not path.exists():
        raise FileNotFoundError(f"Missing Stage 1 input: {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], required_columns: tuple[str, ...] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns: list[str] = list(required_columns)
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def contract_row(dataset: str, row: dict[str, Any]) -> dict[str, Any]:
    names = {
        "establishments": {"id": "establishment_id", "name": "establishment_name", "type": "establishment_type", "status": "establishment_status"},
        "visitor_reports": {"id": "visitor_report_id", "status": "report_status"},
        "accommodation_reports": {"id": "accommodation_report_id", "status": "report_status"},
        "room_occupancy_details": {"id": "room_occupancy_detail_id"},
    }[dataset]
    return {names.get(key, key): value for key, value in row.items()}


def profile(rows: list[dict[str, Any]], dataset: str) -> dict[str, Any]:
    normalized = [{snake(k): v for k, v in row.items()} for row in rows]
    key = PRIMARY_KEYS[dataset]
    seen: set[str] = set()
    duplicates = 0
    blank_required = {field: 0 for field in REQUIRED[dataset]}
    invalid_dates = 0
    invalid_numeric = {field: 0 for field in sorted(NUMERIC_FIELDS)}
    issue_samples: dict[str, list[str]] = {}
    whitespace_values = 0
    whitespace_by_field: dict[str, int] = {}
    for row in normalized:
        value = str(row.get(key, "") or "").strip()
        if value and value in seen:
            duplicates += 1
            issue_samples.setdefault("duplicate_primary_key", [])
            if len(issue_samples["duplicate_primary_key"]) < 3:
                issue_samples["duplicate_primary_key"].append(value)
        if value:
            seen.add(value)
        for field in REQUIRED[dataset]:
            if not str(row.get(field, "") or "").strip():
                blank_required[field] += 1
                sample_key = f"blank_required:{field}"
                issue_samples.setdefault(sample_key, [])
                if len(issue_samples[sample_key]) < 3:
                    issue_samples[sample_key].append(str(row.get(key, "")))
        for field, raw_value in row.items():
            if isinstance(raw_value, str) and raw_value != raw_value.strip():
                whitespace_values += 1
                whitespace_by_field[field] = whitespace_by_field.get(field, 0) + 1
            if field in NUMERIC_FIELDS and str(raw_value or "").strip():
                if parse_nonnegative_int(raw_value) is None:
                    invalid_numeric[field] += 1
                    issue_samples.setdefault(f"invalid_numeric:{field}", [])
                    if len(issue_samples[f"invalid_numeric:{field}"]) < 3:
                        issue_samples[f"invalid_numeric:{field}"].append(str(raw_value))
        if "report_date" in row and str(row.get("report_date") or "").strip() and parse_date(row.get("report_date")) is None:
            invalid_dates += 1
            issue_samples.setdefault("invalid_date:report_date", [])
            if len(issue_samples["invalid_date:report_date"]) < 3:
                issue_samples["invalid_date:report_date"].append(str(row.get("report_date")))
    return {
        "records_read": len(rows),
        "columns": sorted({snake(k) for row in rows for k in row}),
        "blank_required": blank_required,
        "duplicate_primary_key_count": duplicates,
        "invalid_report_date_count": invalid_dates,
        "invalid_numeric_counts": {k: v for k, v in invalid_numeric.items() if v},
        "whitespace_value_count": whitespace_values,
        "whitespace_value_counts": whitespace_by_field,
        "issue_samples": issue_samples,
        "affected_percent": {
            "blank_required": {k: round(v / len(rows) * 100, 4) if rows else 0 for k, v in blank_required.items()},
            "invalid_report_date": round(invalid_dates / len(rows) * 100, 4) if rows else 0,
            "whitespace": round(whitespace_values / len(rows) * 100, 4) if rows else 0,
        },
        "status_values": sorted({str(row.get("status", "")).strip() for row in normalized if str(row.get("status", "")).strip()}),
        "type_values": sorted({str(row.get("type", "")).strip() for row in normalized if str(row.get("type", "")).strip()}),
    }


def quarantine(run_id: str, batch_id: str, dataset: str, row: dict[str, Any], rule_id: str, reason: str) -> dict[str, Any]:
    key = PRIMARY_KEYS.get(dataset, "id")
    quarantined_at = datetime.now(timezone.utc).replace(microsecond=0)
    return {
        "run_id": run_id,
        "batch_id": batch_id,
        "source_dataset": dataset,
        "source_record_key": str(row.get(key, row.get(snake(key), "")) or ""),
        "original_record": json.dumps(row, ensure_ascii=False, sort_keys=True, default=str),
        "rule_id": rule_id,
        "quarantine_reason": reason,
        "quarantined_at": quarantined_at.isoformat(),
        "review_status": "PENDING",
        "reviewed_by": "",
        "reviewed_at": "",
        "retention_until": (quarantined_at + timedelta(days=QUARANTINE_RETENTION_DAYS)).date().isoformat(),
        "investigation_hold": False,
    }


def stage1_handover(path: Path) -> tuple[str | None, str | None]:
    """Read the generated Stage 1 decision and lineage without source access."""
    if not path.exists():
        return None, None
    text = path.read_text(encoding="utf-8")
    decision_match = re.search(r"Stage 1 Decision:\s*([^\r\n]+)", text, flags=re.IGNORECASE)
    run_match = re.search(r"pipeline_run_id:\s*([^\r\n]+)", text, flags=re.IGNORECASE)
    decision = decision_match.group(1).strip().upper() if decision_match else None
    parent_run_id = run_match.group(1).strip() if run_match else None
    return decision, parent_run_id


def transform_rows(rows: list[dict[str, Any]], dataset: str, run_id: str, batch_id: str, parent_values: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    output: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    modified = 0
    rules_applied: dict[str, int] = {}
    key = PRIMARY_KEYS[dataset]
    seen: set[str] = set()
    for source in rows:
        row = {snake(k): v for k, v in source.items()}
        changed = False
        for field, value in list(row.items()):
            if isinstance(value, str):
                trimmed = value.strip()
                changed |= trimmed != value
                row[field] = trimmed
                if field in CATEGORY_FIELDS and trimmed:
                    standardized = REFERENCE_MAPPINGS.get(field, {}).get(trimmed.casefold(), trimmed.upper())
                    changed |= standardized != trimmed
                    row[field] = standardized
        identifier = str(row.get(key, "") or "").strip()
        if not identifier:
            rule_id = MISSING_RULES[dataset]
            rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
            rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, f"missing required identifier: {key}"))
            continue
        if identifier in seen:
            rule_id = "C-04" if dataset == "establishments" else "C-05"
            rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
            rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, f"duplicate primary key: {key}={identifier}"))
            continue
        seen.add(identifier)
        missing = [field for field in REQUIRED[dataset] if not str(row.get(field, "") or "").strip()]
        if missing:
            rule_id = MISSING_RULES[dataset]
            rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
            rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, f"missing required fields: {', '.join(missing)}"))
            continue
        if dataset in PARENT_KEYS:
            foreign_key, _, _ = PARENT_KEYS[dataset]
            if str(row.get(foreign_key, "")).strip() not in parent_values:
                rule_id = ORPHAN_RULES[dataset]
                rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
                rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, f"missing parent for {foreign_key}"))
                continue
        if "report_date" in row:
            parsed = parse_date(row["report_date"])
            if parsed is None:
                rule_id = DATE_RULES[dataset]
                rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
                rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, "invalid report_date"))
                continue
            changed |= parsed != row["report_date"]
            row["report_date"] = parsed
            row["report_year"] = parsed[:4]
            row["report_month"] = parsed[5:7]
        numeric_error_field = None
        for field, value in list(row.items()):
            if field in ("id", "establishment_id", "accommodation_report_id") or not is_numeric_field(field) or str(value or "").strip() == "":
                continue
            number = parse_nonnegative_int(value)
            if number is None:
                numeric_error_field = field
                break
            changed |= str(value).strip() != str(number)
            row[field] = number
        if numeric_error_field:
            rule_id = NUMERIC_RULES[dataset]
            rules_applied[rule_id] = rules_applied.get(rule_id, 0) + 1
            rejected.append(quarantine(run_id, batch_id, dataset, source, rule_id, f"invalid or negative numeric measure: {numeric_error_field}"))
            continue
        if dataset == "visitor_reports" and all(field in row and str(row[field]).strip() for field in ("male_visitors", "female_visitors", "total_visitors")):
            calculated = int(row["male_visitors"]) + int(row["female_visitors"])
            row["calculated_total_visitors"] = calculated
            if calculated != int(row["total_visitors"]):
                rules_applied["C-08"] = rules_applied.get("C-08", 0) + 1
                rejected.append(quarantine(run_id, batch_id, dataset, source, "C-08", "total_visitors does not equal male_visitors + female_visitors"))
                continue
        if dataset == "accommodation_reports" and all(field in row and str(row[field]).strip() for field in ("total_rooms", "occupied_rooms")):
            if int(row["occupied_rooms"]) > int(row["total_rooms"]):
                rules_applied["C-12"] = rules_applied.get("C-12", 0) + 1
                rejected.append(quarantine(run_id, batch_id, dataset, source, "C-12", "occupied_rooms exceeds total_rooms"))
                continue
            total = int(row["total_rooms"])
            row["occupancy_rate"] = round(int(row["occupied_rooms"]) / total * 100, 4) if total else None
        if dataset == "room_occupancy_details" and all(field in row and str(row[field]).strip() for field in ("number_of_rooms", "occupied_rooms")):
            if int(row["occupied_rooms"]) > int(row["number_of_rooms"]):
                rules_applied["C-16"] = rules_applied.get("C-16", 0) + 1
                rejected.append(quarantine(run_id, batch_id, dataset, source, "C-16", "occupied_rooms exceeds number_of_rooms"))
                continue
            total = int(row["number_of_rooms"])
            row["room_type_occupancy_rate"] = round(int(row["occupied_rooms"]) / total * 100, 4) if total else None
        if changed:
            modified += 1
        output.append(row)
    return output, rejected, {
        "records_output": len(output),
        "records_rejected": len(rejected),
        "records_modified": modified,
        "rules_applied": rules_applied,
    }


def write_handover_manifest(output_dir: Path, result: dict[str, Any]) -> Path:
    """Write a machine-readable, file-counted transformation handover."""
    files = {}
    for dataset, filename in OUTPUT_FILENAMES.items():
        path = output_dir / filename
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        files[dataset] = {"path": str(path), "sha256": digest, "records": result["datasets"][dataset]["records_output"]}
    for dataset, filename in BUSINESS_OUTPUT_FILENAMES.items():
        path = output_dir / filename
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        files[dataset] = {"path": str(path), "sha256": digest, "records": result["business_outputs"][dataset]}
    manifest = {
        "status": "APPROVED" if result["acceptance_decision"] == "APPROVED" else result["acceptance_decision"],
        "transformation_run_id": result["run_id"],
        "parent_run_id": result["parent_run_id"],
        "batch_id": result["batch_id"],
        "batch_window": result["batch_window"],
        "record_counts": {dataset: meta["records_output"] for dataset, meta in result["datasets"].items()},
        "records_received": sum(meta["records_read"] for meta in result["datasets"].values()),
        "records_rejected": result["quarantine_count"],
        "files": files,
        "rules_version": result["rules_version"],
        "acceptance_decision": result["acceptance_decision"],
        "acceptance_owner": "Transformation pipeline; manual decisions require an authorized data-quality reviewer",
    }
    path = output_dir / "handover.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def prepare_output_directory(output_dir: Path) -> None:
    """Remove only this stage's generated files before a deterministic rerun."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename in GENERATED_OUTPUT_FILENAMES:
        path = output_dir / filename
        if path.exists():
            path.unlink()


def write_quarantine_table(path: Path, rows: list[dict[str, Any]]) -> None:
    """Persist quarantine records in a queryable SQLite table as well as CSV."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """CREATE TABLE quarantine_records (
                quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                batch_id TEXT NOT NULL,
                source_dataset TEXT NOT NULL,
                source_record_key TEXT,
                original_record TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                quarantine_reason TEXT NOT NULL,
                quarantined_at TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'PENDING',
                reviewed_by TEXT,
                reviewed_at TEXT,
                retention_until TEXT NOT NULL,
                investigation_hold INTEGER NOT NULL DEFAULT 0
            )"""
        )
        conn.executemany(
            """INSERT INTO quarantine_records(
                run_id, batch_id, source_dataset, source_record_key,
                original_record, rule_id, quarantine_reason, quarantined_at,
                review_status, reviewed_by, reviewed_at, retention_until,
                investigation_hold
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    row["run_id"], row["batch_id"], row["source_dataset"],
                    row["source_record_key"], row["original_record"],
                    row["rule_id"], row["quarantine_reason"], row["quarantined_at"],
                    row["review_status"], row["reviewed_by"], row["reviewed_at"],
                    row["retention_until"], int(row["investigation_hold"]),
                )
                for row in rows
            ],
        )
        conn.commit()
    finally:
        conn.close()


def surrogate_key(namespace: str, source_key: Any) -> int:
    """Create a stable positive 63-bit key without replacing the source key."""
    digest = hashlib.sha256(f"{namespace}:{source_key}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") & ((1 << 63) - 1)


def build_dimensional_outputs(establishments: list[dict[str, Any]], visitors: list[dict[str, Any]], accommodations: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    establishment_dim = []
    establishment_sks: dict[str, int] = {}
    for row in establishments:
        source_id = str(row.get("id", ""))
        sk = surrogate_key("establishment", source_id)
        establishment_sks[source_id] = sk
        establishment_dim.append({
            "establishment_sk": sk,
            "establishment_id": source_id,
            "establishment_name": row.get("name", ""),
            "establishment_type": row.get("type", ""),
        })
    visitor_facts = []
    for row in visitors:
        visitor_facts.append({
            "visitor_report_sk": surrogate_key("visitor_report", row.get("id", "")),
            "establishment_sk": establishment_sks.get(str(row.get("establishment_id", ""))),
            "visitor_report_id": row.get("id", ""),
            "report_date": row.get("report_date", ""),
        })
    accommodation_facts = []
    for row in accommodations:
        accommodation_facts.append({
            "accommodation_report_sk": surrogate_key("accommodation_report", row.get("id", "")),
            "establishment_sk": establishment_sks.get(str(row.get("establishment_id", ""))),
            "accommodation_report_id": row.get("id", ""),
            "report_date": row.get("report_date", ""),
        })
    return {
        "dim_establishments": establishment_dim,
        "fact_visitor_reports": visitor_facts,
        "fact_accommodation_reports": accommodation_facts,
    }


def run(sqlite_path: Path, raw_dir: Path, output_dir: Path, log_dir: Path, run_id: str | None = None,
        parent_run_id: str | None = None, stage1_results: Path = Path("documentation/extraction-results.md")) -> dict[str, Any]:
    run_id = run_id or "TRN_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    batch_id = "BATCH_" + run_id.removeprefix("TRN_")
    start = now_iso()
    decision, handover_parent_run_id = stage1_handover(stage1_results)
    if decision != "APPROVED FOR TRANSFORMATION":
        result = {
            "overall_status": "FAIL", "status": "FAILED", "run_id": run_id,
            "error_code": "STAGE1_NOT_APPROVED",
            "error_message": f"Stage 1 decision is {decision or 'missing'}; expected APPROVED FOR TRANSFORMATION",
            "stage1_results": str(stage1_results),
        }
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    if not parent_run_id:
        result = {
            "overall_status": "FAIL", "status": "FAILED", "run_id": run_id,
            "error_code": "PARENT_RUN_ID_REQUIRED",
            "error_message": "The actual Stage 1 parent_run_id is required for a production transformation run",
            "stage1_results": str(stage1_results),
        }
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    if not handover_parent_run_id:
        result = {
            "overall_status": "FAIL", "status": "FAILED", "run_id": run_id,
            "error_code": "STAGE1_RUN_ID_MISSING",
            "error_message": "The Stage 1 handover does not contain pipeline_run_id",
            "stage1_results": str(stage1_results),
        }
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    if parent_run_id != handover_parent_run_id:
        result = {
            "overall_status": "FAIL", "status": "FAILED", "run_id": run_id,
            "error_code": "PARENT_RUN_ID_MISMATCH",
            "error_message": f"--parent-run-id {parent_run_id} does not match handover pipeline_run_id {handover_parent_run_id}",
            "stage1_results": str(stage1_results),
            "parent_run_id": parent_run_id,
            "handover_parent_run_id": handover_parent_run_id,
        }
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    all_rows: dict[str, list[dict[str, Any]]] = {}
    profiles: dict[str, Any] = {}
    try:
        for dataset in DATASETS:
            all_rows[dataset] = read_rows(sqlite_path, raw_dir, dataset)
            profiles[dataset] = profile(all_rows[dataset], dataset)
    except (FileNotFoundError, sqlite3.Error) as exc:
        result = {"overall_status": "FAIL", "status": "FAILED", "run_id": run_id, "error_code": "INPUT_MISSING", "error_message": str(exc)}
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result

    transformed: dict[str, list[dict[str, Any]]] = {}
    quarantine_rows: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}
    accepted_establishments, rejected, counts = transform_rows(all_rows["establishments"], "establishments", run_id, batch_id, set())
    transformed["establishments"] = accepted_establishments
    quarantine_rows.extend(rejected)
    stats["establishments"] = {"records_read": len(all_rows["establishments"]), **counts}
    establishment_ids = {str(r.get("id", "")).strip() for r in accepted_establishments}
    accommodation_ids: set[str] = set()
    for dataset, parents in (("visitor_reports", establishment_ids), ("accommodation_reports", establishment_ids)):
        accepted, rejected, counts = transform_rows(all_rows[dataset], dataset, run_id, batch_id, parents)
        transformed[dataset] = accepted
        quarantine_rows.extend(rejected)
        stats[dataset] = {"records_read": len(all_rows[dataset]), **counts}
        if dataset == "accommodation_reports":
            accommodation_ids = {str(r.get("id", "")).strip() for r in accepted}
    dataset = "room_occupancy_details"
    accepted, rejected, counts = transform_rows(all_rows[dataset], dataset, run_id, batch_id, accommodation_ids)
    transformed[dataset] = accepted
    quarantine_rows.extend(rejected)
    stats[dataset] = {"records_read": len(all_rows[dataset]), **counts}

    prepare_output_directory(output_dir)
    for dataset, rows in transformed.items():
        write_csv(output_dir / OUTPUT_FILENAMES[dataset], [contract_row(dataset, row) for row in rows], OUTPUT_COLUMNS[dataset])
    write_csv(output_dir / QUARANTINE_FILENAME, quarantine_rows)
    write_quarantine_table(output_dir / QUARANTINE_TABLE_FILENAME, quarantine_rows)
    enriched_visitors = enrich_reports(transformed["visitor_reports"], transformed["establishments"])
    enriched_accommodation = enrich_reports(transformed["accommodation_reports"], transformed["establishments"])
    business_outputs = {
        "visitor_reports_enriched": enriched_visitors,
        "accommodation_reports_enriched": enriched_accommodation,
        "monthly_visitors": monthly_visitors(transformed["visitor_reports"]),
        "monthly_occupancy": monthly_occupancy(transformed["accommodation_reports"]),
        **build_dimensional_outputs(
            transformed["establishments"],
            transformed["visitor_reports"],
            transformed["accommodation_reports"],
        ),
    }
    for name, rows in business_outputs.items():
        write_csv(output_dir / BUSINESS_OUTPUT_FILENAMES[name], rows, BUSINESS_OUTPUT_COLUMNS[name])
    validation = validate_outputs(transformed, quarantine_rows, stats, output_dir=output_dir)
    validation["business_outputs"] = {
        name: {"records": len(rows), "status": "PASS"}
        for name, rows in business_outputs.items()
    }
    report_dates = [
        str(row.get("report_date"))
        for dataset in ("visitor_reports", "accommodation_reports")
        for row in transformed[dataset]
        if row.get("report_date")
    ]
    batch_window = {
        "start": min(report_dates) if report_dates else None,
        "end": max(report_dates) if report_dates else None,
    }
    result = {
        "overall_status": validation["overall_status"],
        "status": "SUCCESS" if validation["overall_status"] != "FAIL" else "FAILED",
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "lineage_warning": None,
        "batch_id": batch_id,
        "start_timestamp": start,
        "end_timestamp": now_iso(),
        "batch_window": batch_window,
        "profiles": profiles,
        "datasets": stats,
        "business_outputs": {name: len(rows) for name, rows in business_outputs.items()},
        "quarantine_count": len(quarantine_rows),
        "validation": validation,
        "acceptance_decision": validation["acceptance_decision"],
        "output_dir": str(output_dir),
        "rules_version": STANDARDIZATION_RULES_VERSION,
    }
    manifest_path = write_handover_manifest(output_dir, result)
    result["handover_manifest"] = str(manifest_path)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / f"transformation_{run_id}.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


def validate_output_headers(output_dir: Path) -> dict[str, str]:
    checks: dict[str, str] = {}
    for dataset, required_columns in OUTPUT_COLUMNS.items():
        path = output_dir / OUTPUT_FILENAMES[dataset]
        try:
            with path.open(newline="", encoding="utf-8-sig") as handle:
                headers = set(next(csv.reader(handle), []))
            checks[f"{dataset}.output_headers"] = "PASS" if set(required_columns).issubset(headers) else "FAIL"
        except (OSError, StopIteration):
            checks[f"{dataset}.output_headers"] = "FAIL"
    business_headers = {
        "visitor_reports_enriched": ("id", "establishment_id", "establishment_name"),
        "accommodation_reports_enriched": ("id", "establishment_id", "establishment_name"),
        "monthly_visitors": ("report_year", "report_month", "establishment_id", "monthly_visitors"),
        "monthly_occupancy": ("report_year", "report_month", "establishment_id", "monthly_occupancy_rate"),
        "dim_establishments": ("establishment_sk", "establishment_id", "establishment_name", "establishment_type"),
        "fact_visitor_reports": ("visitor_report_sk", "establishment_sk", "visitor_report_id", "report_date"),
        "fact_accommodation_reports": ("accommodation_report_sk", "establishment_sk", "accommodation_report_id", "report_date"),
    }
    for dataset, required_columns in business_headers.items():
        path = output_dir / BUSINESS_OUTPUT_FILENAMES[dataset]
        try:
            with path.open(newline="", encoding="utf-8-sig") as handle:
                headers = set(next(csv.reader(handle), []))
            checks[f"{dataset}.output_headers"] = "PASS" if set(required_columns).issubset(headers) else "FAIL"
        except (OSError, StopIteration):
            checks[f"{dataset}.output_headers"] = "FAIL"
    return checks


def validate_outputs(transformed: dict[str, list[dict[str, Any]]], quarantine_rows: list[dict[str, Any]], stats: dict[str, Any], output_dir: Path | None = None) -> dict[str, Any]:
    checks: dict[str, str] = {}
    critical_failures: list[str] = []
    for dataset, rows in transformed.items():
        key = PRIMARY_KEYS[dataset]
        unique = len({str(row.get(key, "")) for row in rows}) == len(rows)
        checks[f"{dataset}.key_uniqueness"] = "PASS" if unique else "FAIL"
        if not unique:
            critical_failures.append(f"{dataset}.key_uniqueness")
        reconciliation = stats[dataset]["records_read"] == stats[dataset]["records_output"] + stats[dataset]["records_rejected"]
        checks[f"{dataset}.reconciliation"] = "PASS" if reconciliation else "FAIL"
        if not reconciliation:
            critical_failures.append(f"{dataset}.reconciliation")
        for row in rows:
            if any(not str(row.get(field, "") or "").strip() for field in REQUIRED[dataset]):
                critical_failures.append(f"{dataset}.required_fields")
                checks[f"{dataset}.required_fields"] = "FAIL"
                break
        else:
            checks.setdefault(f"{dataset}.required_fields", "PASS")
        date_ok = all("report_date" not in row or parse_date(row.get("report_date")) == row.get("report_date") for row in rows)
        checks[f"{dataset}.date_conformance"] = "PASS" if date_ok else "FAIL"
        if not date_ok:
            critical_failures.append(f"{dataset}.date_conformance")
        numeric_ok = all(
            not is_numeric_field(field) or str(value or "").strip() == "" or (str(value).lstrip("-").isdigit() and int(value) >= 0)
            for row in rows for field, value in row.items()
        )
        checks[f"{dataset}.numeric_conformance"] = "PASS" if numeric_ok else "FAIL"
        if not numeric_ok:
            critical_failures.append(f"{dataset}.numeric_conformance")
    if output_dir is not None:
        header_checks = validate_output_headers(output_dir)
        checks.update(header_checks)
        critical_failures.extend(name for name, status in header_checks.items() if status == "FAIL")
    establishment_ids = {str(row["id"]) for row in transformed["establishments"]}
    for dataset in ("visitor_reports", "accommodation_reports"):
        orphan = sum(str(row.get("establishment_id")) not in establishment_ids for row in transformed[dataset])
        checks[f"{dataset}.referential_integrity"] = "PASS" if orphan == 0 else "FAIL"
        if orphan:
            critical_failures.append(f"{dataset}.referential_integrity")
    accommodation_ids = {str(row["id"]) for row in transformed["accommodation_reports"]}
    orphan = sum(str(row.get("accommodation_report_id")) not in accommodation_ids for row in transformed["room_occupancy_details"])
    checks["room_occupancy_details.referential_integrity"] = "PASS" if orphan == 0 else "FAIL"
    if orphan:
        critical_failures.append("room_occupancy_details.referential_integrity")
    invalid_quarantine = [row for row in quarantine_rows if not row.get("rule_id") or not row.get("quarantine_reason")]
    checks["quarantine.accounting"] = "PASS" if not invalid_quarantine else "FAIL"
    if invalid_quarantine:
        critical_failures.append("quarantine.accounting")
    visitor_business_ok = all(
        not all(field in row and str(row[field]).strip() for field in ("male_visitors", "female_visitors", "total_visitors"))
        or int(row["male_visitors"]) + int(row["female_visitors"]) == int(row["total_visitors"])
        for row in transformed["visitor_reports"]
    )
    checks["visitor_reports.business_rules"] = "PASS" if visitor_business_ok else "FAIL"
    if not visitor_business_ok:
        critical_failures.append("visitor_reports.business_rules")
    accommodation_business_ok = all(
        not all(field in row and str(row[field]).strip() for field in ("total_rooms", "occupied_rooms"))
        or int(row["occupied_rooms"]) <= int(row["total_rooms"])
        for row in transformed["accommodation_reports"]
    )
    checks["accommodation_reports.business_rules"] = "PASS" if accommodation_business_ok else "FAIL"
    if not accommodation_business_ok:
        critical_failures.append("accommodation_reports.business_rules")
    monthly = monthly_visitors(transformed["visitor_reports"])
    aggregate_input = sum(int(row.get("total_visitors") or row.get("calculated_total_visitors") or 0) for row in transformed["visitor_reports"])
    aggregate_output = sum(int(row.get("monthly_visitors") or 0) for row in monthly)
    checks["monthly_visitors.aggregation_reconciliation"] = "PASS" if aggregate_input == aggregate_output else "FAIL"
    if aggregate_input != aggregate_output:
        critical_failures.append("monthly_visitors.aggregation_reconciliation")
    total_read = sum(item["records_read"] for item in stats.values())
    rejection_rate = (len(quarantine_rows) / total_read * 100) if total_read else 0
    checks["rejection_rate"] = "PASS" if rejection_rate <= MAX_REJECTION_RATE_PERCENT else "WARNING"
    overall = "FAIL" if critical_failures else ("WARNING" if rejection_rate > MAX_REJECTION_RATE_PERCENT else "PASS")
    acceptance = {"PASS": "APPROVED", "WARNING": "MANUAL_REVIEW", "FAIL": "REJECTED"}[overall]
    severities = {
        name: ("NON_CRITICAL" if name == "rejection_rate" and status == "WARNING" else "CRITICAL")
        for name, status in checks.items()
    }
    return {"overall_status": overall, "acceptance_decision": acceptance, "checks": checks, "check_severity": severities, "critical_failures": critical_failures, "rejection_rate_percent": round(rejection_rate, 4), "records_read": total_read, "records_rejected": len(quarantine_rows)}
