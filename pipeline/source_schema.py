"""Validate extracted CSVs against the verified PostgreSQL source contract."""
from __future__ import annotations

import csv
import json
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_contract(schema_path: Path, constraints_path: Path) -> tuple[dict[str, dict[str, dict[str, str]]], list[dict[str, str]]]:
    schema_rows = _csv(schema_path)
    columns: dict[str, dict[str, dict[str, str]]] = {}
    for row in schema_rows:
        columns.setdefault(row["table_name"], {})[row["column_name"]] = row
    return columns, _csv(constraints_path)


def _valid(value: str, data_type: str) -> bool:
    if data_type in {"text", "character varying"}:
        return True
    if data_type == "uuid":
        try:
            uuid.UUID(value)
            return True
        except ValueError:
            return False
    if data_type in {"integer", "bigint", "smallint"}:
        return value.lstrip("-").isdigit()
    if data_type == "boolean":
        return value.lower() in {"true", "false", "t", "f", "0", "1"}
    if data_type == "date":
        try:
            date.fromisoformat(value[:10])
            return True
        except ValueError:
            return False
    if "timestamp" in data_type:
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False
    if data_type == "ARRAY":
        try:
            json.loads(value)
            return True
        except json.JSONDecodeError:
            return False
    return True


def validate_source_contract(raw_dir: Path, schema_path: Path, constraints_path: Path) -> dict[str, Any]:
    columns, constraints = load_contract(schema_path, constraints_path)
    issues: list[dict[str, Any]] = []
    tables: dict[str, dict[str, Any]] = {}
    primary_keys: dict[str, str] = {}
    foreign_keys: list[tuple[str, str, str, str]] = []
    nonnegative: dict[str, set[str]] = {}
    for row in constraints:
        if row["constraint_type"] == "PRIMARY KEY" and row["column_name"]:
            primary_keys[row["table_name"]] = row["column_name"]
        if row["constraint_type"] == "FOREIGN KEY" and row["column_name"] and row["referenced_table"]:
            foreign_keys.append((row["table_name"], row["column_name"], row["referenced_table"], row["referenced_column"]))
        if row["constraint_type"] == "CHECK" and "nonnegative" in row["constraint_name"] and row["referenced_column"]:
            nonnegative.setdefault(row["table_name"], set()).add(row["referenced_column"])
    loaded: dict[str, list[dict[str, str]]] = {}
    for table, expected in columns.items():
        path = raw_dir / f"{table}.csv"
        if not path.exists():
            issues.append({"severity": "FAIL", "table": table, "check": "file_presence", "details": str(path)})
            continue
        rows = _csv(path)
        loaded[table] = rows
        actual = set(rows[0].keys()) if rows else set(expected)
        missing = sorted(set(expected) - actual)
        unexpected = sorted(actual - set(expected))
        if missing:
            issues.append({"severity": "FAIL", "table": table, "check": "schema_columns", "details": {"missing": missing}})
        tables[table] = {"records": len(rows), "missing_columns": missing, "unexpected_columns": unexpected, "status": "PASS" if not missing else "FAIL"}
        for row_number, row in enumerate(rows, 2):
            for field, contract in expected.items():
                value = (row.get(field) or "").strip()
                if contract["is_nullable"] == "NO" and not value:
                    issues.append({"severity": "FAIL", "table": table, "row": row_number, "check": "not_null", "column": field})
                if value and not _valid(value, contract["data_type"]):
                    issues.append({"severity": "FAIL", "table": table, "row": row_number, "check": "data_type", "column": field, "expected": contract["data_type"], "value": value})
                if value and field in nonnegative.get(table, set()) and value.lstrip("-").isdigit() and int(value) < 0:
                    issues.append({"severity": "FAIL", "table": table, "row": row_number, "check": "nonnegative", "column": field, "value": value})
            if len(issues) > 1000:
                break
    for table, key in primary_keys.items():
        values = [row.get(key, "").strip() for row in loaded.get(table, [])]
        if len(values) != len(set(values)):
            issues.append({"severity": "FAIL", "table": table, "check": "primary_key_uniqueness", "column": key})
    for child, child_field, parent, parent_field in foreign_keys:
        if parent not in loaded or child not in loaded:
            continue
        parent_values = {row.get(parent_field, "").strip() for row in loaded[parent]}
        orphan_count = sum(1 for row in loaded[child] if row.get(child_field, "").strip() and row.get(child_field, "").strip() not in parent_values)
        if orphan_count:
            issues.append({"severity": "FAIL", "table": child, "check": "foreign_key", "column": child_field, "referenced_table": parent, "orphan_count": orphan_count})
    return {"status": "PASS" if not issues else "FAIL", "schema_file": str(schema_path), "constraints_file": str(constraints_path), "tables": tables, "issues": issues}
