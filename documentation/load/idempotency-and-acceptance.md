# Idempotency and acceptance evidence

Load uses `batch_id` as the batch identity and the transformed primary key as the row match key. A successful batch is recorded in `load_log`; attempting to load the same successful batch again is rejected before inserting duplicate rows.

After the write phase, the loader checks target row counts and referential integrity. The result reports `pre_load_result`, `post_load_result`, record counts, acceptance decision, and the path to the machine-readable log.

The old test files listed in earlier versions of this document are not in this repository. The separate [private unit-test repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests) contains the current SQA loading cases; verify actual target read-back separately because mocked tests do not establish a completed live load.
