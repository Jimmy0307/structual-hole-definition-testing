<#
.SYNOPSIS
  Request a graceful stop of the offline supervisor.

.DESCRIPTION
  Writes state\STOP. The supervisor stops launching jobs, terminates running cell processes (they resume
  from their last committed checkpoint on the next start), writes a final heartbeat/queue snapshot and exits.
  The STOP file is consumed (renamed STOP.consumed-*) by the supervisor on a graceful exit.
  A pending STOP also prevents the next logon start until start_supervisor.ps1 is run (it clears STOP).

  -Wait N   wait up to N seconds for the supervisor to exit.
  -Disable  also disable the scheduled task SHB_OfflineSupervisor (no restart at next logon).
  -DryRun   print what would be done; change nothing.
#>
[CmdletBinding()]
param(
    [int]$Wait = 0,
    [switch]$Disable,
    [switch]$DryRun,
    [string]$TaskName = "SHB_OfflineSupervisor",
    [string]$Root = ""
)
$ErrorActionPreference = "Stop"
$S = if ($Root) { $Root } else { Split-Path -Parent $PSScriptRoot }
$State = Join-Path $S "state"
$StopFile = Join-Path $State "STOP"
$LockFile = Join-Path $State "supervisor.lock"

function Test-SupervisorAlive {
    if (-not (Test-Path -LiteralPath $LockFile)) { return $false }
    try {
        $lock = Get-Content -LiteralPath $LockFile -Raw | ConvertFrom-Json
        $p = Get-Process -Id ([int]$lock.pid) -ErrorAction Stop
        return ($p.ProcessName -like "python*")
    } catch {
        return $false
    }
}

if ($DryRun) {
    Write-Output "DRY-RUN: would create $StopFile"
    if ($Disable) { Write-Output "DRY-RUN: would run: schtasks /change /tn $TaskName /disable" }
    Write-Output ("DRY-RUN: supervisor currently alive: {0}" -f (Test-SupervisorAlive))
    exit 0
}

New-Item -ItemType Directory -Force -Path $State | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
[System.IO.File]::WriteAllText($StopFile, "stop requested $stamp by $env:USERNAME`n", [System.Text.Encoding]::ASCII)
Write-Output "STOP requested: $StopFile"

if ($Disable) {
    & schtasks.exe /change /tn $TaskName /disable | Write-Output
}

if ($Wait -gt 0) {
    $deadline = (Get-Date).AddSeconds($Wait)
    while ((Get-Date) -lt $deadline -and (Test-SupervisorAlive)) { Start-Sleep -Seconds 2 }
    if (Test-SupervisorAlive) {
        Write-Output "Supervisor still running after $Wait s (it finishes killing children and writing receipts first)."
        exit 1
    }
    Write-Output "Supervisor has stopped."
}
exit 0
