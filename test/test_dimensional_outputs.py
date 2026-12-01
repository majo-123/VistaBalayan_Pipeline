# Author: VistaBalayan ETL SQA Team
# Date: 2026-12-01
# Test Suite: Extraction, Transformation, and Loading
# Description: Unit and contract tests for the VistaBalayan ETL pipeline.

import tempfile
import unittest
from pathlib import Path

from pipeline.transform import build_dimensional_outputs, surrogate_key


class DimensionalOutputTests(unittest.TestCase):
    def test_surrogate_key_is_stable_and_dimension_fact_links_are_preserved(self):
        establishments = [{"id": "e1", "name": "Hotel", "type": "hotel"}]
        visitors = [{"id": "v1", "establishment_id": "e1", "report_date": "2026-01-01"}]
        accommodations = [{"id": "a1", "establishment_id": "e1", "report_date": "2026-01-01"}]
        outputs = build_dimensional_outputs(establishments, visitors, accommodations)
        self.assertEqual(surrogate_key("establishment", "e1"), outputs["dim_establishments"][0]["establishment_sk"])
        self.assertEqual(outputs["dim_establishments"][0]["establishment_sk"], outputs["fact_visitor_reports"][0]["establishment_sk"])
        self.assertEqual(outputs["dim_establishments"][0]["establishment_sk"], outputs["fact_accommodation_reports"][0]["establishment_sk"])
        self.assertNotEqual(outputs["fact_visitor_reports"][0]["visitor_report_sk"], outputs["fact_accommodation_reports"][0]["accommodation_report_sk"])


if __name__ == "__main__":
    unittest.main()
