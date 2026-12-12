# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import json
import sys
import tempfile
import unittest
from pathlib import Path

from main import build_parser
from pipeline.extract import export_all_tables, validate_extracted_rows
from pipeline.load import load


class CompletionCriteriaTests(unittest.TestCase):
    def test_empty_extraction_requires_manual_review(self):
        result = validate_extracted_rows("establishments", ["id", "name", "type", "status"], [])
        self.assertEqual(result["validation_result"], "WARNING")
        self.assertEqual(result["validation_issues"][0]["severity"], "WARNING")

    def test_per_table_watermark_is_passed_to_each_table(self):
        class Client:
            class config:
                batch_size = 10

            def __init__(self):
                self.calls = []

            def fetch_rows(self, table, offset=0, limit=None, window_column=None, window_start=None, window_end=None):
                self.calls.append((table, window_column, window_start, window_end))
                return [{"id": "e1", "name": "Stay", "type": "Hotel", "status": "active"}]

        client = Client()
        with tempfile.TemporaryDirectory() as directory:
            result = export_all_tables(
                client,
                output_dir=Path(directory),
                tables=("establishments",),
                window_column="updated_at",
                window_end="2026-12-01T00:00:00Z",
                window_starts={"establishments": "2026-11-01T00:00:00Z"},
            )
        self.assertEqual(result["acceptance_decision"], "APPROVED")
        self.assertEqual(client.calls[0][2], "2026-11-01T00:00:00Z")

    def test_retention_and_full_pipeline_commands_are_registered(self):
        parser = build_parser()
        retention = parser.parse_args(["retention", "--root", "."])
        full = parser.parse_args(["all", "--transform-output", "out", "--load-target", "target.sqlite"])
        self.assertEqual(retention.command, "retention")
        self.assertEqual(full.command, "all")
        self.assertEqual(str(full.transform_output), "out")

    def test_load_emits_severity_bearing_reconciliation_checks(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from test_load import LoadTests
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_dir, handover = LoadTests("test_approved_batch_loads_and_rerun_is_blocked").fixture(root)
            result = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_COMPLETION")
        self.assertEqual(result["acceptance_decision"], "APPROVED")
        checks = result["post_load_checks"]
        self.assertTrue(checks)
        self.assertTrue(all(check["severity"] == "CRITICAL" for check in checks))
        self.assertTrue(any(check["check"] == "aggregate:total_visitors" for check in checks))
        self.assertEqual({item["metric"] for item in result["performance_summary"]}, {"best_visitor_month", "best_occupancy_month"})


if __name__ == "__main__":
    unittest.main()
