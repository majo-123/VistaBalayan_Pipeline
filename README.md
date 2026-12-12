# VistaBalayan ETL pipeline

Local, standard-library Python ETL for four VistaBalayan tourism tables: `establishments`, `visitor_reports`, `accommodation_reports`, and `room_occupancy_details`. Source reads use Supabase/PostgREST; staging and reporting use **local SQLite**. The dashboard reads only the local loaded reporting database.

**Start here: [USAGE.md](USAGE.md)** — gated live extraction, transformation, loading, dashboard, and preview-first reset.

```text
PostgREST read → raw CSV + final extraction log [APPROVED only]
 → SQLite staging + Stage 1 handover [APPROVED FOR TRANSFORMATION only]
 → transformation + quarantine + handover [APPROVED only]
 → SQLite reporting tables + load audit → local dashboard
```

`MANUAL_REVIEW` and `REJECTED` extraction decisions stop before staging, transformation, and loading. `build-sqlite` requires the final approved extraction log and verifies extracted-file hashes; transformation and load each enforce their own approved handovers.

## Local-only assets and unit tests

- The synthetic `datasets/` folder is **not published** in this repository. Existing local copies are preserved. The optional fixture walkthrough in `USAGE.md` requires an independently retained local copy; a fresh clone can run the live ETL without it.
- The 19 mocked SQA unit cases are kept in the separate private repository [`ninyorico/VistaBalayan_ETL_Unit_Tests`](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests), partitioned among three member issues. Collaborators need access to that repository. This application repository does not contain test files or a test-running workflow.
- PostgreSQL schema and constraint snapshots in `documentation/source_schema.csv` and `documentation/source_constraints.csv` remain because `validate-source-schema` uses them by default; `extract-csv` and `all` can also use them when explicitly passed by flag. Other historical technical narratives may describe proposed warehouse controls that are **not** implemented here.

## Scope and privacy

The dashboard aggregates loaded reports; it does not display raw-source or quarantine rows. It has no sign-in, tracking cookies, third-party assets, or analytics. Do not expose the local dashboard port publicly. Operational access controls, backups, retention execution, Philippine Data Privacy Act compliance, and any public hosting require separate review; see the [draft privacy and terms](documentation/privacy-and-terms.md).
