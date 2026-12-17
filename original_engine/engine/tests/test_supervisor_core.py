"""Supervisor tests: lock, heartbeat, STOP, resume after kill, bounded retry, oracle-fail blocking, disk guard, snapshot."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402
import sv_proc  # noqa: E402
from sv_store import JobStore  # noqa: E402

SLOW = {"SHB_TEST_CHUNK_SLEEP": "0.7"}


def _counter(tmp_path: Path, fails: int) -> dict[str, str]:
    return {"SHB_TEST_TRANSIENT_FILE": str(tmp_path / "transient_count.txt"), "SHB_TEST_TRANSIENT_FAILS": str(fails)}


def test_supervisor_instance_lock_exclusive_and_stale(tmp_path):
    lock = tmp_path / "state" / "supervisor.lock"
    events = []
    record = sv_proc.acquire_instance_lock(lock, lambda *a, **k: events.append((a, k)))
    with pytest.raises(sv_proc.AlreadyRunning):
        sv_proc.acquire_instance_lock(lock, lambda *a, **k: None)
    sv_proc.release_instance_lock(lock, record)
    assert not lock.exists()
    # stale: same PID but a different process start time (PID reuse) -> replaced, never trusted
    lock.write_text(json.dumps({"pid": record["pid"], "create_time": record["create_time"] - 1000}), encoding="utf-8")
    again = sv_proc.acquire_instance_lock(lock, lambda *a, **k: events.append(a))
    assert again["pid"] == record["pid"] and list(lock.parent.glob("supervisor.lock.stale-*"))
    sv_proc.release_instance_lock(lock, again)


def test_supervisor_job_order_is_deterministic(tmp_path):
    store = JobStore(tmp_path / "q.sqlite")
    base = {"wall_limit": 1, "rss_limit": 1}
    store.add({**base, "job_id": "run|b|w2", "kind": "run", "method_id": "b", "window_id": "w2", "est_seconds": 5})
    store.add({**base, "job_id": "run|a|w2", "kind": "run", "method_id": "a", "window_id": "w2", "est_seconds": 9})
    store.add({**base, "job_id": "run|a|w1", "kind": "run", "method_id": "a", "window_id": "w1", "est_seconds": 1})
    store.add({**base, "job_id": "pilot_run_1|z|p", "kind": "pilot_run_1", "method_id": "z", "window_id": "p"})
    store.add({**base, "job_id": "prepare|x", "kind": "prepare"})
    assert not store.add({**base, "job_id": "prepare|x", "kind": "prepare"})  # idempotent
    order = [j["job_id"] for j in store.runnable(time.time())]
    assert order == ["prepare|x", "pilot_run_1|z|p", "run|a|w1", "run|b|w2", "run|a|w2"]  # cheap first
    store.close()


def test_supervisor_lock_heartbeat_and_stop_file(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    sup = h.start_background(env, extra_env=SLOW)
    try:
        h.wait_for(lambda: any(j["state"] == "RUNNING" and j["kind"] != "prepare" for j in h.jobs(env).values()), 120)
        beat1 = h.wait_for(lambda: h.heartbeat(env), 30)
        assert beat1["pid"] == sup.pid
        h.wait_for(lambda: h.heartbeat(env)["updated_epoch"] > beat1["updated_epoch"], 30)
        assert h.heartbeat(env)["sleep_prevention_active"] is True
        # a second instance refuses to start (exit 10) while the first holds the lock
        second = h.start_background(env)
        assert second.wait(timeout=60) == 10
        # graceful stop via STOP file
        (env["root"] / "state" / "STOP").write_text("stop", encoding="utf-8")
        assert sup.wait(timeout=90) == 0
    finally:
        if sup.poll() is None:
            sv_proc.kill_tree(sup.pid)
    events = [e["event"] for e in h.log_events(env)]
    assert "STOP_REQUESTED" in events and "GRACEFUL_STOP_COMPLETE" in events and "ALREADY_RUNNING" in events
    assert not (env["root"] / "state" / "STOP").exists() and list((env["root"] / "state").glob("STOP.consumed-*"))
    assert not (env["root"] / "state" / "supervisor.lock").exists()
    assert all(j["state"] != "RUNNING" for j in h.jobs(env).values())
    assert h.heartbeat(env)["status"] == "STOPPED" and h.heartbeat(env)["sleep_prevention_active"] is False
    # restart finishes the remaining work from checkpoints
    assert h.run_until_idle(env) == 0
    assert len(h.accepted(env)) == 3  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result


def test_supervisor_resume_after_kill_no_duplicate_accept(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    sup = h.start_background(env, extra_env=SLOW)
    try:
        h.wait_for(lambda: list((env["root"] / "attempts").rglob("commit-*.json")), 120)
    finally:
        sv_proc.kill_tree(sup.pid)  # hard kill of supervisor + children (power loss / crash)
    sup.wait(timeout=30)
    killed_running = [j for j in h.jobs(env).values() if j["state"] == "RUNNING"]
    assert killed_running and (env["root"] / "state" / "supervisor.lock").exists()
    assert h.run_until_idle(env) == 0
    events = h.log_events(env)
    assert any(e["event"] == "STALE_LOCK_REPLACED" for e in events)
    resumed = {e["job_id"] for e in events if e["event"] == "RESUME_AFTER_RESTART"}
    assert {j["job_id"] for j in killed_running} <= resumed
    final = h.jobs(env)
    assert all(j["state"] == "DONE" for j in final.values()), {k: v["state"] for k, v in final.items()}
    records = h.accepted(env)
    assert [p.parent.name for p in records] == ["year_2016", "year_2017", "year_2018"]  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    pilots = list((env["root"] / "accepted").rglob("PILOT_ACCEPTANCE.json"))
    assert len(pilots) == 1
    for job in final.values():  # each accept wrote at most once; re-runs end ALREADY_ACCEPTED
        if job["kind"] == "accept":
            assert job["last_exit_code"] == 0
    # the interrupted run resumed from its committed chunk instead of restarting blindly
    for job in killed_running:
        if job["kind"] != "prepare" and job["run_id"]:
            attempt = env["root"] / "attempts" / job["method_id"] / job["window_id"] / job["run_id"]
            assert len(list((attempt / "processes").glob("process-*.json"))) >= 2


def test_supervisor_bounded_retry_recovers(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    assert h.run_until_idle(env, "--max-parallel", "1", extra_env=_counter(tmp_path, 2)) == 0
    final = h.jobs(env)
    assert all(j["state"] == "DONE" for j in final.values())
    assert sum(j["transient_retries"] for j in final.values()) == 2
    assert len(h.accepted(env)) == 3  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result


def test_supervisor_bounded_retry_exhausted_blocks(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    assert h.run_until_idle(env, "--max-parallel", "1", extra_env=_counter(tmp_path, 10_000)) == 0
    final = h.jobs(env)
    pilot = final["pilot_run_1|dummy_degree|year_2016|v001"]
    assert pilot["state"] == "BLOCKED" and pilot["blocked_code"] == "TRANSIENT_IO_RETRIES_EXHAUSTED"
    assert pilot["launches"] == 4 and pilot["transient_retries"] == 3  # 1 + 3 retries, then stop
    assert final["accept|dummy_degree|year_2016|v001"]["blocked_code"].startswith("DEPENDENCY_BLOCKED")
    assert not any(j["kind"] == "run" for j in final.values())
    assert not h.accepted(env)
    receipts = list((env["root"] / "logs" / "job_receipts").glob("pilot_run_1__dummy_degree*.json"))
    assert len(receipts) == 4


def test_supervisor_oracle_fail_blocked_others_accepted_and_snapshot(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree", "dummy_oraclefail", "dummy_domainfail", "dummy_pairs", "dummy_ineligible"))
    queue_sha = hashlib.sha256(Path(env["queue"]).read_bytes()).hexdigest()
    upstream = se.tree_digest(env["upstream"])
    assert h.run_until_idle(env) == 0
    final = h.jobs(env)
    bad = final["pilot_run_1|dummy_oraclefail|year_2016|v001"]
    assert bad["state"] == "BLOCKED" and bad["blocked_code"] == "ORACLE_FAIL" and bad["launches"] == 1  # never retried
    assert bad["receipt_path"] and Path(bad["receipt_path"]).is_file()
    assert sorted(f"{p.parent.parent.name}/{p.parent.name}" for p in h.accepted(env)) == [  # C1 R2: + the 2016 pilots
        "dummy_degree/year_2016", "dummy_degree/year_2017", "dummy_degree/year_2018",
        "dummy_pairs/year_2016", "dummy_pairs/year_2017", "dummy_pairs/year_2018"]
    progress = json.loads((env["root"] / "state" / "progress.json").read_text(encoding="utf-8"))
    assert progress["accepted_production_cells"] == 6
    assert {c["method_id"] for c in progress["cells_blocked_at_prepare"]} == {"dummy_domainfail"}
    # additive queue snapshot: source queue unchanged; P0/P1 accepted and reuse rows carried, not recounted
    receipts = sorted((env["root"] / "evidence").glob("UPDATED_RUN_QUEUE_OFFLINE_*_RECEIPT.json"))
    last = json.loads(receipts[-1].read_text(encoding="utf-8"))
    assert last["new_offline_acceptances"] == 6  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    assert last["p0_p1_accepted_preserved_not_recounted"] == 2 and last["historical_reuse_preserved_not_recounted"] == 1
    assert last["status_counts_after_offline"]["ACCEPTED_PRODUCTION_RESULT"] == 8  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    rows = list(csv.DictReader(Path(last["snapshot_path"]).open(encoding="utf-8")))
    assert len(rows) == 18 and sum(r["status_after_offline"] == "REUSE_ACCEPTED" for r in rows) == 1
    assert hashlib.sha256(Path(env["queue"]).read_bytes()).hexdigest() == queue_sha
    assert se.tree_digest(env["upstream"]) == upstream


def test_supervisor_disk_guard_pauses(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",), supervisor={"disk_min_free_bytes": 10 ** 18})
    sup = h.start_background(env)
    try:
        beat = h.wait_for(lambda: (b := h.heartbeat(env))["status"] == "PAUSED_DISK_LOW" and b, 60)
        assert beat["disk_free_bytes"] < beat["disk_min_free_bytes"]
        time.sleep(2)
        assert all(j["launches"] == 0 for j in h.jobs(env).values())
        assert not (env["root"] / "attempts").exists() and not (env["root"] / "cells").exists()
        (env["root"] / "state" / "STOP").write_text("stop", encoding="utf-8")
        assert sup.wait(timeout=60) == 0
    finally:
        if sup.poll() is None:
            sv_proc.kill_tree(sup.pid)
    assert any(e["event"] == "PAUSED_DISK_LOW" for e in h.log_events(env))


def test_supervisor_dry_run_launches_nothing(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    proc = se.run_script(env, "supervisor.py", "--dry-run")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(Path(json.loads(proc.stdout.strip().splitlines()[-1])["dry_run_report"]).read_text(encoding="utf-8"))
    assert [j["job_id"].split("|")[0] for j in report["jobs"]] == ["prepare"]
    assert not (env["root"] / "state" / "queue.sqlite").exists()
    assert not (env["root"] / "cells").exists() and not (env["root"] / "attempts").exists()
    assert not [p for p in psutil.Process().children(recursive=True)]
