<#
.SYNOPSIS
  Start the offline structural-hole supervisor in the background (no window, no network, no admin).

.DESCRIPTION
  Clears a pending STOP request, then launches pythonw.exe -B supervisor.py hidden.
  The supervisor itself refuses to start twice (state\supervisor.lock, PID + process start time),
  so running this script while a supervisor is alive is harmless (the new copy exits with code 10).

  -DryRun     plan once against a read-only copy of the queue, write logs\dry_run\DRY_RUN_*.json, launch nothing.
  -Foreground run in this console with python.exe (Ctrl+C = graceful stop).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File start_supervisor.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File start_supervisor.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [string]$Config = "",
    [int]$MaxParallel = 0,
    [switch]$DryRun,
    [switch]$Foreground,
    [string]$PythonDir = "C:\Program Files\Python314"
)
$ErrorActionPreference = "Stop"
$S = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $S "supervisor\supervisor.py"
$Python = Join-Path $PythonDir "python.exe"
$PythonW = Join-Path $PythonDir "pythonw.exe"
$StopFile = Join-Path $S "state\STOP"

foreach ($p in @($Script, $Python, $PythonW)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "Missing required file: $p" }
}

$argList = @("-B", "`"$Script`"")
if ($Config) { $argList += @("--config", "`"$Config`"") }
if ($MaxParallel -gt 0) { $argList += @("--max-parallel", "$MaxParallel") }

if ($DryRun) {
    $argList += "--dry-run"
    Write-Output ("DRY-RUN: `"{0}`" {1}" -f $Python, ($argList -join " "))
    $proc = Start-Process -FilePath $Python -ArgumentList $argList -WorkingDirectory $S -NoNewWindow -Wait -PassThru
    Write-Output ("DRY-RUN exit code: {0} (no job launched, live queue untouched)" -f $proc.ExitCode)
    exit $proc.ExitCode
}

if (Test-Path -LiteralPath $StopFile) {
    $cleared = Join-Path $S ("state\STOP.cleared-{0}" -f (Get-Date -Format "yyyyMMddTHHmmss"))
    Move-Item -LiteralPath $StopFile -Destination $cleared
    Write-Output "Cleared pending STOP request -> $cleared"
}

if ($Foreground) {
    Write-Output ("Foreground: `"{0}`" {1}" -f $Python, ($argList -join " "))
    $proc = Start-Process -FilePath $Python -ArgumentList $argList -WorkingDirectory $S -NoNewWindow -Wait -PassThru
    exit $proc.ExitCode
}

$proc = Start-Process -FilePath $PythonW -ArgumentList $argList -WorkingDirectory $S -WindowStyle Hidden -PassThru
Write-Output ("Supervisor launched: pid={0}. Check with status.ps1 (heartbeat at {1})." -f $proc.Id, (Join-Path $S "state\heartbeat.json"))
exit 0
