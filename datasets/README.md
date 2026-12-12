# Lab 5 fixture reproduction

Both committed batches are fictional and contain no personal information.

## Success

Input: `datasets/success/raw/`

Expected transformation: `PASS` / `APPROVED FOR LOAD`

Transformed handover: `datasets/success/transformed/handover.json`

## Failed-quality batch

Input: `datasets/failed/raw/`

Expected transformation: `WARNING` / `MANUAL REVIEW`

Quarantine: `datasets/failed/transformed/transformation_quarantine.csv`

The invalid batch is intentionally not a Load input. It demonstrates rejected rows and preserves a machine-readable log for review.

## Reproduce transformation

Use the repository's normal `transform` command with the fixture SQLite staging database and the corresponding Stage 1 handover. The committed transformed outputs and logs are retained as evidence of the executed fixture runs; they are not hand-authored claims.
