# Extraction, Transformation, and Load Criteria Evidence

This is a new supplemental evidence file. It does not modify the original documentation from `majo-123` or `FRONTEND-CASANOVA`.

## Extraction criteria

- Source tables and required columns: implemented and checked by source-contract validation.
- Full/incremental extraction: implemented as a configurable incremental window with per-table persisted watermarks.
- Extraction metadata: emitted with run ID, table, timestamps, status, counts, window, validation, errors, and duration.
- Validation: required columns, identifiers, uniqueness, UUID checks where configured, and record counts are checked.
- Handover: raw datasets and metadata remain separate from transformation business rules.
- Acceptance: `APPROVED`, `MANUAL_REVIEW`, and `REJECTED` follow the extraction documentation terminology.

## Transformation criteria

- Stage 1 lineage: actual `parent_run_id` is required and must match the Stage 1 handover.
- Profiling: observed counts and percentages are emitted in the transformation result; documentation estimates are not rewritten.
- Cleaning and standardization: required fields, dates, numeric measures, whitespace, identifiers, and relationship rules are validated.
- Business rules: visitor totals, accommodation room limits, occupancy measures, monthly aggregation, and reconciliation are checked.
- Quarantine: rejected rows retain run, batch, source dataset, source key, original record, rule ID, reason, timestamp, review status, retention date, reviewer fields, and hold state.
- Acceptance: output status is `APPROVED`, `MANUAL_REVIEW`, or `REJECTED`; only `APPROVED` is handed to Load.
- Handover: manifest includes parent run, transformation run, batch, window, counts, file hashes, rules version, and acceptance owner.

## Load criteria

**Scope interpretation:** The Load objective is to load the validated and transformed handover into the target SQLite database/data warehouse and demonstrate that the loaded data is complete, accurate, traceable, and ready to support downstream reports, dashboards, or analysis. This criterion does **not** require the ETL repository itself to implement a dashboard or presentation. Downstream consumer applications are separate deliverables unless another explicit rubric criterion requires them.

- Input contract: only approved transformed handovers are accepted.
- Pre-load validation: required files, SHA-256 hashes, counts, keys, uniqueness, and referential integrity are checked.
- Transaction safety: load uses a transaction and rolls back on failure.
- Idempotency: a successfully loaded batch ID is rejected on rerun.
- Post-load validation: row counts and referential integrity are reconciled.
- Auditability: load log includes run, transformation run, batch, window, status, counts, duration, version, and validation JSON.
- Performance summary: best visitor month and best occupancy month are persisted.
- Retention: extraction/transformation operational logs use 30 days; Load operational artifacts use 90 days; audit records use 365 days; archive-before-delete and investigation holds are enforced.

## Verification commands

```text
python -m unittest discover -s test -p 'test_*.py'
python main.py validate-source-schema --raw-dir datasets/success/raw
python main.py transform --parent-run-id <actual-stage1-run-id> --sqlite-path <staging.sqlite> --output-dir <output-dir>
python main.py load --input-dir <output-dir> --handover <output-dir>/handover.json --target <target.sqlite>
python main.py retention --root .
```

The final report records the actual outputs from these commands after verification.
