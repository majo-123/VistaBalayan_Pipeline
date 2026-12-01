# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import unittest

from pipeline.business import enrich_reports, monthly_occupancy, monthly_visitors


class BusinessOutputTests(unittest.TestCase):
    def test_enrichment_and_monthly_visitor_aggregation(self):
        establishments = [{"id": "e1", "name": "Stay", "type": "HOTEL"}]
        reports = [{"id": "v1", "establishment_id": "e1", "report_date": "2026-01-03", "total_visitors": 4},
                   {"id": "v2", "establishment_id": "e1", "report_date": "2026-01-20", "total_visitors": 3}]
        self.assertEqual(enrich_reports(reports, establishments)[0]["establishment_name"], "Stay")
        self.assertEqual(monthly_visitors(reports)[0]["monthly_visitors"], 7)

    def test_monthly_occupancy_aggregates_before_rate(self):
        rows = [{"establishment_id": "e1", "report_date": "2026-01-01", "occupied_rooms": 1, "total_rooms": 2},
                {"establishment_id": "e1", "report_date": "2026-01-02", "occupied_rooms": 2, "total_rooms": 4}]
        result = monthly_occupancy(rows)[0]
        self.assertEqual(result["monthly_occupancy_rate"], 50.0)


if __name__ == "__main__":
    unittest.main()
