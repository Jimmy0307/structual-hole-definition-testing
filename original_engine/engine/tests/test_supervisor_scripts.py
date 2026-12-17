"""Supervisor tests: PowerShell control scripts in dry-run / read-only mode (nothing is registered or started)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402

PS = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]


def _ps(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(PS + [str(se.SUPERVISOR / script), *args], capture_output=True, text=True, timeout=180)


def test_supervisor_register_task_dry_run_registers_nothing():
    before = subprocess.run(["schtasks.exe", "/query", "/tn", "SHB_OfflineSupervisor"], capture_output=True, text=True)
    proc = _ps("register_task.ps1", "-DryRun", "-RunNow")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = proc.stdout
    for needle in ("<LogonTrigger>", "<RunLevel>LeastPrivilege</RunLevel>", "<LogonType>InteractiveToken</LogonType>",
                   "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>",
                   "pythonw.exe", "supervisor.py", "schtasks /create /tn SHB_OfflineSupervisor /xml", "/f",
                   "schtasks /run /tn SHB_OfflineSupervisor"):
        assert needle in out, needle
    after = subprocess.run(["schtasks.exe", "/query", "/tn", "SHB_OfflineSupervisor"], capture_output=True, text=True)
    assert after.returncode == before.returncode  # registration state unchanged


def test_supervisor_status_and_stop_scripts(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    assert h.run_until_idle(env) == 0
    status = _ps("status.ps1", "-Root", str(env["root"]))
    assert status.returncode == 0, status.stdout + status.stderr
    assert "NOT RUNNING" in status.stdout and "Accepted production cells: 3" in status.stdout  # C1 R2: + the 2016 pilot
    dry = _ps("stop_supervisor.ps1", "-Root", str(env["root"]), "-DryRun", "-Disable")
    assert dry.returncode == 0 and "DRY-RUN" in dry.stdout
    assert not (env["root"] / "state" / "STOP").exists()
    real = _ps("stop_supervisor.ps1", "-Root", str(env["root"]))
    assert real.returncode == 0 and (env["root"] / "state" / "STOP").is_file()
    # a pending STOP keeps a (logon-)started supervisor from doing anything
    assert h.run_until_idle(env) == 0
    assert h.log_events(env)[-1]["event"] == "STOP_FILE_PRESENT_AT_START"
