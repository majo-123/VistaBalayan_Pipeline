# Lab 5 Load Implementation Status

## Runtime metadata

Every load attempt writes `documentation/load/logs/<run_id>.json` with:

- `run_id`, `transformation_run_id`, `batch_id`, and optional `batch_window`
- start/end timestamps and duration
- pre-load and post-load results
- records received, inserted, updated, and rejected
- acceptance decision
- table-level counts
- validation checks
- error code and message when rejected
- `load_code_version`

The SQLite target also stores the same audit contract in `load_log`. A successful batch ID is unique and cannot be loaded again as a successful duplicate.

## Rejected records and retention

The target schema includes `rejected_records` for load-level rejects. Critical validation failures roll back the target transaction; the failure remains in `load_log` and the JSON run log for investigation. Operational retention is documented as 90 days and audit retention as one year. Automated deletion is intentionally not enabled by the lab runner; deletion must be performed by an authorized retention process after the period and any investigation hold have ended.

## Recovery

A failed batch is retried only after its input or target problem is corrected. The same transformed primary keys are used for upsert, and a successful batch ID is blocked from duplicate execution. The loader never re-extracts or re-transforms source data during recovery.

## Retention and access control

Retention is implemented and policy-controlled. `documentation/load/retention-policy.json` defines 30-day extraction/transformation log retention, 90-day Load artifact retention, and one-year audit retention, investigation-hold protection, archive-before-delete, protected directories, and the authorized operators `lab-admin` and `etl-operator`.

`main.py retention` performs a dry run by default. Applying deletion requires `--operator` and rejects names not in the policy allowlist. Expired artifacts are archived under `documentation/archive/retention` by default before deletion. The behavior is covered by unit tests for dry run, authorization failure, archive-before-delete, and deletion.
