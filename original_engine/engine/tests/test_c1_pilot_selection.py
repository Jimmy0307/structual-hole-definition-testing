"""Regression tests for audit finding C1 (researcher decision round 8, 2026-12-11): pilot selection never recomputes an
ACCEPTED queue cell; pilot necessity follows the contract hashes, not the release / run-version string.

Cases (a)-(i) of the C1 fix brief. Planner tests use fake, hash-consistent manifests in a temp root (fixture style of
test_supervisor_core / test_supervisor_offline); the end-to-end tests drive the real supervisor on the synthetic
sidecar environment (tests/fixtures/sidecar_env.py).
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_config  # noqa: E402
import shb_pilot_contract as contract  # noqa: E402
from sv_planner import ACCEPTED_GUARD_CODE, NO_NEW_WORK, VALIDATION_BLOCK, plan  # noqa: E402
from sv_store import BLOCKED, DONE, PENDING, RETRY, RUNNING, JobStore  # noqa: E402

try:  # integrated V3.3 (M2 staged): every synthetic config needs a pinned effective-status view for its queue rows
    import m2_fixture  # noqa: E402
except ImportError:  # C1-only deployment: raw lane status is the effective status
    m2_fixture = None

P0_LANE, SC_LANE = "ASSIGNEE_P0_GRAPH", "SIDECAR_NETWORK_P3"


M2_MANIFEST_BINDING: dict | None = None  # set per test by ``world`` when M2 is deployed (fake manifests record it)


def m2_pin(cfg: dict) -> dict:
    """Re-pin the M2 view after a test rewrote the queue (identity without M2)."""
    return m2_fixture.attach(cfg) if m2_fixture else cfg


def m2_pin_rows(cfg: dict, rows, directory: Path) -> dict:
    """Pin an M2 view of hand-built queue rows (identity without M2)."""
    return m2_fixture.attach_rows(cfg, list(rows), directory) if m2_fixture else cfg
ANNUAL = [f"year_{y}" for y in range(2016, 2020)]


# ---------------------------------------------------------------------------------------------------------------
# fake-manifest fixture (planner level)
# ---------------------------------------------------------------------------------------------------------------

def _h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture()
def world(tmp_path):
    root = tmp_path / "S"
    (root / "methods").mkdir(parents=True)
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"root": str(root), "methods_dir": str(root / "methods"),
                                  "registry_addendum_path": str(root / "methods_decisions" / "ABSENT.csv"),
                                  "registry_addendum_sha256": ""}), encoding="utf-8")
    events: list[tuple[str, dict]] = []
    cfg = shb_config.load_config(config)
    global M2_MANIFEST_BINDING
    M2_MANIFEST_BINDING = None
    if m2_fixture is not None:  # integrated V3.3: pin an (empty) synthetic view; fake manifests record its binding as
        import shb_effective_status  # prepare would, so the M2 planner / dispatch hooks treat them as current
        cfg = m2_fixture.attach_rows(cfg, [], tmp_path / "m2")
        M2_MANIFEST_BINDING = shb_effective_status.manifest_binding(cfg)
    return SimpleNamespace(root=root, cfg=cfg, events=events, log=lambda event, **kw: events.append((event, kw)))


def make_manifest(root: Path, group: str, window: str, version: int, kind: str, pilot_window: str, *,
                  layer: str = "assignee_projection", lane: str = P0_LANE, plugin: str = "p1", params: str = "k1",
                  code: str = "c1", queue: str = "q1", row: bool = True, network: str | None = None,
                  addendum_file: str = "a1", limits_rss: int = 1 << 30) -> dict:
    method = group.split("@")[0]
    net = network or _h(f"net:{layer}:{window}")
    queue_path = "C:/fake/QUEUE.csv"
    core = {
        "schema": cells.MANIFEST_SCHEMA, "method_id": method, "window_id": window, "cell_kind": kind,
        "queue_binding": {"queue_row_present": row, "queue_cell_id": f"FX|{method}|{layer}|{window}" if row else None,
                          "source_queue_path": queue_path, "source_queue_sha256": _h(queue)},
        "registry_binding": {"path": "C:/fake/REGISTRY.csv", "sha256": _h("registry"), "method_id": method,
                             "addendum": {"addendum_path": f"C:/fake/ADDENDUM_{addendum_file}.csv", "addendum_sha256": _h(addendum_file),
                                          "addendum_row": {"method_id": method}, "addendum_row_sha256": _h("row:" + method)}},
        "plugin": {"path": f"C:/fake/{method}.py", "sha256": _h(plugin), "plugin_version": "1.0"},
        "parameters": {"k": params}, "parameter_sha256": _h(params), "domain": {"graph_type": "one_mode_undirected"},
        "source": {"formula": "test"}, "unit_level": "node", "output_columns": ["node_id", "value"],
        "code_hashes": [{"path": "C:/fake/harness.py", "sha256": _h(code)}],
        "input_hashes": [{"path": queue_path, "sha256": _h(queue)}, {"path": f"C:/fake/net/{window}.parquet", "sha256": net}],
        "resource_limits": {"max_rss_bytes": limits_rss, "max_wall_seconds": 60.0, "max_cpu_seconds": 60.0, "parallel_workers": 1,
                            "checkpoint_chunk_nodes": 4, "resource_tiers_sha256": _h("tiers")},
        "oracle_sample_seed": 1, "oracle_min_units": 1, "production_graph": False,
        "network_fingerprint_sha256": net, "cohort_fingerprint_sha256": _h(f"cohort:{window}"),
        "release": {"release_date": "2026-04-14"}, "cohort_binding": {"window_id": window},
        "network_binding": {"builder_id": "test", "graph_type": "one_mode_undirected", "network_layer": layer, "status": "PASS",
                            "network_fingerprint_sha256": net, "receipt_sha256": _h(f"receipt:{net}"),
                            **({"m2_effective_status_binding": M2_MANIFEST_BINDING} if M2_MANIFEST_BINDING else {})},
        "graph_expectation": {"node_count": 10, "network_fingerprint_sha256": net},
        "cell_group": group, "network_layer": layer, "graph_type": "one_mode_undirected", "lane_id": lane,
        "pilot_selection": {"pilot_window": pilot_window, "reason": "TEST", "network_layer": layer},
    }
    manifest = {**core, "binding_sha256": cells.binding_sha256(core), "manifest_version": version,
                "run_ids": cells.run_ids_for(kind, version), "attached_domain_inputs": [],
                "resource_estimate": {"est_seconds": 1.0, "est_peak_rss_bytes": 1000}}
    vdir = cells.version_dir(root, group, window, version)
    vdir.mkdir(parents=True)
    (vdir / cells.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def make_blocked(root: Path, group: str, window: str, version: int, kind: str = cells.KIND_PRODUCTION) -> None:
    vdir = cells.version_dir(root, group, window, version)
    vdir.mkdir(parents=True)
    (vdir / cells.BLOCKED_NAME).write_text(json.dumps({"status": "BLOCKED_DOMAIN", "codes": ["X"], "cell_kind": kind,
                                                       "binding_sha256": _h(f"b:{window}:{version}")}), encoding="utf-8")


def accept_pilot(root: Path, manifest: dict, production: bool = True) -> Path:
    group = cells.group_of(manifest)
    path = cells.pilot_accept_dir(root, group, manifest) / cells.PILOT_ACCEPTED_NAME
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"status": "ACCEPTED_PILOT_REPRODUCIBILITY", **cells.pilot_key(manifest),
                                "binding_sha256": manifest["binding_sha256"], "window_id": manifest["window_id"],
                                "attached_domain_inputs_sha256": cells.attached_inputs_sha256(manifest),
                                "pilot_selection": manifest["pilot_selection"], "accepted_utc": "2026-12-10T00:00:00Z"}),
                    encoding="utf-8")
    if production:
        accept_production(root, group, manifest["window_id"])
    return path


def accept_production(root: Path, group: str, window: str) -> Path:
    path = cells.accepted_cell_dir(root, group, window) / cells.ACCEPTED_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"status": "ACCEPTED_PRODUCTION_RESULT", "window_id": window}), encoding="utf-8")
    return path


def lane_row(method: str, window: str, layer: str = "assignee_projection", **fields: str) -> dict:
    """A queue row the P0 assignee lane admits (raw status BLOCKED, RESOURCE;EXECUTOR, method gate PASS)."""
    return {"queue_id": f"FX|{method}|{layer}|{window}", "method_id": method, "network_layer": layer, "window": window,
            "status": "BLOCKED", "status_after_p1": "BLOCKED", "current_blocking_gates": "RESOURCE;EXECUTOR",
            "method_validation_gate": "PASS", "p1_accepted_result_path": "", **fields}


def run_plan(world, store: JobStore | None = None) -> tuple[dict, JobStore]:
    store = store or JobStore(Path(":memory:"))
    stats = plan(world.cfg, store, world.log, wait_for_prepare=False)
    return stats, store


def cell_jobs(store: JobStore) -> dict[str, dict]:
    return {j["job_id"]: j for j in store.all() if j["kind"] != "prepare"}


def flags(store: JobStore) -> dict:
    return store.get_meta("c1_planner_flags", {})


def tree_digest(path: Path) -> dict[str, str]:
    return {str(p.relative_to(path)): _sha_file(p) for p in sorted(path.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------------------------------------------------------
# (a) an already-accepted year_2016 is never re-run after a binding / version change
# ---------------------------------------------------------------------------------------------------------------

def test_a_accepted_2016_pilot_not_rerun_after_binding_change(world):
    g = "m_a"
    p1 = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016")
    accept_pilot(world.root, p1)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    accept_production(world.root, g, "year_2017")
    # the C1 situation: a pre-fix prepare re-prepared the accepted pilot row (v002, new run version / code hash)
    make_manifest(world.root, g, "year_2016", 2, cells.KIND_PILOT, "year_2016", queue="q2", code="c2")
    make_manifest(world.root, g, "year_2018", 2, cells.KIND_PRODUCTION, "year_2016", queue="q2", code="c2")
    stats, store = run_plan(world)
    jobs = cell_jobs(store)
    assert not [j for j in jobs if "|year_2016|" in j], jobs  # never recomputed, whatever the version
    assert not jobs  # and the pending window is not released without a valid pilot
    assert stats["blocked_binding_validation_cells"] == 1
    assert flags(store)["blocked_binding_validation"] == [
        {"cell_group": g, "window_id": "year_2018", "status": VALIDATION_BLOCK, "reason": "PILOT_WINDOW_ALREADY_ACCEPTED_NO_RECOMPUTE"}]
    assert any(e == VALIDATION_BLOCK for e, _ in world.events)


def test_a_queued_pilot_jobs_on_accepted_cell_are_blocked(world):
    g = "m_a2@CPC_group_projection"
    p1 = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016", layer="CPC_group_projection", lane=SC_LANE)
    accept_pilot(world.root, p1)
    store = JobStore(Path(":memory:"))
    base = {"wall_limit": 1.0, "rss_limit": 1, "method_id": g, "window_id": "year_2016", "version": 4}
    store.add({**base, "job_id": f"pilot_run_1|{g}|year_2016|v004", "kind": "pilot_run_1"})
    store.add({**base, "job_id": f"pilot_run_2|{g}|year_2016|v004", "kind": "pilot_run_2", "state": RETRY})
    store.add({**base, "job_id": f"accept|{g}|year_2016|v004", "kind": "accept",
               "depends_on": [f"pilot_run_1|{g}|year_2016|v004", f"pilot_run_2|{g}|year_2016|v004"]})
    stats, store = run_plan(world, store)
    jobs = cell_jobs(store)
    assert jobs[f"pilot_run_1|{g}|year_2016|v004"]["state"] == BLOCKED
    assert jobs[f"pilot_run_1|{g}|year_2016|v004"]["blocked_code"] == ACCEPTED_GUARD_CODE
    assert jobs[f"pilot_run_2|{g}|year_2016|v004"]["state"] == BLOCKED
    assert stats["accepted_cell_jobs_blocked"] == 2
    assert store.propagate_blocked_dependencies() == [f"accept|{g}|year_2016|v004"]


# ---------------------------------------------------------------------------------------------------------------
# (b) binding version change: contract hashes unchanged vs changed
# ---------------------------------------------------------------------------------------------------------------

def test_b_version_change_with_identical_contract_needs_no_new_pilot(world):
    g = "m_b"
    p1 = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016", queue="q1", addendum_file="v3_1")
    accept_pilot(world.root, p1)
    # V3.2-style release switch: new queue file + new addendum file, same code / plugin / parameters / network contract
    prod = make_manifest(world.root, g, "year_2017", 2, cells.KIND_PRODUCTION, "year_2016", queue="q2", addendum_file="v3_2")
    assert prod["binding_sha256"] != p1["binding_sha256"]
    assert contract.contract_key(prod) == contract.contract_key(p1)
    stats, store = run_plan(world)
    jobs = cell_jobs(store)
    assert set(jobs) == {f"run|{g}|year_2017|v002", f"accept|{g}|year_2017|v002"}
    assert stats["pilots_reused_accepted"] == 1 and stats["methods_pilot_accepted"] == 1
    assert not [j for j in jobs if j.startswith("pilot_run")]


@pytest.mark.parametrize("change", [{"code": "c2"}, {"plugin": "p2"}, {"params": "k2"}, {"limits_rss": 2 << 30}])
def test_b_version_change_with_changed_contract_is_not_validated_by_old_pilot(world, change):
    g = "m_b2"
    p1 = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016")
    accept_pilot(world.root, p1)
    make_manifest(world.root, g, "year_2017", 2, cells.KIND_PRODUCTION, "year_2016", queue="q2", **change)
    stats, store = run_plan(world)
    assert not cell_jobs(store)
    [flag] = flags(store)["blocked_binding_validation"]
    assert flag["window_id"] == "year_2017" and flag["reason"].startswith("CONTRACT_HASH_MISMATCH:")


def test_b_contract_classification_version_vs_contract():
    base = {"schema": cells.MANIFEST_SCHEMA, "method_id": "m", "window_id": "year_2017", "cell_kind": "PRODUCTION",
            "plugin": {"path": "C:/a/m.py", "sha256": "1" * 64, "plugin_version": "1"}, "parameters": {"k": 1},
            "parameter_sha256": "2" * 64, "code_hashes": [{"path": "C:/a/h.py", "sha256": "3" * 64}],
            "queue_binding": {"source_queue_path": "C:/q/A.csv", "source_queue_sha256": "4" * 64},
            "registry_binding": {"sha256": "5" * 64, "addendum": {"addendum_path": "C:/x/V31.csv", "addendum_sha256": "6" * 64,
                                                                    "addendum_row_sha256": "7" * 64}},
            "input_hashes": [{"path": "C:/q/A.csv", "sha256": "4" * 64}, {"path": "C:/n/E.parquet", "sha256": "8" * 64}],
            "network_binding": {"builder_id": "cpc", "built_utc": "t1", "manifest_row_index": 3, "receipt_sha256": "9" * 64},
            "resource_limits": {"max_rss_bytes": 1}, "pilot_selection": {"pilot_window": "year_2016"}}
    key = contract.contract_key(base)
    net = contract.network_input_sha256(base)

    def variant(**path_values):
        out = json.loads(json.dumps(base))
        for dotted, value in path_values.items():
            node = out
            *parents, last = dotted.split(".")
            for p in parents:
                node = node[p]
            node[last] = value
        return out

    version_only = [variant(**{"queue_binding.source_queue_sha256": "a" * 64, "queue_binding.source_queue_path": "C:/q/B.csv"}),
                    variant(**{"registry_binding.addendum.addendum_sha256": "b" * 64,
                               "registry_binding.addendum.addendum_path": "C:/x/V32.csv"}),
                    variant(**{"plugin.path": "C:/moved/m.py"}),
                    variant(**{"network_binding.built_utc": "t2", "network_binding.manifest_row_index": 9}),
                    variant(**{"pilot_selection": {"pilot_window": "year_2017"}})]
    for v in version_only:
        assert contract.contract_key(v) == key
    queue_moved = variant(**{"queue_binding.source_queue_path": "C:/q/B.csv",
                             "input_hashes": [{"path": "C:/q/B.csv", "sha256": "a" * 64}, {"path": "C:/n/E.parquet", "sha256": "8" * 64}]})
    assert contract.network_input_sha256(queue_moved) == net  # the queue CSV is version identity, never network input
    contract_changes = {"method_code_sha256": [variant(**{"plugin.sha256": "c" * 64}), variant(code_hashes=[{"path": "C:/a/h.py", "sha256": "d" * 64}])],
                        "parameter_sha256": [variant(parameter_sha256="e" * 64)],
                        "binding_contract_sha256": [variant(**{"registry_binding.addendum.addendum_row_sha256": "f" * 64}),
                                                    variant(**{"resource_limits.max_rss_bytes": 2}),
                                                    variant(**{"network_binding.builder_id": "other"})]}
    for component, variants in contract_changes.items():
        for v in variants:
            assert contract.contract_key(v)[component] != key[component]
    rebuilt = variant(input_hashes=[{"path": "C:/q/A.csv", "sha256": "4" * 64}, {"path": "C:/n/E.parquet", "sha256": "0" * 64}])
    assert contract.network_input_sha256(rebuilt) != net and contract.reuse_mismatch(rebuilt, base) == ["network_input_sha256"]


# ---------------------------------------------------------------------------------------------------------------
# (c) all annual windows accepted, rolling windows pending
# ---------------------------------------------------------------------------------------------------------------

def test_c_candidate_order_and_reason():
    windows = ["pooled_2016_2025", "rolling5_2016_2020", "rolling3_2017_2019", "rolling3_2016_2018", "year_2019",
               "year_2017", "2016-2025"]
    assert contract.order_candidates(windows) == ["year_2017", "year_2019", "rolling3_2016_2018", "rolling3_2017_2019",
                                                  "rolling5_2016_2020", "pooled_2016_2025"]
    legacy = {"pilot_window": "year_2016", "reason": "YEAR_2016_NETWORK_PASS", "network_layer": "L"}
    assert contract.selection_for("year_2016", "L", legacy) is legacy  # unchanged choice -> unchanged binding
    assert contract.selection_for("year_2017", "L", legacy)["reason"] == contract.REASON_ANNUAL
    assert contract.selection_for("rolling3_2016_2018", "L", legacy)["reason"] == contract.REASON_ROLLING_POOLED


def test_c_prepare_candidates_skip_accepted_annual_windows(world):
    import prepare_cells as pc

    rows = {w: (lane_row("m_c", w), None) for w in ANNUAL + ["rolling3_2016_2018", "pooled_2016_2025"]}
    group = {"group": "m_c", "method_id": "m_c", "layer": "assignee_projection", "rows": rows, "duplicates": {},
             "lane": {"lane_id": P0_LANE, "network_source": "p0_assignee_graph"}}
    ctx = SimpleNamespace(index=None)
    cfg = m2_pin_rows(world.cfg, [r for r, _m in rows.values()], world.root.parent / "m2")
    accepted = {"year_2016", "year_2017", "year_2018", "year_2019"}
    assert pc._pilot_candidates(cfg, "m_c", group, ctx, lambda _g, w: w in accepted) == ["rolling3_2016_2018", "pooled_2016_2025"]
    # R2: the configured pilot window (year_2016) without a queue row is never a candidate (no pilot-only pilot) ...
    no_2016 = {**group, "rows": {w: r for w, r in rows.items() if w != "year_2016"}}
    assert world.cfg["pilot_window"] == "year_2016"
    assert pc._pilot_candidates(cfg, "m_c", no_2016, ctx, lambda _g, w: False)[0] == "year_2017"
    # ... and a window whose queue row is ambiguous (duplicate rows) is not one either
    dup = {**group, "duplicates": {"year_2016": ["a", "b"]}}
    assert pc._pilot_candidates(cfg, "m_c", dup, ctx, lambda _g, w: False)[0] == "year_2017"
    # only pilot-only / accepted windows left -> no candidate at all
    assert pc._pilot_candidates(cfg, "m_c", {**no_2016, "rows": {"year_2017": rows["year_2017"]}}, ctx, lambda _g, w: True) == []


def test_c_all_annual_accepted_rolling_pilot_planned(world):
    g = "m_c3"
    for w in ANNUAL:
        accept_production(world.root, g, w)
        make_manifest(world.root, g, w, 1, cells.KIND_PILOT if w == "year_2016" else cells.KIND_PRODUCTION, "year_2016")
    make_manifest(world.root, g, "rolling3_2016_2018", 2, cells.KIND_PILOT, "rolling3_2016_2018", code="c2")
    make_manifest(world.root, g, "rolling5_2016_2020", 2, cells.KIND_PRODUCTION, "rolling3_2016_2018", code="c2")
    stats, store = run_plan(world)
    jobs = set(cell_jobs(store))
    assert jobs == {f"{k}|{g}|rolling3_2016_2018|v002" for k in ("pilot_run_1", "pilot_run_2", "accept")}
    assert stats["methods_pilot_pending"] == 1


# ---------------------------------------------------------------------------------------------------------------
# (d) no legal new window -> NO_NEW_WORK
# ---------------------------------------------------------------------------------------------------------------

def test_d_no_new_work(world):
    g = "m_d"
    p1 = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016")
    accept_pilot(world.root, p1)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    accept_production(world.root, g, "year_2017")
    make_blocked(world.root, g, "rolling3_2016_2018", 1)
    # pretend the pilot acceptance was lost / the binding changed: nothing pending, so still no pilot
    for path in (world.root / "accepted" / g / "_pilot").rglob("*.json"):
        path.unlink()
    stats, store = run_plan(world)
    assert not cell_jobs(store)
    assert stats["no_new_work_groups"] == 1 and stats["groups_complete_pilot_skipped"] == 1
    assert flags(store)["no_new_work_groups"] == [g]
    assert [e for e, _ in world.events].count(NO_NEW_WORK) == 1
    run_plan(world, store)  # unchanged state: the event is not repeated every cycle
    assert [e for e, _ in world.events].count(NO_NEW_WORK) == 1


def test_r2_pilot_only_pilot_never_planned_blocks_pending_work(world):
    """R2: a (legacy) prepared pilot WITHOUT a queue row never gets pilot jobs; pending production windows that name it
    are not released (fail closed), even if that pilot-only cell was accepted earlier."""
    g = "m_r2"
    p = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016", row=False)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    _stats, store = run_plan(world)
    assert not cell_jobs(store)
    assert flags(store)["blocked_binding_validation"] == [
        {"cell_group": g, "window_id": "year_2017", "status": VALIDATION_BLOCK, "reason": "PILOT_WINDOW_WITHOUT_QUEUE_ROW"}]
    accept_pilot(world.root, p, production=False)  # a historical pilot-only acceptance does not validate production
    _stats, store2 = run_plan(world)
    assert not cell_jobs(store2) and flags(store2)["blocked_binding_validation"][0]["reason"] == "PILOT_WINDOW_WITHOUT_QUEUE_ROW"


def test_d_pilot_only_cell_alone_is_no_new_work(world):
    g = "m_d2"
    make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016", row=False)  # pilot-only, never accepted
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    accept_production(world.root, g, "year_2017")
    stats, store = run_plan(world)
    assert not cell_jobs(store) and stats["no_new_work_groups"] == 1


# ---------------------------------------------------------------------------------------------------------------
# (e) new work that cannot be validated -> BLOCKED_BINDING_VALIDATION
# ---------------------------------------------------------------------------------------------------------------

def test_e_pilot_blocked_at_prepare(world):
    g = "m_e"
    make_blocked(world.root, g, "year_2016", 1, cells.KIND_PILOT)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    _stats, store = run_plan(world)
    assert not cell_jobs(store)
    assert flags(store)["blocked_binding_validation"][0]["reason"] == "PILOT_BLOCKED_AT_PREPARE"


def test_e_inconsistent_or_missing_pilot(world):
    make_manifest(world.root, "m_e2", "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    make_manifest(world.root, "m_e2", "year_2018", 1, cells.KIND_PRODUCTION, "year_2017")
    make_manifest(world.root, "m_e3", "year_2017", 1, cells.KIND_PRODUCTION, "year_2016")
    _stats, store = run_plan(world)
    assert not cell_jobs(store)
    reasons = {(f["cell_group"], f["reason"].split(":")[0]) for f in flags(store)["blocked_binding_validation"]}
    assert reasons == {("m_e2", "PILOT_SELECTION_INCONSISTENT"), ("m_e3", "PILOT_CELL_NOT_PREPARED")}


def test_e_prepare_marks_unvalidatable_work_fail_closed(world):
    import prepare_cells as pc

    plugin = world.root / "methods" / "m_e4.py"
    plugin.write_text("# fake\n", encoding="utf-8")
    group = {"group": "m_e4", "method_id": "m_e4", "layer": "assignee_projection", "duplicates": {},
             "rows": {w: (lane_row("m_e4", w), None) for w in ("year_2017", "year_2018")}, "pilot_selection": None,
             "lane": {"lane_id": P0_LANE, "network_source": "p0_assignee_graph"}}

    def failing_core(grp, window_id):  # every candidate fails a window gate (e.g. graph receipt mismatch)
        return None, pc._cell_result(pc._ids(grp, window_id), "WINDOW_GATE_FAIL", None, "GATE_FAIL", code="X", detail="")

    ctx = SimpleNamespace(index=None, core=failing_core, plugins={"m_e4": plugin}, disk=None)
    cfg = m2_pin_rows(world.cfg, [r for r, _m in group["rows"].values()], world.root.parent / "m2")
    results: list[dict] = []
    left = pc._select_pilot_and_windows(cfg, "m_e4", group, ctx, results, None, lambda _g, _w: False)
    assert left == [] and group["pilot_selection"] is None
    for window in ("year_2017", "year_2018"):
        latest = cells.latest_complete(world.root, "m_e4", window)
        receipt = json.loads((latest[1] / cells.BLOCKED_NAME).read_text(encoding="utf-8"))
        assert latest[2] == "BLOCKED" and receipt["status"] == "BLOCKED_BINDING_VALIDATION"
        assert receipt["codes"] == ["NO_LEGAL_UNACCEPTED_PILOT_WINDOW"] and receipt["cell_kind"] == "PRODUCTION"
    again: list[dict] = []  # idempotent: unchanged refusals are kept, not re-versioned
    pc._select_pilot_and_windows(cfg, "m_e4", {**group, "pilot_selection": None}, ctx, again, None, lambda _g, _w: False)
    assert {r["action"] for r in again if r.get("codes")} == {"KEPT"}
    _stats, store = run_plan(world)
    assert not cell_jobs(store)


# ---------------------------------------------------------------------------------------------------------------
# (f) pilot success is the production acceptance; the cell is never computed again
# ---------------------------------------------------------------------------------------------------------------

def test_f_accepted_pilot_window_gets_no_second_compute(world):
    g = "m_f"
    accept_production(world.root, g, "year_2016")
    p = make_manifest(world.root, g, "year_2017", 2, cells.KIND_PILOT, "year_2017", code="c2")
    make_manifest(world.root, g, "year_2018", 2, cells.KIND_PRODUCTION, "year_2017", code="c2")
    _stats, store = run_plan(world)
    assert {j for j in cell_jobs(store)} == {f"{k}|{g}|year_2017|v002" for k in ("pilot_run_1", "pilot_run_2", "accept")}
    accept_pilot(world.root, p)  # twice-run pilot accepted = production result of year_2017
    _stats, store2 = run_plan(world)
    jobs = set(cell_jobs(store2))
    assert jobs == {f"run|{g}|year_2018|v002", f"accept|{g}|year_2018|v002"}
    assert not [j for j in jobs if "|year_2017|" in j]


# ---------------------------------------------------------------------------------------------------------------
# (g) crash / resume with RUNNING / RETRY pilot jobs: no duplicate compute
# ---------------------------------------------------------------------------------------------------------------

def test_g_resume_with_running_and_retry_pilot_jobs(world, tmp_path):
    g = "m_g"
    accept_production(world.root, g, "year_2016")
    p = make_manifest(world.root, g, "year_2017", 1, cells.KIND_PILOT, "year_2017")
    make_manifest(world.root, g, "year_2018", 1, cells.KIND_PRODUCTION, "year_2017")
    store = JobStore(tmp_path / "queue.sqlite")
    run_plan(world, store)
    ids = sorted(cell_jobs(store))
    store.update(f"pilot_run_1|{g}|year_2017|v001", state=RUNNING, pid=123)
    store.update(f"pilot_run_2|{g}|year_2017|v001", state=RETRY, transient_retries=1)
    stats, _ = run_plan(world, store)  # supervisor restarted while the pilot was in flight
    assert stats["new_jobs"] == 0 and sorted(cell_jobs(store)) == ids
    assert cell_jobs(store)[f"pilot_run_1|{g}|year_2017|v001"]["state"] == RUNNING  # planner never touches RUNNING
    # the accept finished just before the crash, its job row still says RUNNING; recover() resets to PENDING
    accept_pilot(world.root, p)
    for job_id in (f"pilot_run_1|{g}|year_2017|v001", f"accept|{g}|year_2017|v001"):
        store.update(job_id, state=PENDING)
    stats, _ = run_plan(world, store)
    jobs = cell_jobs(store)
    assert jobs[f"pilot_run_1|{g}|year_2017|v001"]["blocked_code"] == ACCEPTED_GUARD_CODE
    assert jobs[f"pilot_run_2|{g}|year_2017|v001"]["blocked_code"] == ACCEPTED_GUARD_CODE
    assert jobs[f"accept|{g}|year_2017|v001"]["state"] == PENDING  # accept of an accepted cell = ALREADY_ACCEPTED, no compute
    assert f"run|{g}|year_2018|v001" in jobs and stats["accepted_cell_jobs_blocked"] == 2
    store.close()


def test_g_dispatch_guard_never_launches_accepted_cell(world, tmp_path, monkeypatch):
    import supervisor as sv_main

    g = "m_g2"
    accept_production(world.root, g, "year_2017")
    sup = sv_main.Supervisor(world.cfg, max_parallel=1, exit_when_idle=True, dry_run=False)
    sup.store = JobStore(tmp_path / "q.sqlite")
    base = {"wall_limit": 1.0, "rss_limit": 1, "method_id": g, "version": 1}
    sup.store.add({**base, "job_id": f"run|{g}|year_2017|v001", "kind": "run", "window_id": "year_2017"})
    launched = []
    monkeypatch.setattr(sup, "launch", lambda job, tier=None: launched.append(job["job_id"]))
    monkeypatch.setattr(sup, "_disk_ok", lambda: True)
    sup.dispatch()
    job = sup.store.get(f"run|{g}|year_2017|v001")
    assert launched == [] and job["state"] == BLOCKED and job["blocked_code"] == ACCEPTED_GUARD_CODE
    sup.store.close()


# ---------------------------------------------------------------------------------------------------------------
# (h) hash mismatch (plugin / parameters / code / network) blocks
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change, component", [({"plugin": "p9"}, "method_code_sha256"), ({"code": "c9"}, "method_code_sha256"),
                                               ({"params": "k9"}, "parameter_sha256")])
def test_h_production_hash_mismatch_blocks(world, change, component):
    g = "m_h"
    p = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016")
    accept_pilot(world.root, p)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016", **change)
    make_manifest(world.root, g, "year_2018", 1, cells.KIND_PRODUCTION, "year_2016")
    _stats, store = run_plan(world)
    assert set(cell_jobs(store)) == {f"run|{g}|year_2018|v001", f"accept|{g}|year_2018|v001"}
    [flag] = flags(store)["blocked_binding_validation"]
    assert flag["window_id"] == "year_2017" and component in flag["reason"]


def _network_row(layer: str, window: str, fp: str) -> dict:
    return {"network_layer": layer, "window_id": window, "graph_type": "one_mode_undirected", "status": "NETWORK_PASS_BUILT_SIDECAR",
            "receipt_path": "C:/fake/NETWORK_RECEIPT.json", "receipt_sha256": _h(f"receipt:{fp}"), "network_fingerprint_sha256": fp,
            "cohort_sorted_patent_id_sha256": "", "node_count": 10, "edge_count": 5, "isolate_count": 0, "max_degree": 3,
            "built_utc": "2026-12-08T00:00:00Z", "builder_id": "test"}


def test_h_pilot_network_input_change_blocks(world):
    layer = "CPC_group_projection"
    g = f"m_hn@{layer}"
    p = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016", layer=layer, lane=SC_LANE)
    accept_pilot(world.root, p)
    make_manifest(world.root, g, "year_2017", 1, cells.KIND_PRODUCTION, "year_2016", layer=layer, lane=SC_LANE)
    (world.root / "networks").mkdir()
    sc.append_manifest(world.root, [_network_row(layer, "year_2016", p["network_fingerprint_sha256"])])
    _stats, store = run_plan(world)
    assert set(cell_jobs(store)) == {f"run|{g}|year_2017|v001", f"accept|{g}|year_2017|v001"}  # control: same network
    sc.append_manifest(world.root, [{**_network_row(layer, "year_2016", _h("rebuilt")), "built_utc": "2026-12-11T00:00:00Z"}],
                       shard="late")
    _stats, store2 = run_plan(world)
    assert not cell_jobs(store2)
    assert flags(store2)["blocked_binding_validation"][0]["reason"] == "PILOT_NETWORK_INPUT_CHANGED"


# ---------------------------------------------------------------------------------------------------------------
# (i) planner never writes accepted receipts
# ---------------------------------------------------------------------------------------------------------------

def test_i_planner_leaves_accepted_tree_byte_identical(world):
    g = "m_i"
    p = make_manifest(world.root, g, "year_2016", 1, cells.KIND_PILOT, "year_2016")
    accept_pilot(world.root, p)
    make_manifest(world.root, g, "year_2017", 2, cells.KIND_PILOT, "year_2016", code="c2")  # stale C1-style pilot
    make_manifest(world.root, g, "year_2018", 2, cells.KIND_PRODUCTION, "year_2016", code="c2")
    before = tree_digest(world.root / "accepted")
    run_plan(world)
    assert tree_digest(world.root / "accepted") == before


# ---------------------------------------------------------------------------------------------------------------
# end to end on the synthetic sidecar environment (real prepare / exec / accept / supervisor)
# ---------------------------------------------------------------------------------------------------------------

LAYER = "citation_directed"
GROUP = f"dummy_layer_dir@{LAYER}"


def _add_window_2018(env) -> None:
    root = Path(env["root"])
    with open(env["queue"], newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    extra = {**[r for r in rows if r["queue_id"] == f"FX|dummy_layer_dir|{LAYER}|year_2017"][0],
             "queue_id": f"FX|dummy_layer_dir|{LAYER}|year_2018", "window": "year_2018",
             "cohort_fingerprint_sha256_post_correction": sc.cohort_fp("year_2018")}
    with open(env["queue"], "a", newline="", encoding="utf-8") as stream:
        csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS).writerow(extra)
    cfg = m2_pin({**env["cfg"], "queue_sha256": _sha_file(Path(env["queue"]))})
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    sc.append_manifest(root, [sc.write_network(root, LAYER, "year_2018", sc.cohort_fp("year_2018"))], shard="late")


def _drop_queue_row(env, window_label: str) -> None:
    with open(env["queue"], newline="", encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["queue_id"] != f"FX|dummy_layer_dir|{LAYER}|{window_label}"]
    with open(env["queue"], "w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    cfg = m2_pin({**env["cfg"], "queue_sha256": _sha_file(Path(env["queue"]))})
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg


def test_e2e_r2_pilot_only_2016_skipped_for_first_queue_row_window(tmp_path):
    """R2: the configured pilot window year_2016 has a PASS network but NO queue row -> it is never computed; the pilot is
    the first unaccepted queue-row annual window (year_2017), whose twice-run acceptance is its production result."""
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    root = Path(env["root"])
    _drop_queue_row(env, "2016")
    _add_window_2018(env)
    assert h.run_until_idle(env, timeout=600) == 0
    jobs = h.jobs(env)
    assert all(j["state"] == DONE for j in jobs.values()), {k: j["blocked_code"] for k, j in jobs.items() if j["state"] != DONE}
    assert cells.latest_complete(root, GROUP, "year_2016") is None and not [j for j in jobs if "|year_2016|" in j]
    pilot = se.read(se.latest_manifest(env, GROUP, "year_2017"))
    assert pilot["cell_kind"] == "PILOT" and pilot["queue_binding"]["queue_row_present"]
    assert pilot["pilot_selection"]["pilot_window"] == "year_2017" and pilot["pilot_selection"]["reason"] == contract.REASON_ANNUAL
    assert pilot["pilot_selection"]["selection_rule"] == contract.SELECTION_RULE
    assert not [j for j in jobs if j.startswith(f"run|{GROUP}|year_2017|")]  # no second compute of the pilot cell
    assert se.read(root / "accepted" / GROUP / "year_2017" / cells.ACCEPTED_NAME)["reproducibility"]["independent_runs"] == 2
    assert se.read(root / "accepted" / GROUP / "year_2018" / cells.ACCEPTED_NAME)["reproducibility"]["status"] == \
        "PASS_SINGLE_EXECUTION_AFTER_ACCEPTED_PILOT"


def test_e2e_r2_only_pilot_only_candidate_left_is_no_new_work(tmp_path):
    """R2: after a contract change, every queue-row window is accepted; the only remaining window (year_2016, PASS network,
    configured pilot window) has no queue row -> NO_NEW_WORK, nothing prepared or computed for it."""
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    root = Path(env["root"])
    _drop_queue_row(env, "2016")
    assert h.run_until_idle(env, timeout=600) == 0
    assert (root / "accepted" / GROUP / "year_2017" / cells.ACCEPTED_NAME).is_file()
    before = tree_digest(root / "accepted")
    plugin = root / "methods" / "dummy_layer_dir.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# contract change, only a pilot-only window remains\n", encoding="utf-8")
    assert h.run_until_idle(env, timeout=600) == 0
    jobs = h.jobs(env)
    assert not [j for j in jobs if j.startswith(("pilot_run", "run|", "accept|")) and "|year_2017|" not in j]
    assert cells.latest_complete(root, GROUP, "year_2016") is None
    summaries = sorted((root / "logs" / "prepare").glob("PREPARE_SUMMARY_*.json"))
    assert any(c.get("action") == "NO_NEW_WORK" and c["cell_group"] == GROUP for c in se.read(summaries[-1])["cells"])
    assert any(e["event"] == NO_NEW_WORK and GROUP in e.get("cell_groups", []) for e in h.log_events(env))
    assert tree_digest(root / "accepted") == before


def _first_round(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    root = Path(env["root"])
    assert h.run_until_idle(env, timeout=600) == 0
    assert all(j["state"] == DONE for j in h.jobs(env).values())
    for w in ("year_2016", "year_2017"):
        assert (root / "accepted" / GROUP / w / cells.ACCEPTED_NAME).is_file()
    versions = {w: cells.latest_complete(root, GROUP, w)[0] for w in ("year_2016", "year_2017")}
    return env, root, tree_digest(root / "accepted"), versions


def _assert_history_untouched(root: Path, before: dict, versions: dict) -> None:
    after = tree_digest(root / "accepted")
    assert {k: after.get(k) for k in before} == before  # (i) every pre-existing accepted file byte-identical
    for w, v in versions.items():  # accepted cells never re-prepared
        assert cells.latest_complete(root, GROUP, w)[0] == v


def test_e2e_contract_change_pilots_first_unaccepted_window(tmp_path):
    env, root, before, versions = _first_round(tmp_path)
    _add_window_2018(env)
    plugin = root / "methods" / "dummy_layer_dir.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# contract change (method code)\n", encoding="utf-8")
    assert h.run_until_idle(env, timeout=600) == 0
    jobs = h.jobs(env)
    assert all(j["state"] == DONE for j in jobs.values()), {k: j["blocked_code"] for k, j in jobs.items() if j["state"] != DONE}
    # (a) year_2016 (accepted) is never recomputed; only its original v001 pilot jobs exist
    assert sorted(j for j in jobs if "|year_2016|" in j) == sorted(f"{k}|{GROUP}|year_2016|v001" for k in ("pilot_run_1", "pilot_run_2", "accept"))
    # (b, changed contract) a fresh pilot on the first unaccepted annual window
    pilot = se.read(se.latest_manifest(env, GROUP, "year_2018"))
    assert pilot["cell_kind"] == "PILOT" and pilot["pilot_selection"]["reason"] == contract.REASON_ANNUAL
    # (f) its twice-run acceptance is the production result; no production run of the same cell
    assert not [j for j in jobs if j.startswith(f"run|{GROUP}|year_2018|")]
    record = se.read(root / "accepted" / GROUP / "year_2018" / cells.ACCEPTED_NAME)
    assert record["cell_kind"] == "PILOT" and record["reproducibility"]["independent_runs"] == 2
    assert sorted(p.name for p in (root / "attempts" / GROUP / "year_2018").iterdir()) == ["pilot-a-v001", "pilot-b-v001"]
    assert sorted(p.name.split("-")[0] for p in (root / "accepted" / GROUP / "_pilot").iterdir()) == ["year_2016", "year_2018"]
    _assert_history_untouched(root, before, versions)


def test_e2e_version_only_change_reuses_accepted_pilot(tmp_path):
    env, root, before, versions = _first_round(tmp_path)
    _add_window_2018(env)  # queue file + network manifest change: binding of every new cell changes, contract does not
    assert h.run_until_idle(env, timeout=600) == 0
    jobs = h.jobs(env)
    assert all(j["state"] == DONE for j in jobs.values()), {k: j["blocked_code"] for k, j in jobs.items() if j["state"] != DONE}
    assert sorted(j for j in jobs if j.startswith("pilot_run")) == [f"pilot_run_1|{GROUP}|year_2016|v001", f"pilot_run_2|{GROUP}|year_2016|v001"]
    prod = se.read(se.latest_manifest(env, GROUP, "year_2018"))
    assert prod["cell_kind"] == "PRODUCTION" and prod["pilot_selection"]["pilot_window"] == "year_2016"
    record = se.read(root / "accepted" / GROUP / "year_2018" / cells.ACCEPTED_NAME)
    assert record["reproducibility"]["status"] == "PASS_SINGLE_EXECUTION_AFTER_ACCEPTED_PILOT"
    summaries = sorted((root / "logs" / "prepare").glob("PREPARE_SUMMARY_*.json"))
    reused = [c for c in se.read(summaries[-1])["cells"] if c.get("action") == "PILOT_REUSED_IDENTICAL_CONTRACT"]
    assert [c["pilot_window"] for c in reused if c["cell_group"] == GROUP] == ["year_2016"]
    assert len(list((root / "accepted" / GROUP / "_pilot").iterdir())) == 1
    _assert_history_untouched(root, before, versions)


def test_e2e_no_pending_work_after_contract_change_is_no_new_work(tmp_path):
    env, root, before, versions = _first_round(tmp_path)
    plugin = root / "methods" / "dummy_layer_dir.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# contract change, nothing pending\n", encoding="utf-8")
    assert h.run_until_idle(env, timeout=600) == 0
    jobs = h.jobs(env)
    assert not [j for j in jobs if j.startswith(("pilot_run", "run|")) and not j.endswith("|v001")]
    summaries = sorted((root / "logs" / "prepare").glob("PREPARE_SUMMARY_*.json"))
    assert any(c.get("action") == "NO_NEW_WORK" and c["cell_group"] == GROUP for c in se.read(summaries[-1])["cells"])
    assert any(e["event"] == NO_NEW_WORK and GROUP in e.get("cell_groups", []) for e in h.log_events(env))
    _assert_history_untouched(root, before, versions)
