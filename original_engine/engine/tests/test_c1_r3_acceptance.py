"""C1 R3: researcher round-10 final acceptance criteria that fall on C1.

  (1) explicit pilot-candidate gates (queue row, effective status, not accepted, not reuse, domain, resource incl. tier
      and runtime evidence) - the selection moves on when a gate fails and never loops on a RAM-refuted window;
  (2) accepted immutability at all four stages: harness prepare, supervisor planning, dispatch, result commit;
  (3) crash / resume reconciliation: a finished run (verified execution receipt) or a committed accept is reconciled
      to DONE without a recompute; a failed reconciliation is logged and never silently recomputed;
  (4) a result-affecting shb_config.py / config change is still a contract change (fresh pilot on the first
      unaccepted window); a change that affects no result keeps every binding.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sv_helpers as h  # noqa: E402
import synthetic_env as se  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_config  # noqa: E402
import shb_pilot_contract as contract  # noqa: E402
import shb_pilot_gates as gates  # noqa: E402
import sv_reconcile  # noqa: E402
from shb_io import GateFail  # noqa: E402
from sv_planner import ACCEPTED_GUARD_CODE, plan  # noqa: E402
from sv_store import BLOCKED, DONE, PENDING, RUNNING, JobStore  # noqa: E402
from test_c1_pilot_selection import (  # noqa: E402,F401  (world is a fixture)
    accept_pilot, accept_production, cell_jobs, lane_row, m2_pin_rows, make_manifest, run_plan, tree_digest, world)

PASS, GATE_FAIL = 0, 3
P0 = {"lane_id": "ASSIGNEE_P0_GRAPH", "network_source": "p0_assignee_graph"}


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _prepare(env) -> dict:
    proc = se.run_script(env, "prepare_cells.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _summary(env) -> dict:
    return se.read(sorted((Path(env["root"]) / "logs" / "prepare").glob("PREPARE_SUMMARY_*.json"))[-1])


def _exec(env, group, window, run_index=0, extra_env=None):
    path = se.latest_manifest(env, group, window)
    run_id = se.read(path)["run_ids"][run_index]
    proc = se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", run_id, extra_env=extra_env)
    return proc, Path(env["root"]) / "attempts" / group / window / run_id


def _accept(env, group, window):
    return se.run_script(env, "accept_cells.py", "--manifest", str(se.latest_manifest(env, group, window)))


def _group(rows: dict, duplicates: dict | None = None, layer: str = "assignee_projection", lane=P0) -> dict:
    return {"group": "m", "method_id": "m", "layer": layer, "lane": lane, "rows": rows, "duplicates": duplicates or {}}


def _pinned(world, group: dict) -> dict:
    """world.cfg with an M2 view pinned for the group's hand-built rows (identity in a C1-only deployment)."""
    return m2_pin_rows(world.cfg, [r for r, _m in group["rows"].values() if r is not None], world.root.parent / "m2")


# =================================================================================================================
# (1) pilot-candidate gates
# =================================================================================================================

@pytest.mark.parametrize("fields, code", [
    ({}, None),
    ({"status": "REUSE_ACCEPTED"}, "RAW_STATUS_FINAL:status=REUSE_ACCEPTED"),
    ({"status_after_offline": "ACCEPTED_PRODUCTION_RESULT"}, "RAW_STATUS_FINAL:status_after_offline=ACCEPTED_PRODUCTION_RESULT"),
    ({"status": "NOT_APPLICABLE"}, "RAW_STATUS_FINAL:status=NOT_APPLICABLE"),
    ({"p1_accepted_result_path": "C:/x/ACCEPTED.json"}, "ROW_ALREADY_ACCEPTED:p1_accepted_result_path"),
    ({"offline_accepted_result_path": "C:/x/ACCEPTED.json"}, "ROW_ALREADY_ACCEPTED:offline_accepted_result_path"),
    ({"status_after_p1": "ACCEPTED_PRODUCTION_RESULT"}, "RAW_STATUS_FINAL:status_after_p1=ACCEPTED_PRODUCTION_RESULT"),
    ({"current_blocking_gates": "METHOD"}, "EFFECTIVE_STATUS_NOT_IN_LANE"),
])
def test_1_row_gate_each_condition(world, fields, code):
    group = _group({"year_2017": (lane_row("m", "year_2017", **fields), None)})
    assert gates.row_gate(_pinned(world, group), group, "year_2017") == code


def test_1_row_gate_existence_uniqueness_and_m2(world, monkeypatch):
    assert gates.row_gate(world.cfg, _group({}), "year_2016") == "NO_QUEUE_ROW"
    assert gates.row_gate(world.cfg, _group({}, {"year_2016": ["a", "b"]}), "year_2016") == "QUEUE_ROW_NOT_UNIQUE"
    ok = _group({"year_2017": (lane_row("m", "year_2017"), None)})
    cfg = _pinned(world, ok)

    class M2:  # stand-in for the M2 effective queue view (shb_effective_status)
        verdict: tuple = (True, "PASS")

        @classmethod
        def row_verdict(cls, cfg, row):
            if cls.verdict is None:
                raise GateFail("M2_VIEW_SHA256_MISMATCH")
            return cls.verdict

    monkeypatch.setattr(gates, "_m2", M2)
    assert gates.row_gate(cfg, ok, "year_2017") is None
    M2.verdict = (False, "M2_EFFECTIVE_STATUS_NOT_APPLICABLE")
    assert gates.row_gate(cfg, ok, "year_2017") == "EFFECTIVE_STATUS_M2_EFFECTIVE_STATUS_NOT_APPLICABLE"
    M2.verdict = None
    assert gates.row_gate(cfg, ok, "year_2017") == "EFFECTIVE_STATUS_M2_UNVERIFIABLE:M2_VIEW_SHA256_MISMATCH"


def test_1_candidate_gate_accepted_and_domain(world):
    group = _group({"year_2017": (lane_row("m", "year_2017"), None)})
    assert gates.candidate_gate(world.cfg, "m", group, "year_2017", None, lambda g, w: True) == "ALREADY_ACCEPTED"
    sidecar = _group({"year_2017": (lane_row("m", "year_2017", layer="CPC_group_projection",
                                             current_blocking_gates="NETWORK;RESOURCE;EXECUTOR"), None)},
                     layer="CPC_group_projection", lane={"lane_id": "SIDECAR_NETWORK_P3", "network_source": "sidecar_network"})
    no_net = SimpleNamespace(pass_row=lambda layer, w: None)
    net = SimpleNamespace(pass_row=lambda layer, w: {"status": "PASS"})
    cfg = _pinned(world, sidecar)
    assert gates.candidate_gate(cfg, "m", sidecar, "year_2017", no_net, lambda g, w: False) == "DOMAIN_NETWORK_NOT_PASS"
    assert gates.candidate_gate(cfg, "m", sidecar, "year_2017", net, lambda g, w: False) is None


def test_1_runtime_block_rules():
    ev = [{"window_id": "year_2016", "run_id": "pilot-a-v004", "est_peak_rss_bytes": 100, "cap_bytes": 1000}]
    assert gates.runtime_block(ev, "year_2016", None, 1000).startswith(gates.RUNTIME_BLOCK_STATUS + ":SAME_WINDOW")
    assert gates.runtime_block(ev, "year_2017", None, 1000) is None  # estimate unknown before prepare: same-window rule only
    assert gates.runtime_block(ev, "year_2017", 100, 1000).startswith(gates.RUNTIME_BLOCK_STATUS + ":EST_NOT_BELOW_FAILED")
    assert gates.runtime_block(ev, "year_2017", 99, 1000) is None  # strictly smaller estimate may be tried
    assert gates.runtime_block(ev, "year_2016", 100, 2000) is None  # cap raised since: evidence lapses
    unknown = [{**ev[0], "est_peak_rss_bytes": None, "cap_bytes": None}]
    assert gates.runtime_block(unknown, "year_2017", 1, 10**12)  # unknown evidence: fail closed


def test_1_selection_moves_to_next_window_on_preflight_or_domain_block(world, monkeypatch):
    import prepare_cells as pc

    plugin = world.root / "methods" / "m.py"
    plugin.write_text("# fake\n", encoding="utf-8")
    rows = {w: (lane_row("m", w), None) for w in ("year_2016", "year_2017", "year_2018", "year_2019")}
    group = {**_group(rows), "pilot_selection": {"pilot_window": "year_2016", "reason": "LEGACY", "network_layer": "assignee_projection"}}
    outcome = {"year_2016": ("BLOCKED", ["BLOCKED_RESOURCE:RSS:est=9,cap=1"]), "year_2017": ("BLOCKED", ["DOMAIN_X"]),
               "year_2018": ("MANIFEST", None)}
    tried: list[str] = []

    def fake_prepare(cfg, module, core, graph_cache, disk):
        tried.append(core["window_id"])
        state, codes = outcome[core["window_id"]]
        return {"cell_group": "m", "window_id": core["window_id"], "action": "CREATED", "state": state, "codes": codes}

    monkeypatch.setattr(pc, "prepare_cell", fake_prepare)
    monkeypatch.setattr(pc, "_known_blocked", lambda cfg, core, disk: False)
    ctx = SimpleNamespace(index=None, plugins={"m": plugin}, disk=None, module=lambda g: None,
                          graph_cache=None, core=lambda grp, w: ({"window_id": w, "cell_group": "m",
                                                                  "pilot_selection": grp["pilot_selection"]}, None))
    results: list[dict] = []
    left = pc._select_pilot_and_windows(_pinned(world, group), "m", group, ctx, results, None, lambda g, w: False)
    assert tried == ["year_2016", "year_2017", "year_2018"]  # resource preflight fail -> next; domain fail -> next
    assert group["pilot_selection"]["pilot_window"] == "year_2018"
    assert group["pilot_selection"]["reason"] == contract.REASON_ANNUAL
    assert sorted(left) == ["year_2016", "year_2017", "year_2019"]


def test_1_runtime_rss_failure_is_not_rerun_and_never_loops(tmp_path):
    """F12-like: the pilot window's two runs exceeded the RSS cap at RUNTIME (preflight had passed). After a contract
    change the next prepare refuses that window (same-window evidence) and every window whose estimate is not below the
    failed one; nothing is launched again and repeated cycles are stable. Raising the cap lets the evidence lapse."""
    cap = 400 * 1024 * 1024
    env = se.build(tmp_path, plugins=("dummy_degree",), extra={"caps": {"max_rss_bytes": cap}})
    root = Path(env["root"])
    assert h.run_until_idle(env, "--max-parallel", "1", extra_env={"SHB_TEST_ALLOC_MB": "700"}, timeout=600) == 0
    jobs = h.jobs(env)
    for kind in ("pilot_run_1", "pilot_run_2"):
        job = jobs[f"{kind}|dummy_degree|year_2016|v001"]
        assert job["state"] == BLOCKED and ("RESOURCE" in job["blocked_code"] or "RSS" in job["blocked_code"]), job
    assert not h.accepted(env)
    evidence = gates.runtime_evidence(shb_config.load_config(env["config"]), "dummy_degree")
    assert {e["window_id"] for e in evidence} == {"year_2016"} and all(e["cap_bytes"] == cap for e in evidence)

    plugin = root / "methods" / "dummy_degree.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# contract change after the RSS failure\n", encoding="utf-8")
    for _cycle in range(2):  # two full cycles: the second must change nothing (no loop)
        assert h.run_until_idle(env, "--max-parallel", "1", timeout=600) == 0
    jobs = h.jobs(env)
    launched = {k: j["launches"] for k, j in jobs.items() if j["kind"] in ("pilot_run_1", "pilot_run_2", "run")}
    assert {k for k in launched if "|year_2016|" in k} == {"pilot_run_1|dummy_degree|year_2016|v001",
                                                         "pilot_run_2|dummy_degree|year_2016|v001"}
    assert all(v <= 1 for v in launched.values()), launched
    latest16 = cells.latest_complete(root, "dummy_degree", "year_2016")
    assert latest16[2] == "BLOCKED"
    assert se.read(latest16[1] / cells.BLOCKED_NAME)["status"] == gates.RUNTIME_BLOCK_STATUS
    failed_est = se.read(root / "cells" / "dummy_degree" / "year_2016" / "v001" / cells.MANIFEST_NAME)["resource_estimate"]["est_peak_rss_bytes"]
    for window in ("year_2017", "year_2018"):  # the synthetic estimate is equal in every window: not below -> blocked
        version, vdir, kind = cells.latest_complete(root, "dummy_degree", window)
        receipt = se.read(vdir / cells.BLOCKED_NAME)
        assert kind == "BLOCKED" and receipt["status"] == "BLOCKED_RESOURCE_PREFLIGHT", receipt
        assert receipt["codes"] == [f"BLOCKED_RESOURCE:RUNTIME_EVIDENCE:EST_NOT_BELOW_FAILED:year_2016/pilot-a-v001:"
                                    f"est={failed_est},failed_est={failed_est},cap={cap}"]
    prepares = [j for j in jobs.values() if j["kind"] == "prepare"]
    assert len(prepares) == 2 and all(j["state"] == DONE for j in prepares)  # the second cycle planned nothing new

    # the researcher raises the cap (new contract): the evidence recorded under 400 MiB no longer applies
    cfg = {**env["cfg"], "caps": {**env["cfg"]["caps"], "max_rss_bytes": 2 * 1024 ** 3}}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    assert h.run_until_idle(env, "--max-parallel", "1", timeout=600) == 0
    assert (root / "accepted" / "dummy_degree" / "year_2016" / cells.ACCEPTED_NAME).is_file()


# =================================================================================================================
# (2) accepted immutability at all four stages
# =================================================================================================================

@pytest.fixture(scope="module")
def done_env(tmp_path_factory):
    env = se.build(tmp_path_factory.mktemp("c1r3_done"), plugins=("dummy_degree",))
    assert h.run_until_idle(env, timeout=600) == 0
    assert len(h.accepted(env)) == 3
    return env


def test_2_stage_prepare_never_reprepares_accepted(done_env, tmp_path):
    import shutil

    work = tmp_path / "copy"
    shutil.copytree(done_env["tmp"], work)
    env = {**done_env, "tmp": work, "root": work / "S", "config": work / "config.json", "queue": Path(str(done_env["queue"]).replace(str(done_env["tmp"]), str(work)))}
    cfg = json.loads(Path(env["config"]).read_text(encoding="utf-8"))
    cfg = json.loads(json.dumps(cfg).replace(json.dumps(str(done_env["tmp"]))[1:-1], json.dumps(str(work))[1:-1]))
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    root = Path(env["root"])
    before_versions = {w: cells.latest_complete(root, "dummy_degree", w)[0] for w in ("year_2016", "year_2017", "year_2018")}
    before = tree_digest(root / "accepted")
    plugin = root / "methods" / "dummy_degree.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# binding change\n", encoding="utf-8")
    _prepare(env)
    summary = _summary(env)
    already = sorted(c["window_id"] for c in summary["cells"] if c.get("action") == "ALREADY_ACCEPTED")
    assert already == ["year_2016", "year_2017", "year_2018"]
    assert {w: cells.latest_complete(root, "dummy_degree", w)[0] for w in before_versions} == before_versions
    assert tree_digest(root / "accepted") == before


def test_2_stage_planning_blocks_jobs_on_accepted_cells(world):
    g = "m_p"
    accept_production(world.root, g, "year_2017")
    store = JobStore(Path(":memory:"))
    for kind in ("pilot_run_1", "run"):
        store.add({"job_id": f"{kind}|{g}|year_2017|v009", "kind": kind, "wall_limit": 1.0, "rss_limit": 1,
                   "method_id": g, "window_id": "year_2017", "version": 9})
    stats, store = run_plan(world, store)
    for kind in ("pilot_run_1", "run"):
        job = store.get(f"{kind}|{g}|year_2017|v009")
        assert job["state"] == BLOCKED and job["blocked_code"] == ACCEPTED_GUARD_CODE
    assert stats["accepted_cell_jobs_blocked"] == 2


def test_2_stage_dispatch_never_launches_accepted_cell(world, tmp_path, monkeypatch):
    import supervisor as sv_main

    g = "m_d"
    accept_production(world.root, g, "year_2018")
    sup = sv_main.Supervisor(world.cfg, max_parallel=1, exit_when_idle=True, dry_run=False)
    sup.store = JobStore(tmp_path / "q.sqlite")
    sup.store.add({"job_id": f"pilot_run_2|{g}|year_2018|v003", "kind": "pilot_run_2", "wall_limit": 1.0, "rss_limit": 1,
                   "method_id": g, "window_id": "year_2018", "version": 3})
    launched: list[str] = []
    monkeypatch.setattr(sup, "launch", lambda job, tier=None: launched.append(job["job_id"]))
    monkeypatch.setattr(sup, "_disk_ok", lambda: True)
    sup.dispatch()
    assert launched == [] and sup.store.get(f"pilot_run_2|{g}|year_2018|v003")["blocked_code"] == ACCEPTED_GUARD_CODE
    sup.store.close()


def test_2_stage_result_commit_is_write_once(done_env):
    root = Path(done_env["root"])
    record = root / "accepted" / "dummy_degree" / "year_2017" / cells.ACCEPTED_NAME
    before = tree_digest(root / "accepted")
    proc = _accept(done_env, "dummy_degree", "year_2017")  # re-commit of the same cell: idempotent, nothing written
    assert proc.returncode == PASS and "ALREADY_ACCEPTED" in proc.stdout, proc.stdout
    assert tree_digest(root / "accepted") == before
    # a different result for the same accepted cell is refused and the existing record is not overwritten
    original = record.read_bytes()
    data = json.loads(original)
    for output in data["accepted_outputs"]:
        if output["kind"] in ("rows_jsonl_gz", "result_parquet"):
            output["sha256"] = "0" * 64
    record.write_bytes(json.dumps(data).encode("utf-8"))  # stands in for "a different prior acceptance"
    conflicting = record.read_bytes()
    proc = _accept(done_env, "dummy_degree", "year_2017")
    assert proc.returncode == GATE_FAIL and "IMMUTABLE_ACCEPTED_RESULT_CONFLICT" in proc.stdout, proc.stdout
    assert record.read_bytes() == conflicting
    record.write_bytes(original)
    assert tree_digest(root / "accepted") == before


# =================================================================================================================
# (3) crash / resume reconciliation
# =================================================================================================================

def _fake_run(tmp_path: Path, *, tamper: bool = False, other_manifest: bool = False, run_id: str = "pilot-a-v001"):
    root = tmp_path / "S"
    manifest = tmp_path / "CELL_MANIFEST.json"
    manifest.write_text('{"cell_kind": "PILOT"}', encoding="utf-8")
    attempt = cells.attempt_dir(root, "g", "year_2016", "pilot-a-v001")
    (attempt / "results").mkdir(parents=True)
    out = attempt / "results" / "rows.jsonl.gz"
    out.write_bytes(b"rows")
    receipt = {"status": "PASS_PLUGIN_CELL_EXECUTION", "run_id": run_id,
               "manifest_sha256": "f" * 64 if other_manifest else _sha(manifest),
               "output_hashes": [{"kind": "rows_jsonl_gz", "path": str(out), "sha256": _sha(out)}]}
    (attempt / cells.EXEC_RECEIPT_NAME).write_text(json.dumps(receipt), encoding="utf-8")
    if tamper:
        out.write_bytes(b"rows changed after the receipt")
    job = {"job_id": "pilot_run_1|g|year_2016|v001", "kind": "pilot_run_1", "method_id": "g", "window_id": "year_2016",
           "run_id": "pilot-a-v001", "manifest_path": str(manifest)}
    return root, job


@pytest.mark.parametrize("kwargs, decision, reason", [
    ({}, sv_reconcile.RECONCILED_DONE, "RECEIPT_AND_OUTPUT_HASHES_VERIFIED"),
    ({"tamper": True}, "RESUME", "RECONCILE_FAILED:OUTPUT_SHA256_MISMATCH"),
    ({"other_manifest": True}, "RESUME", "RECONCILE_FAILED:MANIFEST_SHA256_MISMATCH"),
    ({"run_id": "pilot-b-v001"}, "RESUME", "RECONCILE_FAILED:RUN_ID_MISMATCH"),
])
def test_3_reconcile_run_decisions(tmp_path, kwargs, decision, reason):
    root, job = _fake_run(tmp_path, **kwargs)
    got = sv_reconcile.reconcile(root, job)
    assert (got[0], got[1]) == (decision, reason)


def test_3_reconcile_no_receipt_and_accept(tmp_path):
    root, job = _fake_run(tmp_path)
    assert sv_reconcile.reconcile(root, {**job, "run_id": "pilot-b-v001"})[1] == "NO_RECEIPT"
    accept_job = {**job, "job_id": "accept|g|year_2016|v001", "kind": "accept", "run_id": None}
    assert sv_reconcile.reconcile(root, accept_job)[0] == "RESUME"
    record = cells.accepted_cell_dir(root, "g", "year_2016") / cells.ACCEPTED_NAME
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"manifest_sha256": "e" * 64}), encoding="utf-8")
    assert sv_reconcile.reconcile(root, accept_job)[1] == "NO_ACCEPTED_RECORD_FOR_THIS_MANIFEST"
    record.write_text(json.dumps({"manifest_sha256": _sha(Path(job["manifest_path"]))}), encoding="utf-8")
    assert sv_reconcile.reconcile(root, accept_job) [0] == sv_reconcile.RECONCILED_DONE


def _crashed_after_receipt(tmp_path, tamper: bool = False):
    """Prepared env whose store says pilot_run_1 is RUNNING (dead pid) although its run finished and wrote its receipt."""
    env = se.build(tmp_path, plugins=("dummy_degree",))
    root = Path(env["root"])
    _prepare(env)
    (root / "state").mkdir(parents=True, exist_ok=True)
    store = JobStore(root / "state" / "queue.sqlite")
    plan(shb_config.load_config(env["config"]), store, lambda *a, **k: None, wait_for_prepare=False)
    for job in store.all():
        if job["kind"] == "prepare":
            store.update(job["job_id"], state=DONE)
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0)
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    if tamper:
        output = next(p for p in (attempt / "results").iterdir() if p.name.endswith((".gz", ".parquet")))
        output.write_bytes(output.read_bytes() + b"x")
    job_id = "pilot_run_1|dummy_degree|year_2016|v001"
    store.update(job_id, state=RUNNING, pid=999_999_9, pid_create_time=1.0, launches=1)
    store.close()
    processes = sorted(p.name for p in (attempt / "processes").iterdir())
    return env, root, attempt, job_id, processes


def test_3_resume_after_crash_reconciles_instead_of_recomputing(tmp_path):
    env, root, attempt, job_id, processes = _crashed_after_receipt(tmp_path)
    receipt_bytes = (attempt / cells.EXEC_RECEIPT_NAME).read_bytes()
    assert h.run_until_idle(env, timeout=600) == 0
    events = [e for e in h.log_events(env) if e.get("job_id") == job_id]
    assert any(e["event"] == "RESUME_RECONCILED" and e["reason"] == "RECEIPT_AND_OUTPUT_HASHES_VERIFIED" for e in events)
    jobs = h.jobs(env)
    assert jobs[job_id]["state"] == DONE and jobs[job_id]["launches"] == 1  # never relaunched
    assert sorted(p.name for p in (attempt / "processes").iterdir()) == processes  # no new compute process
    assert (attempt / cells.EXEC_RECEIPT_NAME).read_bytes() == receipt_bytes
    assert all(j["state"] == DONE for j in jobs.values()) and len(h.accepted(env)) == 3


def test_3_failed_reconciliation_is_logged_and_never_silently_recomputed(tmp_path):
    env, root, attempt, job_id, processes = _crashed_after_receipt(tmp_path, tamper=True)
    computed = {k: v for k, v in tree_digest(attempt).items() if k.startswith(("results", "checkpoints", "resume_states"))}
    receipt_bytes = (attempt / cells.EXEC_RECEIPT_NAME).read_bytes()
    assert h.run_until_idle(env, timeout=600) == 0
    events = [e for e in h.log_events(env) if e.get("job_id") == job_id]
    assert any(e["event"] == "RESUME_AFTER_RESTART" and e["reconcile"] == "RECONCILE_FAILED:OUTPUT_SHA256_MISMATCH" for e in events)
    job = h.jobs(env)[job_id]
    assert job["state"] == BLOCKED and job["blocked_code"] == "GATE_FAIL"  # write-once receipt: fail closed, no overwrite
    # the relaunch stops at cell_exec's receipt check (one process record, one failure receipt): nothing is recomputed
    assert len(list((attempt / "processes").iterdir())) == len(processes) + 1
    failure = se.read(next(attempt.glob("FAILURE_RECEIPT_*.json")))
    assert failure["code"] == "OUTPUT_SHA256_MISMATCH"
    assert {k: v for k, v in tree_digest(attempt).items() if k.startswith(("results", "checkpoints", "resume_states"))} == computed
    assert (attempt / cells.EXEC_RECEIPT_NAME).read_bytes() == receipt_bytes
    assert not (root / "accepted" / "dummy_degree" / "year_2016" / cells.ACCEPTED_NAME).exists()


# =================================================================================================================
# (4) shb_config.py code hash / result-affecting config stays contract
# =================================================================================================================

def _pilot_2016_accepted(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    _prepare(env)
    for i in (0, 1):
        assert _exec(env, "dummy_degree", "year_2016", i)[0].returncode == PASS
    assert _accept(env, "dummy_degree", "year_2016").returncode == PASS
    return env, Path(env["root"])


def _assert_fresh_pilot_on_2017(env, root, component: str) -> None:
    _prepare(env)
    assert cells.latest_complete(root, "dummy_degree", "year_2016")[0] == 1  # accepted: never re-prepared
    old_pilot = se.read(root / "cells" / "dummy_degree" / "year_2016" / "v001" / cells.MANIFEST_NAME)
    fresh = se.read(se.latest_manifest(env, "dummy_degree", "year_2017"))
    assert fresh["cell_kind"] == "PILOT" and fresh["pilot_selection"]["pilot_window"] == "year_2017"
    assert fresh["pilot_selection"]["reason"] == contract.REASON_ANNUAL
    assert component in contract.contract_mismatch(fresh, old_pilot)
    production = se.read(se.latest_manifest(env, "dummy_degree", "year_2018"))
    assert production["pilot_selection"]["pilot_window"] == "year_2017"
    proc, _ = _exec(env, "dummy_degree", "year_2018")
    assert proc.returncode == PASS
    proc = _accept(env, "dummy_degree", "year_2018")  # the old 2016 pilot never validates the changed contract
    assert proc.returncode == GATE_FAIL and "PILOT_NOT_ACCEPTED" in proc.stdout, proc.stdout


def test_4_shb_config_py_change_is_contract_and_forces_fresh_pilot(tmp_path):
    env, root = _pilot_2016_accepted(tmp_path)
    config_py = se.HARNESS / "shb_config.py"
    original = config_py.read_bytes()
    try:
        # any byte change of shb_config.py (it holds result-affecting defaults: caps, tiers, oracle settings) is contract
        config_py.write_bytes(original + b"\n# C1 R3 test: result-affecting default changed\n")
        _assert_fresh_pilot_on_2017(env, root, "method_code_sha256")
    finally:
        config_py.write_bytes(original)
    assert config_py.read_bytes() == original


def test_4_result_affecting_config_value_is_contract(tmp_path):
    env, root = _pilot_2016_accepted(tmp_path)
    cfg = {**env["cfg"], "oracle_min_units": int(env["cfg"].get("oracle_min_units", 1)) + 1}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    _assert_fresh_pilot_on_2017(env, root, "binding_contract_sha256")


def test_4_config_change_without_result_effect_keeps_bindings(tmp_path):
    env, root = _pilot_2016_accepted(tmp_path)
    before = {w: cells.latest_complete(root, "dummy_degree", w)[0] for w in ("year_2017", "year_2018")}
    sv = dict(env["cfg"].get("supervisor") or {})
    sv["heartbeat_seconds"] = float(sv.get("heartbeat_seconds", 10)) + 1  # supervisor cadence: no cell reads it
    cfg = {**env["cfg"], "supervisor": sv}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    _prepare(env)
    assert {w: cells.latest_complete(root, "dummy_degree", w)[0] for w in before} == before


def test_4_every_core_key_is_classified_and_unknown_keys_are_contract(tmp_path):
    """Conservative default (round 8 rule 5): a core key or network_binding key nobody classified is CONTRACT."""
    env = se.build(tmp_path, plugins=("dummy_degree",))
    _prepare(env)
    pilot = se.read(se.latest_manifest(env, "dummy_degree", "year_2016"))
    assert contract.unclassified_core_keys(pilot) == []
    assert contract.reuse_mismatch(pilot, pilot) == []
    future = {**pilot, "future_core_key": 1}
    assert "binding_contract_sha256" in contract.contract_mismatch(future, pilot)
    net = dict(pilot["network_binding"])
    for key, contract_kind in (("p0_accepted_result_sha256", True), ("future_network_key", True), ("built_utc", False),
                               ("manifest_row_index", False), ("m2_effective_status_binding", False)):
        changed = {**pilot, "network_binding": {**net, key: "changed"}}
        assert ("network_input_sha256" in contract.reuse_mismatch(changed, pilot)) is contract_kind, key
