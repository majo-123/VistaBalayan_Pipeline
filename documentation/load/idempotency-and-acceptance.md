# Idempotency and acceptance evidence

Load uses `batch_id` as the batch identity and the transformed primary key as the row match key. A successful batch is recorded in `load_log`; attempting to load the same successful batch again is rejected before inserting duplicate rows.

After the write phase, the loader checks target row counts and referential integrity. The result reports `pre_load_result`, `post_load_result`, record counts, acceptance decision, and the path to the machine-readable local log.

The application repository contains only the seven local Member 1 tests in `test/test_sqa_19_cases.py`. See the [separate private 19-case SQA repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests) for the complete mocked suite, including loading and failure-handling tests. These cases do not replace an approved live-run target read-back.
