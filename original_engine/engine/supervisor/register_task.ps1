<#
.SYNOPSIS
  Register (or remove) the per-user scheduled task "SHB_OfflineSupervisor". No administrator rights needed.

.DESCRIPTION
  Task definition (written as XML, then: schtasks /create /tn SHB_OfflineSupervisor /xml <file> /f):
    * trigger: at logon of the CURRENT user only (a per-user logon trigger does not need admin, unlike /sc ONLOGON for all users)
    * principal: current user, InteractiveToken, RunLevel LeastPrivilege (= /rl LIMITED)
    * action: pythonw.exe -B "<S>\supervisor\supervisor.py" [--config ...], working directory <S>
    * no execution time limit, runs on battery, MultipleInstances IgnoreNew, restart on failure 3x every 5 min
  -RunNow      after registering, start it once now: schtasks /run /tn SHB_OfflineSupervisor
  -Unregister  remove the task (schtasks /delete /tn SHB_OfflineSupervisor /f); the supervisor itself is not stopped
  -DryRun      print the XML and the exact schtasks commands; register nothing

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File register_task.ps1 -DryRun
  powershell -NoProfile -ExecutionPolicy Bypass -File register_task.ps1 -RunNow
#>
[CmdletBinding()]
param(
    [switch]$RunNow,
    [switch]$Unregister,
    [switch]$DryRun,
    [string]$Config = "",
    [string]$TaskName = "SHB_OfflineSupervisor",
    [string]$PythonDir = "C:\Program Files\Python314"
)
$ErrorActionPreference = "Stop"
$S = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $S "supervisor\supervisor.py"
$PythonW = Join-Path $PythonDir "pythonw.exe"
$UserId = "{0}\{1}" -f $env:USERDOMAIN, $env:USERNAME

function Format-Xml([string]$Text) { return [System.Security.SecurityElement]::Escape($Text) }

if ($Unregister) {
    $cmd = "schtasks /delete /tn $TaskName /f"
    if ($DryRun) { Write-Output "DRY-RUN: $cmd"; exit 0 }
    & schtasks.exe /delete /tn $TaskName /f
    exit $LASTEXITCODE
}

foreach ($p in @($Script, $PythonW)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "Missing required file: $p" }
}
$arguments = "-B `"$Script`""
if ($Config) { $arguments += " --config `"$Config`"" }

$xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Structural-hole benchmark offline supervisor (local only, no network). Stop: supervisor\stop_supervisor.ps1</Description>
    <URI>\$TaskName</URI>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>$(Format-Xml $UserId)</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>$(Format-Xml $UserId)</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure>
      <Interval>PT5M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$(Format-Xml $PythonW)</Command>
      <Arguments>$(Format-Xml $arguments)</Arguments>
      <WorkingDirectory>$(Format-Xml $S)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@

[xml]$null = $xml  # well-formedness check (throws on malformed XML)

$xmlDir = Join-Path $S "logs\task"
$xmlPath = Join-Path $xmlDir ("{0}_{1}.xml" -f $TaskName, (Get-Date -Format "yyyyMMddTHHmmss"))
$createCmd = "schtasks /create /tn $TaskName /xml `"$xmlPath`" /f"
$runCmd = "schtasks /run /tn $TaskName"

if ($DryRun) {
    Write-Output "DRY-RUN: task XML (not written, not registered):"
    Write-Output $xml
    Write-Output "DRY-RUN: would run: $createCmd"
    if ($RunNow) { Write-Output "DRY-RUN: would run: $runCmd" }
    exit 0
}

New-Item -ItemType Directory -Force -Path $xmlDir | Out-Null
[System.IO.File]::WriteAllText($xmlPath, $xml, [System.Text.Encoding]::Unicode)
& schtasks.exe /create /tn $TaskName /xml $xmlPath /f
if ($LASTEXITCODE -ne 0) { throw "schtasks /create failed with exit code $LASTEXITCODE (XML kept at $xmlPath)" }
Write-Output "Registered task $TaskName (XML: $xmlPath)"
if ($RunNow) {
    $stop = Join-Path $S "state\STOP"
    if (Test-Path -LiteralPath $stop) { Write-Output "NOTE: state\STOP exists; the supervisor will exit immediately. Run start_supervisor.ps1 to clear it." }
    & schtasks.exe /run /tn $TaskName
    if ($LASTEXITCODE -ne 0) { throw "schtasks /run failed with exit code $LASTEXITCODE" }
}
exit 0
