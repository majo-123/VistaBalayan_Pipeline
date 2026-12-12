# Idempotency and acceptance evidence

Load uses `batch_id` as the batch identity and the transformed primary key as the row match key. A successful batch is recorded in `load_log`; attempting to load the same successful batch again is rejected before inserting duplicate rows.

After the write phase, the loader checks target row counts and referential integrity. The result reports `pre_load_result`, `post_load_result`, record counts, acceptance decision, and the path to the machine-readable log.

Tests covering this contract:

- `test/test_idempotency.py`
- `test/test_preload_validation.py`
- `test/test_output_contract.py`
- `test/test_load.py`
