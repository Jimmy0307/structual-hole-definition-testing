"""Regression tests for the P3 review fixes (H1, M1-M4, L1) and the hardened, pinned registry addendum gate."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402
from test_harness_sidecar_p3 import _cells, _exec, _manifest, _prepare, _rewrite_queue, _set_cfg  # noqa: E402


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _accept(env, group: str, window: str) -> tuple[int, dict]:
    result = se.run_script(env, "accept_cells.py", "--manifest", str(se.latest_manifest(env, group, window)))
    return result.returncode, json.loads(result.stdout.strip().splitlines()[-1])


def _all_done(env) -> None:
    jobs = h.jobs(env)
    assert all(j["state"] == "DONE" for j in jobs.values()), {k: j["blocked_code"] for k, j in jobs.items() if j["state"] != "DONE"}


# ---- H1 --------------------------------------------------------------------------------------------------------

def test_h1_fallback_pilot_then_2016_pass_reuses_identical_contract_pilot(tmp_path):
    # C1 fix (researcher decision round 8, rule 5): a 2016 network that becomes PASS later does not change the pilot
    # contract (method code, parameters, binding contract, the pilot window's network input), so the accepted fallback
    # pilot (year_2017) is reused and year_2016 runs once as an ordinary production cell (pre-fix: a second pilot).
    env = sc.build(tmp_path, plugins=("dummy_layer_und",))
    root = Path(env["root"])
    assert h.run_until_idle(env, timeout=600) == 0
    _all_done(env)
    group = "dummy_layer_und@CPC_group_projection"
    assert _manifest(env, group, "year_2017")["cell_kind"] == "PILOT"
    sc.append_manifest(root, [sc.write_network(root, "CPC_group_projection", "year_2016", sc.cohort_fp("year_2016"),
                                               built_utc="2026-12-09T00:00:00Z")], shard="late")
    assert h.run_until_idle(env, timeout=600) == 0
    _all_done(env)
    production = _manifest(env, group, "year_2016")
    assert production["cell_kind"] == "PRODUCTION" and production["pilot_selection"]["pilot_window"] == "year_2017"
    pilots = sorted(p.parent.name for p in (root / "accepted" / group / "_pilot").glob("*/PILOT_ACCEPTANCE.json"))
    assert [p.split("-")[0] for p in pilots] == ["year_2017"]  # no second pilot
    record = json.loads((root / "accepted" / group / "year_2016" / "ACCEPTED_PRODUCTION_RESULT.json").read_text(encoding="utf-8"))
    assert record["reproducibility"]["status"] == "PASS_SINGLE_EXECUTION_AFTER_ACCEPTED_PILOT"
    assert f"pilot_run_1|{group}|year_2016|v001" not in h.jobs(env) and f"run|{group}|year_2016|v001" in h.jobs(env)


def test_h1_m1_pilot_rebuild_reruns_pilot_once_and_never_reaccepts_its_row(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    root = Path(env["root"])
    assert h.run_until_idle(env, timeout=600) == 0
    group = "dummy_layer_dir@citation_directed"
    row_record = root / "accepted" / group / "year_2016" / "ACCEPTED_PRODUCTION_RESULT.json"
    before = _sha(row_record)
    # M1: a changed plugin does not re-prepare accepted cells (the pilot row included) when nothing is pending
    plugin = root / "methods" / "dummy_layer_dir.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    cells = _cells(_prepare(env))
    assert cells[(group, "year_2016")]["action"] == "ALREADY_ACCEPTED" and cells[(group, "year_2017")]["action"] == "ALREADY_ACCEPTED"
    # a pending window + a rebuilt pilot network: fresh pilot (new dir), the accepted 2016 row stays untouched
    with open(env["queue"], newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    extra = {**[r for r in rows if r["queue_id"] == "FX|dummy_layer_dir|citation_directed|year_2017"][0],
             "queue_id": "FX|dummy_layer_dir|citation_directed|year_2018", "window": "year_2018",
             "cohort_fingerprint_sha256_post_correction": sc.cohort_fp("year_2018")}
    with open(env["queue"], "a", newline="", encoding="utf-8") as stream:
        csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS).writerow(extra)
    _set_cfg(env, queue_sha256=_sha(Path(env["queue"])))
    sc.append_manifest(root, [sc.write_network(root, "citation_directed", "year_2016", sc.cohort_fp("year_2016"), n=13,
                                               subdir="rebuild2", built_utc="2026-12-09T00:00:00Z"),
                              sc.write_network(root, "citation_directed", "year_2018", sc.cohort_fp("year_2018"))], shard="late")
    assert h.run_until_idle(env, timeout=600) == 0
    _all_done(env)
    assert _sha(row_record) == before
    assert len(list((root / "accepted" / group / "_pilot").glob("*/PILOT_ACCEPTANCE.json"))) == 2
    assert (root / "accepted" / group / "year_2018" / "ACCEPTED_PRODUCTION_RESULT.json").is_file()
    pilot_jobs = [j for j in h.jobs(env) if j.startswith("pilot_run_1|")]
    assert len(pilot_jobs) == 2  # first pilot + exactly one re-pilot: no planner loop


# ---- M2 / M3 / M4 ----------------------------------------------------------------------------------------------

def test_m2_accept_rechecks_sidecar_context_after_rebuild(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    _prepare(env)
    group = "dummy_layer_dir@citation_directed"
    code, _ = _exec(env, group, "year_2017", "prod-v001")
    assert code == 0
    root = Path(env["root"])
    sc.append_manifest(root, [sc.write_network(root, "citation_directed", "year_2017", sc.cohort_fp("year_2017"), n=13,
                                               subdir="rebuild2", built_utc="2026-12-09T00:00:00Z")], shard="late")
    code, record = _accept(env, group, "year_2017")
    assert code == 3 and record["code"] == "SIDECAR_NETWORK_SUPERSEDED_BY_REBUILD"
    assert not (root / "accepted" / group / "year_2017").exists()


def test_m3_disk_reserve_pauses_exec_and_accept_and_supervisor_threshold(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    _prepare(env)
    group = "dummy_layer_dir@citation_directed"
    _set_cfg(env, disk_reserve_bytes=10 ** 18)
    code, record = _exec(env, group, "year_2016", "pilot-a-v001")
    assert code == 6 and record["status"] == "DISK_RESERVE_PAUSE"
    _set_cfg(env, disk_reserve_bytes=12 * 1024 ** 3)
    assert _exec(env, group, "year_2016", "pilot-a-v001")[0] == 0  # resumes; nothing was blocked
    assert _exec(env, group, "year_2016", "pilot-b-v001")[0] == 0
    _set_cfg(env, disk_reserve_bytes=10 ** 18)
    code, record = _accept(env, group, "year_2016")
    assert code == 6 and record["status"] == "DISK_RESERVE_PAUSE"
    assert not (Path(env["root"]) / "accepted" / group).exists()
    import shb_config
    from supervisor import Supervisor

    cfg = shb_config.load_config(None)
    assert Supervisor(cfg, max_parallel=1, exit_when_idle=True, dry_run=True).disk_min_free == cfg["disk_reserve_bytes"] == 12 * 1024 ** 3


def test_m3_supervisor_treats_disk_pause_as_retry_not_block(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",), extra={"supervisor": {"disk_min_free_bytes": 1, "disk_recheck_seconds": 0.5,
                                                                                    "python_exe": se.PYTHON, "poll_seconds": 0.2,
                                                                                    "plan_seconds": 0.5, "heartbeat_seconds": 1.0}})
    _prepare(env)
    _set_cfg(env, disk_reserve_bytes=10 ** 18)
    proc = h.start_background(env)
    try:
        h.wait_for(lambda: any(e["event"] == "DISK_RESERVE_PAUSE_RETRY" for e in h.log_events(env)), timeout=180)
    finally:
        (Path(env["root"]) / "state" / "STOP").write_text("test", encoding="utf-8")
        proc.wait(timeout=120)
    jobs = h.jobs(env)
    assert not [j for j in jobs.values() if j["state"] == "BLOCKED"]
    assert any(j["last_exit_code"] == 6 and j["state"] in ("FAILED_RETRYABLE", "PENDING") for j in jobs.values())


def test_m4_loader_checks_parquet_rows_before_read_and_exec_checks_load_estimate(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    import shb_bindings as bind
    import shb_graph_sidecar as sidecar
    from shb_io import GateFail

    cfg = sc.load_cfg(env)
    expectation = bind.build_sidecar_context(cfg, sidecar.NetworkIndex(cfg), "citation_directed", "year_2016")["graph_expectation"]
    with pytest.raises(GateFail) as err:
        bind.load_graph(cfg, {**expectation, "arc_count": expectation["arc_count"] + 1}, "year_2016")
    assert err.value.code == "SIDECAR_GRAPH_CONTRACT_FAIL" and "parquet_rows" in err.value.detail
    _prepare(env)
    _set_cfg(env, graph_load_bytes={"base": 0, "per_node": 10 ** 12, "per_edge": 0, "per_arc": 0, "per_incidence": 0})
    code, record = _exec(env, "dummy_layer_dir@citation_directed", "year_2016", "pilot-a-v001")
    assert code == 4 and record["code"] == "GRAPH_LOAD_ESTIMATE_ABOVE_RSS_CAP"


# ---- L1 --------------------------------------------------------------------------------------------------------

def test_l1_duplicate_queue_row_blocks_only_that_cell(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir", "dummy_layer_two"))
    rows = list(csv.DictReader(open(env["queue"], newline="", encoding="utf-8")))
    dup = {**[r for r in rows if r["queue_id"] == "FX|dummy_layer_dir|citation_directed|year_2017"][0], "queue_id": "FX|dup|x"}
    with open(env["queue"], "a", newline="", encoding="utf-8") as stream:
        csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS).writerow(dup)
    _set_cfg(env, queue_sha256=_sha(Path(env["queue"])))
    summary = _prepare(env)
    cells = _cells(summary)
    blocked = cells[("dummy_layer_dir@citation_directed", "year_2017")]
    assert blocked["state"] == "BLOCKED" and blocked["codes"] == ["LANE_QUEUE_ROW_NOT_UNIQUE"]
    assert summary["rows_not_admitted_by_reason"]["LANE_QUEUE_ROW_NOT_UNIQUE"] == 2
    assert cells[("dummy_layer_dir@citation_directed", "year_2016")]["state"] == "MANIFEST"
    assert cells[("dummy_layer_two@inventor_patent_incidence", "year_2017")]["state"] == "MANIFEST"


# ---- hardened addendum gate --------------------------------------------------------------------------------------

@pytest.mark.parametrize("case, expected", [
    ("blank_layer", "ADDENDUM_NO_ROW_FOR_LAYER"),
    ("duplicate_row", "ADDENDUM_ROW_AMBIGUOUS"),
    ("plugin_sha", "ADDENDUM_PLUGIN_SHA256_MISMATCH"),
    ("pin_mismatch", "ADDENDUM_SHA_MISMATCH"),
    ("not_pinned", "ADDENDUM_SHA_NOT_PINNED"),
    ("base_registry", "ADDENDUM_BASE_REGISTRY_SHA256_MISMATCH"),
    ("second_native_file", "ADDENDUM_NATIVE_SHA256_MISMATCH"),
    ("native_json_disagrees", "ADDENDUM_NATIVE_SHA256_MISMATCH"),
    ("additional_test_file", "ADDENDUM_TEST_SHA256_MISMATCH"),
])
def test_addendum_gate_fails_closed(tmp_path, case, expected):
    env = sc.build(tmp_path, plugins=("dummy_addendum",))
    good = sc.addendum_row(env)
    rows = {"blank_layer": [{**good, "network_layer": ""}], "duplicate_row": [good, good],
            "plugin_sha": [{**good, "plugin_sha256": "0" * 64}], "base_registry": [{**good, "base_registry_sha256": "1" * 64}]}
    rows["native_json_disagrees"] = [{**good, "native_sha256": json.dumps({"ATTACHED_COUNTS.bin": "3" * 64})}]
    pin = sc.write_addendum(env, rows.get(case, [good]))
    decisions = Path(env["root"]) / "methods_decisions"
    tamper = {"second_native_file": decisions / "native" / "dummy_native_core.py",
              "additional_test_file": decisions / "evidence" / "test_dummy_addendum_source_example.py"}
    if case in tamper:  # every listed file is verified, not only the first one
        with tamper[case].open("a", encoding="utf-8") as stream:
            stream.write("# edited after the addendum was pinned\n")
    _set_cfg(env, registry_addendum_sha256={"pin_mismatch": "f" * 64, "not_pinned": ""}.get(case, pin))
    summary = _prepare(env)
    assert summary["rows_not_admitted_by_reason"][expected] == 2
    cell = _cells(summary)[("dummy_addendum@inventor_projection", "year_2017")]
    assert cell["state"] == "BLOCKED" and cell["codes"] == [expected]


def test_addendum_grant_recorded_and_allowlist_and_lanes_switch(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_addendum",))
    _prepare(env)
    m = _manifest(env, "dummy_addendum@inventor_projection", "year_2017")
    grant = m["registry_binding"]["addendum"]
    assert grant["addendum_sha256"] == env["cfg"]["registry_addendum_sha256"] and len(grant["addendum_row_sha256"]) == 64
    assert sorted(f["kind"] for f in grant["verified_files"]) == ["evidence", "native", "native", "plugin", "test", "test"]
    code, receipt = _exec(env, "dummy_addendum@inventor_projection", "year_2016", "pilot-a-v001")
    assert code == 0
    exec_receipt = se.read(Path(env["root"]) / "attempts" / "dummy_addendum@inventor_projection" / "year_2016" / "pilot-a-v001" / "EXECUTION_RECEIPT.json")
    assert exec_receipt["method_gate"]["gate_source"] == "P3_REGISTRY_ADDENDUM"
    assert exec_receipt["method_gate"]["addendum_row_sha256"] == grant["addendum_row_sha256"]
    import shb_bindings as bind

    cfg = sc.load_cfg(env)
    registry, registry_sha = bind.load_registry(cfg)
    addendum = bind.load_addendum(cfg)
    sidecar_lane = bind.lane_by_id(cfg, "SIDECAR_NETWORK_P3")
    assert bind.method_gate(cfg, registry, registry_sha, addendum, "dummy_addendum", sidecar_lane, "inventor_projection")[1] == "PASS"
    off = {**cfg, "addendum_method_allowlist": ["ego_betweenness"]}
    assert bind.method_gate(off, registry, registry_sha, addendum, "dummy_addendum", sidecar_lane, "inventor_projection")[1] == "METHOD_GATE_NOT_PASS"
    p0_lane = bind.lane_by_id(cfg, "ASSIGNEE_P0_GRAPH")
    assert cfg["addendum_lanes"] == ["SIDECAR_NETWORK_P3", "ASSIGNEE_P0_GRAPH"]  # production default
    assert bind.method_gate(cfg, registry, registry_sha, addendum, "dummy_addendum", p0_lane, "inventor_projection")[1] == "PASS"
    assert bind.method_gate(cfg, registry, registry_sha, addendum, "dummy_addendum", p0_lane, "assignee_projection")[1] == "ADDENDUM_NO_ROW_FOR_LAYER"
    off = {**cfg, "addendum_lanes": ["SIDECAR_NETWORK_P3"]}  # the one-line switch
    assert bind.method_gate(off, registry, registry_sha, addendum, "dummy_addendum", p0_lane, "inventor_projection")[1] == "METHOD_GATE_NOT_PASS"


def test_addendum_on_p0_lane_grants_only_the_method_gate(tmp_path):
    """ASSIGNEE_P0_GRAPH: the addendum replaces the registry method gate only; graph / cohort / release / queue-row
    bindings stay enforced exactly as for a registry-gated method (same refusal code for the same defect)."""
    env = se.build(tmp_path, plugins=("dummy_degree", "dummy_ineligible"))  # dummy_ineligible: registry gate not PASS
    before = _cells(_prepare(env)).get(("dummy_ineligible", "year_2018"), {})
    assert before.get("state") != "MANIFEST", before  # no pinned addendum => no grant
    pin = sc.write_addendum(env, [sc.addendum_row(env, method_id="dummy_ineligible", network_layer="assignee_projection")])
    _set_cfg(env, registry_addendum_sha256=pin, addendum_method_allowlist=["dummy_ineligible"])
    cells = _cells(_prepare(env))
    assert cells[("dummy_ineligible", "year_2018")]["state"] == "MANIFEST"
    m = _manifest(env, "dummy_ineligible", "year_2018")
    assert m["lane_id"] == "ASSIGNEE_P0_GRAPH" and m["registry_binding"]["gate_source"] == "P3_REGISTRY_ADDENDUM"
    reference = _manifest(env, "dummy_degree", "year_2018")
    for key in ("network_binding", "cohort_binding", "release_binding"):
        if key in reference:
            assert m[key] == reference[key]
    code, receipt = _exec(env, "dummy_ineligible", "year_2016", "pilot-a-v001")
    assert code == 0, receipt

    def tamper(row):
        if row["window"] == "year_2018" and row["method_id"] in ("dummy_degree", "dummy_ineligible"):
            row["cohort_fingerprint_sha256_post_correction"] = "0" * 64
        return row

    _rewrite_queue(env, tamper)
    _set_cfg(env, queue_sha256=_sha(env["queue"]))
    cells = _cells(_prepare(env))
    granted, registry_gated = cells[("dummy_ineligible", "year_2018")], cells[("dummy_degree", "year_2018")]
    assert granted["state"] == registry_gated["state"] == "GATE_FAIL"
    assert granted["code"] == registry_gated["code"] == "QUEUE_COHORT_FINGERPRINT_MISMATCH"
