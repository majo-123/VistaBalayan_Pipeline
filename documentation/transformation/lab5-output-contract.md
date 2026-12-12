# Transformation output contract

Transformation produces a canonical CSV for each configured dataset, derived CSV datasets, a machine-readable local run log, and `handover.json`. Outputs preserve source identifiers for lineage and add normalized dates, numeric measures, and derived fields used by the analytics layer.

Invalid records are not silently dropped. They are written to `transformation_quarantine.csv` with the dataset, source record identifier, rule identifier, reason, batch identifier, and review status. Loading is allowed only when the transformation result says `APPROVED`; a `MANUAL_REVIEW` or `REJECTED` handover must not be loaded.

The old synthetic success and failure fixture directories are intentionally **not included** in this published application repository. Implementation is in `pipeline/transform.py` and `pipeline/business.py`; the [separate private SQA repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests) contains mock-backed tests. See [`USAGE.md`](../../USAGE.md) for an isolated local run with approval gates.
