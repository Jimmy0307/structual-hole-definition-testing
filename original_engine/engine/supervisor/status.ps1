<#
.SYNOPSIS
  Show offline supervisor status: liveness, heartbeat age, job counts, accepted cells, blocked jobs.
  Read-only. -Json prints the raw heartbeat and progress files.
#>
[CmdletBinding()]
param([switch]$Json, [string]$Root = "")
$ErrorActionPreference = "Stop"
$S = if ($Root) { $Root } else { Split-Path -Parent $PSScriptRoot }
$State = Join-Path $S "state"
$HeartbeatFile = Join-Path $State "heartbeat.json"
$ProgressFile = Join-Path $State "progress.json"
$LockFile = Join-Path $State "supervisor.lock"

function Read-JsonFile([string]$Path) {
    for ($i = 0; $i -lt 5; $i++) {
        try { return (Get-Content -LiteralPath $Path -Raw -ErrorAction Stop | ConvertFrom-Json) } catch { Start-Sleep -Milliseconds 200 }
    }
    return $null
}

if (-not (Test-Path -LiteralPath $HeartbeatFile)) {
    Write-Output "No heartbeat yet ($HeartbeatFile). The supervisor has never run here."
    exit 1
}
$hb = Read-JsonFile $HeartbeatFile
$pg = if (Test-Path -LiteralPath $ProgressFile) { Read-JsonFile $ProgressFile } else { $null }
if ($Json) {
    Get-Content -LiteralPath $HeartbeatFile -Raw
    if ($pg) { Get-Content -LiteralPath $ProgressFile -Raw }
    exit 0
}

$alive = $false
if (Test-Path -LiteralPath $LockFile) {
    try {
        $lock = Get-Content -LiteralPath $LockFile -Raw | ConvertFrom-Json
        $p = Get-Process -Id ([int]$lock.pid) -ErrorAction Stop
        $alive = ($p.ProcessName -like "python*")
    } catch { $alive = $false }
}
$age = [int]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [double]$hb.updated_epoch)

Write-Output ("Supervisor pid {0}: {1}" -f $hb.pid, $(if ($alive) { "ALIVE" } else { "NOT RUNNING" }))
Write-Output ("Status: {0}   heartbeat age: {1} s   updated: {2}" -f $hb.status, $age, $hb.updated_utc)
if ($alive -and $age -gt 120) { Write-Output "WARNING: heartbeat older than 120 s while the process is alive." }
Write-Output ("Sleep prevention active: {0}   max_parallel: {1}   disk free: {2:N1} GB" -f $hb.sleep_prevention_active, $hb.max_parallel, ([double]$hb.disk_free_bytes / 1GB))
Write-Output ("Job counts: {0}" -f (($hb.counts.PSObject.Properties | ForEach-Object { "$($_.Name)=$($_.Value)" }) -join "  "))
if ($hb.current_jobs) {
    Write-Output "Running now:"
    foreach ($j in $hb.current_jobs) {
        Write-Output ("  {0}  pid={1}  {2} s  rss={3:N0} MB" -f $j.job_id, $j.pid, $j.elapsed_seconds, ([double]$j.rss_bytes / 1MB))
    }
}
if ($pg) {
    Write-Output ("Accepted production cells: {0}   accepted pilots: {1}" -f $pg.accepted_production_cells, $pg.accepted_pilots)
    Write-Output ("Estimated pending compute: {0:N0} s" -f [double]$pg.estimated_pending_compute_seconds)
    if ($pg.blocked_jobs) {
        Write-Output ("Blocked jobs ({0}):" -f @($pg.blocked_jobs).Count)
        foreach ($b in $pg.blocked_jobs) { Write-Output ("  {0}  code={1}  exit={2}" -f $b.job_id, $b.code, $b.exit) }
    }
    if ($pg.last_queue_snapshot) { Write-Output ("Last queue snapshot: {0}" -f $pg.last_queue_snapshot.path) }
}
if (Test-Path -LiteralPath (Join-Path $State "STOP")) { Write-Output "A STOP request is pending (state\STOP)." }
exit 0
