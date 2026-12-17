"""Plugin: constraint_fractional (Burt constraint, E&B20 Eq. (1)-(2), on fractional team weights).

C_i = sum_j (p_ij + sum_q p_iq p_qj)^2, p_ij = w_ij / sum_x w_ix, w_ij = sum over patents p jointly assigned
to i and j of 1/(s_p - 1), s_p = number of distinct assignees of p.
Native: closure_20261204/native_burt_constraint_methods.py::constraint_fractional ("use supplied fractional
team weights without rescaling or binarizing").  The 1/(s-1) per-patent rule is the registry native input
contract and the registry-hashed weighted_projection.py (sha256 ef8f2519...) rule
`fractional[a,b] += 1/(len(N)-1)` over distinct team members N.
Domain input: weights derived deterministically from the frozen, hash-bound window INCIDENCE.parquet;
pair support and integer pair multiplicities must equal the frozen PROJECTION_EDGES.parquet
(shared_patent_count) or domain_check fails.  Isolates: undefined (None).
P3 (2026-12-08): layer-aware.  DOMAIN["network_layers"] lists every one-mode undirected layer on which the registry
and the queue apply this method; sidecar layers are read through their hash-verified NETWORK_RECEIPT.json.  The
assignee_projection code path (compute, oracle, estimate) is unchanged; sidecar oracles skip the P0 core_constraint
parity (core_constraint is None there) and use independent sparse / native / NetworkX references instead.
Sidecar layers: counts = EDGES.parquet shared_patent_count (receipt-verified); fractional weights only from
EDGES.parquet fractional_weight when the receipt froze semantic_contract.fractional_rule, otherwise domain_check
returns DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:<layer>.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "constraint_fractional"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_burt_constraint_methods",)
NATIVE_FUNCTION = "native_burt_constraint_methods.constraint_fractional"
INPUT_KIND = "fractional_tie_weights"
INPUT_WHAT = "fractional_tie_weights:INCIDENCE.parquet(1/(team_size-1))+PROJECTION_EDGES.parquet(support)"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block({**C.DOMAIN_BINARY, "requires": [INPUT_WHAT], "tie_weight_source": "sum_p 1/(team_size_p - 1)"}, NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ1_EQ2_UNDIRECTED_VALUED_FRACTIONAL_WEIGHTS",
    "tie_weight": "sum_over_shared_patents_1_over_team_size_minus_1_unrescaled",
    "team_size_definition": "distinct_entity_id_per_patent_id_in_window_INCIDENCE",
    "isolate_semantics": "undefined_null",
}
WEIGHT_RULE_SOURCE = {
    "path": str(C.INVENTORY_ROOT.parent / "weighted_projection.py"),
    "sha256": "ef8f25193099fcd28dc32a8005c1322141773cdf471c889480a7d81955498550",
    "rule": "for a,b in combinations(sorted(set(team)),2): fractional[a,b] += 1/(len(N)-1)",
}
SOURCE = {**C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_burt_constraint_methods.py::test_each_weight_semantics_uses_same_source_formula_without_rescaling[fractional_weighted]",
    "Native input contract: fractional 1/(team_size-1) weighted undirected one-mode projection; weights preserved. "
    "Weights are derived from hash-bound incidence (no pre-frozen fractional edge file exists).",
), "weight_rule_source": WEIGHT_RULE_SOURCE}
OUTPUT_COLUMNS = ["node_id", "degree", "strength", "constraint", "undefined_reason"]
TOLERANCE = 1e-12


def _attach_sidecar(graph: dict, window_id: str) -> dict:
    """Sidecar layer: receipt-verified EDGES/NODES weights.  An unfrozen fractional rule leaves the graph without the
    input so that domain_check reports DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:<layer>; any other
    integrity failure raises (the harness turns DOMAIN_INPUT* messages into BLOCKED codes)."""
    try:
        payload = L.sidecar_weight_payload(graph, window_id, INPUT_KIND)
    except ValueError as exc:
        if "fractional_rule_not_frozen" in str(exc):
            return dict(graph)
        raise
    return C.attach_weights(graph, payload)


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    """Return a NEW graph dict with hash-verified fractional weights under graph['domain_inputs']."""
    if L.is_sidecar(graph):
        return _attach_sidecar(graph, window_id)
    try:
        payload = C.load_fractional_weights(graph, window_id)
    except KeyError:
        return dict(graph)  # domain_check will report DOMAIN_INPUT_NOT_AVAILABLE
    return C.attach_weights(graph, payload)


def domain_check(graph: dict) -> list[str]:
    failures = L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)
    if not failures and L.is_sidecar(graph):
        return L.fractional_rule_failures(graph) or C.weighted_failures(graph, INPUT_KIND, INPUT_WHAT)
    if not failures and C.sha256_file(WEIGHT_RULE_SOURCE["path"]) != WEIGHT_RULE_SOURCE["sha256"]:
        failures.append("WEIGHT_RULE_SOURCE_SHA256_MISMATCH:weighted_projection.py")
    return failures or C.weighted_failures(graph, INPUT_KIND, INPUT_WHAT)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    payload = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]
    weights, strength = payload["weights"], payload["strength"]
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "strength": 0.0, "constraint": None,
                         "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        rows.append({"node_id": ids[i], "degree": degree[i], "strength": strength[i],
                     "constraint": C.ego_weighted_constraint(adjacency, weights, strength, i), "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    import networkx as nx

    native_fn = getattr(C.load_native("native_burt_constraint_methods"), "constraint_fractional")
    payload = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]
    weights, strength, degree = payload["weights"], payload["strength"], graph["degree"]
    run = L.native_local_eval(graph, native_fn, weights, strength)
    reread = L.weights_reread_error(graph, payload)
    return L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, weights=weights, extra_error=reread,
        extra_details={"weights_reread_max_rel_error": reread},
        isolate_ok=lambda r: r["constraint"] is None and bool(r["undefined_reason"]),
        row_check=lambda r, i: r["degree"] == degree[i] and L.err(r["strength"], strength[i]) <= TOLERANCE * max(1.0, strength[i]),
        sparse_expect=lambda ref, i: {"constraint": ref.ego(i)["total"]},
        native_expect=lambda i: {"constraint": run(i)[0]},
        nx_expect=lambda G, i: {"constraint": nx.constraint(G, nodes=[i], weight="weight")[i]},
        method="independent numpy re-read of receipt-verified EDGES weights + scipy sparse valued P[i]@P on every "
               "selected ego + native constraint_fractional on exact valued local reduction (seeded subset) + weighted nx.constraint")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    return C.weighted_constraint_oracle(graph, rows, INPUT_KIND, "constraint_fractional", sample_seed, TOLERANCE)


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=len(graph["degree"]), weighted=True)
    return {**C.estimate(graph, oracle="native_local", weighted=True),
            "est_output_bytes": L.output_bytes(len(graph["degree"]))}
