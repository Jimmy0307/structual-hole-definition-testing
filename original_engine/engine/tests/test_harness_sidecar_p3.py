"""P3 harness tests: sidecar network lane (3 graph types), receipts, layer domain, pilots per (method, layer),
resource preflight codes, snapshot invariants, and the unchanged assignee path. All data is synthetic (temp dirs)."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import m2_fixture  # noqa: E402  M2 (round 9)
import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402
import sv_helpers as h  # noqa: E402


def _prepare(env) -> dict:
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    return se.read(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"])


def _cells(summary: dict) -> dict:
    return {(c["cell_group"], c["window_id"]): c for c in summary["cells"]}


def _manifest(env, group: str, window: str) -> dict:
    return se.read(se.latest_manifest(env, group, window))


def _exec(env, group: str, window: str, run_id: str) -> tuple[int, dict]:
    path = se.latest_manifest(env, group, window)
    result = se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", run_id)
    return result.returncode, json.loads(result.stdout.strip().splitlines()[-1])


def _rewrite_queue(env, mutate) -> None:
    queue = Path(env["queue"])
    with queue.open("r", newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    rows = [mutate(dict(r)) for r in rows]
    with queue.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    cfg = m2_fixture.attach({**env["cfg"], "queue_sha256": hashlib.sha256(queue.read_bytes()).hexdigest()})  # M2 re-pin
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg


def _set_cfg(env, **changes) -> None:
    cfg = m2_fixture.attach({**env["cfg"], **changes})  # M2: re-pin the view when a test rewrote the queue
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg


@pytest.fixture(scope="module")
def e2e(tmp_path_factory):
    env = sc.build(tmp_path_factory.mktemp("p3e2e"))
    summary = _prepare(env)
    assert h.run_until_idle(env, timeout=600) == 0
    return env, summary


def test_p3_sidecar_end_to_end_all_graph_types(e2e):
    env, summary = e2e
    root = Path(env["root"])
    jobs = h.jobs(env)
    assert jobs and all(j["state"] == "DONE" for j in jobs.values()), {k: j["blocked_code"] for k, j in jobs.items() if j["state"] != "DONE"}
    accepted = {str(p.relative_to(root / "accepted").parent) for p in h.accepted(env)}
    sidecar_groups = ("dummy_layer_und@inventor_projection", "dummy_layer_dir@citation_directed",
                      "dummy_layer_two@inventor_patent_incidence", "dummy_addendum@inventor_projection")
    for group in sidecar_groups:  # the legacy "2016" row is accepted as the pilot's production result
        assert {f"{group}\\year_2016", f"{group}\\year_2017"} <= accepted
    assert {"dummy_layer_und@CPC_group_projection\\year_2017", "dummy_layer_und@CPC_group_projection\\year_2018"} <= accepted
    assert {"dummy_degree\\year_2016", "dummy_degree\\year_2017", "dummy_degree\\year_2018"} <= accepted  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    assert len(accepted) == 13

    # graph types and network binding of the sidecar pilots
    for group, graph_type in (("dummy_layer_und@inventor_projection", "one_mode_undirected"),
                              ("dummy_layer_dir@citation_directed", "one_mode_directed"),
                              ("dummy_layer_two@inventor_patent_incidence", "two_mode")):
        m = _manifest(env, group, "year_2016")
        assert m["schema"] == "shb-offline-plugin-cell-manifest/2"
        assert m["cell_kind"] == "PILOT" and m["graph_type"] == graph_type and m["lane_id"] == "SIDECAR_NETWORK_P3"
        nb = m["network_binding"]
        assert nb["status"] == "PASS_SIDECAR_NETWORK_BUILT_P3" and nb["note"] == "queue_network_fingerprint_was_missing"
        assert nb["receipt_sha256"] == hashlib.sha256(Path(nb["receipt_path"]).read_bytes()).hexdigest()
        assert m["network_fingerprint_sha256"] == nb["network_fingerprint_sha256"]
        qb = m["queue_binding"]
        assert qb["queue_row_present"] and qb["window_label_in_queue"] == "2016"
        assert qb["window_label_mapping"]["status"] == "PASS_COHORT_ROW_MATCH" and qb["window_label_mapping"]["window_id"] == "year_2016"
        assert m["registry_binding"]["gate_source"] == "REGISTRY"
        assert m["pilot_selection"]["pilot_window"] == "year_2016"
        record = se.read(root / "accepted" / group / "year_2016" / "ACCEPTED_PRODUCTION_RESULT.json")
        assert record["reproducibility"]["status"] == "PASS_IDENTICAL_OUTPUT_HASHES" and record["network_layer"] == m["network_layer"]
        pilots = list((root / "accepted" / group / "_pilot").glob("*/PILOT_ACCEPTANCE.json"))
        assert len(pilots) == 1 and se.read(pilots[0])["network_layer"] == m["network_layer"]
        receipt = se.read(Path(record["executions"][0]["receipt_path"]))
        assert receipt["cell_group"] == group and receipt["oracle"]["status"] == "PASS"

    # addendum grant recorded; fallback pilot recorded; layer not declared; 2016 network not built
    add = _manifest(env, "dummy_addendum@inventor_projection", "year_2017")
    assert add["registry_binding"]["gate_source"] == "P3_REGISTRY_ADDENDUM"
    assert add["registry_binding"]["addendum"]["evidence"]["sha256"]
    cpc = _manifest(env, "dummy_layer_und@CPC_group_projection", "year_2017")
    assert cpc["cell_kind"] == "PILOT" and "EARLIEST_PASS_ANNUAL_WINDOW" in cpc["pilot_selection"]["reason"]
    assert cpc["queue_binding"]["queue_row_present"] and cpc["queue_binding"]["window_label_mapping"] is None
    cells = _cells(summary)
    blocked = cells[("dummy_degree@inventor_projection", "year_2017")]
    assert blocked["state"] == "BLOCKED" and blocked["codes"] == ["BLOCKED_DOMAIN_LAYER_NOT_DECLARED:inventor_projection"]
    assert summary["rows_not_admitted_by_reason"]["NETWORK_NOT_PASS:NOT_BUILT"] == 1

    # assignee path unchanged: original lane, P0 graph binding, pilot-only year_2016, pre-P3 registry/queue binding shape
    a = _manifest(env, "dummy_degree", "year_2016")
    assert a["cell_group"] == "dummy_degree" and a["lane_id"] == "ASSIGNEE_P0_GRAPH" and a["network_layer"] == "assignee_projection"
    assert a["network_binding"]["status"] == "PASS_P0_ASSIGNEE_GRAPH_REBOUND_FOR_OFFLINE_PLUGIN"
    assert "gate_source" not in a["registry_binding"] and "lane_id" not in a["queue_binding"]
    assert a["queue_binding"]["queue_row_present"] and a["pilot_selection"]["reason"] == "CONFIG_PILOT_WINDOW_P0_ASSIGNEE_GRAPH"  # C1 R2

    # snapshot: ACCEPTED / REUSE rows untouched and counted once
    result = se.run_script(env, "queue_snapshot.py")
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout.strip().splitlines()[-1])
    assert receipt["new_offline_acceptances"] == 13  # C1 R2: the 2016 pilot holds a queue row, so its accept is also a production result
    assert receipt["status_counts_after_offline"]["ACCEPTED_PRODUCTION_RESULT"] == 2 + 13  # C1 R2: + dummy_degree/year_2016
    assert receipt["status_counts_after_offline"]["REUSE_ACCEPTED"] == receipt["status_counts_after_p1"]["REUSE_ACCEPTED"] == 1
    with open(receipt["snapshot_path"], newline="", encoding="utf-8") as stream:
        rows = {r["queue_id"]: r for r in csv.DictReader(stream)}
    assert rows["FX|dummy_layer_two|inventor_patent_incidence|2016"]["status_after_offline"] == "ACCEPTED_PRODUCTION_RESULT"
    assert rows["F02|old_reuse|assignee_projection|year_2017"]["status_after_offline"] == "REUSE_ACCEPTED"
    assert rows["F01|local_constraint|assignee_projection|year_2017"]["offline_accepted_result_path"] == ""
    progress = json.loads((root / "state" / "progress.json").read_text(encoding="utf-8"))
    assert progress["accepted_production_cells_by_layer"]["inventor_projection"] == 4


def test_p3_planner_skips_pilot_rerun_for_complete_groups(e2e, tmp_path):
    env, _ = e2e
    work = tmp_path / "copy"
    shutil.copytree(env["tmp"], work)  # never mutate the shared module env
    cenv = {**env, "tmp": work, "root": work / "S", "config": work / "config.json"}
    cfg = json.loads(Path(env["config"]).read_text(encoding="utf-8"))
    cfg["root"], cfg["methods_dir"] = str(cenv["root"]), str(cenv["root"] / "methods")
    Path(cenv["config"]).write_text(json.dumps(cfg), encoding="utf-8")
    import shb_config
    from sv_planner import plan
    from sv_store import JobStore

    for group in ("dummy_degree", "dummy_layer_und@inventor_projection"):  # pretend the pilot needs re-acceptance
        shutil.rmtree(cenv["root"] / "accepted" / group / "_pilot")
    store = JobStore(Path(":memory:"))
    stats = plan(shb_config.load_config(cenv["config"]), store, lambda *a, **k: None, wait_for_prepare=False)
    assert not [j for j in store.all() if j["kind"].startswith("pilot")]
    assert stats["groups_complete_pilot_skipped"] >= 2
    shutil.rmtree(cenv["root"] / "accepted" / "dummy_degree" / "year_2018")  # an unaccepted window
    store2 = JobStore(Path(":memory:"))
    stats2 = plan(shb_config.load_config(cenv["config"]), store2, lambda *a, **k: None, wait_for_prepare=False)
    # C1 (round 8 + R2): the pilot window year_2016 is an ACCEPTED queue cell -> never recomputed; the pending window is
    # not released without a valid pilot (fail closed until a re-prepare picks a fresh pilot on an unaccepted window)
    assert not [j for j in store2.all() if j["kind"] != "prepare"]
    assert stats2["blocked_binding_validation_cells"] == 1
    assert store2.get_meta("c1_planner_flags", {})["blocked_binding_validation"] == [
        {"cell_group": "dummy_degree", "window_id": "year_2018", "status": "BLOCKED_BINDING_VALIDATION",
         "reason": "PILOT_WINDOW_ALREADY_ACCEPTED_NO_RECOMPUTE"}]


def test_p3_graph_loader_shapes_no_mutation_and_contract(tmp_path):
    env = sc.build(tmp_path)
    import shb_bindings as bind
    import shb_graph_sidecar as sidecar
    from shb_io import GateFail

    cfg = sc.load_cfg(env)
    index = sidecar.NetworkIndex(cfg)
    expected_keys = {
        "one_mode_undirected": {"adjacency", "edge_pairs"},
        "one_mode_directed": {"out_adjacency", "in_adjacency", "arc_pairs"},
        "two_mode": {"patent_ids", "memberships"},
    }
    common = {"node_ids", "degree", "node_count", "edge_count", "isolate_count", "max_degree", "core_constraint",
              "network_layer", "window_id", "graph_type", "network_dir", "network_receipt_sha256"}
    for layer in ("inventor_projection", "citation_directed", "inventor_patent_incidence"):
        context = bind.build_sidecar_context(cfg, index, layer, "year_2016")
        expectation = context["graph_expectation"]
        frozen = json.dumps(expectation, sort_keys=True)
        g1 = bind.load_graph(cfg, expectation, "year_2016")
        g2 = bind.load_graph(cfg, expectation, "year_2016")
        assert json.dumps(expectation, sort_keys=True) == frozen and g1 is not g2 and g1 == g2
        gt = g1["graph_type"]
        assert set(g1) == common | expected_keys[gt], set(g1) ^ (common | expected_keys[gt])
        assert isinstance(g1["node_ids"], tuple) and list(g1["node_ids"]) == sorted(g1["node_ids"])
        assert isinstance(g1["degree"], tuple) and g1["core_constraint"] is None and isinstance(g1["network_dir"], str)
        assert g1["network_receipt_sha256"] == expectation["receipt_sha256"] and g1["network_layer"] == layer
        if gt == "one_mode_undirected":
            assert all(u < v for u, v in g1["edge_pairs"]) and all(tuple(sorted(a)) == a for a in g1["adjacency"])
            assert sum(g1["degree"]) == 2 * g1["edge_count"]
        elif gt == "one_mode_directed":
            assert len(g1["arc_pairs"]) == expectation["arc_count"] == sum(len(a) for a in g1["out_adjacency"])
        else:
            assert len(g1["memberships"]) == g1["node_count"] and all(tuple(sorted(m)) == m for m in g1["memberships"])
            assert sum(len(m) for m in g1["memberships"]) == expectation["incidence_rows"]
        with pytest.raises(GateFail) as err:
            bind.load_graph(cfg, {**expectation, "node_count": expectation["node_count"] + 1}, "year_2016")
        assert err.value.code == "SIDECAR_GRAPH_CONTRACT_FAIL"
    p0 = bind.build_window_context(cfg, "year_2016", None)
    assignee = bind.load_graph(cfg, p0["graph_expectation"], "year_2016")
    assert assignee["network_layer"] == "assignee_projection" and assignee["graph_type"] == "one_mode_undirected"
    assert assignee["network_dir"] is None and assignee["window_id"] == "year_2016"


def test_p3_tampered_receipt_or_output_is_gate_fail(tmp_path):
    env = sc.build(tmp_path)
    _prepare(env)
    receipt = Path(env["root"]) / "networks" / "inventor_projection" / "year_2016" / "NETWORK_RECEIPT.json"
    receipt.write_bytes(receipt.read_bytes() + b" ")
    code, record = _exec(env, "dummy_layer_und@inventor_projection", "year_2016", "pilot-a-v001")
    assert code == 3 and record["status"] == "GATE_FAIL"
    edges = Path(env["root"]) / "networks" / "CPC_group_projection" / "year_2018" / "EDGES.parquet"
    edges.write_bytes(edges.read_bytes() + b"x")
    code, record = _exec(env, "dummy_layer_und@CPC_group_projection", "year_2018", "prod-v001")
    assert code == 3 and record["status"] == "GATE_FAIL"
    summary = _prepare(env)  # a fresh prepare refuses the tampered windows at the window gate
    cells = _cells(summary)
    assert cells[("dummy_layer_und@inventor_projection", "year_2016")]["code"] == "SIDECAR_NETWORK_RECEIPT_SHA256_MISMATCH"
    assert cells[("dummy_layer_und@CPC_group_projection", "year_2018")]["code"] == "SIDECAR_NETWORK_OUTPUT_SHA256_MISMATCH"


def test_p3_rebuild_supersedes_and_addendum_evidence_is_rechecked(tmp_path):
    env = sc.build(tmp_path)
    _prepare(env)
    root = Path(env["root"])
    rebuilt = sc.write_network(root, "citation_directed", "year_2017", sc.cohort_fp("year_2017"), n=13, subdir="rebuild2",
                               built_utc="2026-12-09T00:00:00Z")
    sc.append_manifest(root, [rebuilt], shard="test2")
    code, record = _exec(env, "dummy_layer_dir@citation_directed", "year_2017", "prod-v001")
    assert code == 3 and record["code"] == "SIDECAR_NETWORK_SUPERSEDED_BY_REBUILD"
    evidence = root / "methods_decisions" / "evidence" / "dummy_addendum_closure.json"
    evidence.write_text("{}", encoding="utf-8")
    code, record = _exec(env, "dummy_addendum@inventor_projection", "year_2016", "pilot-a-v001")
    assert code == 3 and record["code"] in ("INPUT_SHA256_MISMATCH", "METHOD_REGISTRY_GATE_FAIL")
    import shb_bindings as bind
    from shb_io import GateFail

    with pytest.raises(GateFail) as err:  # the gate itself re-derives the grant from the addendum + evidence
        bind.verify_method_gate(sc.load_cfg(env), _manifest(env, "dummy_addendum@inventor_projection", "year_2016"))
    assert err.value.code == "METHOD_REGISTRY_GATE_FAIL"
    summary = _prepare(env)
    assert summary["rows_not_admitted_by_reason"]["ADDENDUM_EVIDENCE_SHA256_MISMATCH"] == 2
    cell = _cells(summary)[("dummy_layer_dir@citation_directed", "year_2017")]
    assert cell["action"] == "CREATED" and cell["version"] == 2  # the rebuild is a new binding
    assert _manifest(env, "dummy_layer_dir@citation_directed", "year_2017")["network_binding"]["receipt_path"] == rebuilt["receipt_path"]


def test_p3_resource_preflight_codes_caps_and_disk_not_sticky(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_und", "dummy_layer_dir"))
    _set_cfg(env, disk_reserve_bytes=10 ** 18)
    cells = _cells(_prepare(env))
    disk = cells[("dummy_layer_und@inventor_projection", "year_2017")]
    assert disk["state"] == "BLOCKED" and re.fullmatch(r"BLOCKED_RESOURCE:DISK:free=\d+,est_output=\d+,reserve=1000000000000000000", disk["codes"][0])
    _set_cfg(env, disk_reserve_bytes=0)
    cells = _cells(_prepare(env))
    again = cells[("dummy_layer_und@inventor_projection", "year_2017")]
    assert again["action"] == "CREATED" and again["state"] == "MANIFEST" and again["version"] == 2  # not sticky
    assert cells[("dummy_layer_dir@citation_directed", "year_2017")]["action"] == "CREATED"
    _set_cfg(env, graph_load_bytes={"base": 0, "per_node": 10 ** 12, "per_edge": 0, "per_arc": 0, "per_incidence": 0})
    cells = _cells(_prepare(env))  # binding unchanged -> KEPT; new windows would be refused before loading
    assert cells[("dummy_layer_und@inventor_projection", "year_2017")]["action"] == "KEPT"
    _set_cfg(env, caps={"max_rss_bytes": 4 * 1024 ** 3, "max_wall_seconds": 0.05, "max_cpu_seconds": 0.05, "parallel_workers": 1})
    cells = _cells(_prepare(env))
    codes = cells[("dummy_layer_und@inventor_projection", "year_2017")]["codes"]
    assert codes[0].startswith("BLOCKED_RESOURCE:GRAPH_LOAD_RSS:est=")
    _set_cfg(env, graph_load_bytes={"base": 0, "per_node": 1, "per_edge": 1, "per_arc": 1, "per_incidence": 1},
             caps={"max_rss_bytes": 4 * 1024 ** 3, "max_wall_seconds": 0.06, "max_cpu_seconds": 0.06, "parallel_workers": 1})
    codes = _cells(_prepare(env))[("dummy_layer_und@inventor_projection", "year_2017")]["codes"]
    assert any(c.startswith("BLOCKED_RESOURCE:WALL:est_seconds=") for c in codes)
    assert any(c.startswith("BLOCKED_RESOURCE:CPU:est_seconds=") for c in codes)


def test_p3_window_label_mapping_requires_cohort_match(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))

    def corrupt(row):
        if row["queue_id"] == "FX|dummy_layer_dir|citation_directed|2016":
            row["cohort_fingerprint_sha256_post_correction"] = "0" * 64
        return row

    _rewrite_queue(env, corrupt)
    summary = _prepare(env)
    assert summary["rows_not_admitted_by_reason"]["WINDOW_LABEL_MAPPING_COHORT_MISMATCH"] == 1
    # C1 R2: a window without an admitted queue row is never a (pilot-only) pilot; the first queue-row window is
    import shb_cells as cells

    assert cells.latest_complete(Path(env["root"]), "dummy_layer_dir@citation_directed", "year_2016") is None
    pilot = _manifest(env, "dummy_layer_dir@citation_directed", "year_2017")
    assert pilot["cell_kind"] == "PILOT" and pilot["queue_binding"]["queue_row_present"]
    assert pilot["pilot_selection"]["pilot_window"] == "year_2017"


def test_p3_plugin_domain_validation():
    import shb_plugin as plug
    from shb_io import GateFail

    class M:  # minimal module stand-in
        METHOD_ID, PLUGIN_VERSION, PARAMETERS, SOURCE = "m", "1", {}, {}
        OUTPUT_COLUMNS = ["node_id", "x"]
        domain_check = compute_chunk = oracle = estimate_work = staticmethod(lambda *a, **k: None)

    M.DOMAIN = {"network_layers": ["citation_directed"], "graph_type": "one_mode_directed"}
    plug.validate_plugin(M, "m")
    assert plug.layer_domain_block(M, "citation_directed", "one_mode_directed") is None
    assert plug.layer_domain_block(M, "inventor_projection", "one_mode_undirected")[0] == "BLOCKED_DOMAIN_LAYER_NOT_DECLARED"
    M.DOMAIN = {"network_layers": ["citation_directed"], "graph_type": "one_mode_undirected_binary"}
    assert plug.layer_domain_block(M, "citation_directed", "one_mode_directed")[0] == "BLOCKED_DOMAIN_GRAPH_TYPE_MISMATCH"
    M.DOMAIN = {"network_layers": [], "graph_type": "two_mode"}
    with pytest.raises(GateFail):
        plug.validate_plugin(M, "m")
    M.DOMAIN = {"network_layer": "assignee_projection", "graph_type": "one_mode_undirected_binary", "directed": False, "weighted": False}
    plug.validate_plugin(M, "m")  # pre-P3 plugin: treated as ["assignee_projection"]
    assert plug.declared_layers(M) == ["assignee_projection"] and plug.declared_graph_type(M) == "one_mode_undirected"
