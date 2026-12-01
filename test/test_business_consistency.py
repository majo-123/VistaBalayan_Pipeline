# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import unittest

from pipeline.transform import transform_rows


class BusinessConsistencyTests(unittest.TestCase):
    def test_visitor_total_mismatch_is_quarantined(self):
        rows, rejected, _ = transform_rows([{
            "id": "v1", "establishment_id": "e1", "report_date": "2026-01-01", "status": "submitted",
            "male_visitors": "2", "female_visitors": "2", "total_visitors": "5",
        }], "visitor_reports", "T", "B", {"e1"})
        self.assertEqual(rows, [])
        self.assertEqual(rejected[0]["rule_id"], "C-08")

    def test_occupied_rooms_cannot_exceed_capacity(self):
        rows, rejected, _ = transform_rows([{
            "id": "a1", "establishment_id": "e1", "report_date": "2026-01-01", "status": "submitted",
            "total_rooms": "2", "occupied_rooms": "3",
        }], "accommodation_reports", "T", "B", {"e1"})
        self.assertEqual(rows, [])
        self.assertEqual(rejected[0]["rule_id"], "C-12")

    def test_room_occupancy_rate_is_derived(self):
        rows, rejected, _ = transform_rows([{
            "id": "r1", "accommodation_report_id": "a1", "room_type": "Deluxe",
            "number_of_rooms": "4", "occupied_rooms": "1",
        }], "room_occupancy_details", "T", "B", {"a1"})
        self.assertEqual(rejected, [])
        self.assertEqual(rows[0]["room_type_occupancy_rate"], 25.0)


if __name__ == "__main__":
    unittest.main()
