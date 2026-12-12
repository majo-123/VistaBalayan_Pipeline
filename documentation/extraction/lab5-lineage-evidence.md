# Lab 5 extraction evidence

The extraction stage reads the four configured tourism tables and records the batch run, table name, source row count, output row count, required-column checks, and status in its machine-readable local log.

## Handover fields

An approved extraction log is required to build the local SQLite staging database. The Stage 1 handover carries the actual parent run identifier consumed by transformation as `parent_run_id`. The CSVs and handover generated during a run must match; a historical handover is not evidence of a new extraction.

## Scope limitation

The published application repository does **not** include fixture datasets or unit tests. The removed synthetic fixture artifacts were not production submissions; any retained local copies must remain clearly labeled as examples. Run the current live-source path only with authorized read-only access and follow the approval gates in [`USAGE.md`](../../USAGE.md).

## Evidence

- Implementation: `pipeline/extract.py` and `pipeline/staging.py`.
- Separate mock-backed SQA suite: [`ninyorico/VistaBalayan_ETL_Unit_Tests`](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests).
- A fresh run's extraction and staging logs are written to the operator's chosen local log directory, not committed here.
