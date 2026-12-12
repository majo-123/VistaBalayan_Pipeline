# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import os
import tempfile
import time
import unittest
from pathlib import Path

from pipeline.retention import apply_retention, find_expired


class RetentionTests(unittest.TestCase):
    def test_retention_is_dry_run_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "documentation" / "logs" / "old.json"
            target.parent.mkdir(parents=True)
            target.write_text("{}", encoding="utf-8")
            old = time.time() - 31 * 86400
            os.utime(target, (old, old))
            result = apply_retention(root, 30)
            self.assertTrue(result["dry_run"])
            self.assertTrue(target.exists())
            self.assertEqual(len(find_expired(root, 30)), 1)

    def test_apply_requires_authorized_operator(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(PermissionError):
                apply_retention(Path(directory), 30, apply=True, operator="unknown")

    def test_retention_apply_deletes_expired_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "documentation" / "logs" / "old.json"
            target.parent.mkdir(parents=True)
            target.write_text("{}", encoding="utf-8")
            old = time.time() - 31 * 86400
            os.utime(target, (old, old))
            result = apply_retention(root, 30, apply=True, operator="lab-admin")
            self.assertFalse(result["dry_run"])
            self.assertFalse(target.exists())
            self.assertEqual(result["deleted"], [str(target)])


if __name__ == "__main__":
    unittest.main()
