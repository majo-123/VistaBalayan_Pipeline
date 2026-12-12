# SQA final: 19 unit testing cases

Source: supplied `final_project_sqa.pdf`, pages 2–6. Labels E/T/L are repository navigation aliases, **not** identifiers printed in the PDF. The **19 mocked cases live in the separate private** [`ninyorico/VistaBalayan_ETL_Unit_Tests`](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests) repository: seven in `test/test_member_1.py`, six in `test/test_member_2.py`, and six in `test/test_member_3.py`. The published application repository intentionally contains no `test/` folder. Run discovery **from the test repository** with `PYTHONPATH` pointing to a compatible application checkout, as shown in [`USAGE.md`](../../USAGE.md). Mocked source/DB behavior is separate from a live ETL run.

| Alias | Case name from PDF | Test method | Project-specific expected rule |
|---|---|---|---|
| E1 | Successful Data Retrieval | `test_E1_successful_data_retrieval` | Source values retained in CSV; no trimming in extraction |
| E2 | Data Completeness Validation | `test_E2_data_completeness_validation` | Required fields permit zero missing; at threshold passes, above fails |
| E3 | Data Consistency Validation | `test_E3_data_consistency_validation` | Strict UUID mode rejects date in primary key |
| E4 | Successful Extraction with Valid Data | `test_E4_successful_extraction_with_valid_data` | Approved validation and verified CSV hash allow staging |
| E5 | Empty Source Data Validation | `test_E5_empty_source_data_validation` | Empty required extract is WARNING/MANUAL_REVIEW; staging, transform and load never called |
| T1 | Successful Data Transformation | `test_T1_successful_data_transformation` | Parsed report year/month and calculated visitor total |
| T2 | Missing Value Handling | `test_T2_missing_value_handling` | Missing required report date quarantined under C-06 |
| T3 | Data Type Conversion | `test_T3_data_type_conversion` | Date normalized to ISO and numeric string to integer |
| T4 | Data Standardization | `test_T4_data_standardization` | Establishment type and status map to uppercase canonical values |
| T5 | Invalid Data Handling | `test_T5_invalid_data_handling` | Nonnumeric visitor count quarantined under C-07 |
| T6 | Duplicate Record Handling | `test_T6_duplicate_record_handling` | First primary-key occurrence retained, later occurrence quarantined C-05 |
| L1 | Successful Data Preparation for Loading | `test_L1_successful_data_preparation_for_loading` | Select allowed target columns; add batch ID; ignore extra |
| L2 | Existing Record Validation | `test_L2_existing_record_validation` | Existing primary key is updated, not inserted |
| L3 | New Record Identification | `test_L3_new_record_identification` | Absent key inserted |
| L4 | Database Connection Error Handling | `test_L4_database_connection_error_handling` | Failed connection returns error; insertion never called |
| L5 | Data Integrity Validation | `test_L5_data_integrity_validation` | Orphan relationship rejected before insertion |
| L6 | Successful Loading Validation | `test_L6_successful_loading_validation` | Four valid inputs pass counts, keys and relationships |
| L7 | Loading Failure Handling | `test_L7_loading_failure_handling` | Mocked insert error rolls back transaction |
| L8 | Successful Database Insertion | `test_L8_successful_database_insertion` | Four mocked insert calls, success, commit; no actual DB write |

The PDF does not prescribe a numeric completeness limit, specific fixture rows, or a PostgreSQL adapter. The repository's required-field completeness limit is zero missing. The transformation rejection-rate rule remains `MAX_REJECTION_RATE_PERCENT = 1` in `pipeline/transform.py` (a separate stage gate). SQA case L8 **only** proves the mock; an approved live run needs a separate local target read-back. Synthetic test fixtures in the private test repository do not validate live source connectivity or production-data correctness.
