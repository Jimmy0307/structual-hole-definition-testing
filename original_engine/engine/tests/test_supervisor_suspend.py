"""Supervisor/harness tests: time spent in system sleep (lid close) is not charged to wall-time limits.

Run in subprocesses because importing cell_exec / supervisor installs the process-wide offline socket guard.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402

GUARD_SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
import cell_exec
limits = {"max_wall_seconds": 50, "max_cpu_seconds": 50, "max_rss_bytes": 8 * 1024 ** 3}
g = cell_exec.Guard(limits, lambda reason: None)
# simulated 100 s suspension: wall advanced, CPU did not
g.start -= 100; g._last_seen = (g._last_seen[0] - 100, g._last_seen[1])
u = g.usage()
assert u["wall"] < 5 and 99 < g.suspended_seconds < 101 and g.breach() is None, (u, g.suspended_seconds)
# 100 s of real computation (CPU advanced with wall): charged in full -> wall breach
g2 = cell_exec.Guard(limits, lambda reason: None)
g2.start -= 100; g2.cpu_start -= 0; g2._last_seen = (g2._last_seen[0] - 100, g2._last_seen[1] - 100)
assert g2.usage()["wall"] > 99 and g2.suspended_seconds == 0 and g2.breach().startswith("MAX_WALL_SECONDS")
print("OK")
"""

SUPERVISOR_SCRIPT = """
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import supervisor as sv
import sv_proc
from shb_config import load_config
s = sv.Supervisor(load_config(sys.argv[2]), max_parallel=2, exit_when_idle=True, dry_run=False)
idle = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
busy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
try:
    s.children = {"idle": {"popen": idle, "start": time.time() - 500}, "busy": {"popen": busy, "start": time.time() - 500}}
    s._credit_suspend_gap()                               # first tick only initialises per-child CPU baselines
    s.last_tick = (s.last_tick[0] - 400, s.last_tick[1])  # 400 s loop gap with no supervisor CPU
    s.children["busy"]["cpu_seen"] -= 300                 # ...but this child computed 300 CPU-s during the gap
    s._credit_suspend_gap()
    idle_elapsed = time.time() - s.children["idle"]["start"]
    busy_elapsed = time.time() - s.children["busy"]["start"]
    assert 95 < idle_elapsed < 110, idle_elapsed           # credited: the child also saw the suspension
    assert busy_elapsed > 495, busy_elapsed                # not credited: the child kept computing
    # a gap while the supervisor itself was busy (plan/snapshot) is never credited
    s.last_tick = (s.last_tick[0] - 400, s.last_tick[1] - 300)
    before = s.children["idle"]["start"]
    s._credit_suspend_gap()
    assert s.children["idle"]["start"] == before
finally:
    sv_proc.kill_tree(idle.pid); sv_proc.kill_tree(busy.pid)
print("OK")
"""

REAP_TIMEOUT_SCRIPT = """
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import supervisor as sv
from pathlib import Path
from shb_config import load_config
from sv_store import JobStore
cfg = load_config(sys.argv[2])
s = sv.Supervisor(cfg, max_parallel=1, exit_when_idle=True, dry_run=False)
s.store = JobStore(Path(sys.argv[3]))
s.store.add({"job_id": "run|m|w|v001", "kind": "run", "method_id": "m", "window_id": "w", "run_id": "prod-v001",
             "wall_limit": 0.0, "rss_limit": 10 ** 12})
sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
class StuckPopen:
    pid = sleeper.pid
    def poll(self):
        return None
    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("x", timeout)
job = s.store.get("run|m|w|v001")
s.children = {job["job_id"]: {"popen": StuckPopen(), "job": job, "start": time.time() - 5, "slot": 0, "reservation": 0,
                              "out": Path(sys.argv[3]).with_name("o.log"), "err": Path(sys.argv[3]).with_name("e.log"),
                              "peak_rss": 0, "launch": 1}}
s.reap()
row = s.store.get("run|m|w|v001")
assert not s.children and row["state"] == "BLOCKED" and row["blocked_code"].startswith("SUPERVISOR_WALL_LIMIT"), row
assert sleeper.wait(timeout=30) is not None
print("OK")
"""



def test_supervisor_guard_does_not_charge_suspend_time(tmp_path):
    script = tmp_path / "guard_check.py"
    script.write_text(GUARD_SCRIPT, encoding="utf-8")
    proc = subprocess.run([se.PYTHON, "-B", str(script), str(se.HARNESS)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stdout + proc.stderr


def test_supervisor_loop_credits_suspend_gap(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    script = tmp_path / "sv_check.py"
    script.write_text(SUPERVISOR_SCRIPT, encoding="utf-8")
    proc = subprocess.run([se.PYTHON, "-B", str(script), str(se.SUPERVISOR), str(env["config"])], capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stdout + proc.stderr


def test_supervisor_reap_survives_wait_timeout_after_kill(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    script = tmp_path / "reap_check.py"
    script.write_text(REAP_TIMEOUT_SCRIPT, encoding="utf-8")
    proc = subprocess.run([se.PYTHON, "-B", str(script), str(se.SUPERVISOR), str(env["config"]), str(tmp_path / "q.sqlite")],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stdout + proc.stderr
