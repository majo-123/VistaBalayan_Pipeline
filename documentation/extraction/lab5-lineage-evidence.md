# Lab 5 extraction evidence

The extraction stage reads the four configured tourism tables and records the batch run, table name, source row count, output row count, required-column checks, and status in its machine-readable log.

## Handover fields

The extraction handover supplies the parent run identifier consumed by transformation as `parent_run_id`. The extracted CSVs are treated as the immutable Stage 1 input for the local Lab 5 fixtures.

## Scope limitation

The formerly committed success and failed datasets were fictional CSV fixtures; they are now local-only and not distributed with this repository. They do not contain production identifiers or credentials.

## Evidence

- Implementation: `pipeline/extract.py` and `pipeline/staging.py`
- Unit cases: [separate private test repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests), Member 1 (extraction).
- Fixture logs, if retained locally: `datasets/success/logs/` and `datasets/failed/logs/`.
