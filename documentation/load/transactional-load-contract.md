# Approved transactional Load

After an approved transformation, run the final stage from this application checkout in **PowerShell**. Set `$run` to the same local run directory used for the successful transformation (see [`USAGE.md`](../../USAGE.md)):

```powershell
py -3.13 main.py load --input-dir (Join-Path $run 'transformed') --handover (Join-Path $run 'transformed\handover.json') --target (Join-Path $run 'loaded.sqlite') --log-dir (Join-Path $run 'load_logs')
```

The loader first checks handover approval, file completeness, expected counts, required keys, duplicate keys, and parent-child references. Only after these checks pass does it open the write transaction. Source tables are loaded in parent-to-child order. Post-load reconciliation and the analytical summary are written before the same transaction commits.

A validation or database error rolls back the transaction and returns `FAILED`/`REJECTED`. Review the JSON result and local load log; do not claim dashboard freshness without reading back the target. The application repository does not bundle the old fixture directories, and the target is local SQLite rather than a production warehouse.
