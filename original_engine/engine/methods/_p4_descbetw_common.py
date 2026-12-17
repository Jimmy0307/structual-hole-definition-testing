"""P4 lane "descbetw" shared helpers (NOT a plugin; no METHOD_ID): descriptive ego-level CONTROL variables
(degree, density = ego density, strength, clustering_closure = local clustering, open_triads) under researcher
decision R2-Q1 (S\\p4_definitions\\RESEARCHER_DECISIONS_P4.md, 2026-12-09).

R2-Q1 contract implemented here (numbered as in the decision):
 1. every metric carries its full mathematical definition and the network types it applies to (SOURCE["definition"]);
 2. ego density and local clustering are two registry fields; on simple undirected binary graphs they are the same
    number t_i / C(k_i, 2) (Latapy, Magnien & Del Vecchio 2008, PDF p. 2-3: cc(v) "is nothing but the density of the
    neighbourhood of v"); each oracle REQUIRES exact parity with the other field (never two constructs);
 3. k < 2: density denominator C(k,2) = 0 -> None + undefined_reason; clustering -> None in ``clustering_local`` and
    the NetworkX convention 0.0 only in the separate column ``clustering_networkx_convention``;
 4. strength only from the frozen native edge weight of the layer (receipt semantic_contract.weights =
    ["shared_patent_count"] on the projections; assignee PROJECTION_EDGES.shared_patent_count); incidence layers have
    weights = [] and get no strength plugin domain;
 5. open triads = ego-centred open wedges = number of unconnected alter pairs C(k,2) - t (k < 2 -> 0, empty count);
 6. only one-mode undirected binary layers are declared; directed / weighted / bipartite formulas are not copied;
 7. NetworkX independent oracle + native metrics_v2 parity + boundary tests; input fingerprint and parameter hash are
    bound by the harness manifest/receipt (network_fingerprint_sha256, parameter_sha256);
 8. PARAMETERS["analysis_role"] = CONTROL_VARIABLE (hash-bound) so analyses never count these as SH methods.

Native: revision_20261203/metrics_v2.py::score (sha256 a427f96c...) statements degree = k,
t = sum(len(g[j] & alters) for j in alters) // 2, P = comb(k, 2) - t, closure = t/comb(k, 2) if k > 1 else None;
compute_chunk executes exact ports of these statements (same set-graph input shape) and the oracle re-runs
metrics_v2.score itself on a seeded subset.  Strength: 01_FINAL_MEASUREMENT_CONTRACT s2 "strength is s_i = sum_j
w_ij"; native weighted_projection.score_weighted(...)['strength'] = sum(g[node].values()) (sha256 ef8f2519...).
Wasserman & Faust (1994) is the descriptive anchor named by the lane brief; NO local copy was found
(C:\\NTUST_PAPER, user Downloads/Documents/Desktop searched 2026-12-09), so formulas are anchored on the local
Latapy et al. (2008) PDF and the frozen contract text instead.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import random
import sys
from math import comb
from pathlib import Path
from typing import Any, Callable, Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_c1b_common as K  # noqa: E402
import _p4_c1b_estimate as E  # noqa: E402

LANE = "descbetw"
S_ROOT = Path(_HERE).parent
REVISION_ROOT = C.INVENTORY_ROOT.parent
LANE_DIR = S_ROOT / "p4_impl" / LANE
CANDIDATE_ADDENDUM = LANE_DIR / "REGISTRY_ADDENDUM_P4_DESCBETW_CANDIDATE.csv"
CANDIDATE_STATUS = "CANDIDATE_PENDING_V3_2_MERGE_AND_INDEPENDENT_AUDIT"
DECISIONS = S_ROOT / "p4_definitions" / "RESEARCHER_DECISIONS_P4.md"

ASSIGNEE = "assignee_projection"
CPC_ONE_MODE = ("CPC_subclass_projection", "CPC_group_projection")
CONTROL_ROLE = "CONTROL_VARIABLE_DESCRIPTIVE_NOT_STRUCTURAL_HOLE_MEASURE"

NATIVE = {
    "metrics_v2": (REVISION_ROOT / "metrics_v2.py",
                   "a427f96c4c4509d680445f4b1133bd9617698547299a6afbfd5b0a8c9a37487d"),
    "weighted_projection": (REVISION_ROOT / "weighted_projection.py",
                            "ef8f25193099fcd28dc32a8005c1322141773cdf471c889480a7d81955498550"),
    "native_freeman_betweenness": (C.INVENTORY_ROOT / "closure_20261204" / "native_freeman_betweenness.py",
                                   "77dd0b8b80e700c3ca774f6921dda1388dc6a681a2353ad14100569519be5806"),
    "build_js_covariance_audit": (REVISION_ROOT / "assignee_2016" / "build_js_covariance_audit.py",
                                  "f7c046553f2fed2cba8d39b00e6988ccf9d0e1653355d8eedf6d7dd02a3722f5"),
}
LATAPY08_PDF = (r"C:\NTUST_PAPER\data\structural_hole_literature_20261202\fulltext\R25_latapy_2008.pdf", None)
CONTRACT_01 = REVISION_ROOT / "01_FINAL_MEASUREMENT_CONTRACT.md"
NETWORK_ARTIFACT_CONTRACT = S_ROOT / "docs" / "NETWORK_ARTIFACT_CONTRACT_V1.md"

_HASH: dict[tuple[str, int, int], str] = {}


def sha256_file(path: Path) -> str:
    p = Path(path)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _HASH:
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                h.update(block)
        _HASH[key] = h.hexdigest()
    return _HASH[key]


def native_failures(names: Sequence[str]) -> list[str]:
    out = []
    for name in names:
        path, sha = NATIVE[name]
        if not path.is_file():
            out.append(f"NATIVE_CODE_MISSING:{path.name}")
        elif sha256_file(path) != sha:
            out.append(f"NATIVE_CODE_SHA256_MISMATCH:{path.name}")
    return out


_LOADED: dict[str, Any] = {}


def load_native(name: str):
    """Hash-verified, read-only import from the original path; no bytecode written."""
    failures = native_failures([name])
    if failures:
        raise ImportError(";".join(failures))
    if name == "metrics_v2":
        return K.load_native("metrics_v2")
    hit = _LOADED.get(name)
    path = NATIVE[name][0]
    if hit is not None:
        return hit
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(f"p4descbetw_native_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    _LOADED[name] = module
    return module


def source_block(method_id: str, natives: Sequence[str], *, formula_source: str, definition: str, applies_to: str,
                 native_function: str, binding: str, notes: str, role: str | None = CONTROL_ROLE,
                 decision_items: str = "R2-Q1") -> dict:
    block = {
        "registry_row_method_id": method_id,
        "registry_path": str(C.REGISTRY_PATH),
        "registry_sha256": C.REGISTRY_SHA256,
        "registry_gate_original": "unchanged (eligibility only via the P4 V3.2 addendum after audit)",
        "researcher_decision": {"path": str(DECISIONS), "items": decision_items},
        "candidate_addendum_path": str(CANDIDATE_ADDENDUM),
        "candidate_addendum_status": CANDIDATE_STATUS,
        "formula_source": formula_source,
        "definition": definition,
        "applies_to_network_types": applies_to,
        "native_function": native_function,
        "native_binding": binding,
        "native_code_paths": [str(NATIVE[n][0]) for n in natives],
        "native_code_sha256": {str(NATIVE[n][0]): NATIVE[n][1] for n in natives},
        "plugin_helper_path": str(Path(__file__).resolve()),
        "notes": notes,
    }
    if role is not None:
        block["analysis_role"] = role
    return block


def one_mode_domain(layers: Sequence[str], **extra) -> dict:
    return L.domain_block({"directed": False, "weighted": False, "requires": [], **extra}, layers)


def one_mode_failures(graph: dict, domain: dict, natives: Sequence[str]) -> list[str]:
    failures = L.layer_failures(graph, domain)
    if failures:
        return failures
    return C.binary_graph_failures(graph, ()) + native_failures(natives)


# --------------------------------------------------------------------------------------------- descriptive ports

def port_degree(g, i) -> int:
    """metrics_v2.score: alters = g[i]; k = len(alters); base degree = k."""
    return len(g[i])


def port_t(g, i) -> int:
    """metrics_v2.score: t = sum(len(g[j] & alters) for j in alters) // 2 (ties among alters; 0 at k = 0)."""
    alters = g[i]
    if not len(alters):
        return 0
    return sum(len(g[j] & alters) for j in alters) // 2


def port_closure(g, i) -> float | None:
    """metrics_v2.score: closure = t/comb(k, 2) if k > 1 else None (k = 0 -> base closure None)."""
    k = len(g[i])
    if k <= 1:
        return None
    return port_t(g, i) / comb(k, 2)


def port_open_wedges(g, i) -> int:
    """metrics_v2.score: P = comb(k, 2) - t (k = 0 -> base P = 0); = number of unconnected alter pairs."""
    k = len(g[i])
    if not k:
        return 0
    return comb(k, 2) - port_t(g, i)


K_LT2_REASON = "DEGREE_LT_2_DENOMINATOR_C(k,2)_ZERO_UNDEFINED"


def descriptive_values(g, i) -> dict:
    """Every descriptive quantity of ego i from one t evaluation (ports above, same arithmetic)."""
    k = len(g[i])
    t = port_t(g, i)
    pairs = comb(k, 2)
    ratio = t / pairs if k > 1 else None
    return {"k": k, "t": t, "pairs": pairs, "ratio": ratio, "open": pairs - t}


# ---------------------------------------------------------------------------------------------------- oracle

NX_MAX_DEGREE = 60
NX_MAX_EGOS = 300
NX_EDGE_BUDGET = 400_000


def nx_selection(adjacency, degree, egos: Sequence[int], seed: int) -> list[int]:
    """Seeded bounded subset (k <= 60, edge budget) for NetworkX closed-neighbourhood references."""
    pool = [i for i in egos if degree[i] <= NX_MAX_DEGREE]
    random.Random(seed + 59).shuffle(pool)
    chosen, budget = [], 0
    for i in pool:
        cost = degree[i] + sum(min(degree[j], degree[i]) for j in adjacency[i])
        if budget + cost > NX_EDGE_BUDGET or len(chosen) >= NX_MAX_EGOS:
            break
        chosen.append(i)
        budget += cost
    small = [i for i in egos if 0 < degree[i] <= 2][:20]
    return sorted(set(chosen) | set(small))


def nx_closed_neighbourhood(adjacency, i):
    """NetworkX graph on {i} + N(i) with every edge among those nodes (enough for clustering/ego density of i)."""
    import networkx as nx

    nodes = {i, *adjacency[i]}
    H = nx.Graph()
    H.add_nodes_from(sorted(nodes))
    for a in sorted(nodes):
        for b in adjacency[a]:
            if b in nodes and a < b:
                H.add_edge(a, b)
    return H


def nx_reference(adjacency, i) -> dict:
    """Independent NetworkX values for ego i: degree, local clustering, density of the alter subgraph, open wedges."""
    import networkx as nx

    H = nx_closed_neighbourhood(adjacency, i)
    alters = sorted(adjacency[i])
    k = len(alters)
    sub = H.subgraph(alters)
    m_alters = sub.number_of_edges()
    return {"degree": H.degree(i), "clustering_nx": nx.clustering(H, i),
            "alter_density_nx": nx.density(sub) if k > 1 else None,
            "ties_among_alters": m_alters, "open_wedges": k * (k - 1) // 2 - m_alters}


def descriptive_oracle(graph: dict, rows: list[dict], *, sample_seed: int, method: str,
                       check_row: Callable[[dict, dict, dict], float], isolate_ok: Callable[[dict], bool],
                       native_extract: Callable[[dict], dict], native_observed: Callable[[dict], dict],
                       parity_name: str) -> dict:
    """Coverage + independent scipy sparse t = nnz(A[N,N])/2 on the selected egos (all non-isolates up to 10,000, else
    seeded 2,000 + top-25 degree) + NetworkX closed-neighbourhood references on a bounded subset (which also carry the
    R2-Q1(2) density <-> clustering parity) + exact metrics_v2.score parity on a seeded subset.

    check_row(row, sparse_ref, nx_ref_or_None) returns the max abs error of that row (inf for a structural mismatch)."""
    degree, adjacency = graph["degree"], graph["adjacency"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(0 if isolate_ok(by_index[i]) else 1 for i in isolates)
    A = K.csr(graph)
    max_sparse = 0.0
    for i in egos:
        ref = K.reference_ego(A, degree, i, set())
        k, P = ref["k"], ref["P"]
        t = k * (k - 1) // 2 - P
        sparse = {"k": k, "t": t, "pairs": k * (k - 1) // 2, "ratio": (t / (k * (k - 1) // 2)) if k > 1 else None,
                  "open": P}
        max_sparse = max(max_sparse, check_row(by_index[i], sparse, None))
    nx_set = nx_selection(adjacency, degree, egos, sample_seed)
    max_nx, parity_bad = 0.0, 0
    for i in nx_set:
        ref = nx_reference(adjacency, i)
        k = ref["degree"]
        sparse = {"k": k, "t": ref["ties_among_alters"], "pairs": k * (k - 1) // 2,
                  "ratio": ref["clustering_nx"] if k > 1 else None, "open": ref["open_wedges"]}
        max_nx = max(max_nx, check_row(by_index[i], sparse, ref))
        # R2-Q1(2): ego density (alter-subgraph density) and local clustering must be the same number for k >= 2
        if k > 1 and ref["alter_density_nx"] != ref["clustering_nx"]:
            parity_bad += 1
    parity = K.native_score_parity(graph, by_index, egos + isolates[:3], native_extract, native_observed, sample_seed)
    max_err = max(max_sparse, max_nx)
    ok = (coverage_ok and isolate_bad == 0 and parity_bad == 0 and max_err <= 0.0
          and parity["native_parity_exact_mismatches"] == 0
          and (parity["native_parity_checked"] > 0 or len(degree) == 0))
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, 0.0, method, {
        "selection": selection, "layer": L.graph_layer(graph), "sparse_checked": len(egos),
        "sparse_max_abs_error": max_sparse, "networkx_checked": len(nx_set), "networkx_max_abs_error": max_nx,
        f"{parity_name}_parity_failures": int(parity_bad), "isolates_checked": len(isolates),
        "isolate_convention_failures": int(isolate_bad), "row_coverage_and_degree_ok": bool(coverage_ok),
        "analysis_role": CONTROL_ROLE, **parity})


def exact_err(observed, expected) -> float:
    """0.0 when identical (None == None, ints equal, floats bit-equal), inf otherwise (tolerance 0 by design)."""
    if observed is None or expected is None:
        return 0.0 if observed is None and expected is None else math.inf
    if isinstance(observed, bool) or isinstance(expected, bool):
        return math.inf
    return 0.0 if observed == expected else max(abs(float(observed) - float(expected)), 5e-324)


def estimate_descriptive(graph: dict, method_id: str, with_t: bool = True) -> dict:
    """Whole-cell preflight: the C1b calibrated one-mode model of P (same t loop over set intersections) plus the
    NetworkX subset; degree alone needs no t loop but keeps the (larger) P model as a conservative bound."""
    est = E.estimate_one_mode(graph, "P")
    seconds = est["est_seconds"] + 1.5 * (2.0e-5 * NX_EDGE_BUDGET)
    return {**est, "est_seconds": float(round(seconds, 3)),
            "model": {**est["model"], "method": method_id, "basis": "C1b P model (t loop) + NetworkX subset",
                      "t_loop": with_t}}
