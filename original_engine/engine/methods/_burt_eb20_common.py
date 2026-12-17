"""Shared helpers for the Burt / Everett-Borgatti (2020) plugins.  NOT a plugin (no METHOD_ID).

Formula (registry formula_id EverettBorgatti20_unreviewed_measurement, VERIFIED):
    c_ij = (p_ij + sum_q p_iq p_qj)^2 ;  C_i = sum_j c_ij
         = sum_j p_ij^2 + 2 sum_j p_ij sum_q p_iq p_qj + sum_j (sum_q p_iq p_qj)^2
On the frozen binary undirected assignee graph (unit tie weight, the binary specialization exercised by
the registry's binary fixture A0 and by native constraint_binary): p_ij = 1/k_i for j in N(i), so the
indirect share is sum_{q in N(i) & N(j)} 1/(k_i k_q).  Nothing in this file changes or re-parameterises
the formula; it only evaluates it sparsely ego by ego.  Native code is imported from its original,
hash-verified path and never copied.
"""
from __future__ import annotations

import hashlib
import importlib
import math
import random
import sys
from pathlib import Path
from typing import Iterable, Sequence

INVENTORY_ROOT = Path(
    r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
    r"\implementation_inventory_20261204"
)
CLOSURE_DIR = INVENTORY_ROOT / "closure_20261204"
REGISTRY_PATH = INVENTORY_ROOT / "closure_20261207_data_preflight" / "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv"
REGISTRY_SHA256 = "0581ec541f97a0fe84f52fcbd018fa68b4bedbcd102b44164856bea524c5eb83"
REGISTRY_REL = "implementation_inventory_20261204/closure_20261204/"

# sha256 values exactly as recorded in the registry column native_method_code_sha256
NATIVE_SHA256 = {
    "native_burt_constraint_methods": "8fa25d175777d6da141ffdace8f87f7b9964703a8001af311edff7d557d2512f",
    "native_eb20_constraint_decomposition": "edf9cb6bf88789684177797ee457717526edb9b87325753ff54aa93d283c3d90",
    "native_eb20_binary_constraint_bounds": "e25ea373fe5ae34d8daa222ba210e711aa6a8880e18fc21d8342949f6543b5d9",
}
# import-time dependencies of each native module (verified before importing)
NATIVE_DEPENDS = {
    "native_burt_constraint_methods": ("native_eb20_constraint_decomposition",),
    "native_eb20_constraint_decomposition": (),
    "native_eb20_binary_constraint_bounds": (),
}

FORMULA_SOURCE_ID = "EverettBorgatti20_unreviewed_measurement"
FORMULA_LOCATORS = "Sections 2-4; Equations (1)-(2), (4)-(5), directed/valued discussion"
SOURCE_DOI = "10.1016/j.socnet.2020.02.001"

DOMAIN_BINARY = {
    "network_layer": "assignee_projection",
    "graph_type": "one_mode_undirected_binary",
    "directed": False,
    "weighted": False,
    "requires": [],
}
REQUIRED_GRAPH_KEYS = ("node_ids", "adjacency", "degree", "edge_pairs", "node_count", "edge_count")

# Oracle sampling (verification only; not formula parameters)
ORACLE_FULL_LIMIT = 10000      # check every non-isolate ego if at most this many
ORACLE_SAMPLE_SIZE = 2000      # otherwise a seeded sample of this many non-isolates ...
ORACLE_TOP_DEGREE = 25         # ... plus the highest-degree egos
NATIVE_ORACLE_MAX_DEGREE = 1000  # dense native evaluation on the exact local reduction
NX_ORACLE_MAX_DEGREE = 60      # NetworkX per-node constraint is O(k^3)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


HELPER_PATH = Path(__file__).resolve()
HELPER_SHA256 = sha256_file(HELPER_PATH)


def native_path(module_name: str) -> Path:
    return CLOSURE_DIR / f"{module_name}.py"


def registry_rel_path(module_name: str) -> str:
    return REGISTRY_REL + f"{module_name}.py"


def native_hash_failures(module_names: Iterable[str]) -> list[str]:
    failures = []
    seen = set()
    for name in module_names:
        for dep in (name, *NATIVE_DEPENDS[name]):
            if dep in seen:
                continue
            seen.add(dep)
            path = native_path(dep)
            if not path.is_file():
                failures.append(f"NATIVE_CODE_MISSING:{dep}.py")
            elif sha256_file(path) != NATIVE_SHA256[dep]:
                failures.append(f"NATIVE_CODE_SHA256_MISMATCH:{dep}.py")
    return failures


def load_native(module_name: str):
    """Import a validated native module from its original path after hash verification."""
    failures = native_hash_failures([module_name])
    if failures:
        raise ImportError(";".join(failures))
    if str(CLOSURE_DIR) not in sys.path:
        sys.path.append(str(CLOSURE_DIR))
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # never write __pycache__ into the protected closure folder
    try:
        module = importlib.import_module(module_name)
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != native_path(module_name).resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{module_name}:{module.__file__}")
    return module


def source_block(method_id: str, native_modules: Sequence[str], test_evidence: str, notes: str,
                 formula_source_id: str = FORMULA_SOURCE_ID, locators: str = FORMULA_LOCATORS) -> dict:
    return {
        "registry_row_method_id": method_id,
        "registry_path": str(REGISTRY_PATH),
        "registry_sha256": REGISTRY_SHA256,
        "formula_source_ids": formula_source_id,
        "formula_locators": locators,
        "native_code_paths": [str(native_path(m)) for m in native_modules],
        "native_code_sha256": {str(native_path(m)): NATIVE_SHA256[m] for m in native_modules},
        "method_test_evidence": test_evidence,
        "plugin_helper_path": str(HELPER_PATH),
        "plugin_helper_sha256": HELPER_SHA256,
        "notes": notes,
    }


# --------------------------------------------------------------------------- domain

def binary_graph_failures(graph: dict, native_modules: Sequence[str]) -> list[str]:
    """Check the frozen P0 binary undirected loopless graph contract; never coerce."""
    if not isinstance(graph, dict):
        return ["GRAPH_NOT_A_DICT"]
    missing = [key for key in REQUIRED_GRAPH_KEYS if key not in graph]
    if missing:
        return ["GRAPH_KEY_MISSING:" + ",".join(missing)]
    failures: list[str] = []
    node_ids, adjacency, degree = graph["node_ids"], graph["adjacency"], graph["degree"]
    n = len(node_ids)
    if len(adjacency) != n or len(degree) != n or graph["node_count"] != n:
        failures.append("NODE_LENGTH_MISMATCH")
        return failures
    if len(set(node_ids)) != n:
        failures.append("DUPLICATE_NODE_ID")
    from bisect import bisect_left
    asym = loop = unsorted = degbad = 0
    for i, nbrs in enumerate(adjacency):
        if len(nbrs) != degree[i]:
            degbad += 1
        prev = -1
        for j in nbrs:
            if j <= prev:
                unsorted += 1
            prev = j
            if j == i:
                loop += 1
                continue
            if not 0 <= j < n:
                asym += 1
                continue
            other = adjacency[j]
            pos = bisect_left(other, i)
            if pos >= len(other) or other[pos] != i:
                asym += 1
    if degbad:
        failures.append("DEGREE_ADJACENCY_MISMATCH")
    if loop:
        failures.append("SELF_LOOP_NOT_IN_DOMAIN")
    if unsorted:
        failures.append("ADJACENCY_NOT_SORTED_UNIQUE")
    if asym:
        failures.append("ASYMMETRIC_ADJACENCY_NOT_UNDIRECTED")
    if sum(degree) != 2 * graph["edge_count"] or len(graph["edge_pairs"]) != graph["edge_count"]:
        failures.append("EDGE_COUNT_MISMATCH")
    for key in ("weights", "edge_weights", "tie_weights", "directed"):
        if graph.get(key):
            failures.append(f"GRAPH_DECLARES_{key.upper()}_OUTSIDE_BINARY_UNDIRECTED_DOMAIN")
    failures.extend(native_hash_failures(native_modules))
    return failures


def check_parameters(parameters: dict | None, frozen: dict) -> None:
    if parameters is not None and dict(parameters) != frozen:
        raise ValueError("PARAMETER_MISMATCH: plugin parameters are frozen")


def check_ego_indices(graph: dict, ego_indices: Sequence[int]) -> tuple[int, ...]:
    n = len(graph["node_ids"])
    selected = tuple(ego_indices)
    if any((not isinstance(i, int)) or isinstance(i, bool) or i < 0 or i >= n for i in selected):
        raise ValueError("EGO_INDEX_OUT_OF_RANGE")
    if len(set(selected)) != len(selected):
        raise ValueError("DUPLICATE_EGO_INDEX")
    return selected


# --------------------------------------------------------------------------- sparse kernel

def ego_dyads(adjacency: Sequence[Sequence[int]], degree: Sequence[int], i: int) -> list[tuple[int, float, float]]:
    """(j, p_ij, indirect_ij) for every alter j of a non-isolate ego i, in sorted alter order.

    p_ij = 1/k_i ; indirect_ij = sum_{q in N(i) & N(j)} p_iq p_qj = sum 1/(k_i k_q)."""
    k = degree[i]
    nbrs = adjacency[i]
    nset = set(nbrs)
    direct = 1.0 / k
    out = []
    for j in nbrs:
        indirect = math.fsum(1.0 / (k * degree[q]) for q in adjacency[j] if q in nset)
        out.append((j, direct, indirect))
    return out


def ego_three_terms(adjacency, degree, i) -> tuple[float, float, float, float]:
    dyads = ego_dyads(adjacency, degree, i)
    c_size = math.fsum(p * p for _, p, _ in dyads)
    c_density = 2.0 * math.fsum(p * ind for _, p, ind in dyads)
    c_hierarchy = math.fsum(ind * ind for _, _, ind in dyads)
    return c_size, c_density, c_hierarchy, math.fsum((c_size, c_density, c_hierarchy))


def ego_raw_constraint(adjacency, degree, i) -> float:
    return math.fsum((p + ind) ** 2 for _, p, ind in ego_dyads(adjacency, degree, i))


def ties_among_alters(adjacency, i) -> int:
    nset = set(adjacency[i])
    twice = sum(1 for j in adjacency[i] for q in adjacency[j] if q in nset)
    return twice // 2


def sum_alter_degree_work(graph: dict) -> int:
    degree = graph["degree"]
    return int(sum(d * d for d in degree)) + len(degree)


# Resource model calibrated on 2016 and pooled_2016_2025 (215,981 nodes) runs of compute + oracle.
ORACLE_COST = {
    # (seconds per sum_sel k^2, per sum_sel(k<=NX) k^3, per selected ego)
    "native_local": (8.0e-6, 4.5e-6, 1.0e-3),
    "egonet": (1.0e-7, 0.0, 5.0e-4),
    "nx_plus_core": (0.0, 4.5e-6, 5.0e-4),
    "scalar": (0.0, 0.0, 0.0),
}


def estimate(graph: dict, *, rows_per_node: float = 1.0, bytes_per_row: int = 300, oracle: str = "native_local",
             weighted: bool = False) -> dict:
    """Resource preflight for one cell = compute over all nodes + oracle (+ weight attach/recount if weighted)."""
    degree = graph["degree"]
    n = len(degree)
    edges = int(graph.get("edge_count", sum(degree) // 2))
    work = sum_alter_degree_work(graph)
    rows = rows_per_node * n
    egos, _, _ = select_oracle_egos(graph, range(n), 20261208)
    sq = sum(degree[i] ** 2 for i in egos)
    cube = sum(degree[i] ** 3 for i in egos if degree[i] <= NX_ORACLE_MAX_DEGREE)
    a, b, c = ORACLE_COST[oracle]
    seconds = 0.5 + 2.0e-7 * work + 3.0e-6 * rows + 2.0e-6 * n
    seconds += a * sq + b * cube + c * len(egos)
    kmax = max(degree, default=0)
    rss = 150_000_000 + 800 * n + 600 * edges + bytes_per_row * rows
    if oracle == "native_local":
        rss += 16 * (2 * kmax + 1) ** 2
    if weighted:
        inc_bytes = 0
        for payload in (graph.get(DOMAIN_INPUTS_KEY) or {}).values():
            inc_bytes = max(inc_bytes, sum(f.get("bytes") or 0 for f in payload["files"] if f["role"] == "incidence"))
        if not inc_bytes:
            inc_bytes = 300 * n  # pre-attach fallback (~300 incidence bytes per node in these windows)
        seconds += 2.5e-7 * inc_bytes
        rss += 12 * inc_bytes
    return {"work_units": int(work + sq + cube), "est_seconds": float(round(seconds, 3)),
            "est_peak_rss_bytes": int(rss)}


def to_float_or_none(value) -> float | None:
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) else value


# --------------------------------------------------------------------------- oracle support

def abs_err(observed, expected) -> float:
    """0 when both undefined; inf when exactly one is undefined."""
    obs = to_float_or_none(observed)
    exp = to_float_or_none(expected)
    if obs is None and exp is None:
        return 0.0
    if obs is None or exp is None:
        return math.inf
    return abs(obs - exp)


def select_oracle_egos(graph: dict, ego_indices: Sequence[int], sample_seed: int) -> tuple[list[int], list[int], str]:
    degree = graph["degree"]
    nonisolates = sorted(i for i in ego_indices if degree[i] > 0)
    isolates = sorted(i for i in ego_indices if degree[i] == 0)
    if len(nonisolates) <= ORACLE_FULL_LIMIT:
        return nonisolates, isolates, "ALL_NONISOLATE_EGOS"
    rng = random.Random(sample_seed)
    chosen = set(rng.sample(nonisolates, ORACLE_SAMPLE_SIZE))
    chosen.update(sorted(nonisolates, key=lambda i: (-degree[i], i))[:ORACLE_TOP_DEGREE])
    return sorted(chosen), isolates, f"SEEDED_SAMPLE_{ORACLE_SAMPLE_SIZE}_PLUS_TOP_{ORACLE_TOP_DEGREE}_DEGREE"


def index_rows(graph: dict, rows: Sequence[dict], key: str) -> dict[int, dict]:
    position = {node: i for i, node in enumerate(graph["node_ids"])}
    out: dict[int, dict] = {}
    for row in rows:
        node = row.get(key)
        if node not in position:
            raise ValueError(f"ORACLE_ROW_UNKNOWN_NODE:{node}")
        i = position[node]
        if i in out:
            raise ValueError(f"ORACLE_DUPLICATE_ROW:{node}")
        out[i] = row
    return out


def native_local_valued_matrix(adjacency, degree, i):
    """Exact local reduction for ego i used only by the oracle.

    Nodes: ego i, its alters N(i), and one stub per alter q carrying q's ties that leave {i} | N(i) as a
    single valued tie of weight (k_q - ties of q inside the local set).  Every row sum used by p_iq and
    p_qj therefore equals the full-graph degree, so row 0 of the native constraint_decomposition is the
    full-graph value for ego i.  Returns (matrix, local_node_list)."""
    import numpy as np

    local = [i, *adjacency[i]]
    pos = {v: t for t, v in enumerate(local)}
    stubs = []
    for q in adjacency[i]:
        inside = sum(1 for x in adjacency[q] if x in pos)
        outside = degree[q] - inside
        if outside > 0:
            stubs.append((pos[q], float(outside)))
    m = len(local)
    A = np.zeros((m + len(stubs), m + len(stubs)), dtype=np.float64)
    for v in local:
        for x in adjacency[v]:
            if x in pos:
                A[pos[v], pos[x]] = 1.0
    for s, (row, weight) in enumerate(stubs):
        A[row, m + s] = weight
        A[m + s, row] = weight
    return A, local


def native_ego_binary_matrix(adjacency, i):
    """Binary induced ego network {i} | N(i) (exact for degree / alter-tie quantities)."""
    import numpy as np

    local = [i, *adjacency[i]]
    pos = {v: t for t, v in enumerate(local)}
    A = np.zeros((len(local), len(local)), dtype=np.int8)
    for v in local:
        for x in adjacency[v]:
            if x in pos:
                A[pos[v], pos[x]] = 1
    return A, local


def nx_two_hop_graph(graph: dict, egos: Iterable[int]):
    """NetworkX graph holding every edge incident to an ego or to an ego's alter (exact degrees for both)."""
    import networkx as nx

    adjacency = graph["adjacency"]
    keep = set()
    for i in egos:
        keep.add(i)
        keep.update(adjacency[i])
    G = nx.Graph()
    G.add_nodes_from(sorted(keep))
    for v in sorted(keep):
        for x in adjacency[v]:
            G.add_edge(v, x)
    return G


def oracle_result(ok: bool, checked: int, max_err: float, tol: float, method: str, details: dict) -> dict:
    return {
        "status": "PASS" if ok else "FAIL",
        "checked_units": int(checked),
        "max_abs_error": float(max_err),
        "tolerance": float(tol),
        "method": method,
        "details": details,
    }


# --------------------------------------------------------------------------- valued (count / fractional) ties

DOMAIN_INPUTS_KEY = "domain_inputs"


def _window_spec(window_id: str) -> dict | None:
    from _bridge_cooc_window_inputs import WINDOW_INPUTS  # frozen generated table, reused read-only

    return WINDOW_INPUTS.get(window_id)


def _verified_file(rec: dict, role: str) -> dict:
    observed = sha256_file(rec["path"])
    if observed != rec["sha256"]:
        raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:{role}:{rec['path']}")
    return {"role": role, "path": rec["path"], "sha256": observed, "bytes": rec.get("bytes")}


def _aligned_weights(graph: dict, pair_weight: dict) -> tuple[tuple[tuple[float, ...], ...], tuple[float, ...]]:
    adjacency = graph["adjacency"]
    weights = tuple(
        tuple(pair_weight[(i, j) if i < j else (j, i)] for j in nbrs) for i, nbrs in enumerate(adjacency)
    )
    return weights, tuple(math.fsum(w) for w in weights)


def counts_payload(graph: dict, pair_weight: dict, *, window_id: str, files: list, checks: dict,
                   synthetic_teams: tuple | None = None) -> dict:
    if set(pair_weight) != {(i, j) for i, nbrs in enumerate(graph["adjacency"]) for j in nbrs if i < j}:
        raise ValueError("DOMAIN_INPUT_PAIR_SUPPORT_MISMATCH:counts_vs_binary_core")
    weights, strength = _aligned_weights(graph, pair_weight)
    return {"window_id": window_id, "kind": "tie_counts", "weight_rule": "shared_patent_count (integer co-assignment count)",
            "files": files, "pair_weight": dict(pair_weight), "weights": weights, "strength": strength,
            "checks": dict(checks), "synthetic_teams": synthetic_teams}


def fractional_pair_weights(graph: dict, teams) -> tuple[dict, dict, int]:
    """Attach path: w_ij = sum_p 1/(s_p - 1) over distinct-member teams (weighted_projection.py rule)."""
    from itertools import combinations

    position = {node: i for i, node in enumerate(graph["node_ids"])}
    contributions: dict[tuple[int, int], list[float]] = {}
    multiplicity: dict[tuple[int, int], int] = {}
    unknown = 0
    for members in teams:
        members = sorted(set(members))
        if any(m not in position for m in members):
            unknown += 1
            continue
        if len(members) < 2:
            continue
        share = 1.0 / (len(members) - 1)
        for a, b in combinations(sorted(position[m] for m in members), 2):
            contributions.setdefault((a, b), []).append(share)
            multiplicity[(a, b)] = multiplicity.get((a, b), 0) + 1
    return {k: math.fsum(sorted(v)) for k, v in contributions.items()}, multiplicity, unknown


def fractional_payload(graph: dict, teams, counts: dict, *, window_id: str, files: list,
                       synthetic_teams: tuple | None = None) -> dict:
    pair_weight, multiplicity, unknown = fractional_pair_weights(graph, teams)
    if set(pair_weight) != set(counts["pair_weight"]):
        raise ValueError("DOMAIN_INPUT_PAIR_SUPPORT_MISMATCH:fractional_vs_PROJECTION_EDGES")
    count_ok = all(float(multiplicity[k]) == counts["pair_weight"][k] for k in pair_weight)
    weights, strength = _aligned_weights(graph, pair_weight)
    checks = {"pair_count_parity_with_PROJECTION_EDGES": bool(count_ok), "no_team_with_unknown_entity": unknown == 0,
              **{f"counts_{k}": v for k, v in counts["checks"].items()}}
    return {"window_id": window_id, "kind": "fractional_tie_weights",
            "weight_rule": "sum_p 1/(s_p - 1) over shared patents; s_p = distinct assignees on patent p",
            "files": files, "pair_weight": pair_weight, "weights": weights, "strength": strength,
            "checks": checks, "synthetic_teams": synthetic_teams}


def load_tie_counts(graph: dict, window_id: str) -> dict:
    """shared_patent_count of the frozen PROJECTION_EDGES.parquet (same file as the binary core edges)."""
    import pyarrow.parquet as pq

    spec = _window_spec(window_id)
    if spec is None:
        raise KeyError(f"no frozen tie-count input for window {window_id}")
    edges = _verified_file(spec["files"]["pair_counts"], "pair_counts")
    marg = _verified_file(spec["files"]["marginals"], "node_level_core")
    inc = _verified_file(spec["files"]["incidence"], "incidence")
    position = {node: i for i, node in enumerate(graph["node_ids"])}
    pair_weight: dict[tuple[int, int], float] = {}
    for r in pq.read_table(edges["path"], columns=["node_u", "node_v", "shared_patent_count"]).to_pylist():
        i, j = position[r["node_u"]], position[r["node_v"]]
        key = (i, j) if i < j else (j, i)
        if key in pair_weight:
            raise ValueError("DOMAIN_INPUT_DUPLICATE_PAIR")
        pair_weight[key] = float(int(r["shared_patent_count"]))
    _, strength = _aligned_weights(graph, pair_weight)
    stored = pq.read_table(marg["path"], columns=["node_id", "strength"]).to_pylist()
    parity = [r["node_id"] for r in stored] == list(graph["node_ids"]) and all(
        float(r["strength"]) == s for r, s in zip(stored, strength))
    return counts_payload(graph, pair_weight, window_id=window_id, files=[edges, marg, inc],
                          checks={"strength_parity_with_NODE_LEVEL_CORE": bool(parity)})


def _incidence_teams_arrow(path: str) -> list[list[str]]:
    """Distinct (patent, entity) incidence grouped by patent via Arrow hash group-by on dictionary codes
    (attach path).  Only patents with >= 2 distinct assignees are materialised (others add no tie)."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=["patent_id", "entity_id"])
    p_enc = pc.dictionary_encode(table.column("patent_id").combine_chunks())
    e_enc = pc.dictionary_encode(table.column("entity_id").combine_chunks())
    del table
    names = e_enc.dictionary
    codes = pa.table({"p": p_enc.indices, "e": e_enc.indices})
    del p_enc, e_enc
    distinct = codes.group_by(["p", "e"]).aggregate([])
    del codes
    sizes = distinct.group_by("p").aggregate([("e", "count")])
    multi = sizes.filter(pc.greater_equal(sizes.column("e_count"), 2)).column("p")
    kept = distinct.filter(pc.is_in(distinct.column("p"), value_set=multi))
    grouped = kept.group_by("p").aggregate([("e", "list")])
    return [names.take(pa.array(members)).to_pylist() for members in grouped.column("e_list").to_pylist()]


def load_fractional_weights(graph: dict, window_id: str) -> dict:
    """Fractional weights from the frozen hash-bound INCIDENCE.parquet; support and multiplicities must equal
    the frozen PROJECTION_EDGES.parquet shared_patent_count."""
    spec = _window_spec(window_id)
    if spec is None:
        raise KeyError(f"no frozen incidence input for window {window_id}")
    counts = load_tie_counts(graph, window_id)
    inc = next(f for f in counts["files"] if f["role"] == "incidence")
    return fractional_payload(graph, _incidence_teams_arrow(inc["path"]), counts, window_id=window_id,
                              files=list(counts["files"]))


def attach_weights(graph: dict, payload: dict) -> dict:
    """Return a NEW graph dict; the input graph is never mutated."""
    inputs = dict(graph.get(DOMAIN_INPUTS_KEY) or {})
    inputs[payload["kind"]] = payload
    return {**graph, DOMAIN_INPUTS_KEY: inputs}


def weighted_failures(graph: dict, kind: str, what: str) -> list[str]:
    payload = (graph.get(DOMAIN_INPUTS_KEY) or {}).get(kind)
    if payload is None:
        return [f"DOMAIN_INPUT_NOT_AVAILABLE:{what}"]
    weights, adjacency = payload["weights"], graph["adjacency"]
    if len(weights) != len(adjacency) or any(len(w) != len(a) for w, a in zip(weights, adjacency)):
        return ["DOMAIN_INPUT_ALIGNMENT_MISMATCH"]
    failures = []
    flat = [v for w in weights for v in w]
    if any(not (math.isfinite(v) and v > 0) for v in flat):
        failures.append("DOMAIN_INPUT_NONPOSITIVE_OR_NONFINITE_WEIGHT")
    if kind == "tie_counts" and any(v != math.floor(v) for v in flat):
        failures.append("DOMAIN_INPUT_NONINTEGER_COUNT")
    for name, ok in payload["checks"].items():
        if ok is False:
            failures.append(f"DOMAIN_INPUT_CHECK_FAIL:{name}")
    for rec in payload["files"]:
        if sha256_file(rec["path"]) != rec["sha256"]:
            failures.append(f"DOMAIN_INPUT_SHA256_MISMATCH:{rec['role']}")
    return failures


def ego_weighted_constraint(adjacency, weights, strength, i) -> float:
    """C_i = sum_j (p_ij + sum_q p_iq p_qj)^2 with p_ij = w_ij / s_i (E&B20 Eq. (1), valued undirected)."""
    w_i = dict(zip(adjacency[i], weights[i]))
    s_i = strength[i]
    terms = []
    for j, w_ij in zip(adjacency[i], weights[i]):
        indirect = math.fsum((w_i[q] / s_i) * (w_qj / strength[q])
                             for q, w_qj in zip(adjacency[j], weights[j]) if q in w_i)
        terms.append((w_ij / s_i + indirect) ** 2)
    return math.fsum(terms)


def native_local_weighted_matrix(adjacency, weights, strength, i):
    """Exact valued local reduction (oracle only): ego, alters, one stub per alter carrying its outside strength."""
    import numpy as np

    local = [i, *adjacency[i]]
    pos = {v: t for t, v in enumerate(local)}
    stubs = []
    for q in adjacency[i]:
        inside = math.fsum(w for x, w in zip(adjacency[q], weights[q]) if x in pos)
        outside = strength[q] - inside
        if outside > 1e-12 * strength[q]:
            stubs.append((pos[q], outside))
    m = len(local)
    A = np.zeros((m + len(stubs), m + len(stubs)), dtype=np.float64)
    for v in local:
        for x, w in zip(adjacency[v], weights[v]):
            if x in pos:
                A[pos[v], pos[x]] = w
    for s, (row, w) in enumerate(stubs):
        A[row, m + s] = w
        A[m + s, row] = w
    return A


def _teams_from_incidence_numpy(path: str, position: dict) -> list[list[int]]:
    """Oracle-only: distinct (patent, entity) via integer encoding + np.unique, split by patent."""
    import numpy as np
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=["patent_id", "entity_id"])
    p_enc = pc.dictionary_encode(table.column("patent_id").combine_chunks())
    e_enc = pc.dictionary_encode(table.column("entity_id").combine_chunks())
    del table
    names = e_enc.dictionary.to_pylist()
    n_ent = len(names)
    keys = np.unique(p_enc.indices.to_numpy().astype(np.int64) * n_ent + e_enc.indices.to_numpy().astype(np.int64))
    del p_enc, e_enc
    pat, ent = keys // n_ent, keys % n_ent
    team = np.bincount(pat)
    mask = team[pat] > 1
    mpat, ment = pat[mask], ent[mask]
    node_of = np.asarray([position[name] for name in names], dtype=np.int64)
    if not mpat.size:
        return []
    cuts = np.flatnonzero(np.diff(mpat)) + 1
    return [sorted(group.tolist()) for group in np.split(node_of[ment], cuts)]


def recount_pairs(payload: dict, node_ids: Sequence[str]) -> tuple[dict, dict]:
    """Oracle-only recount of pair counts and fractional weights from raw incidence rows."""
    position = {node: i for i, node in enumerate(node_ids)}
    if payload.get("synthetic_teams") is not None:
        teams = [sorted({position[m] for m in members}) for members in payload["synthetic_teams"]]
    else:
        inc = next(f for f in payload["files"] if f["role"] == "incidence")
        if sha256_file(inc["path"]) != inc["sha256"]:
            raise ValueError("ORACLE_INCIDENCE_SHA256_MISMATCH")
        teams = _teams_from_incidence_numpy(inc["path"], position)
    counts: dict[tuple[int, int], int] = {}
    frac: dict[tuple[int, int], float] = {}
    for idx in teams:
        if len(idx) < 2:
            continue
        share = 1.0 / (len(idx) - 1)
        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                key = (idx[x], idx[y])
                counts[key] = counts.get(key, 0) + 1
                frac[key] = frac.get(key, 0.0) + share
    return counts, frac


def weighted_constraint_oracle(graph: dict, rows: list[dict], kind: str, native_name: str,
                               sample_seed: int, tol: float) -> dict:
    """(1) recount weights from raw incidence; (2) native constraint_count/_fractional on the exact local
    reduction; (3) weighted nx.constraint per node (k <= NX_ORACLE_MAX_DEGREE)."""
    import networkx as nx

    native = load_native("native_burt_constraint_methods")
    native_fn = getattr(native, native_name)
    payload = graph[DOMAIN_INPUTS_KEY][kind]
    weights, strength = payload["weights"], payload["strength"]
    adjacency, degree = graph["adjacency"], graph["degree"]
    counts, frac = recount_pairs(payload, graph["node_ids"])
    reference = {k: float(v) for k, v in counts.items()} if kind == "tie_counts" else frac
    # relative error: weights are sums of up to thousands of per-patent shares
    weight_err = math.inf if set(reference) != set(payload["pair_weight"]) else max(
        (abs(payload["pair_weight"][k] - v) / max(1.0, abs(v)) for k, v in reference.items()), default=0.0)
    by_index = index_rows(graph, rows, "node_id")
    egos, isolates, selection = select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(1 for i in isolates if by_index[i]["constraint"] is not None or not by_index[i]["undefined_reason"])
    nx_egos = [i for i in egos if degree[i] <= NX_ORACLE_MAX_DEGREE]
    keep = set(nx_egos)
    for i in nx_egos:
        keep.update(adjacency[i])
    G = nx.Graph()
    G.add_nodes_from(sorted(keep))
    for v in sorted(keep):
        for x, w in zip(adjacency[v], weights[v]):
            G.add_edge(v, x, weight=w)
    max_native = max_nx = 0.0
    n_native = n_nx = unverified = 0
    for i in egos:
        covered = False
        if degree[i] <= NATIVE_ORACLE_MAX_DEGREE:
            A = native_local_weighted_matrix(adjacency, weights, strength, i)
            max_native = max(max_native, abs_err(by_index[i]["constraint"], native_fn(A)[0]))
            n_native += 1
            covered = True
        if degree[i] <= NX_ORACLE_MAX_DEGREE:
            max_nx = max(max_nx, abs_err(by_index[i]["constraint"], nx.constraint(G, nodes=[i], weight="weight")[i]))
            n_nx += 1
            covered = True
        unverified += not covered
    max_err = max(max_native, max_nx, weight_err)
    ok = max_err <= tol and isolate_bad == 0 and unverified == 0
    return oracle_result(ok, len(egos) + len(isolates), max_err, tol,
                         f"incidence recount of weights + native {native_name} on exact valued local reduction + weighted nx.constraint per node",
                         {"selection": selection, "weight_pairs_recounted": len(reference),
                          "weight_recount_max_rel_error": weight_err, "native_checked": n_native,
                          "native_max_abs_error": max_native, "networkx_checked": n_nx,
                          "networkx_max_abs_error": max_nx, "isolates_checked": len(isolates),
                          "isolate_convention_failures": isolate_bad, "egos_without_independent_check": unverified})
