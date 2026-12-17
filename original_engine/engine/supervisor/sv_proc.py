"""OS-level helpers for the offline supervisor: instance lock, sleep inhibition, child processes, disk guard."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import psutil

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


class AlreadyRunning(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Single-instance lock (PID + process create time; stale if that process is gone)
# ---------------------------------------------------------------------------------------------------------------

def _holder_alive(holder: dict[str, Any]) -> bool:
    try:
        pid = int(holder["pid"])
        if not psutil.pid_exists(pid):
            return False
        return abs(psutil.Process(pid).create_time() - float(holder["create_time"])) < 1e-3
    except (KeyError, ValueError, TypeError, psutil.Error):
        return False


def acquire_instance_lock(lock_path: Path, log) -> dict[str, Any]:
    me = psutil.Process()
    record = {"pid": me.pid, "create_time": me.create_time(), "started_epoch": time.time(),
              "executable": sys.executable, "argv": sys.argv}
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(5):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                holder = json.loads(lock_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                holder = {}
            if _holder_alive(holder):
                raise AlreadyRunning(f"supervisor already running: pid={holder.get('pid')}")
            stale = lock_path.with_name(f"{lock_path.name}.stale-{uuid.uuid4().hex[:8]}")
            try:
                os.replace(lock_path, stale)
                log("STALE_LOCK_REPLACED", holder=holder, moved_to=str(stale))
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        return record
    raise AlreadyRunning("could not acquire instance lock (contended)")


def release_instance_lock(lock_path: Path, record: dict[str, Any]) -> None:
    try:
        holder = json.loads(lock_path.read_text(encoding="utf-8"))
        if holder.get("pid") == record["pid"] and holder.get("create_time") == record["create_time"]:
            lock_path.unlink()
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------------------------------------------------------
# Windows idle-sleep inhibition
# ---------------------------------------------------------------------------------------------------------------

class SleepInhibitor:
    """SetThreadExecutionState(ES_CONTINUOUS|ES_SYSTEM_REQUIRED) while work exists; released otherwise/on exit.

    Prevents *idle* sleep only. Closing the lid / pressing the power button follows the Windows power plan.
    """

    def __init__(self) -> None:
        self.active = False
        self._kernel32 = None
        if sys.platform == "win32":
            import ctypes

            self._kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    def set(self, want: bool) -> None:
        if want == self.active:
            return
        if self._kernel32 is None:
            self.active = want
            return
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if want else ES_CONTINUOUS
        if self._kernel32.SetThreadExecutionState(flags):
            self.active = want

    def release(self) -> None:
        self.set(False)


# ---------------------------------------------------------------------------------------------------------------
# Child processes
# ---------------------------------------------------------------------------------------------------------------

def child_python(configured: str) -> str:
    if configured:
        return configured
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return str(exe)


def launch(cmd: list[str], out_path: Path, err_path: Path, env: dict[str, str], below_normal: bool) -> subprocess.Popen:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    flags = 0
    if sys.platform == "win32":
        flags = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | (BELOW_NORMAL_PRIORITY_CLASS if below_normal else 0)
    out = out_path.open("ab")
    err = err_path.open("ab")
    try:
        return subprocess.Popen(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=env, creationflags=flags,
                                close_fds=True)
    finally:
        out.close()
        err.close()


def tree_rss(pid: int) -> int:
    try:
        proc = psutil.Process(pid)
        total = proc.memory_info().rss
        for child in proc.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.Error:
                pass
        return total
    except psutil.Error:
        return 0


def tree_cpu_seconds(pid: int) -> float:
    """User+system CPU seconds of a process and its descendants (0.0 if gone)."""
    total = 0.0
    try:
        proc = psutil.Process(pid)
        procs = [proc] + proc.children(recursive=True)
    except psutil.Error:
        return total
    for p in procs:
        try:
            times = p.cpu_times()
            total += times.user + times.system
        except psutil.Error:
            pass
    return total


def kill_tree(pid: int) -> None:
    try:
        proc = psutil.Process(pid)
    except psutil.Error:
        return
    procs = [proc]
    try:
        procs += proc.children(recursive=True)
    except psutil.Error:
        pass
    for p in reversed(procs):
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=10)


def pid_matches(pid: int | None, create_time: float | None) -> bool:
    if not pid or create_time is None:
        return False
    try:
        return psutil.pid_exists(pid) and abs(psutil.Process(pid).create_time() - create_time) < 1e-3
    except psutil.Error:
        return False


def create_time(pid: int) -> float | None:
    try:
        return psutil.Process(pid).create_time()
    except psutil.Error:
        return None


def disk_free_bytes(path: Path) -> int:
    return psutil.disk_usage(str(path)).free


def total_ram_bytes() -> int:
    return psutil.virtual_memory().total
