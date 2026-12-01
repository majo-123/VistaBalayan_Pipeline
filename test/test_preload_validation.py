# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from test_load import LoadTests
from pipeline.load import load


class PreloadValidationTests(unittest.TestCase):
    def test_record_count_mismatch_is_rejected_before_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_dir, handover = LoadTests().fixture(root)
            payload = json.loads(handover.read_text())
            payload["record_counts"]["visitor_reports"] = 99
            handover.write_text(json.dumps(payload), encoding="utf-8")
            result = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_BAD_COUNT")
            self.assertEqual(result["acceptance_decision"], "REJECTED")
            self.assertIn("record count mismatch", result["errors"][0]["error_message"])

    def test_file_hash_mismatch_is_rejected_before_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_dir, handover = LoadTests().fixture(root)
            payload = json.loads(handover.read_text())
            payload["files"] = {}
            for filename in (
                "establishments_transformed.csv",
                "visitor_reports_transformed.csv",
                "accommodation_reports_transformed.csv",
                "room_occupancy_details_transformed.csv",
            ):
                path = input_dir / filename
                table = filename.removesuffix("_transformed.csv")
                payload["files"][table] = {
                    "path": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            target = input_dir / "visitor_reports_transformed.csv"
            target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            handover.write_text(json.dumps(payload), encoding="utf-8")
            result = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_BAD_HASH")
            self.assertEqual(result["acceptance_decision"], "REJECTED")
            self.assertIn("sha256 mismatch", result["errors"][0]["error_message"])


if __name__ == "__main__":
    unittest.main()
