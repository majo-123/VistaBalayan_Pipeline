# VistaBalayan ETL and dashboard: local PowerShell guide

This application snapshot comes from `ninyorico/VistaBalayan_Pipeline_Revised` with the dataset and test folders excluded. The **separate private** [SQA test repository](https://github.com/ninyorico/VistaBalayan_ETL_Unit_Tests) contains the 19 mocked unit cases. The source repository's historical README and stage narratives may mention fixture folders or a test suite that are **not included in this application checkout**. Use this guide for the published CLI commands.

Use **PowerShell** in this repository. On the verified Windows machine, use `py -3.13`, not the Microsoft Store `python` alias. Copy only command lines from the code blocks, not the `PS ...>` prompt or printed JSON. The ETL reads the live source through Supabase/PostgREST and writes raw CSV, staging, transformed outputs, logs, and reporting SQLite **locally**. It does not write to the source database.

## Prepare

Keep an authorized read-only Supabase URL and publishable/anon key in a Git-ignored local `.env`; **do not commit or print the credentials**. Copy `.env.example` only if `.env` does not exist, then configure the copy privately:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
py -3.13 main.py test-connection --env .env
```

A passing connection test is not proof that all report tables have visible rows. If an extraction returns `MANUAL_REVIEW`, stop and investigate source counts/access; do not change approval statuses to force subsequent stages.

## Full ETL in one command (new isolated local output directory)

```powershell
$run = Join-Path (Get-Location) ('.verification_run\run-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
py -3.13 main.py all --env .env --raw-dir (Join-Path $run 'raw') --sqlite-output (Join-Path $run 'staging.sqlite') --log-dir (Join-Path $run 'logs') --transform-output (Join-Path $run 'transformed') --load-target (Join-Path $run 'loaded.sqlite') --load-log-dir (Join-Path $run 'load_logs')
if ($LASTEXITCODE -ne 0) { throw 'ETL stopped at a gate; inspect this run directory and do not start the dashboard as if a new load succeeded.' }
```

`all` runs extraction → staging → validation → transformation → load, stopping if an approval gate fails. Check the emitted JSON for `"overall_status": "PASS"` and `"stage": "complete"`; read the actual handover and load log under `$run` to confirm lineage and counts. The date window in a handover is not an automatic schedule. To start the dashboard in **a second PowerShell window**, use the actual `$run` directory created above (set its path again in that second window):

```powershell
$run = '<absolute path to the successful run directory>'
py -3.13 dashboard.py --db (Join-Path $run 'loaded.sqlite') --port 8765
```

Open `http://127.0.0.1:8765/` on the same machine; press `Ctrl+C` to stop the server. The dashboard reads the local reporting SQLite in read-only mode and has no sign-in; do not expose this port publicly. It shows an empty state before a successful load.

## Run each ETL stage separately

Use one PowerShell window and a fresh local directory. Keep the exact extraction log and Stage 1 run ID returned by the previous commands; do not use a historical handover or invent an ID.

```powershell
$run = Join-Path (Get-Location) ('.verification_run\staged-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$extract = py -3.13 main.py extract-csv --env .env --output-dir (Join-Path $run 'raw') --log-dir (Join-Path $run 'logs') | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $extract.acceptance_decision -ne 'APPROVED') { throw 'Extraction not approved. Stop.' }
$stage1 = py -3.13 main.py build-sqlite --extraction-log $extract.log_path --raw-dir (Join-Path $run 'raw') --sqlite-output (Join-Path $run 'staging.sqlite') --log-dir (Join-Path $run 'logs') | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $stage1.overall_status -ne 'PASS' -or $stage1.acceptance_decision -ne 'APPROVED FOR TRANSFORMATION') { throw 'Staging not approved. Stop.' }
$validation = py -3.13 main.py validate --sqlite-output (Join-Path $run 'staging.sqlite') --log-dir (Join-Path $run 'logs') | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $validation.overall_status -ne 'PASS') { throw 'Staging validation failed. Stop.' }
$transformation = py -3.13 main.py transform --parent-run-id $stage1.pipeline_run_id --stage1-results $stage1.handover_path --raw-dir (Join-Path $run 'raw') --sqlite-output (Join-Path $run 'staging.sqlite') --transform-output (Join-Path $run 'transformed') --log-dir (Join-Path $run 'logs') | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $transformation.overall_status -ne 'PASS' -or $transformation.acceptance_decision -ne 'APPROVED') { throw 'Transformation not approved. Stop.' }
$loaded = py -3.13 main.py load --input-dir (Join-Path $run 'transformed') --handover (Join-Path $run 'transformed\handover.json') --target (Join-Path $run 'loaded.sqlite') --log-dir (Join-Path $run 'load_logs') | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $loaded.status -ne 'SUCCESS') { throw 'Loading failed. Stop.' }
$extract | Select-Object overall_status, acceptance_decision, pipeline_run_id, log_path
$transformation | Select-Object overall_status, acceptance_decision, run_id, batch_id, quarantine_count
$loaded | Select-Object status, records_inserted, log_path
```

A rejected/`MANUAL_REVIEW` extraction or transformation **must not** be loaded. Do not confuse a tracked historical `documentation/transformation/stage1-handover.md` with this run's generated `logs/stage1-handover.md`. Raw/local logs may contain personal data; review them only in an authorized local environment.

## SQA unit tests (separate repository)

Clone the private `ninyorico/VistaBalayan_ETL_Unit_Tests` repository as a sibling directory and obtain access from its owner. From this application directory in PowerShell:

```powershell
$app = (Get-Location).Path
Set-Location '..\VistaBalayan_ETL_Unit_Tests'
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = $app
    py -3.13 -m unittest discover -s test -p 'test_*.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'SQA unit tests failed.' }
} finally {
    if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue } else { $env:PYTHONPATH = $previousPythonPath }
}
```

Those **19 mocked tests** are not a live extraction or a production load. The application repository has no `test/` directory or bundled fixture datasets.

## Daily schedule and demo reset

See [scheduling.md](documentation/scheduling.md) for the daily 04:00 Philippine-time Task Scheduler installer, prerequisites, snapshot approval/read-back gates, monitoring, and limitations. The task is **not enabled by cloning this repository**. From a stable checkout in PowerShell, preview with `py -3.13 scheduled_etl.py` and `powershell.exe -NoProfile -File .\scripts\install_schedule.ps1`; install only after the data owner approves the cutoff and local read-only `.env` is securely configured. The installed task runs only while its user is signed in; it is not an unattended production SLA.

To preview only recognized manual demo outputs, run `py -3.13 reset_demo.py`. `--apply` deletes the listed demo files after review, but deliberately preserves `.env`, `datasets/`, scheduled run evidence, and the published reporting SQLite. The published target requires a separate explicit `--include-reporting-target` opt-in with `--apply`; back it up and stop the dashboard/scheduler first. Neither reset option deletes the scheduled run directory automatically.
