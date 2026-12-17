"""P4 Lane A: resource tier (exclusive single worker, system-RAM margin, tier pilot, memory trace, requeue)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
S = HERE.parent
for p in (str(HERE / "fixtures"), str(S / "harness"), str(S / "supervisor")):
    if p not in sys.path:
        sys.path.insert(0, p)

import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402
import shb_cells as cells  # noqa: E402
from shb_io import GateFail  # noqa: E402
from sv_store import BLOCKED, PENDING, RETRY, JobStore  # noqa: E402
from sv_tier import MARGIN_CODE, MARGIN_RUN_PREFIX, PILOT_FAILED_CODE, PILOT_NOT_RUN_CODE, TierGate  # noqa: E402
import requeue_margin_blocked as rq  # noqa: E402

GiB = 1024 ** 3
TIER = {"tier_id": "T12", "network_layers": ["CPC_group_projection"], "max_rss_bytes": 12 * GiB, "exclusive": True,
        "system_available_margin_bytes": 6 * GiB, "commit_headroom_margin_bytes": 6 * GiB, "tier_pilot_required": True}
BASE = {"max_rss_bytes": 4 * GiB, "max_wall_seconds": 1800.0, "max_cpu_seconds": 1800.0, "parallel_workers": 1,
        "checkpoint_chunk_nodes": 4096, "transient_io_retry_owner": "x", "resource_tiers_sha256": "abc"}


def _cfg(**sv) -> dict:
    return {"resource_tiers": [dict(TIER)], "supervisor": {"tier_settle_seconds": 0.0, **sv}}


# ---- effective limits -------------------------------------------------------------------------------------------

def _preflight(tmp_path, binding: str, eff: dict, tier_id: str = "T12") -> dict:
    import uuid  # noqa: PLC0415
    path = tmp_path / f"PREFLIGHT_{binding}_{tier_id}_{uuid.uuid4().hex}.json"
    path.write_text(json.dumps({"binding_sha256": binding, "resource_tier_applied": tier_id, "effective_caps": eff}), encoding="utf-8")
    import hashlib  # noqa: PLC0415
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def test_effective_limits_plain_tier_and_tamper(tmp_path):
    cfg = _cfg()
    plain = {"resource_limits": dict(BASE), "network_layer": "CPC_group_projection", "binding_sha256": "b1",
             "resource_estimate": {"est_peak_rss_bytes": 5 * GiB}}
    assert cells.effective_limits(cfg, plain) == BASE
    good_eff = cells.tiered_limits(BASE, TIER)
    tiered = {**plain, "effective_resource_limits": good_eff, "resource_preflight": _preflight(tmp_path, "b1", good_eff)}
    eff = cells.effective_limits(cfg, tiered)
    assert eff["max_rss_bytes"] == 12 * GiB and {k: v for k, v in eff.items() if k not in ("max_rss_bytes", "resource_tier")} == \
        {k: v for k, v in BASE.items() if k != "max_rss_bytes"}
    wall = {**tiered, "effective_resource_limits": {**tiered["effective_resource_limits"], "max_wall_seconds": 9999.0}}
    with pytest.raises(GateFail, match="RESOURCE_TIER_LIMITS_MISMATCH"):
        cells.effective_limits(cfg, wall)
    with pytest.raises(GateFail, match="RESOURCE_TIER_NOT_CONFIGURED"):
        cells.effective_limits({"resource_tiers": []}, tiered)
    changed = {"resource_tiers": [{**TIER, "max_rss_bytes": 16 * GiB}]}
    with pytest.raises(GateFail, match="RESOURCE_TIER_NOT_CONFIGURED"):
        cells.effective_limits(changed, tiered)
    with pytest.raises(GateFail, match="RESOURCE_TIER_NOT_CONFIGURED"):
        cells.effective_limits(cfg, {**tiered, "network_layer": "CPC_subclass_projection"})
    # M2: a hand-added tier block without matching preflight evidence, or an estimate outside the tier, fails closed
    for est in (3 * GiB, 13 * GiB):
        with pytest.raises(GateFail, match="RESOURCE_TIER_ESTIMATE_OUTSIDE_TIER"):
            cells.effective_limits(cfg, {**tiered, "resource_estimate": {"est_peak_rss_bytes": est}})
    with pytest.raises(GateFail, match="RESOURCE_PREFLIGHT_MISSING"):
        cells.effective_limits(cfg, {k: v for k, v in tiered.items() if k != "resource_preflight"})
    with pytest.raises(GateFail, match="RESOURCE_TIER_PREFLIGHT_MISMATCH"):
        cells.effective_limits(cfg, {**tiered, "resource_preflight": _preflight(tmp_path, "b1", BASE)})
    with pytest.raises(GateFail, match="RESOURCE_TIER_PREFLIGHT_MISMATCH"):
        cells.effective_limits(cfg, {**tiered, "binding_sha256": "other"})
    tampered = _preflight(tmp_path, "b1", good_eff)
    Path(tampered["path"]).write_text("{}", encoding="utf-8")
    with pytest.raises(GateFail, match="RESOURCE_PREFLIGHT_SHA256_MISMATCH"):
        cells.effective_limits(cfg, {**tiered, "resource_preflight": tampered})


def test_applicable_tier_only_for_pure_rss_blocks_within_cap():
    import prepare_cells as pc  # noqa: PLC0415

    cfg = _cfg()
    core = {"network_layer": "CPC_group_projection"}
    est = {"est_peak_rss_bytes": 10 * GiB}
    assert pc._applicable_tier(cfg, core, est, ["BLOCKED_RESOURCE:RSS:est=1,cap=2"])["tier_id"] == "T12"
    assert pc._applicable_tier(cfg, core, est, []) is None
    assert pc._applicable_tier(cfg, core, est, ["BLOCKED_RESOURCE:RSS:x", "BLOCKED_RESOURCE:WALL:x"]) is None
    assert pc._applicable_tier(cfg, core, {"est_peak_rss_bytes": 13 * GiB}, ["BLOCKED_RESOURCE:RSS:x"]) is None
    assert pc._applicable_tier(cfg, {"network_layer": "CPC_subclass_projection"}, est, ["BLOCKED_RESOURCE:RSS:x"]) is None


# ---- tier gate unit tests ---------------------------------------------------------------------------------------

def _gate(tmp_path, mem):
    events = []
    gate = TierGate(_cfg(), tmp_path, tmp_path / "logs", lambda e, **k: events.append((e, k)), memory=lambda: dict(mem))
    return gate, events


def _job(tmp_path, name, est, kind="run", window="year_2019"):
    manifest = tmp_path / f"{name}.json"
    manifest.write_text(json.dumps({"effective_resource_limits": cells.tiered_limits(BASE, TIER)}), encoding="utf-8")
    return {"job_id": f"{kind}|{name}@CPC_group_projection|{window}|v001", "kind": kind, "method_id": f"{name}@CPC_group_projection",
            "window_id": window, "version": 1, "manifest_path": str(manifest), "est_rss_bytes": est, "est_seconds": 10.0}


MEM_OK = {"available": 20 * GiB, "total": 32 * GiB, "commit_total": 30 * GiB, "commit_limit": 60 * GiB}


def test_gate_selects_cheapest_pilot_and_waits_others(tmp_path):
    gate, events = _gate(tmp_path, MEM_OK)
    a, b = _job(tmp_path, "a", 9 * GiB), _job(tmp_path, "b", 5 * GiB)
    verdict, _ = gate.decide(a, TIER, 0, [a, b])
    assert verdict == "WAIT" and gate.pilot_state("T12")["cell"] == gate.cell_key(b)
    assert gate.decide(b, TIER, 0, [a, b])[0] == "LAUNCH"
    assert gate.decide(b, TIER, 1, [a, b]) == ("WAIT", {"reason": "EXCLUSIVE_WAIT_FOR_IDLE"})
    assert events[0][0] == "TIER_PILOT_SELECTED"


@pytest.mark.parametrize("mem", [
    {**MEM_OK, "available": 10 * GiB},                    # 10 - 5 < 6 GiB physical margin
    {**MEM_OK, "commit_total": 50 * GiB},                 # 60 - 50 - 5 < 6 GiB commit margin
])
def test_gate_blocks_without_safe_margin(tmp_path, mem):
    gate, _ = _gate(tmp_path, mem)
    b = _job(tmp_path, "b", 5 * GiB)
    verdict, detail = gate.decide(b, TIER, 0, [b])
    assert verdict == "BLOCK" and detail["code"].startswith(MARGIN_CODE)


def test_trace_kills_on_margin_breach_and_records_stats(tmp_path):
    mem = dict(MEM_OK)
    gate, _ = _gate(tmp_path, mem)
    child = {"tier": TIER, "start": 0.0, "trace_path": tmp_path / "t.memtrace.jsonl"}
    assert gate.trace(child, 3 * GiB) is None
    gate.memory = lambda: {**MEM_OK, "available": 5 * GiB}
    assert gate.trace(child, 4 * GiB).startswith(MARGIN_CODE + "_DURING_RUN:")
    rec = gate.trace_record(child)
    assert rec["samples"] == 2 and rec["min_available"] == 5 * GiB and rec["max_tree_rss"] == 4 * GiB and rec["sha256"]


def test_superseded_pilot_is_abandoned_and_reselected(tmp_path):
    store = JobStore(tmp_path / "q.sqlite")
    try:
        gate, events = _gate(tmp_path, MEM_OK)
        a, b = _job(tmp_path, "a", 9 * GiB), _job(tmp_path, "b", 5 * GiB)
        store.add({**a, "wall_limit": 1.0, "rss_limit": 1})  # b was superseded (re-prepare): no live job for its cell
        gate._save_pilot_state("T12", {"tier_id": "T12", "tier_sha256": gate.tier_sha256(TIER), "status": "SELECTED",
                                       "cell": gate.cell_key(b), "runs": {}})
        assert gate.decide(a, TIER, 0, [a], store)[0] == "LAUNCH"
        state = gate.pilot_state("T12")
        assert state["cell"] == gate.cell_key(a) and state["abandoned"][0]["cell"] == gate.cell_key(b)
        assert any(e[0] == "TIER_PILOT_ABANDONED" for e in events)
    finally:
        store.close()


def test_pilot_pass_unlocks_and_failure_blocks_pending(tmp_path):
    store = JobStore(tmp_path / "q.sqlite")
    try:
        gate, _ = _gate(tmp_path, MEM_OK)
        a, b = _job(tmp_path, "a", 9 * GiB), _job(tmp_path, "b", 5 * GiB)
        for j in (a, b):
            store.add({**j, "wall_limit": 1.0, "rss_limit": 1})
        gate.decide(b, TIER, 0, [a, b])
        good = {"tier": TIER, "trace_path": tmp_path / "b.trace", "trace_stats": {"samples": 3, "min_available": 9 * GiB, "max_tree_rss": GiB}}
        (tmp_path / "b.trace").write_text("{}\n", encoding="utf-8")
        gate.on_finish(b, good, "DONE", store)
        accept = {**b, "kind": "accept", "job_id": b["job_id"].replace("run|", "accept|"), "depends_on": json.dumps([b["job_id"]])}
        gate.on_finish(accept, {"tier": None}, "DONE", store)
        assert gate.pilot_state("T12")["status"] == "PASS"
        assert gate.decide(a, TIER, 0, [a])[0] == "LAUNCH"
    finally:
        store.close()


def test_pilot_run_failure_blocks_other_tier_jobs(tmp_path):
    store = JobStore(tmp_path / "q.sqlite")
    try:
        gate, _ = _gate(tmp_path, MEM_OK)
        a, b = _job(tmp_path, "a", 9 * GiB), _job(tmp_path, "b", 5 * GiB)
        for j in (a, b):
            store.add({**j, "wall_limit": 1.0, "rss_limit": 1})
        gate.decide(b, TIER, 0, [a, b])
        gate.on_finish(b, {"tier": TIER, "trace_path": None}, "BLOCKED", store)
        assert gate.pilot_state("T12")["status"] == "FAIL"
        assert store.get(a["job_id"])["blocked_code"] == PILOT_FAILED_CODE
        assert gate.decide(a, TIER, 0, [a])[0] == "BLOCK"
    finally:
        store.close()


def _two_jobs_with_store(tmp_path):
    store = JobStore(tmp_path / "q.sqlite")
    gate, events = _gate(tmp_path, MEM_OK)
    a, b = _job(tmp_path, "a", 9 * GiB), _job(tmp_path, "b", 5 * GiB)
    for j in (a, b):
        store.add({**j, "wall_limit": 1.0, "rss_limit": 1})
    gate.decide(b, TIER, 0, [a, b], store)
    return store, gate, events, a, b


def test_transient_retry_does_not_fail_pilot(tmp_path):  # review H2
    store, gate, _, a, b = _two_jobs_with_store(tmp_path)
    try:
        gate.on_finish(b, {"tier": TIER, "trace_path": None}, RETRY, store)
        state = gate.pilot_state("T12")
        assert state["status"] == "SELECTED" and state["attempts"][0]["state"] == RETRY and not state.get("runs")
        assert store.get(a["job_id"])["state"] == PENDING
    finally:
        store.close()


def test_margin_stop_during_run_parks_tier_and_keeps_pilot(tmp_path):  # review M4
    store, gate, events, a, b = _two_jobs_with_store(tmp_path)
    try:
        code = MARGIN_RUN_PREFIX + "available=1<2"
        gate.on_finish(b, {"tier": TIER, "trace_path": None}, BLOCKED, store, code)
        assert gate.pilot_state("T12")["status"] == "SELECTED"
        assert store.get(a["job_id"])["blocked_code"] == PILOT_NOT_RUN_CODE
        assert any(e[0] == "TIER_MARGIN_STOP" for e in events)
    finally:
        store.close()


def test_pilot_pass_requires_every_expected_run(tmp_path):  # review M5
    store, gate, _, a, b = _two_jobs_with_store(tmp_path)
    try:
        (tmp_path / "b.trace").write_text("{}\n", encoding="utf-8")
        good = {"tier": TIER, "trace_path": tmp_path / "b.trace", "trace_stats": {"samples": 3, "min_available": 9 * GiB, "max_tree_rss": GiB}}
        gate.on_finish(b, good, "DONE", store)
        accept = {**b, "kind": "accept", "job_id": "accept|x", "depends_on": json.dumps([b["job_id"], "pilot_run_2|missing"])}
        gate.on_finish(accept, {"tier": None}, "DONE", store)
        state = gate.pilot_state("T12")
        assert state["status"] == "FAIL" and state["missing_runs"] == ["pilot_run_2|missing"]
    finally:
        store.close()


def test_tier_of_never_fails_open(tmp_path):  # review H3 + LOW (tier re-read from config)
    gate, _ = _gate(tmp_path, MEM_OK)
    j = _job(tmp_path, "u", 5 * GiB)
    Path(j["manifest_path"]).unlink()
    assert gate.tier_of(j)["invalid"] == "MANIFEST_UNREADABLE"
    assert gate.decide(j, gate.tier_of(j), 0, [j])[0] == "WAIT"
    Path(j["manifest_path"]).write_text(json.dumps({"effective_resource_limits": cells.tiered_limits(BASE, TIER)}), encoding="utf-8")
    assert gate.tier_of(j) == TIER  # not cached while unreadable; now resolved from the configured tier
    k = _job(tmp_path, "k", 5 * GiB)
    Path(k["manifest_path"]).write_text(json.dumps({"effective_resource_limits": cells.tiered_limits(BASE, {**TIER, "max_rss_bytes": 16 * GiB})}),
                                        encoding="utf-8")
    verdict, detail = gate.decide(k, gate.tier_of(k), 0, [k])
    assert verdict == "BLOCK" and detail["code"].startswith("RESOURCE_TIER_NOT_CONFIGURED")


def test_pilot_state_unreadable_waits_and_tier_change_supersedes(tmp_path):  # review M1
    gate, events = _gate(tmp_path, MEM_OK)
    b = _job(tmp_path, "b", 5 * GiB)
    gate._pilot_path("T12").write_text("{not json", encoding="utf-8")
    assert gate.decide(b, TIER, 0, [b]) == ("WAIT", {"reason": "TIER_PILOT_STATE_UNREADABLE"})
    gate._save_pilot_state("T12", {"tier_id": "T12", "tier_sha256": "old-tier", "status": "FAIL", "cell": "x"})
    assert gate.decide(b, TIER, 0, [b])[0] == "LAUNCH"  # FAIL under another tier config does not carry over
    state = gate.pilot_state("T12")
    assert state["status"] == "SELECTED" and state["superseded"][0]["status"] == "FAIL"
    assert any(e[0] == "TIER_PILOT_STATE_SUPERSEDED" for e in events)


def test_requeue_releases_dependents_and_resets_only_on_request():  # review H1
    blocked = [
        {"job_id": "run|a", "blocked_code": MARGIN_CODE + ":available=1"},
        {"job_id": "run|b", "blocked_code": PILOT_NOT_RUN_CODE},
        {"job_id": "accept|a", "blocked_code": "DEPENDENCY_BLOCKED:run|a"},
        {"job_id": "run|c", "blocked_code": PILOT_FAILED_CODE},
        {"job_id": "accept|c", "blocked_code": "DEPENDENCY_BLOCKED:run|c"},
        {"job_id": "run|d", "blocked_code": "ORACLE_FAIL"},
        {"job_id": "accept|d", "blocked_code": "DEPENDENCY_BLOCKED:run|d"},
    ]
    assert {r["job_id"] for r in rq.releasable(blocked, False)} == {"run|a", "run|b", "accept|a"}
    assert {r["job_id"] for r in rq.releasable(blocked, True)} == {"run|a", "run|b", "accept|a", "run|c", "accept|c"}


# ---- end to end through prepare / supervisor --------------------------------------------------------------------

def _tier_env(tmp_path, margin: int):
    env = sc.build(tmp_path, plugins=("dummy_layer_und",))
    tier = {"tier_id": "TEST_TIER", "network_layers": ["CPC_group_projection"], "max_rss_bytes": 2 * GiB, "exclusive": True,
            "system_available_margin_bytes": margin, "commit_headroom_margin_bytes": 1, "tier_pilot_required": True}
    cfg = {**env["cfg"],
           "caps": {"max_rss_bytes": 40_000_000, "max_wall_seconds": 1800, "max_cpu_seconds": 1800, "parallel_workers": 1},
           "graph_load_bytes": {"base": 1000, "per_node": 1, "per_edge": 1, "per_arc": 1, "per_incidence": 1},
           "resource_tiers": [tier],
           # normal child priority: a below-normal child pinned to CPU slot 0 is starved when other host work saturates
           # core 0 (observed with concurrent benchmark measurements); this test is about the tier gate, not host load
           "supervisor": {**env["cfg"].get("supervisor", {}), "tier_settle_seconds": 0.0, "child_priority": "normal"}}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    return env


def _intervals(env):
    starts, spans = {}, []
    for e in h.log_events(env):
        if e["event"] == "JOB_START":
            starts[e["job_id"]] = e["ts"]
        elif e["event"] == "JOB_END" and e["job_id"] in starts:
            spans.append((starts.pop(e["job_id"]), e["ts"], e["job_id"]))
    return spans


def test_e2e_tier_pilot_then_exclusive_runs_with_memory_traces(tmp_path):
    env = _tier_env(tmp_path, margin=1)
    root = Path(env["root"])
    assert h.run_until_idle(env, timeout=900) == 0
    jobs = h.jobs(env)
    group = "dummy_layer_und@CPC_group_projection"
    tier_jobs = {k: j for k, j in jobs.items() if group in k and j["kind"] != "accept"}
    assert tier_jobs and all(j["state"] == "DONE" for j in tier_jobs.values()), {k: j["blocked_code"] for k, j in tier_jobs.items()}
    manifest = se.read(se.latest_manifest(env, group, "year_2018"))
    assert manifest["effective_resource_limits"]["resource_tier"]["tier_id"] == "TEST_TIER"
    assert manifest["resource_limits"]["max_rss_bytes"] == 40_000_000
    assert se.read(Path(manifest["resource_preflight"]["path"]))["caps_never_raised"] is False
    state = json.loads((root / "state" / "TIER_PILOT_TEST_TIER.json").read_text(encoding="utf-8"))
    assert state["status"] == "PASS" and state["traces_within_margin"] is True
    receipts = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "logs" / "job_receipts").glob("*launch-*.json")]
    tier_receipts = [r for r in receipts if r.get("resource_tier") == "TEST_TIER"]
    assert tier_receipts and all(r["memory_trace"]["samples"] >= 1 and r["memory_trace"]["sha256"] for r in tier_receipts)
    assert (root / "accepted" / group / "year_2018" / "ACCEPTED_PRODUCTION_RESULT.json").is_file()
    spans = _intervals(env)
    for start, end, job_id in spans:  # nothing overlaps a tier run
        if group in job_id and not job_id.startswith("accept"):
            assert not [o for o in spans if o[2] != job_id and o[0] < end and o[1] > start], job_id


def test_e2e_no_margin_blocks_then_requeue_runs(tmp_path):
    env = _tier_env(tmp_path, margin=10 ** 15)
    root = Path(env["root"])
    assert h.run_until_idle(env, timeout=900) == 0
    jobs = h.jobs(env)
    group = "dummy_layer_und@CPC_group_projection"
    tier_blocked = {k: j["blocked_code"] for k, j in jobs.items() if group in k and j["kind"] != "accept"}
    assert any(c and c.startswith(MARGIN_CODE + ":available") for c in tier_blocked.values()), tier_blocked
    assert all(c and c.startswith(MARGIN_CODE) for c in tier_blocked.values()), tier_blocked
    assert not (root / "accepted" / group).exists() or not list((root / "accepted" / group).glob("*/ACCEPTED_PRODUCTION_RESULT.json"))
    # review H1: same job ids (no config change) -> margin blocks AND their dependency-blocked accept jobs return to PENDING
    blocked_ids = {k for k, j in jobs.items() if group in k and j["state"] == "BLOCKED"}
    assert any(k.startswith("accept|") and jobs[k]["blocked_code"].startswith("DEPENDENCY_BLOCKED:") for k in blocked_ids), blocked_ids
    result = se.run_script(env, "../supervisor/requeue_margin_blocked.py")
    assert result.returncode == 0, result.stdout + result.stderr
    after = h.jobs(env)
    assert all(after[k]["state"] == "PENDING" and after[k]["blocked_code"] is None for k in blocked_ids),         {k: (after[k]["state"], after[k]["blocked_code"]) for k in blocked_ids}
    cfg = {**env["cfg"], "resource_tiers": [{**env["cfg"]["resource_tiers"][0], "system_available_margin_bytes": 1}]}
    # the tier policy changed -> cells re-prepare; releasing the margin blocks of the old version is harmless
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "../supervisor/requeue_margin_blocked.py")
    assert result.returncode == 0, result.stdout + result.stderr
    assert h.run_until_idle(env, timeout=900) == 0
    assert (root / "accepted" / group / "year_2018" / "ACCEPTED_PRODUCTION_RESULT.json").is_file()
