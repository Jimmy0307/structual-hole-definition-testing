"""V3.4 integration (candidate): plugins re-granted / extended for the citation input layers (R12-B2 OQ-V34-07) and the
merged N-15 plugins (R12-B3 item 5 + R12-B2).  Proves (1) compute_chunk is AST-identical to the V3.3 plugin (the change is
domain declaration / oracle routing only), (2) every V3.3 layer is still declared, (3) on the REAL bound citation networks
(when installed in <S>\\networks) domain_check passes, the estimate is valid and compute_chunk runs.
"""
from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

import pytest

S = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(S / "harness"))
import shb_bindings as bind  # noqa: E402
import shb_input_binding as inbind  # noqa: E402
import shb_plugin as plug  # noqa: E402
from shb_config import load_config  # noqa: E402

METHODS = S / "methods"
CIT_SOR = "citation_undirected__R1_sym_binary_or"
CIT_R1 = "citation_directed__R1_internal_window"
# sha256 of ast.dump(compute_chunk) of the V3.3 R2 release plugins (S\\methods as pinned by V3_3_RELEASE_RECEIPT.json)
V33_COMPUTE_CHUNK_AST = {
    "HIS": "db90212ad7cc4e80110638c4597373a90d2c22e7bb02c51e7ea280b19e72e1a7",
    "JS_seven_binary_O1": "508977ae3d7c944e1edb6f956952a63837d061d9079ceb1776b6995fa5f24b9b",
    "P": "b8c859d9865459f4962d1b925e51b9af7c2bf664ef1c940eaa31c878184b5b13",
    "PQ": "1b84409d9de3d2d353f2afaf7541660c5847852986577a3155518fefc10ba04b",
    "Q": "5497f84731c03dd58eb5c39caa23f0f57ba00c013b4fa9b292a62a51a2ad5b61",
    "covariance_variance_attribution": "91fa6cfdf9bd24db241303b56fd776a7403f31ab407041389704e006d6cc5ba5",
    "efficiency": "296ed64e08dc86579b01cf79e9775efdf52fcc10dda1e288444b6823327c1131",
    "redundancy": "296ed64e08dc86579b01cf79e9775efdf52fcc10dda1e288444b6823327c1131",
    "shortest_bypass_rho": "56e904316ed667106d00570920866b34c9d1cba5897cd6627d8cdaeffe312754",
    "walk_discounted_quality": "891d39599a0da6ed5addfc3160eaa814b9fe4c4b3389712f1262a637f3f88863",
    "constraint_directed_symmetrized": "7e085afc9d7eb07f4d69eb2ad9cdb7b276b347f9937984727356e11f2185c73c",
    "ISH_degree_weighted": "ada2fec5a0792d62e12be6860f08489dbf7bc4bd3852012a61eaac1d310865f4",
    "RSH_binary_sociocentric": "03332df37fa1c5ea267d520b2c2c63eaa713b03b4efc5ba6df0caf734a70f952",
    "ego_betweenness": "28e8f8785b562e730804c47a7c70d4b3fe53f1039241dbf5810da3932ffaf5d2",
}
V33_LAYERS = {  # declared layers of the V3.3 plugins (must all survive)
    "HIS": ["assignee_projection", "CPC_subclass_projection", "CPC_group_projection"],
    "JS_seven_binary_O1": ["CPC_subclass_projection", "CPC_group_projection"],
    "P": ["CPC_subclass_projection", "CPC_group_projection"], "PQ": ["CPC_subclass_projection", "CPC_group_projection"],
    "Q": ["CPC_subclass_projection", "CPC_group_projection"],
    "covariance_variance_attribution": ["assignee_projection", "CPC_subclass_projection", "CPC_group_projection"],
    "efficiency": ["CPC_subclass_projection", "CPC_group_projection", "inventor_projection"],
    "redundancy": ["assignee_projection", "CPC_subclass_projection", "CPC_group_projection", "inventor_projection"],
    "shortest_bypass_rho": ["CPC_subclass_projection", "CPC_group_projection", "assignee_projection"],
    "walk_discounted_quality": ["CPC_subclass_projection", "CPC_group_projection", "assignee_projection"],
    "constraint_directed_symmetrized": ["citation_directed"],
}
T1 = [m for m in V33_COMPUTE_CHUNK_AST if m != "constraint_directed_symmetrized"]


def _module(method: str):
    return plug.load_plugin(METHODS / f"{method}.py", METHODS, method)


def _ast_sha(method: str) -> str:
    tree = ast.parse((METHODS / f"{method}.py").read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compute_chunk")
    return hashlib.sha256(ast.dump(fn).encode()).hexdigest()


@pytest.mark.parametrize("method", sorted(V33_COMPUTE_CHUNK_AST))
def test_compute_chunk_unchanged_and_layers_extended(method):
    assert _ast_sha(method) == V33_COMPUTE_CHUNK_AST[method]
    layers = plug.declared_layers(_module(method))
    for layer in V33_LAYERS.get(method, ["assignee_projection"]):
        assert layer in layers
    assert (CIT_R1 if method == "constraint_directed_symmetrized" else CIT_SOR) in layers
    if method in ("ISH_degree_weighted", "RSH_binary_sociocentric", "ego_betweenness"):
        assert "CPC_subclass_projection" in layers and "CPC_group_projection" not in layers  # R12-B3 item 6


def _bound_graph(method: str, window: str):
    cfg = load_config()
    binding = inbind.resolve(cfg, method, "citation_directed")
    if binding is None:
        pytest.skip("no V3.4 input-layer binding configured")
    index = bind.sidecar.NetworkIndex(cfg)
    key = inbind.network_key(binding, "citation_directed")
    if index.pass_row(key, window) is None:
        pytest.skip(f"{key}/{window} not installed in this networks dir")
    context = bind.build_sidecar_context(cfg, index, key, window, binding)
    return bind.load_graph(cfg, context["graph_expectation"], window), context


@pytest.fixture(scope="module")
def sor_graph():
    return _bound_graph("efficiency", "year_2017")


@pytest.mark.parametrize("method", T1)
def test_real_citation_sor_domain_estimate_and_compute(method, sor_graph):
    graph, context = sor_graph
    if inbind.resolve(load_config(), method, "citation_directed") is None:
        pytest.skip("method not bound")
    module = _module(method)
    g = plug.plugin_graph(module, graph, "year_2017", context["network_fingerprint_sha256"])
    assert module.domain_check(g) == []
    est = plug.validated_estimate(module, g)
    assert est["work_units"] >= 0 and est["est_peak_rss_bytes"] > 0
    if plug.unit_level(module) == "node" and method not in ("HIS", "shortest_bypass_rho", "walk_discounted_quality",
                                                             "covariance_variance_attribution"):
        egos = [i for i, d in enumerate(g["degree"]) if d > 0][:40]
        rows = module.compute_chunk(g, egos, module.PARAMETERS)
        assert len(rows) == len(egos) and set(rows[0]) == set(module.OUTPUT_COLUMNS)


def test_real_citation_r1_arcs_cds_domain():
    graph, context = _bound_graph("constraint_directed_symmetrized", "year_2017")
    module = _module("constraint_directed_symmetrized")
    g = plug.plugin_graph(module, graph, "year_2017", context["network_fingerprint_sha256"])
    assert g["network_layer"] == CIT_R1
    assert module.domain_check(g) == []


# ------------------------------------------------------------------------------------------- V3.4 R2 (AUDIT_V3_4 M-1/M-2)
def _addendum_rows() -> list[dict]:
    cfg = load_config()
    addendum = bind.load_addendum(cfg)
    assert addendum["status"] == "PASS"
    return addendum["rows"]


def test_addendum_has_no_lane_folder_reference_and_every_file_verifies():
    rows = _addendum_rows()
    cfg = load_config()
    base = bind.registry_addendum_path(cfg).parent
    for row in rows:
        for col in ("evidence_path", "test_path", "additional_test_paths"):
            for text in [x for x in row.get(col, "").split(";") if x]:
                assert "p4_r11" not in text.replace("\\", "/"), (row["method_id"], col, text)
    for row in rows:
        if row["closure_validation_status"] == bind.RECORD_ONLY_STATUS:
            for col, sha_col in (("evidence_path", "evidence_sha256"), ("test_path", "test_sha256")):
                path = bind._addendum_file(cfg, row[col], base)
                assert path is not None, (row["method_id"], row[col])
                assert hashlib.sha256(path.read_bytes()).hexdigest() == row[sha_col]


def test_every_registry_pass_new_layer_has_one_record_only_row():
    """M-1: every bound (method, input key) outside the method's V3.3 layer set has exactly one record-only row citing
    its R12 decision (unbound new layers are covered by the admission dry-run: a missing row refuses the cell)."""
    cfg = load_config()
    v33 = cfg["registry_pass_v33_layers"]
    rows = [r for r in _addendum_rows() if r["closure_validation_status"] == bind.RECORD_ONLY_STATUS]
    keys = [(r["method_id"], r["network_layer"]) for r in rows]
    assert keys and len(keys) == len(set(keys))
    for row in rows:
        assert row["method_id"] in v33 and row["network_layer"] not in v33[row["method_id"]]
        assert "R12-" in row["supersedes"] and row["inventory_status"] == "REGISTRY_PASS_RECORD_ONLY"
    bindings = inbind.load_bindings(cfg)
    assert bindings["status"] == "PASS"
    for (method, _queue_layer), binding in bindings["rows"].items():
        key = binding["input_network_key"]
        if method in v33 and key not in v33[method]:
            assert (method, key) in keys, (method, key)


def test_overlap26_membership_binding_is_release_relative():
    import json  # noqa: PLC0415

    binding = json.loads((METHODS / "OVERLAP26_MEMBERSHIP_BINDING.json").read_text(encoding="utf-8"))
    paths = [entry["manifest_path"] for entry in binding["windows"].values()]
    assert paths
    for path in paths:
        assert not Path(path).is_absolute() and "p4_r11" not in path
        assert path.startswith("methods_decisions/v3_4_evidence/")
