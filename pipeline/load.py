"""Stage 3 batch loader for approved transformed CSV handovers.

The implementation uses SQLite so the pipeline is runnable in a local lab and in CI.
A production PostgreSQL adapter can use the same validation and audit contract later.
The loader never reads the source database; it consumes only the approved handover.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TABLES = (
    ("establishments", "establishments_transformed.csv", "establishment_id", None),
    ("visitor_reports", "visitor_reports_transformed.csv", "visitor_report_id", "establishment_id"),
    ("accommodation_reports", "accommodation_reports_transformed.csv", "accommodation_report_id", "establishment_id"),
    ("room_occupancy_details", "room_occupancy_details_transformed.csv", "room_occupancy_detail_id", "accommodation_report_id"),
)

LOAD_COLUMNS = {
    "establishments": ["establishment_id", "establishment_name", "establishment_type", "establishment_status"],
    "visitor_reports": ["visitor_report_id", "establishment_id", "report_date", "report_status", "male_visitors", "female_visitors", "total_visitors"],
    "accommodation_reports": ["accommodation_report_id", "establishment_id", "report_date", "report_status", "total_rooms", "occupied_rooms", "guest_check_ins", "guest_nights", "foreign_guest_check_ins", "foreign_guest_nights"],
    "room_occupancy_details": ["room_occupancy_detail_id", "accommodation_report_id", "number_of_rooms", "occupied_rooms", "check_ins", "guest_nights"],
}


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_handover(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    required = ("status", "transformation_run_id", "batch_id", "record_counts")
    missing = [key for key in required if not data.get(key)]
    if missing:
        raise ValueError(f"handover missing required fields: {', '.join(missing)}")
    if str(data["status"]).upper() != "APPROVED":
        raise ValueError(f"handover status is {data['status']}; expected APPROVED")
    return data


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"missing CSV header: {path}")
        return list(reader.fieldnames), [dict(row) for row in reader]


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS load_log (
      run_id TEXT PRIMARY KEY, transformation_run_id TEXT NOT NULL, batch_id TEXT NOT NULL UNIQUE,
      batch_window TEXT, status TEXT NOT NULL, pre_load_result TEXT, post_load_result TEXT,
      records_received INTEGER NOT NULL DEFAULT 0, records_inserted INTEGER NOT NULL DEFAULT 0,
      records_updated INTEGER NOT NULL DEFAULT 0, records_rejected INTEGER NOT NULL DEFAULT 0,
      load_start_ts TEXT NOT NULL, load_end_ts TEXT, load_duration_sec REAL,
      load_code_version TEXT NOT NULL, error_code TEXT, error_message TEXT, validation_json TEXT
    );
    CREATE TABLE IF NOT EXISTS rejected_records (
      rejection_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, batch_id TEXT NOT NULL,
      table_name TEXT NOT NULL, source_record_id TEXT, reason TEXT NOT NULL, rejected_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS performance_summary (
      run_id TEXT NOT NULL, batch_id TEXT NOT NULL, metric TEXT NOT NULL, period TEXT NOT NULL,
      value REAL NOT NULL, calculated_at TEXT NOT NULL, PRIMARY KEY(batch_id, metric)
    );
    """)
    definitions = {
      "establishments": "establishment_id TEXT PRIMARY KEY, establishment_name TEXT, establishment_type TEXT, establishment_status TEXT, batch_id TEXT NOT NULL",
      "visitor_reports": "visitor_report_id TEXT PRIMARY KEY, establishment_id TEXT, report_date TEXT, report_status TEXT, male_visitors INTEGER, female_visitors INTEGER, total_visitors INTEGER, batch_id TEXT NOT NULL",
      "accommodation_reports": "accommodation_report_id TEXT PRIMARY KEY, establishment_id TEXT, report_date TEXT, report_status TEXT, total_rooms INTEGER, occupied_rooms INTEGER, guest_check_ins INTEGER, guest_nights INTEGER, foreign_guest_check_ins INTEGER, foreign_guest_nights INTEGER, batch_id TEXT NOT NULL",
      "room_occupancy_details": "room_occupancy_detail_id TEXT PRIMARY KEY, accommodation_report_id TEXT, number_of_rooms INTEGER, occupied_rooms INTEGER, check_ins INTEGER, guest_nights INTEGER, batch_id TEXT NOT NULL",
    }
    for table, definition in definitions.items():
        conn.execute(f'CREATE TABLE IF NOT EXISTS "{table}" ({definition})')


def validate_inputs(input_dir: Path, handover: dict[str, Any]) -> tuple[dict[str, list[str]], dict[str, list[dict[str, str]]], list[dict[str, Any]]]:
    headers, data, checks = {}, {}, []
    expected = handover["record_counts"]
    for table, filename, key, parent in TABLES:
        path = input_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"missing transformed input: {path}")
        cols, rows = read_csv(path)
        # Source accommodation exports use rooms_occupied; the reporting target
        # uses occupied_rooms. Map explicitly before load and reconciliation.
        if table == "accommodation_reports" and "rooms_occupied" in cols:
            if "occupied_rooms" in cols and any(
                row.get("occupied_rooms", "") != row.get("rooms_occupied", "") for row in rows
            ):
                raise ValueError("conflicting occupied_rooms and rooms_occupied in accommodation_reports")
            if "occupied_rooms" not in cols:
                cols.append("occupied_rooms")
                for row in rows:
                    row["occupied_rooms"] = row["rooms_occupied"]
        headers[table], data[table] = cols, rows
        manifest_file = handover.get("files", {}).get(table, {})
        expected_hash = manifest_file.get("sha256") if isinstance(manifest_file, dict) else None
        if expected_hash:
            actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise ValueError(f"sha256 mismatch for {table}: handover={expected_hash}, actual={actual_hash}")
        expected_path = manifest_file.get("path") if isinstance(manifest_file, dict) else None
        if expected_path and Path(expected_path).name != path.name:
            raise ValueError(f"handover file name mismatch for {table}: expected {expected_path}, received {path}")
        expected_count = int(expected.get(table, -1))
        if expected_count != len(rows):
            raise ValueError(f"record count mismatch for {table}: expected {expected_count}, received {len(rows)}")
        if key not in cols or any(not str(row.get(key, "")).strip() for row in rows):
            raise ValueError(f"missing required key values in {table}.{key}")
        keys = [row[key].strip() for row in rows]
        if len(keys) != len(set(keys)):
            raise ValueError(f"duplicate primary key in {table}.{key}")
        checks.append({"table": table, "check": "input_contract", "status": "PASS", "records_received": len(rows)})
        if parent:
            parent_keys = {row[TABLES[[x[0] for x in TABLES].index(table)-1][2]].strip() for row in data[TABLES[[x[0] for x in TABLES].index(table)-1][0]]} if table == "room_occupancy_details" else {row["establishment_id"].strip() for row in data["establishments"]}
            missing = sum(1 for row in rows if row.get(parent, "").strip() not in parent_keys)
            if missing:
                raise ValueError(f"{table} has {missing} orphan records for {parent}")
    return headers, data, checks


def insert_or_update(conn: sqlite3.Connection, table: str, columns: list[str], rows: list[dict[str, str]], key: str, batch_id: str) -> tuple[int, int]:
    target_columns = list(columns)
    if "batch_id" not in target_columns:
        target_columns.append("batch_id")
    quoted = ", ".join('"' + c.replace('"', '""') + '"' for c in target_columns)
    placeholders = ", ".join("?" for _ in target_columns)
    inserted = updated = 0
    for row in rows:
        values = [row.get(col, "") for col in columns] + [batch_id]
        exists = conn.execute(f'SELECT 1 FROM "{table}" WHERE "{key}" = ?', (row[key],)).fetchone()
        if exists:
            assignments = ", ".join(f'"{c}" = ?' for c in target_columns if c != key)
            update_values = [row.get(c, "") for c in columns if c != key] + [batch_id, row[key]]
            conn.execute(f'UPDATE "{table}" SET {assignments} WHERE "{key}" = ?', update_values)
            updated += 1
        else:
            conn.execute(f'INSERT INTO "{table}" ({quoted}) VALUES ({placeholders})', values)
            inserted += 1
    return inserted, updated


def post_load_checks(conn: sqlite3.Connection, data: dict[str, list[dict[str, str]]], batch_id: str) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    required_by_table = {
        "establishments": ("establishment_id",),
        "visitor_reports": ("visitor_report_id", "establishment_id", "report_date"),
        "accommodation_reports": ("accommodation_report_id", "establishment_id", "report_date"),
        "room_occupancy_details": ("room_occupancy_detail_id", "accommodation_report_id"),
    }
    numeric_by_table = {
        "visitor_reports": ("male_visitors", "female_visitors", "total_visitors"),
        "accommodation_reports": ("total_rooms", "occupied_rooms", "guest_check_ins", "guest_nights", "foreign_guest_check_ins", "foreign_guest_nights"),
        "room_occupancy_details": ("number_of_rooms", "occupied_rooms", "check_ins", "guest_nights"),
    }
    for table, rows in data.items():
        batch_count = int(conn.execute(f'SELECT COUNT(*) FROM "{table}" WHERE batch_id = ?', (batch_id,)).fetchone()[0])
        checks.append({"table": table, "check": "batch_row_count", "severity": "CRITICAL", "status": "PASS" if batch_count == len(rows) else "FAIL", "expected": len(rows), "actual": batch_count})
        pk = next(item[2] for item in TABLES if item[0] == table)
        duplicate_count = int(conn.execute(f'SELECT COUNT(*) - COUNT(DISTINCT "{pk}") FROM "{table}" WHERE batch_id = ?', (batch_id,)).fetchone()[0])
        checks.append({"table": table, "check": "primary_key_uniqueness", "severity": "CRITICAL", "status": "PASS" if duplicate_count == 0 else "FAIL", "duplicates": duplicate_count})
        for column in required_by_table[table]:
            null_count = int(conn.execute(f"SELECT COUNT(*) FROM \"{table}\" WHERE batch_id = ? AND (\"{column}\" IS NULL OR TRIM(\"{column}\") = '')", (batch_id,)).fetchone()[0])
            checks.append({"table": table, "check": f"required:{column}", "severity": "CRITICAL", "status": "PASS" if null_count == 0 else "FAIL", "null_count": null_count})
        for column in numeric_by_table.get(table, ()):
            if rows and column in rows[0]:
                input_total = sum(int(row.get(column) or 0) for row in rows)
                target_total = int(conn.execute(f'SELECT COALESCE(SUM(CAST("{column}" AS INTEGER)), 0) FROM "{table}" WHERE batch_id = ?', (batch_id,)).fetchone()[0])
                checks.append({"table": table, "check": f"aggregate:{column}", "severity": "CRITICAL", "status": "PASS" if input_total == target_total else "FAIL", "input_total": input_total, "target_total": target_total})
    for child, parent, fk, parent_key in (("visitor_reports", "establishments", "establishment_id", "establishment_id"), ("accommodation_reports", "establishments", "establishment_id", "establishment_id"), ("room_occupancy_details", "accommodation_reports", "accommodation_report_id", "accommodation_report_id")):
        missing = int(conn.execute(f'SELECT COUNT(*) FROM "{child}" c LEFT JOIN "{parent}" p ON c."{fk}" = p."{parent_key}" WHERE c.batch_id = ? AND c."{fk}" != "" AND p.rowid IS NULL', (batch_id,)).fetchone()[0])
        checks.append({"table": child, "check": "referential_integrity", "severity": "CRITICAL", "status": "PASS" if missing == 0 else "FAIL", "missing_parent_count": missing})
    return checks


def calculate_performance_summary(conn: sqlite3.Connection, batch_id: str, run_id: str) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    visitor = conn.execute("SELECT substr(report_date, 1, 7) AS period, COALESCE(SUM(total_visitors), 0) AS value FROM visitor_reports WHERE batch_id = ? AND report_date IS NOT NULL GROUP BY period ORDER BY value DESC, period LIMIT 1", (batch_id,)).fetchone()
    if visitor is not None:
        summaries.append({"metric": "best_visitor_month", "period": visitor[0], "value": float(visitor[1])})
    occupancy = conn.execute("SELECT substr(report_date, 1, 7) AS period, COALESCE(SUM(occupied_rooms), 0) AS occupied, COALESCE(SUM(total_rooms), 0) AS total FROM accommodation_reports WHERE batch_id = ? AND report_date IS NOT NULL GROUP BY period ORDER BY CASE WHEN total = 0 THEN 0 ELSE CAST(occupied AS REAL) / total END DESC, period LIMIT 1", (batch_id,)).fetchone()
    if occupancy is not None:
        value = 0.0 if not occupancy[2] else round(float(occupancy[1]) / float(occupancy[2]), 6)
        summaries.append({"metric": "best_occupancy_month", "period": occupancy[0], "value": value})
    for summary in summaries:
        conn.execute("INSERT OR REPLACE INTO performance_summary(run_id, batch_id, metric, period, value, calculated_at) VALUES(?,?,?,?,?,?)", (run_id, batch_id, summary["metric"], summary["period"], summary["value"], now()))
    return summaries


def load(input_dir: Path, handover_path: Path, target: Path, log_dir: Path, run_id: str | None = None) -> dict[str, Any]:
    started = time.time(); start_ts = now(); run_id = run_id or "LOAD_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    result: dict[str, Any] = {"run_id": run_id, "load_start_ts": start_ts, "status": "FAILED", "pre_load_result": "FAIL", "post_load_result": "NOT_RUN", "tables": [], "errors": []}
    conn: sqlite3.Connection | None = None
    try:
        handover = read_handover(handover_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(target)
        conn.execute("PRAGMA foreign_keys = ON")
        create_schema(conn)
        if conn.execute("SELECT 1 FROM load_log WHERE batch_id = ? AND status = 'SUCCESS'", (handover["batch_id"],)).fetchone():
            raise ValueError(f"batch already loaded successfully: {handover['batch_id']}")
        _, data, checks = validate_inputs(input_dir, handover)
        result["pre_load_result"] = "PASS"; result["pre_load_checks"] = checks
        received = inserted = updated = 0
        conn.execute("BEGIN")
        for table, _, key, _ in TABLES:
            columns = [column for column in LOAD_COLUMNS[table] if data[table] and column in data[table][0]]
            ins, upd = insert_or_update(conn, table, columns or [key], data[table], key, handover["batch_id"])
            received += len(data[table]); inserted += ins; updated += upd
            result["tables"].append({"table": table, "records_received": len(data[table]), "records_inserted": ins, "records_updated": upd})
        result["post_load_checks"] = post_load_checks(conn, data, handover["batch_id"])
        if any(check["status"] == "FAIL" for check in result["post_load_checks"]):
            raise ValueError("post-load reconciliation failed")
        result["performance_summary"] = calculate_performance_summary(conn, handover["batch_id"], run_id)
        result["post_load_result"] = "PASS"
        result.update({"records_received": received, "records_inserted": inserted, "records_updated": updated, "records_rejected": 0})
        result["status"] = "SUCCESS"
        result["acceptance_decision"] = "APPROVED"
        duration = round(time.time() - started, 3)
        batch_window = handover.get("batch_window")
        if not isinstance(batch_window, str):
            batch_window = json.dumps(batch_window, sort_keys=True)
        conn.execute("INSERT INTO load_log(run_id,transformation_run_id,batch_id,batch_window,status,pre_load_result,post_load_result,records_received,records_inserted,records_updated,records_rejected,load_start_ts,load_end_ts,load_duration_sec,load_code_version,validation_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (run_id, handover["transformation_run_id"], handover["batch_id"], batch_window, result["status"], result["pre_load_result"], result["post_load_result"], received, inserted, updated, 0, start_ts, now(), duration, "lab5-v1", json.dumps(result)))
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        if conn is not None: conn.rollback()
        result["status"] = "FAILED"
        result["post_load_result"] = "FAIL" if result.get("pre_load_result") == "PASS" else result["post_load_result"]
        result["errors"].append({"error_code": "LOAD_VALIDATION_OR_DATABASE_ERROR", "error_message": str(exc)})
        result["acceptance_decision"] = "REJECTED"
        if conn is not None:
            try:
                conn.execute("INSERT OR REPLACE INTO load_log(run_id,transformation_run_id,batch_id,status,pre_load_result,post_load_result,load_start_ts,load_end_ts,load_duration_sec,load_code_version,error_code,error_message,validation_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (run_id, "unknown", "unknown", "FAILED", result["pre_load_result"], result["post_load_result"], start_ts, now(), round(time.time()-started,3), "lab5-v1", "LOAD_VALIDATION_OR_DATABASE_ERROR", str(exc), json.dumps(result)))
                conn.commit()
            except sqlite3.Error: pass
    finally:
        if conn is not None: conn.close()
    log_dir.mkdir(parents=True, exist_ok=True); (log_dir / f"{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    result["log_path"] = str(log_dir / f"{run_id}.json")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Load an approved transformed handover")
    parser.add_argument("--input-dir", type=Path, default=Path("pipeline/transformed"))
    parser.add_argument("--handover", type=Path, default=Path("pipeline/transformed/handover.json"))
    parser.add_argument("--target", type=Path, default=Path("pipeline/loaded/vistabalayan_reporting.sqlite"))
    parser.add_argument("--log-dir", type=Path, default=Path("documentation/load/logs"))
    parser.add_argument("--run-id")
    args = parser.parse_args()
    result = load(args.input_dir, args.handover, args.target, args.log_dir, args.run_id)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
