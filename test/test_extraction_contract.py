# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline.extract import export_table_to_csv, validate_extracted_rows


class FakeClient:
    config = SimpleNamespace(batch_size=2)

    def __init__(self, rows):
        self.rows = rows

    def fetch_rows(self, table, offset=0, limit=None):
        return self.rows[offset:offset + (limit or len(self.rows))]


class WindowAwareClient(FakeClient):
    def __init__(self, rows):
        super().__init__(rows)
        self.window_calls = []

    def fetch_rows(self, table, offset=0, limit=None, window_column=None, window_start=None, window_end=None):
        self.window_calls.append((window_column, window_start, window_end))
        return super().fetch_rows(table, offset, limit)


class ExtractionContractTests(unittest.TestCase):
    def test_valid_rows_have_complete_metadata_and_pass(self):
        rows = [{"id": "e1", "name": "Stay", "type": "Hotel", "status": "active"}]
        with tempfile.TemporaryDirectory() as directory:
            result = export_table_to_csv(FakeClient(rows), "establishments", Path(directory))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["records_read"], 1)
        self.assertEqual(result["records_extracted"], 1)
        self.assertEqual(result["validation_result"], "PASS")
        self.assertIn("extraction_start_ts", result)
        self.assertIn("extraction_end_ts", result)

    def test_duplicate_primary_key_fails_structural_gate(self):
        rows = [{"id": "e1", "name": "A", "type": "Hotel", "status": "active"},
                {"id": "e1", "name": "B", "type": "Hotel", "status": "active"}]
        result = validate_extracted_rows("establishments", ["id", "name", "type", "status"], rows)
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertEqual(result["duplicate_primary_key_count"], 1)

    def test_missing_required_column_fails_structural_gate(self):
        result = validate_extracted_rows("visitor_reports", ["id", "report_date"], [{"id": "v1", "report_date": "2026-01-01"}])
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertIn("establishment_id", result["missing_columns"])

    def test_extraction_records_and_passes_incremental_window(self):
        client = WindowAwareClient([{"id": "e1", "name": "Stay", "type": "Hotel", "status": "active"}])
        with tempfile.TemporaryDirectory() as directory:
            result = export_table_to_csv(
                client,
                "establishments",
                Path(directory),
                window_column="updated_at",
                window_start="2026-01-01T00:00:00Z",
                window_end="2026-02-01T00:00:00Z",
            )
        self.assertEqual(result["extraction_window"]["column"], "updated_at")
        self.assertEqual(client.window_calls[0], ("updated_at", "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
