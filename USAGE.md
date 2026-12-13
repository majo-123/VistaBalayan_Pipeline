# VistaBalayan ETL demo: PowerShell walkthrough

Run every command from the root of your `VistaBalayan_Pipeline` checkout in **PowerShell**. This computer uses `py -3.13`; `python` may point to the Microsoft Store alias. The pipeline writes to **local SQLite** only. Choose **one** of the three paths below, or run Reset before switching paths. Do not copy commands that use a live source into a fixture demo.

**Copy only the commands inside the code blocks.** Never paste the `PS C:\...>` prompt, PowerShell's `>>` continuation prompt, printed JSON, or a red error message back into PowerShell. If you see `>>` unexpectedly, press **Ctrl+C** to return to a normal `PS ...>` prompt before pasting a clean command.

## 0. Prepare once

Keep your authorized **read-only** Supabase URL and publishable/anon key in the Git-ignored local `.env`. If you do not have `.env`, copy `.env.example` to `.env` and edit it locally; do not paste keys into chat or commit them. Rotate any previously exposed key. Fixture demonstrations below require **no** `.env`.

```powershell
# Only if .env does not already exist:
Copy-Item .env.example .env
py -3.13 -m unittest discover -s test -p 'test_*.py' -v
```

The seven local SQA tests use mocks. They do not establish that your live source can be read. **Do not overwrite an existing `.env` with the copy command.**

### Run the seven local SQA unit tests

```powershell
cd C:\Users\banco\VistaBalayan_Pipeline
py -3.13 -m unittest discover -s test -p "test_*.py" -v

```

Expected final line: `Ran 7 tests` followed by `OK`. This uses only mocks and temporary files; it does **not** run extraction or change the loaded database. The other member cases remain in the separate private SQA repository.


## A. Live source, step by step: extraction → staging → transformation → loading

This reads the four configured Supabase tables (no source writes). Run these in the **same PowerShell window**: the `$extract` and `$stage1` variables are needed later. Inspect each result; if any gate fails, **stop**, investigate, and do not run subsequent steps. The `throw` lines enforce that in a pasted session.

**1. Check the source connection** (optional, read-only):

```powershell
py -3.13 main.py test-connection --env .env
```

**2. Extract CSVs and check approval:**

```powershell
$extract = py -3.13 main.py extract-csv --env .env --output-dir pipeline/raw --log-dir documentation/logs | ConvertFrom-Json
$extract | Select-Object overall_status, acceptance_decision, pipeline_run_id, log_path | Format-List
if ($LASTEXITCODE -ne 0 -or $extract.acceptance_decision -ne 'APPROVED') { throw 'Extraction not approved; STOP before staging/transform/load.' }
```

The four generated CSVs go to `pipeline/raw/`; the exact extraction-log path appears above. `MANUAL_REVIEW` or `REJECTED` means **stop**; do not edit the log or handover to force approval.

If the decision is `MANUAL_REVIEW`, inspect **counts and check names only** from the exact log returned above (do not print source rows):

```powershell
$report = Get-Content -LiteralPath $extract.log_path -Raw | ConvertFrom-Json
$report.tables.PSObject.Properties | ForEach-Object { [pscustomobject]@{ Table = $_.Name; Status = $_.Value.status; Rows = $_.Value.records_extracted; Checks = ($_.Value.validation_issues | ForEach-Object { $_.check }) -join ',' } } | Format-Table -AutoSize
```

If a required table has zero visible rows, the extractor records `empty_extract` and stops. This may mean no reports exist **or** that the read-only key cannot see them under source access rules; the extraction log alone cannot distinguish those cases. Verify source row counts and access with an authorized administrator. Do **not** bypass the approval gate, invent reports, or run staging validation without an approved staging build. For a dashboard demonstration without live reports, use the synthetic **success fixture in section C**, labeling its data as demo data.

**3. Build the staging SQLite database using that exact extraction log:**

```powershell
$stage1 = py -3.13 main.py build-sqlite --extraction-log $extract.log_path --raw-dir pipeline/raw --sqlite-output pipeline/processed/vistabalayan_staging.sqlite --log-dir documentation/logs | ConvertFrom-Json
$stage1 | Select-Object overall_status, acceptance_decision, pipeline_run_id, handover_path, sqlite_output | Format-List
if ($LASTEXITCODE -ne 0 -or $stage1.overall_status -ne 'PASS' -or $stage1.acceptance_decision -ne 'APPROVED FOR TRANSFORMATION') { throw 'Stage 1 not approved; STOP.' }
```

This creates **`documentation/logs/stage1-handover.md`**. The pre-existing `documentation/transformation/stage1-handover.md` is a **tracked historical REJECTED example**, not your new run; never use it as the stage input.

**4. Validate staging:**

```powershell
$validation = py -3.13 main.py validate --sqlite-output pipeline/processed/vistabalayan_staging.sqlite --log-dir documentation/logs | ConvertFrom-Json
$validation | Select-Object overall_status, log_path | Format-List
if ($LASTEXITCODE -ne 0 -or $validation.overall_status -ne 'PASS') { throw 'Stage 1 validation failed; STOP.' }
```

**5. Transform the approved Stage 1 run, preserving its actual run ID:**

```powershell
$transformation = py -3.13 main.py transform --parent-run-id $stage1.pipeline_run_id --stage1-results $stage1.handover_path --raw-dir pipeline/raw --sqlite-output pipeline/processed/vistabalayan_staging.sqlite --transform-output pipeline/transformed --log-dir documentation/transformation/logs | ConvertFrom-Json
$transformation | Select-Object overall_status, acceptance_decision, quarantine_count, handover_manifest | Format-List
if ($LASTEXITCODE -ne 0 -or $transformation.overall_status -ne 'PASS' -or $transformation.acceptance_decision -ne 'APPROVED') { throw 'Transformation not approved; STOP before loading.' }
```

**6. Load to the local reporting SQLite database:**

```powershell
$loaded = py -3.13 main.py load --input-dir pipeline/transformed --handover pipeline/transformed/handover.json --target pipeline/loaded/vistabalayan_reporting.sqlite --log-dir pipeline/load_logs | ConvertFrom-Json
$loaded | Select-Object status, acceptance_decision, records_received, records_inserted, log_path | Format-List
if ($LASTEXITCODE -ne 0 -or $loaded.status -ne 'SUCCESS') { throw 'Load failed; do not claim data is on the dashboard.' }
```

Then continue to **D. Dashboard**. Re-loading the same approved batch is intentionally refused; use Reset before repeating a demo, after backing up evidence you need.

## B. Live source in one command

This performs extraction, staging, validation, transformation, and loading with the same approval gates as A. It reads the configured **live** source from `.env`, not `datasets/`:

```powershell
py -3.13 main.py all
```

Check that the returned JSON ends with `"overall_status": "PASS"` and `"stage": "complete"`. On a rejected/manual-review extraction or transformation, `all` stops before loading and exits nonzero. Its default output is `pipeline/loaded/vistabalayan_reporting.sqlite`. If you need the longer command with explicit paths, use `py -3.13 main.py all --help`; the defaults above are identical to those paths. Then continue to **D. Dashboard**.

### Detailed console output and unit tests

From the repository root in PowerShell, run **unit tests only** (no source extraction or ETL load):

```powershell
py -3.13 -B main.py unit-tests
```

This prints each member's actual test-case outcome and group totals. These tests use mocks, fixtures, and temporary SQLite; they are not evidence of a live ETL run.

For a **live-source ETL run** with stage-by-stage console output, use `py -3.13 -B main.py all --detailed`. Add `--run-tests` only when you also want the unit tests after a successful load and target read-back. Without `--detailed`, `all` retains JSON output. Do not run `all` merely to preview the format: it reads the configured source and writes local ETL outputs.

## C. Offline dataset demonstrations (no Supabase access)

The `datasets/` folder is **local only and is not published in this repository**. The following offline commands work only if you already have the authorized local synthetic fixtures in `datasets/success/` and `datasets/failed/`, including their Stage 1 handovers. They start at **transformation**, not extraction, and do not prove a live extraction works. Use the success batch to put demo data on the dashboard; the failed-quality batch must **not** be loaded. The missing staging path forces transformation to read the fixture raw CSVs.

**Success fixture: transform, approve, load:**

```powershell
$demo = py -3.13 main.py transform --parent-run-id EXT_LAB5_SUCCESS_20261128 --stage1-results datasets/success/stage1-handover.md --raw-dir datasets/success/raw --sqlite-output pipeline/processed/fixture-staging-absent.sqlite --transform-output pipeline/transformed --log-dir documentation/transformation/logs | ConvertFrom-Json
$demo | Select-Object overall_status, acceptance_decision, handover_manifest | Format-List
if ($LASTEXITCODE -ne 0 -or $demo.acceptance_decision -ne 'APPROVED') { throw 'Success fixture not approved; STOP.' }
$demoLoad = py -3.13 main.py load --input-dir pipeline/transformed --handover pipeline/transformed/handover.json --target pipeline/loaded/vistabalayan_reporting.sqlite --log-dir pipeline/load_logs | ConvertFrom-Json
$demoLoad | Select-Object status, records_inserted, log_path | Format-List
if ($LASTEXITCODE -ne 0 -or $demoLoad.status -ne 'SUCCESS') { throw 'Demo load failed.' }
```

**Failed-quality fixture: transform, review, STOP (no load):**

```powershell
$failed = py -3.13 main.py transform --parent-run-id EXT_LAB5_FAILED_20261128 --stage1-results datasets/failed/stage1-handover.md --raw-dir datasets/failed/raw --sqlite-output pipeline/processed/fixture-staging-absent.sqlite --transform-output pipeline/transformed/failed-demo --log-dir documentation/transformation/logs | ConvertFrom-Json
$failed | Select-Object overall_status, acceptance_decision, quarantine_count, handover_manifest | Format-List
if ($failed.acceptance_decision -ne 'MANUAL_REVIEW') { throw 'Unexpected failed-fixture decision; inspect output.' }
# Inspect pipeline/transformed/failed-demo/transformation_quarantine.csv and handover.json.
# STOP here: MANUAL_REVIEW is not approved for load, even though some rows were transformed.
```

For this fixture, an exit code of **1 is expected** because the overall result is `WARNING` / `MANUAL_REVIEW`. The expected result is **five quarantined rows**. This failed demo uses a separate output directory, so it does not replace an approved success handover or the dashboard data. If you have just run a live load, do not present the success fixture's dashboard numbers as live.

## D. Dashboard (after a successful load)

In a **second PowerShell window** in the repository, run:

```powershell
py -3.13 dashboard.py --db pipeline/loaded/vistabalayan_reporting.sqlite
```

Open **http://127.0.0.1:8765/** on the same computer. Keep that PowerShell window open while viewing; press **Ctrl+C** there to stop the server. The dashboard reads only the loaded local SQLite database. It shows an empty state before a successful load; the failed fixture alone will **not** populate it. “Best visitor month” is the highest sum of loaded visitors by report month. This dashboard has no authentication; never expose its port publicly.

## E. Reset generated demo files, then start over

**First stop the dashboard with Ctrl+C.** Back up any live-run CSVs, databases, or logs you need: this reset intentionally deletes the recognized local generated files from both live and fixture runs. It never deletes `.env`, `datasets/`, source schema files, unknown user files, or the **tracked historical** `documentation/transformation/stage1-handover.md` (which will still exist afterward). It does **not** reset your Supabase source.

Preview the exact paths first:

```powershell
py -3.13 reset_demo.py
```

After reviewing the list, delete **only those listed files**:

```powershell
py -3.13 reset_demo.py --apply
```

Run the preview again to verify it says no recognized generated files. Then choose A, B, or C for the next demo. If your dashboard was left running, Windows may lock the SQLite database: stop it and retry; the script never deletes the entire `pipeline` or `documentation` directories.


Scheduling

PowerShell
   py -3.13 scheduled_etl.py
   powershell.exe -NoProfile -File .\scripts\install_schedule.ps1
   powershell.exe -NoProfile -File .\scripts\install_schedule.ps1 -Install
   Get-ScheduledTask -TaskName 'VistaBalayan ETL' |
     Select-Object TaskName, State


PowerShell
   py -3.13 scheduled_etl.py --run


RUN ETL one command
py -3.13 main.py all

DASHBOARD
py -3.13 dashboard.py

UNIT TEST CASES
py -3.13 -m unittest discover -s test -p 'test_*.py' -v

reset for another demo
py -3.13 reset_demo.py --apply

