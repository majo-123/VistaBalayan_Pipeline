# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import tempfile
import unittest
from pathlib import Path

from pipeline.extraction_state import load_watermark, save_watermark


class ExtractionStateTests(unittest.TestCase):
    def test_successful_watermark_is_persisted_and_read(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            save_watermark(path, "visitor_reports", "updated_at", "2026-02-01T00:00:00Z", "EXT_1")
            self.assertEqual(load_watermark(path, "visitor_reports", "updated_at"), "2026-02-01T00:00:00Z")

    def test_missing_watermark_is_none(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(load_watermark(Path(directory) / "state.json", "establishments", "updated_at"))


if __name__ == "__main__":
    unittest.main()
