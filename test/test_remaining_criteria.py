# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import os
import tempfile
import time
import unittest
from pathlib import Path

from pipeline.extract import validate_extracted_rows
from pipeline.retention import apply_retention
from pipeline.source_schema import load_contract
from pipeline.transform import transform_rows


class RemainingCriteriaTests(unittest.TestCase):
    def test_strict_uuid_validation_rejects_malformed_keys(self):
        result = validate_extracted_rows("establishments", ["id", "name", "type", "status"], [{"id": "not-a-uuid", "name": "A", "type": "HOTEL", "status": "active"}], strict_uuid=True)
        self.assertEqual(result["validation_result"], "FAIL")
        self.assertEqual(result["invalid_uuid_count"], 1)

    def test_reference_mappings_standardize_categories(self):
        accepted, rejected, _ = transform_rows(
            [{"id": "est-1", "name": "A", "type": "Hotel", "status": "active"}],
            "establishments", "TRN_TEST", "BATCH_TEST", set()
        )
        self.assertFalse(rejected)
        self.assertEqual(accepted[0]["type"], "HOTEL")
        self.assertEqual(accepted[0]["status"], "ACTIVE")
    def test_source_contract_snapshot_contains_live_tables_and_keys(self):
        columns, constraints = load_contract(Path("documentation/source_schema.csv"), Path("documentation/source_constraints.csv"))
        self.assertEqual(set(columns), {"establishments", "visitor_reports", "accommodation_reports", "room_occupancy_details"})
        self.assertEqual(columns["establishments"]["id"]["data_type"], "uuid")
        self.assertEqual(columns["visitor_reports"]["report_date"]["data_type"], "date")
        self.assertTrue(any(row["constraint_type"] == "FOREIGN KEY" for row in constraints))

    def test_quarantine_has_review_and_retention_lifecycle_fields(self):
        accepted, rejected, _ = transform_rows(
            [{"id": "v1", "establishment_id": "e1", "report_date": "2026-01-01", "status": "submitted", "male_visitors": "bad"}],
            "visitor_reports", "TRN_TEST", "BATCH_TEST", {"e1"}
        )
        self.assertFalse(accepted)
        self.assertEqual(rejected[0]["review_status"], "PENDING")
        self.assertEqual(rejected[0]["reviewed_by"], "")
        self.assertEqual(rejected[0]["reviewed_at"], "")
        self.assertTrue(rejected[0]["retention_until"])
        self.assertFalse(rejected[0]["investigation_hold"])

    def test_retention_archives_before_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            target = root / "documentation" / "logs" / "old.json"
            target.parent.mkdir(parents=True)
            target.write_text("{}", encoding="utf-8")
            old = time.time() - 31 * 86400
            os.utime(target, (old, old))
            result = apply_retention(root, 30, apply=True, archive_dir=archive, operator="lab-admin")
            self.assertEqual(result["status"], "SUCCESS")
            self.assertFalse(target.exists())
            self.assertTrue((archive / "documentation" / "logs" / "old.json").exists())


if __name__ == "__main__":
    unittest.main()
