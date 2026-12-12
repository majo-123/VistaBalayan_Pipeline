# Lab 5 extraction evidence

The extraction stage reads the four configured tourism tables and records the batch run, table name, source row count, output row count, required-column checks, and status in its machine-readable log.

## Handover fields

The extraction handover supplies the parent run identifier consumed by transformation as `parent_run_id`. The extracted CSVs are treated as the immutable Stage 1 input for the local Lab 5 fixtures.

## Scope limitation

The committed success and failed datasets are fictional CSV fixtures for reproducible CI. They demonstrate the same table names and column contract as the PostgreSQL extraction path; they do not contain production identifiers or credentials.

## Evidence

- Implementation: `pipeline/extract.py` and `pipeline/staging.py`
- Tests: `test/test_extraction.py` and `test/test_staging.py`
- Fixture logs: `datasets/success/logs/` and `datasets/failed/logs/`
