# Success dataset

- Source records: 9 across four raw CSV files.
- Transformation result: `PASS`
- Acceptance: `APPROVED FOR LOAD`
- Rejected records: 0
- Transformed outputs: `transformed/*_transformed.csv`

Notable transformations include whitespace trimming, ISO date normalization, `report_year`/`report_month`, `calculated_total_visitors`, `occupancy_rate`, and `room_type_occupancy_rate`.
