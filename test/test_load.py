import csv
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.load import calculate_performance_summary, load


FILES = {
    "establishments_transformed.csv": (["establishment_id", "establishment_name"], [["e1", "Stay"]]),
    "visitor_reports_transformed.csv": (["visitor_report_id", "establishment_id", "report_date", "total_visitors", "report_year", "report_month"], [["v1", "e1", "2026-01-01", "100", "2026", "01"]]),
    "accommodation_reports_transformed.csv": (["accommodation_report_id", "establishment_id", "report_date", "total_rooms", "occupied_rooms", "report_year", "report_month"], [["a1", "e1", "2026-01-01", "20", "15", "2026", "01"]]),
    "room_occupancy_details_transformed.csv": (["room_occupancy_detail_id", "accommodation_report_id"], [["r1", "a1"]]),
}


class LoadTests(unittest.TestCase):
    def fixture(self, root: Path, status: str = "APPROVED") -> tuple[Path, Path]:
        input_dir = root / "transformed"
        input_dir.mkdir()
        for filename, (fields, rows) in FILES.items():
            with (input_dir / filename).open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh); writer.writerow(fields); writer.writerows(rows)
        handover = input_dir / "handover.json"
        handover.write_text(json.dumps({
            "status": status, "transformation_run_id": "TRN_1", "batch_id": "BATCH_1",
            "batch_window": "2026-01-01 to 2026-01-01",
            "record_counts": {"establishments": 1, "visitor_reports": 1, "accommodation_reports": 1, "room_occupancy_details": 1},
        }), encoding="utf-8")
        return input_dir, handover

    def test_approved_batch_loads_and_rerun_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); input_dir, handover = self.fixture(root)
            first = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_1")
            self.assertEqual(first["acceptance_decision"], "APPROVED")
            self.assertEqual(first["records_inserted"], 4)
            second = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_2")
            self.assertEqual(second["acceptance_decision"], "REJECTED")
            self.assertIn("already loaded", second["errors"][0]["error_message"])

    def test_approved_batch_persists_best_month_summary(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); input_dir, handover = self.fixture(root)
            result = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_SUMMARY")
            summary = {item["metric_name"]: item for item in result["performance_summary"]}
            self.assertEqual(summary["best_month_by_visitors"]["report_month"], "01")
            self.assertEqual(summary["best_month_by_visitors"]["metric_value"], 100.0)
            self.assertEqual(summary["best_month_by_occupancy"]["metric_value"], 75.0)
            conn = sqlite3.connect(root / "target.sqlite")
            try:
                rows = conn.execute("SELECT metric_name, report_month, metric_value FROM performance_summary ORDER BY metric_name").fetchall()
            finally:
                conn.close()
            self.assertEqual(rows, [("best_month_by_occupancy", "01", 75.0), ("best_month_by_visitors", "01", 100.0)])

    def test_best_month_tie_breaks_by_earliest_year_month(self):
        summary = calculate_performance_summary({
            "visitor_reports": [
                {"total_visitors": "10", "report_year": "2026", "report_month": "02"},
                {"total_visitors": "10", "report_year": "2026", "report_month": "01"},
            ],
            "accommodation_reports": [],
        })
        self.assertEqual(summary[0]["metric_name"], "best_month_by_visitors")
        self.assertEqual((summary[0]["report_year"], summary[0]["report_month"]), ("2026", "01"))

    def test_unapproved_handover_does_not_write_target_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); input_dir, handover = self.fixture(root, "MANUAL_REVIEW")
            result = load(input_dir, handover, root / "target.sqlite", root / "logs", "LOAD_1")
            self.assertEqual(result["status"], "FAILED")
            self.assertEqual(result["acceptance_decision"], "REJECTED")


if __name__ == "__main__":
    unittest.main()
