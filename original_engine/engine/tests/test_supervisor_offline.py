"""Supervisor tests: fully offline operation (no network imports; sockets blocked; end-to-end job still completes)."""
from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402

NETWORK_IMPORT = re.compile(r"^\s*(import|from)\s+(requests|urllib|urllib3|http\.client|http|httpx|aiohttp|ftplib|smtplib|websocket|ssl)\b", re.M)
SITECUSTOMIZE = '''
import os, socket
_LOG = os.environ["SHB_TEST_NET_LOG"]
def _blocked(*a, **k):
    with open(_LOG, "a", encoding="utf-8") as s:
        s.write("NETWORK_ATTEMPT\\n")
    raise OSError("network blocked by test sitecustomize")
class _S(socket.socket):
    def __init__(self, *a, **k):
        _blocked()
socket.socket = _S
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.gethostbyname = _blocked
'''


def test_supervisor_no_network_imports_in_code():
    files = sorted((se.SIDECAR / "harness").glob("*.py")) + sorted((se.SIDECAR / "supervisor").glob("*.py"))
    assert files
    offenders = {str(f.name): m.group(0).strip() for f in files if (m := NETWORK_IMPORT.search(f.read_text(encoding="utf-8")))}
    assert offenders == {}


def test_supervisor_offline_guard_blocks_sockets_in_process():
    import shb_io

    original = (socket.socket, socket.create_connection, socket.getaddrinfo, socket.gethostbyname)
    try:
        shb_io.install_offline_guard()
        with pytest.raises(shb_io.OfflineViolation):
            socket.create_connection(("127.0.0.1", 9), timeout=0.1)
        with pytest.raises(shb_io.OfflineViolation):
            socket.socket()
        with pytest.raises(shb_io.OfflineViolation):
            socket.getaddrinfo("localhost", 80)
    finally:
        socket.socket, socket.create_connection, socket.getaddrinfo, socket.gethostbyname = original
        socket._shb_offline_guard = False  # type: ignore[attr-defined]


def test_supervisor_end_to_end_with_sockets_monkeypatched(tmp_path):
    """Every process (supervisor and all children) starts with socket patched to raise; the whole run still completes."""
    env = se.build(tmp_path, plugins=("dummy_degree", "dummy_pairs"))
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    net_log = tmp_path / "network_attempts.log"
    patched_env = {"PYTHONPATH": str(site), "SHB_TEST_NET_LOG": str(net_log)}
    probe_log = tmp_path / "probe.log"
    probe = subprocess.run([se.PYTHON, "-B", "-c", "import socket; socket.create_connection(('127.0.0.1', 9))"],
                           env=se.child_env(env, **{**patched_env, "SHB_TEST_NET_LOG": str(probe_log)}), capture_output=True)
    assert probe.returncode != 0 and probe_log.read_text(encoding="utf-8").strip() == "NETWORK_ATTEMPT"  # patch is live
    code = h.run_until_idle(env, extra_env=patched_env)
    assert code == 0
    assert len(h.accepted(env)) == 6  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    assert all(j["state"] == "DONE" for j in h.jobs(env).values())
    assert not net_log.exists(), net_log.read_text(encoding="utf-8")


def test_supervisor_plugin_network_attempt_is_blocked_not_retried(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    assert h.run_until_idle(env, extra_env={"SHB_TEST_TRY_NETWORK": "1"}) == 0
    final = h.jobs(env)
    pilot = final["pilot_run_1|dummy_degree|year_2016|v001"]
    assert pilot["state"] == "BLOCKED" and pilot["last_exit_code"] == 3 and pilot["launches"] == 1
    failure = json.loads(Path(pilot["receipt_path"]).read_text(encoding="utf-8"))
    assert failure["code"] == "OFFLINE_VIOLATION_NETWORK_ATTEMPT"
    assert not h.accepted(env)
