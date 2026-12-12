# Preview by default. Use -Install only in a stable, secured checkout whose
# local .env contains a least-privilege read-only source credential.
[CmdletBinding()]
param(
    [string]$TaskName = 'VistaBalayan ETL',
    [switch]$Install,
    [switch]$Replace
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script = Join-Path $root 'scheduled_etl.py'
$envFile = Join-Path $root '.env'
$python = (Get-Command py.exe -ErrorAction Stop).Source
$zone = (Get-TimeZone).Id
if ($zone -ne 'Singapore Standard Time') {
    throw "Expected the Philippine-time equivalent Windows timezone (Singapore Standard Time); found '$zone'. No task registered."
}
if (-not (Test-Path -LiteralPath $script -PathType Leaf)) { throw "Missing scheduled_etl.py at $script" }
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
[pscustomobject]@{
    Mode = $(if ($Install) { 'install' } else { 'preview only' })
    TaskName = $TaskName
    RunAt = '04:00 daily (local Philippine time)'
    TimeZone = $zone
    Application = $root
    PythonLauncher = $python
    EnvPresent = (Test-Path -LiteralPath $envFile -PathType Leaf)
    ExistingTask = [bool]$existing
    Logon = 'Current user, only while signed in'
} | Format-List
if (-not $Install) { return }
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    throw 'Missing local .env. No task registered; do not place credentials in the repository.'
}
if ($existing -and -not $Replace) { throw "Task '$TaskName' already exists; refusing to overwrite without -Replace." }
# py.exe resolves a real Python 3.13 interpreter; sys.executable is used by the wrapper.
$action = New-ScheduledTaskAction -Execute $python -Argument ('-3.13 "{0}" --run' -f $script) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At '04:00'
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 90) -StartWhenAvailable -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$params = @{ TaskName = $TaskName; Action = $action; Trigger = $trigger; Settings = $settings; Principal = $principal; Description = 'VistaBalayan approved daily ETL snapshot; 04:00 Asia/Manila' }
if ($Replace) { $params.Force = $true }
Register-ScheduledTask @params | Out-Null
$installed = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($installed.State -eq 'Disabled') { throw 'Task registered but disabled; check Task Scheduler.' }
Write-Output "Registered '$TaskName' ($($installed.State)); daily 04:00 Philippine time, signed-in user only. Review schedule-result.json after a supervised test run."
