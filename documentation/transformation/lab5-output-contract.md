# Transformation output contract

Transformation produces one CSV per configured dataset and a machine-readable run log. Each output preserves source identifiers for lineage and adds normalized dates, normalized numeric measures, and derived fields required by the analytics layer.

Invalid records are not silently dropped. They are written to `transformation_quarantine.csv` with the dataset, source record identifier, rule identifier, reason, batch identifier, and review status. The transformation result is `APPROVED FOR LOAD` only when the acceptance gates pass.

The committed fixtures exercise both paths:

- `datasets/success/` contains valid parent/child keys and approved transformed output.
- `datasets/failed/` contains duplicate/missing keys, invalid values, orphan references, and business-rule inconsistencies; its output is `WARNING`/`MANUAL REVIEW`.

Executable evidence is in `pipeline/transform.py`, `pipeline/business.py`, `test/test_transform_quality.py`, `test/test_business_consistency.py`, and `test/test_acceptance.py`.
