# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import csv
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.load import load
from test_load import FILES


class IdempotencyTests(unittest.TestCase):
    def test_new_batch_upserts_existing_keys_without_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); input_dir = root / "transformed"; input_dir.mkdir()
            for filename, (fields, rows) in FILES.items():
                with (input_dir / filename).open("w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh); writer.writerow(fields); writer.writerows(rows)
            def handover(batch):
                return {"status": "APPROVED", "transformation_run_id": "TRN_" + batch, "batch_id": batch,
                        "record_counts": {"establishments": 1, "visitor_reports": 1, "accommodation_reports": 1, "room_occupancy_details": 1}}
            h1 = input_dir / "h1.json"; h1.write_text(json.dumps(handover("B1")), encoding="utf-8")
            first = load(input_dir, h1, root / "target.sqlite", root / "logs", "L1")
            self.assertEqual(first["records_inserted"], 4)
            h2 = input_dir / "h2.json"; h2.write_text(json.dumps(handover("B2")), encoding="utf-8")
            second = load(input_dir, h2, root / "target.sqlite", root / "logs", "L2")
            self.assertEqual(second["records_inserted"], 0)
            self.assertEqual(second["records_updated"], 4)


if __name__ == "__main__":
    unittest.main()
