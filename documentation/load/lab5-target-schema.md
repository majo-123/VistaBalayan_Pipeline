# Lab 5 target schema and configuration

The Lab 5 destination is a local SQLite database so the complete Load contract can run without a cloud database in CI.

## Target tables

- `establishments` — parent table keyed by `establishment_id`
- `visitor_reports` — child of establishments keyed by `visitor_report_id`
- `accommodation_reports` — child of establishments keyed by `accommodation_report_id`
- `room_occupancy_details` — child of accommodation reports keyed by `room_occupancy_detail_id`
- `load_log` — batch-level status, counts, validation JSON, timing, and code version
- `rejected_records` — rejected-row audit structure
- `performance_summary` — durable best-month analytical metrics

The Load order is parent to child. The input contract is declared by `TABLES` and `LOAD_COLUMNS` in `pipeline/load.py`; extra transformation columns remain available for analytical summaries but are not inserted into a narrower target schema.

The schema is created with standard-library `sqlite3`, making the implementation reproducible and dependency-free.
