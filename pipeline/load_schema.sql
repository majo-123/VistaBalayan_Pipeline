-- Lab 5 target/audit contract (SQLite-compatible subset).
-- Production PostgreSQL deployment should translate TEXT types and add the
-- configured reporting schema without changing the batch contract.
CREATE TABLE IF NOT EXISTS load_log (
  run_id TEXT PRIMARY KEY,
  transformation_run_id TEXT NOT NULL,
  batch_id TEXT NOT NULL UNIQUE,
  batch_window TEXT,
  status TEXT NOT NULL,
  records_received INTEGER NOT NULL DEFAULT 0,
  records_inserted INTEGER NOT NULL DEFAULT 0,
  records_updated INTEGER NOT NULL DEFAULT 0,
  records_rejected INTEGER NOT NULL DEFAULT 0,
  load_start_ts TEXT NOT NULL,
  load_end_ts TEXT,
  load_duration_sec REAL,
  load_code_version TEXT NOT NULL,
  error_code TEXT,
  error_message TEXT,
  validation_json TEXT
);

CREATE TABLE IF NOT EXISTS rejected_records (
  rejection_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  batch_id TEXT NOT NULL,
  table_name TEXT NOT NULL,
  source_record_id TEXT,
  reason TEXT NOT NULL,
  rejected_at TEXT NOT NULL
);
