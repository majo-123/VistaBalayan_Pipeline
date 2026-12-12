# Approved transactional Load

Run the final stage with:

```bash
python3 main.py load \
  --input-dir datasets/success/transformed \
  --handover datasets/success/transformed/handover.json \
  --target /tmp/vistabalayan_reporting.sqlite \
  --log-dir /tmp/vistabalayan-load-logs
```

The loader first checks handover approval, file completeness, expected counts, required keys, duplicate keys, and parent-child references. Only after these checks pass does it open the write transaction. Source tables are loaded in parent-to-child order. Post-load reconciliation and the analytical summary are written before the same transaction commits.

A validation or database error rolls back the transaction and returns `FAILED`/`REJECTED`. The JSON result and load log contain counts and error details without exposing credentials.
