# Daily ETL scheduling (Windows)

This implements the repository's **proposed** daily 04:00 Philippine-time full snapshot, not a claim that the data owner has approved the submission cutoff. Confirm the cutoff and authorized source access before enabling it. `scheduled_etl.py` performs one run; Windows Task Scheduler supplies the clock. No task is registered merely by cloning the repository.

## Install from a stable checkout

Use **PowerShell** on the machine that will run the ETL (not a temporary Git worktree). Python 3.13 (`py -3.13`) and the repository dependencies must already work. Put the read-only source credential in the checkout's untracked `.env` with restrictive file permissions. Do not commit credentials or enter them in chat. The dashboard reads `pipeline/loaded/vistabalayan_reporting.sqlite` in this same checkout; do not install a task against a different tree without updating the dashboard target.

```powershell
cd C:\path\to\VistaBalayan_Pipeline
py -3.13 scheduled_etl.py                     # preview; no source access or writes
powershell.exe -NoProfile -File .\scripts\install_schedule.ps1  # preview only
powershell.exe -NoProfile -File .\scripts\install_schedule.ps1 -Install
Get-ScheduledTask -TaskName 'VistaBalayan ETL' | Select-Object TaskName,State
```

The installer refuses machines not configured for the Windows `Singapore Standard Time` timezone (the fixed UTC+08 zone used for Manila) and refuses to replace an existing task unless `-Replace` is explicitly supplied. It registers 04:00 *local machine time*, starts missed runs when the machine becomes available, prevents overlapping Task Scheduler instances, and limits a run to 90 minutes. The one-run wrapper also holds an OS-managed lock and times out the ETL subprocess after 60 minutes. The task uses the current user's limited token and **runs only while that user is signed in**. This is not an unattended production service; an approved, least-privilege service account/credential and scheduler setup is required for after-logout operation. A sleeping or powered-off machine will not meet the 04:00 deadline. Do not assume task registration alone verifies source access or a successful run.

## Run, monitor and recover

After source-owner approval, a supervised manual test in PowerShell is `py -3.13 scheduled_etl.py --run`; this **reads the configured live source** and writes local generated data. Do not use it merely to test installation. Test with isolated synthetic inputs first. Task Scheduler's Last Run Result must be zero; inspect the most recent ignored `.verification_run\scheduled\<UTC-run-id>\schedule-result.json` for `SUCCESS`. The same directory keeps the CLI output, logs, raw/staging/transformed artifacts, quarantines and an optional `previous_snapshot.sqlite` backup. Restrict access: these may contain personal data. No run artifacts, raw data, secrets or generated databases are committed.

The wrapper runs `main.py all` through extraction (including the tracked source-schema and constraints contract), staging, validation, transformation and transactional load. A nonzero process exit, unapproved transformation, failed SQLite integrity/foreign-key check, mismatched batch/load audit, or handover-versus-target row counts prevents publication. Each attempt uses a fresh local SQLite candidate. Once verified, the wrapper backs up the current published snapshot (if present), then atomically replaces it; a failure keeps the previous snapshot. The dashboard can keep serving that previous snapshot, but an operator must investigate the failed run before claiming data is current. A locked target on Windows causes publication to fail without deleting the prior target; close readers and retry after review. A `MANUAL_REVIEW` or `FAILED` gate requires authorized reconciliation, not forced approval. Review quarantine counts and the source submission cutoff every day, including runs that succeed with rejected rows.

**Not yet automated:** proactive email/SMS/webhook alerts, missed-run alerting when no process starts, an agreed anomaly threshold for quarantine growth, off-machine encrypted backup, retention/deletion policy for the ignored run directories and backup files, and automatic privilege rotation. Task Scheduler history and local JSON are *pull-based monitoring*, not operator notification. Arrange these controls with the data owner before treating this as a production SLA. The existing `main.py all` uses a full snapshot; incremental watermarks and late arrivals need separate validation. The job does not alter the live source.

`reset_demo.py` previews recognized *manual demo* outputs; it does not remove the scheduled run directory or published dashboard SQLite by default. `--apply --include-reporting-target` explicitly opts into deleting the published target, and must not be used while the scheduler or dashboard is active. Back up and confirm scope first.
