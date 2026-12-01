# VistaBalayan Pipeline Technical Metadata (Supplemental)

This supplemental file is new evidence. It does not replace or edit the contributor-owned documentation under `documentation/extraction`, `documentation/transformation`, or `documentation/load`.

## Pipeline overview

The pipeline consumes validated VistaBalayan PostgreSQL/Supabase source data, stages the raw handover, transforms it into standardized and business-ready CSV outputs, and loads only an `APPROVED` handover into the local reporting target used for the lab implementation.

## Stage flow

```text
Source PostgreSQL/Supabase
  -> extract-csv (raw CSV + extraction metadata + watermark state)
  -> build-sqlite / validate (validated Stage 1 handover)
  -> transform (standardized CSV + business outputs + quarantine + handover.json)
  -> load (pre-load contract checks + transactional target load + post-load reconciliation)
```

## Technology roles

- Python standard library: orchestration, CSV/JSON processing, validation, hashing, timestamps, and CLI.
- PostgreSQL/Supabase REST source client: source extraction boundary.
- SQLite: reproducible lab staging, quarantine table, load target, audit log, and performance summary.
- Version-controlled files: rules, schema contracts, fixtures, tests, and evidence.

## Lineage metadata

Each Stage 1 run records `pipeline_run_id`, source table, start/end timestamps, status, counts, extraction window, validation result, error information, and duration. Stage 2 requires and verifies the actual Stage 1 `pipeline_run_id` using `parent_run_id`; it emits `transformation_run_id`, `batch_id`, batch window, counts, SHA-256 file manifests, rules version, acceptance decision, and quarantine references. Stage 3 requires `status=APPROVED`, `transformation_run_id`, `batch_id`, record counts, and file hashes.

## Incremental extraction

The implementation accepts a configurable date/timestamp column and exclusive end window. When a watermark file is supplied, the last successful value is loaded separately for every extracted table and is written only after a successful run. Explicit `--window-start` overrides stored state. The watermark state is protected by an atomic lock.

## Load controls

The loader validates filenames, hashes, record counts, key completeness, uniqueness, and parent references before beginning a transaction. It performs insert/update operations, post-load row-count and referential checks, persists load metadata, and rolls back on failure. A successful batch ID cannot be loaded twice.

## Supplemental status

This file records implementation evidence only. The original contributor-owned documentation remains the authoritative process description and is unchanged.
