# Failed-quality dataset

- Source records: 10 across four raw CSV files.
- Transformation result: `WARNING`
- Acceptance: `MANUAL REVIEW` (not approved for loading)
- Rejected records: 9
- Rejection details: `transformed/transformation_quarantine.csv`

The batch intentionally includes duplicate and blank keys, an invalid date, an orphan foreign key, inconsistent visitor totals, and occupancy values greater than capacity.
