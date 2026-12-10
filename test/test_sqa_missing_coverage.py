# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Tests for the previously missing SQA PDF cases using isolated mocks.

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pipeline.extract import validate_extracted_rows
from pipeline.load import load
from pipeline.transform import transform_rows


class FakeConnection:
    """Minimal mocked database connection; no real database is opened."""

    def __init__(self):
        self.executed = []
        self.rollback_called = False
        self.commit_called = False
        self.closed = False

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        return self

    def executescript(self, sql):
        self.executed.append((sql, ()))

    def fetchone(self):
        return None

    def rollback(self):
        self.rollback_called = True

    def commit(self):
        self.commit_called = True

    def close(self):
        self.closed = True


class MissingSqaCoverageTests(unittest.TestCase):
    def test_extraction_required_value_completeness_rejects_missing_values(self):
        result = validate_extracted_rows(
            "establishments",
            ["id", "name", "type", "status"],
            [{"id": "e1", "name": "", "type": "Hotel", "status": "active"}],
        )
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertEqual(result["missing_required_values"], {"name": 1})
        self.assertEqual(result["validation_issues"][-1]["check"], "required_value_completeness")

    def test_extraction_consistency_rejects_identifier_that_is_not_a_uuid(self):
        result = validate_extracted_rows(
            "establishments",
            ["id", "name", "type", "status"],
            [{"id": "2026-10-22", "name": "Stay", "type": "Hotel", "status": "active"}],
            strict_uuid=True,
        )
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertEqual(result["invalid_uuid_count"], 1)
        self.assertEqual(result["validation_issues"][-1]["check"], "primary_key_uuid_format")

    def test_transformation_missing_required_value_is_quarantined_by_project_rule(self):
        accepted, rejected, stats = transform_rows(
            [{"id": "v1", "establishment_id": "e1", "report_date": "", "status": "submitted"}],
            "visitor_reports", "TRN_TEST", "BATCH_TEST", {"e1"}
        )
        self.assertEqual(accepted, [])
        self.assertEqual(rejected[0]["rule_id"], "C-06")
        self.assertEqual(stats["rules_applied"]["C-06"], 1)

    def test_transformation_duplicate_records_keep_one_and_quarantine_duplicate(self):
        rows = [
            {"id": "v1", "establishment_id": "e1", "report_date": "2026-10-22", "status": "submitted"},
            {"id": "v1", "establishment_id": "e1", "report_date": "2026-10-22", "status": "submitted"},
        ]
        accepted, rejected, stats = transform_rows(rows, "visitor_reports", "TRN_TEST", "BATCH_TEST", {"e1"})
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["rule_id"], "C-05")
        self.assertEqual(stats["rules_applied"]["C-05"], 1)

    def test_loading_connection_failure_does_not_attempt_insertion(self):
        with tempfile.TemporaryDirectory() as directory:
            insert = Mock()
            with patch("pipeline.load.read_handover", return_value={"status": "APPROVED", "transformation_run_id": "TRN", "batch_id": "BATCH", "record_counts": {}}), patch("pipeline.load.sqlite3.connect", side_effect=ConnectionError("database unavailable")), patch("pipeline.load.insert_or_update", insert):
                result = load(Path(directory), Path(directory) / "handover.json", Path(directory) / "target.sqlite", Path(directory) / "logs", "LOAD_CONNECT_FAIL")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["acceptance_decision"], "REJECTED")
        self.assertIn("database unavailable", result["errors"][0]["error_message"])
        insert.assert_not_called()

    def _mock_inputs(self):
        data = {
            "establishments": [{"establishment_id": "e1", "establishment_name": "Stay"}],
            "visitor_reports": [{"visitor_report_id": "v1", "establishment_id": "e1", "report_date": "2026-01-01", "total_visitors": "1"}],
            "accommodation_reports": [{"accommodation_report_id": "a1", "establishment_id": "e1", "report_date": "2026-01-01", "total_rooms": "1", "occupied_rooms": "1"}],
            "room_occupancy_details": [{"room_occupancy_detail_id": "r1", "accommodation_report_id": "a1"}],
        }
        return {}, data, []

    def test_loading_insertion_failure_rolls_back_mocked_connection(self):
        conn = FakeConnection()
        with tempfile.TemporaryDirectory() as directory:
            with patch("pipeline.load.read_handover", return_value={"status": "APPROVED", "transformation_run_id": "TRN", "batch_id": "BATCH", "record_counts": {}}), patch("pipeline.load.sqlite3.connect", return_value=conn), patch("pipeline.load.create_schema"), patch("pipeline.load.validate_inputs", return_value=self._mock_inputs()), patch("pipeline.load.insert_or_update", side_effect=RuntimeError("constraint violation")):
                result = load(Path(directory), Path(directory) / "handover.json", Path(directory) / "target.sqlite", Path(directory) / "logs", "LOAD_ROLLBACK")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["acceptance_decision"], "REJECTED")
        self.assertTrue(conn.rollback_called)
        self.assertIn("constraint violation", result["errors"][0]["error_message"])

    def test_successful_loading_uses_mocked_insertion_path(self):
        conn = FakeConnection()
        with tempfile.TemporaryDirectory() as directory:
            with patch("pipeline.load.read_handover", return_value={"status": "APPROVED", "transformation_run_id": "TRN", "batch_id": "BATCH", "record_counts": {}}), patch("pipeline.load.sqlite3.connect", return_value=conn), patch("pipeline.load.create_schema"), patch("pipeline.load.validate_inputs", return_value=self._mock_inputs()), patch("pipeline.load.insert_or_update", return_value=(1, 0)) as insert, patch("pipeline.load.post_load_checks", return_value=[]), patch("pipeline.load.calculate_performance_summary", return_value=[]):
                result = load(Path(directory), Path(directory) / "handover.json", Path(directory) / "target.sqlite", Path(directory) / "logs", "LOAD_MOCK_SUCCESS")
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["acceptance_decision"], "APPROVED")
        self.assertEqual(insert.call_count, 4)
        self.assertTrue(conn.commit_called)
        self.assertFalse(conn.rollback_called)


if __name__ == "__main__":
    unittest.main()
