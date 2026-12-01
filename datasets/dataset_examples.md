# Lab 5 ETL Dataset Examples

These two synthetic, AI-generated sample batches demonstrate the ETL contract using the repository's SQLite-compatible transformation output.

- `success/`: valid source CSVs. The transformation run has `APPROVED FOR LOAD` and includes transformed CSV output with normalized dates, derived report fields, and occupancy metrics.
- `failed/`: source CSVs containing deliberate data-quality errors. The transformation run rejects invalid records into `transformation_quarantine.csv` and returns `MANUAL REVIEW`/`WARNING`, so the batch is not approved for loading.

All records are fictional and contain no personal information. The source data is split into the four tables expected by `pipeline/pipeline_config.json`.
