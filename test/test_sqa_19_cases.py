"""The 19 named SQA cases; integration verification is run separately with fixtures."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pipeline.extract import export_table_to_csv, validate_extracted_rows
from pipeline.load import LOAD_COLUMNS, TABLES, insert_or_update, load, validate_inputs
from pipeline.staging import approved_extraction
from pipeline.transform import transform_rows


class FakeSource:
    config = SimpleNamespace(batch_size=10)

    def __init__(self, records):
        self.records = records
        self.calls = []

    def fetch_rows(self, table, offset=0, limit=None, **kwargs):
        self.calls.append((table, offset, limit))
        return self.records[offset:offset + limit]


class FakeCursor:
    def __init__(self, existing=False):
        self.existing = existing

    def fetchone(self):
        return (1,) if self.existing else None


class FakeConnection:
    def __init__(self, existing=False):
        self.existing = existing
        self.statements = []
        self.rollback_called = False
        self.commit_called = False

    def execute(self, sql, params=()):
        self.statements.append((sql, params))
        return FakeCursor(self.existing if sql.startswith('SELECT 1 FROM') else False)

    def commit(self):
        self.commit_called = True

    def rollback(self):
        self.rollback_called = True

    def close(self):
        pass


EST = {"id": "e1", "name": "Stay", "type": "Hotel", "status": "active"}
VIS = {"id": "v1", "establishment_id": "e1", "report_date": "2026-01-02", "status": "submitted", "male_visitors": "3", "female_visitors": "2", "total_visitors": "5"}


def transform(records, dataset="visitor_reports"):
    return transform_rows(records, dataset, "TRN_TEST", "BATCH_TEST", {"e1"})


def fixture(root, status="APPROVED"):
    directory = root / "transformed"
    directory.mkdir()
    rows = {
        "establishments": [{"establishment_id": "e1", "establishment_name": "Stay"}],
        "visitor_reports": [{"visitor_report_id": "v1", "establishment_id": "e1", "report_date": "2026-01-02", "total_visitors": "5"}],
        "accommodation_reports": [{"accommodation_report_id": "a1", "establishment_id": "e1", "report_date": "2026-01-02", "total_rooms": "10", "occupied_rooms": "5"}],
        "room_occupancy_details": [{"room_occupancy_detail_id": "r1", "accommodation_report_id": "a1"}],
    }
    for name, filename, _, _ in TABLES:
        with (directory / filename).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[name][0]))
            writer.writeheader()
            writer.writerows(rows[name])
    handover = {"status": status, "transformation_run_id": "TRN", "batch_id": "BATCH", "record_counts": {name: 1 for name in rows}}
    path = directory / "handover.json"
    path.write_text(json.dumps(handover), encoding="utf-8")
    return directory, path, handover, rows



# NINYO
class Member1Cases(unittest.TestCase):
    def test_E1_successful_data_retrieval(self):
        """Mocked source returns unchanged values; extraction is not transformation."""
        source = FakeSource([dict(EST, name="  Stay  ")])
        with tempfile.TemporaryDirectory() as tmp:
            result = export_table_to_csv(source, "establishments", Path(tmp))
            with Path(result["output_csv"]).open(newline="", encoding="utf-8") as stream:
                exported = list(csv.DictReader(stream))
        self.assertEqual(exported[0]["name"], "  Stay  ")
        self.assertEqual(result["records_extracted"], 1)
        self.assertEqual(source.calls[0][0], "establishments")

    def test_E2_data_completeness_validation(self):
        """Required extraction columns use a documented zero-missing threshold."""
        columns = list(EST)
        at = validate_extracted_rows("establishments", columns, [EST])
        above = validate_extracted_rows("establishments", columns, [dict(EST, name="")])
        self.assertEqual(at["validation_result"], "PASS")
        self.assertEqual(above["validation_result"], "FAIL")
        self.assertEqual(above["missing_required_values"], {"name": 1})

    def test_E3_data_consistency_validation(self):
        result = validate_extracted_rows("establishments", list(EST), [dict(EST, id="2026-01-02")], strict_uuid=True)
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertEqual(result["invalid_uuid_count"], 1)

    def test_E4_successful_extraction_with_valid_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = FakeSource([EST])
            result = export_table_to_csv(source, "establishments", root)
            log = root / "extract.json"
            log.write_text(json.dumps({"overall_status": "PASS", "acceptance_decision": "APPROVED", "pipeline_run_id": "EXT_1", "tables": {"establishments": result}}), encoding="utf-8")
            approval = approved_extraction(log, {"tables": {"establishments": {"file": "establishments.csv"}}}, root)
            (root / "establishments.csv").write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "changed"):
                approved_extraction(log, {"tables": {"establishments": {"file": "establishments.csv"}}}, root)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(approval["pipeline_run_id"], "EXT_1")

    def test_E5_empty_source_data_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = export_table_to_csv(FakeSource([]), "establishments", root)
            log = root / "extract.json"
            log.write_text(json.dumps({"overall_status": "WARNING", "acceptance_decision": "MANUAL_REVIEW", "pipeline_run_id": "EXT_2", "tables": {"establishments": result}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not APPROVED"):
                approved_extraction(log, {"tables": {"establishments": {"file": "establishments.csv"}}}, root)
        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(result["validation_issues"][0]["check"], "empty_extract")
        # The convenience command must not even enter staging for an unapproved extract.
        from main import command_all
        with tempfile.TemporaryDirectory() as gate_tmp:
            args = SimpleNamespace(env=Path(gate_tmp) / ".env", tables=["establishments"], raw_dir=Path(gate_tmp),
                                   batch_size=None, log_dir=Path(gate_tmp), window_column=None, window_start=None,
                                   window_end=None, source_schema=None, source_constraints=None)
            extraction = {"overall_status": "WARNING", "acceptance_decision": "MANUAL_REVIEW",
                          "log_path": str(Path(gate_tmp) / "extract.json")}
            with patch("main.create_client"), patch("main.export_all_tables", return_value=extraction), \
                 patch("main.build_sqlite") as staging, patch("main.transform_stage") as downstream, \
                 patch("main.load_stage") as loader:
                outcome = command_all(args)
            self.assertEqual(outcome["stage"], "extract_csv")
            staging.assert_not_called()
            downstream.assert_not_called()
            loader.assert_not_called()

    def test_T1_successful_data_transformation(self):
        accepted, rejected, stats = transform([VIS])
        self.assertEqual(rejected, [])
        self.assertEqual(stats["records_output"], 1)
        self.assertEqual(accepted[0]["report_month"], "01")
        self.assertEqual(accepted[0]["calculated_total_visitors"], 5)

    def test_T2_missing_value_handling(self):
        accepted, rejected, stats = transform([dict(VIS, report_date="")])
        self.assertEqual(accepted, [])
        self.assertEqual(rejected[0]["rule_id"], "C-06")
        self.assertEqual(stats["records_rejected"], 1)

#MAJO
class Member2Cases(unittest.TestCase):
    def test_T3_data_type_conversion(self):
        accepted, rejected, _ = transform([dict(VIS, report_date="2026/01/02", male_visitors="03")])
        self.assertEqual(rejected, [])
        self.assertEqual(accepted[0]["report_date"], "2026-01-02")
        self.assertEqual(accepted[0]["male_visitors"], 3)

    def test_T4_data_standardization(self):
        accepted, rejected, _ = transform([dict(EST, type="  hotel ", status=" active ")], "establishments")
        self.assertEqual(rejected, [])
        self.assertEqual((accepted[0]["type"], accepted[0]["status"]), ("HOTEL", "ACTIVE"))

    def test_T5_invalid_data_handling(self):
        accepted, rejected, _ = transform([dict(VIS, total_visitors="not-a-number")])
        self.assertEqual(accepted, [])
        self.assertEqual(rejected[0]["rule_id"], "C-07")
        self.assertIn("total_visitors", rejected[0]["quarantine_reason"])

    def test_T6_duplicate_record_handling(self):
        accepted, rejected, stats = transform([VIS, dict(VIS)])
        self.assertEqual([row["id"] for row in accepted], ["v1"])
        self.assertEqual(rejected[0]["rule_id"], "C-05")
        self.assertEqual(stats["records_rejected"], 1)

    def test_L1_successful_data_preparation_for_loading(self):
        """Only target columns are selected, in schema order, before insertion."""
        columns = [col for col in LOAD_COLUMNS["visitor_reports"] if col in {"visitor_report_id", "establishment_id", "report_date", "total_visitors"}]
        conn = FakeConnection()
        inserted, updated = insert_or_update(conn, "visitor_reports", columns, [{"visitor_report_id": "v1", "establishment_id": "e1", "report_date": "2026-01-02", "total_visitors": "5", "extra": "ignored"}], "visitor_report_id", "BATCH")
        self.assertEqual((inserted, updated), (1, 0))
        self.assertNotIn("extra", conn.statements[-1][0])
        self.assertIn("batch_id", conn.statements[-1][0])

    def test_L2_existing_record_validation(self):
        conn = FakeConnection(existing=True)
        inserted, updated = insert_or_update(conn, "establishments", ["establishment_id", "establishment_name"], [{"establishment_id": "e1", "establishment_name": "Stay"}], "establishment_id", "BATCH")
        self.assertEqual((inserted, updated), (0, 1))
        self.assertFalse(any(sql.startswith("INSERT INTO") for sql, _ in conn.statements))
