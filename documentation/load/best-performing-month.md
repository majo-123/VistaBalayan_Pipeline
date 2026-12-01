# Best-performing-month Load summary

The final Load stage calculates and persists two metrics from the approved transformed handover:

- `best_month_by_visitors`: maximum monthly sum of `total_visitors` across the batch.
- `best_month_by_occupancy`: maximum weighted monthly occupancy, calculated as `SUM(occupied_rooms) / SUM(total_rooms) * 100`.

The result is written to SQLite table `performance_summary` in the same transaction as the four source target tables. The summary is also returned in the Load JSON result and recorded in the Load audit log.

Tie-breaking is deterministic: when metric values are equal, the earliest `(report_year, report_month)` is selected. Months with zero total rooms are excluded from occupancy ranking rather than causing division by zero.

Example query:

```sql
SELECT metric_name, report_year, report_month, metric_value
FROM performance_summary
ORDER BY metric_name;
```

This is a Load-stage reporting persistence feature. Load consumes only the approved transformation handover and does not re-extract or re-transform source data.
