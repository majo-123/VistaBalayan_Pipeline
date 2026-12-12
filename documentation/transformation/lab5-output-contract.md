# Transformation output contract

Transformation produces one CSV per configured dataset and a machine-readable run log. Each output preserves source identifiers for lineage and adds normalized dates, normalized numeric measures, and derived fields required by the analytics layer.

Invalid records are not silently dropped. They are written to `transformation_quarantine.csv` with the dataset, source record identifier, rule identifier, reason, batch identifier, and review status. The transformation result has `acceptance_decision: APPROVED` only when the acceptance gates pass.

Locally retained fixtures can exercise both paths; they are not included in this repository:

- `datasets/success/` contains valid parent/child keys and approved transformed output.
- `datasets/failed/` contains duplicate/missing keys, invalid values, orphan references, and business-rule inconsistencies; its output is `WARNING`/`MANUAL REVIEW`.

Implementation is in `pipeline/transform.py` and `pipeline/business.py`. The current 19 mocked SQA cases live in the [separate private test repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests).
