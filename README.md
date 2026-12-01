# VistaBalayan Tourism Data Analytics and Decision Support Pipeline

## Overview

The VistaBalayan pipeline implements a local, evidence-backed Extract, Transform, and Load (ETL) workflow for tourism data from the VistaBalayan PostgreSQL/Supabase source. The supported source datasets are:

- `establishments`
- `visitor_reports`
- `accommodation_reports`
- `room_occupancy_details`

The executable implementation separates source extraction and validation, Stage 1 handover, transformation and quarantine, and approved-handover loading. Local verification uses SQLite fixtures; production PostgreSQL behavior remains an environment-dependent gate.

```text
VistaBalayan PostgreSQL/Supabase source
          |
          v
   1. Extract and validate
      full/incremental windows, profiling, metadata
          |
          v
   Stage 1 handover
      APPROVED / rejected
          |
          v
   2. Transform and validate
      cleaning, standardization, business rules, quarantine
          |
          v
   Transformation handover
      APPROVED / MANUAL_REVIEW / REJECTED
          |
          v
   3. Load approved outputs
      transaction, reconciliation, audit, performance summary
          |
          v
   SQLite reporting target for local verification
```

## Current implementation status

- **Extraction:** implemented and locally tested, including source-schema validation, full/incremental windows, independent table watermarks, metadata, and acceptance decisions.
- **Transformation:** implemented and locally tested, including profiling, cleaning, standardization, business rules, dimensional/aggregate outputs, lineage, quarantine lifecycle metadata, and acceptance decisions.
- **Loading:** implemented and locally tested, including approved-handover checks, SHA-256/count validation, transactional writes, rollback safety, duplicate-batch protection, reconciliation, audit logging, performance summaries, and retention controls.
- **Automated regression suite:** 40 tests passing.
- **Production PostgreSQL/Supabase verification:** not claimed from fixtures; requires the authorized production environment.
- **Downstream readiness:** demonstrated through Load completeness, reconciliation, referential-integrity, audit, lineage, and performance-summary checks. A dashboard is not required by the Load stage itself.

## Primary commands

```text
python3 -m unittest discover -s test -p 'test_*.py'
python3 main.py validate-source-schema --raw-dir datasets/success/raw
python3 main.py transform --parent-run-id <actual-stage1-run-id> --stage1-results <stage1-handover.md> --raw-dir <raw-dir> --sqlite-output <staging.sqlite> --transform-output <output-dir>
python3 main.py load --input-dir <output-dir> --handover <output-dir>/handover.json --target <target.sqlite>
python3 main.py retention --root .
```

The transformation command requires the actual Stage 1 handover path and matching `--parent-run-id`; this prevents lineage mismatches and prevents loading data from an unapproved handover.

## Fixture evidence

- `datasets/success`: produces `APPROVED`, then loads successfully.
- `datasets/failed`: produces `MANUAL_REVIEW`, writes quarantine lifecycle records, and is rejected by Load.
- A successful batch ID cannot be loaded twice.
- Retention is dry-run by default; archive-before-delete and investigation holds are enforced by policy.

## Documentation

- Supplemental implementation/evidence mapping: `documentation/criteria-compliance/criteria-matrix.md`
- Fresh verification record: `documentation/criteria-compliance/verification-results.json`
- Retention policy: `documentation/load/retention-policy.json`
- Contributor-owned stage documents are preserved separately and are not rewritten by this implementation audit.
