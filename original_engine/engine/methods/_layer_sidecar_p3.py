"""P3 layer generalisation helpers (NOT a plugin; no METHOD_ID).

Makes the method plugins layer-aware without touching their assignee_projection code path:

* ``graph_layer`` / ``is_sidecar``: a graph dict without ``network_layer`` is the frozen P0 assignee core (P0
  ``load_assignee_binary_graph`` never sets the key); every other layer is a sidecar network built under
  ``S\\networks\\<layer>\\<window>\\`` per NETWORK_ARTIFACT_CONTRACT_V1.
* receipt and file verification: ``NETWORK_RECEIPT.json`` must hash to ``graph["network_receipt_sha256"]``; every
  sidecar file is re-hashed against the receipt's ``outputs`` before use.
* domain inputs for one-mode projections: count weights = EDGES.shared_patent_count, fractional weights only when
  the receipt freezes ``semantic_contract.fractional_rule`` (else DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen),
  co-occurrence marginals s_i = NODES.membership_count, population N = ALL_UTILITY cohort patent_count of the window.
* independent references for sidecar oracles (scipy sparse P = D^-1 W products, exact local reductions for the
  native functions, NetworkX on bounded sub-graphs) and a resource model calibrated on dense layers.

Nothing here changes a formula; the assignee path of every plugin is left byte-identical.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from bisect import bisect_left
from collections.abc import Mapping
from itertools import chain
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

ASSIGNEE = "assignee_projection"
PROJECTION_LAYERS = ("CPC_subclass_projection", "CPC_group_projection", "inventor_projection")
CITATION = "citation_directed"
GT_UNDIRECTED = "one_mode_undirected"
GT_DIRECTED = "one_mode_directed"
RECEIPT_NAME = "NETWORK_RECEIPT.json"
RECEIPT_SCHEMA = "shb-sidecar-network-receipt/1"
RECEIPT_PASS = "NETWORK_PASS_BUILT_SIDECAR"

OFFLINE = Path(
    r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
    r"\implementation_inventory_20261204\offline_engineering_20261207"
)
COHORT_CSV = OFFLINE / "production_cohort_window_fingerprints_20261207" / "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv"
COHORT_CSV_SHA256 = "5e3d8144830a449805fc684fb78cc0aac734e7795e85cba59f906219fa6b9f38"
COHORT_ID = "ALL_UTILITY"

# oracle budgets for sidecar layers (verification only, never formula parameters)
NATIVE_SIDECAR_MAX_EGOS = 200          # exact local reductions evaluated by the native function
NATIVE_SIDECAR_COST_CAP = 4_000_000    # python-op bound of one native dense call
NATIVE_SIDECAR_TOTAL_BUDGET = 150_000_000
NX_SIDECAR_MAX_DEGREE = 60
NX_SIDECAR_EDGE_BUDGET = 400_000       # edge insertions into the NetworkX reference graph
EGONET_DENSE_MAX_DEGREE = 300          # dense binary ego matrix for native redundancy/efficiency/inverse-degree

_SHA_CACHE: dict[tuple[str, int, int], str] = {}


def sha256_file(path: str | Path) -> str:
    p = Path(path)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _SHA_CACHE:
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 22), b""):
                h.update(block)
        _SHA_CACHE[key] = h.hexdigest()
    return _SHA_CACHE[key]


HELPER_PATH = Path(__file__).resolve()


# --------------------------------------------------------------------------------------------------- layer / domain

def graph_layer(graph: dict) -> str:
    return graph.get("network_layer") or ASSIGNEE


def is_sidecar(graph: dict) -> bool:
    return graph_layer(graph) != ASSIGNEE


def domain_block(base: dict, layers: Sequence[str], graph_type: str = GT_UNDIRECTED) -> dict:
    """DOMAIN for a layer-aware plugin: keeps the legacy keys, adds network_layers and the P3 graph_type."""
    return {**base, "graph_type": graph_type, "network_layers": list(layers)}


def layer_failures(graph: dict, domain: dict) -> list[str]:
    """Layer applicability + graph_type + (sidecar) receipt identity.  Never coerces."""
    if not isinstance(graph, dict):
        return ["GRAPH_NOT_A_DICT"]
    layer = graph_layer(graph)
    failures = []
    if layer not in domain["network_layers"]:
        failures.append(f"DOMAIN_LAYER_NOT_APPLICABLE:{layer}")
    gtype = graph.get("graph_type")
    if gtype is not None and gtype != domain["graph_type"]:
        failures.append(f"GRAPH_TYPE_NOT_IN_DOMAIN:{gtype}")
    if failures or not is_sidecar(graph):
        return failures
    try:
        read_receipt(graph)
    except ValueError as exc:
        failures.append(str(exc))
    return failures


def read_receipt(graph: dict) -> dict:
    """Verified NETWORK_RECEIPT.json of a sidecar graph (sha256 bound to the graph dict).  Raises ValueError(code)."""
    network_dir = graph.get("network_dir")
    if not network_dir:
        raise ValueError("DOMAIN_INPUT_NOT_AVAILABLE:network_dir")
    path = Path(network_dir) / RECEIPT_NAME
    if not path.is_file():
        raise ValueError(f"DOMAIN_INPUT_NOT_AVAILABLE:{RECEIPT_NAME}")
    expected = graph.get("network_receipt_sha256")
    if not expected or sha256_file(path) != str(expected).lower():
        raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:{RECEIPT_NAME}")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("schema") != RECEIPT_SCHEMA or receipt.get("status") != RECEIPT_PASS:
        raise ValueError(f"NETWORK_RECEIPT_NOT_PASS:{receipt.get('status')}")
    for key in ("network_layer", "window_id", "graph_type"):
        if graph.get(key) is not None and receipt.get(key) != graph.get(key):
            raise ValueError(f"NETWORK_RECEIPT_BINDING_MISMATCH:{key}")
    counts = receipt.get("counts") or {}
    if counts.get("node_count") != graph.get("node_count"):
        raise ValueError("NETWORK_RECEIPT_COUNT_MISMATCH:node_count")
    if receipt.get("graph_type") == GT_UNDIRECTED and counts.get("edge_count") != graph.get("edge_count"):
        raise ValueError("NETWORK_RECEIPT_COUNT_MISMATCH:edge_count")
    return receipt


def receipt_record(graph: dict) -> dict:
    path = Path(graph["network_dir"]) / RECEIPT_NAME
    return {"role": "network_receipt", "path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def verified_output(graph: dict, receipt: dict, name: str, role: str) -> dict:
    """Hash-verify ``network_dir/name`` against the receipt's outputs entry for that file name."""
    entries = [o for o in receipt.get("outputs") or [] if Path(str(o.get("path", ""))).name == name]
    if len(entries) != 1:
        raise ValueError(f"DOMAIN_INPUT_NOT_AVAILABLE:{name}_not_in_receipt")
    path = Path(graph["network_dir"]) / name
    if not path.is_file():
        raise ValueError(f"DOMAIN_INPUT_NOT_AVAILABLE:{name}")
    sha = sha256_file(path)
    if sha != str(entries[0].get("sha256", "")).lower():
        raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:{name}")
    return {"role": role, "path": str(path), "sha256": sha, "bytes": path.stat().st_size}


def fractional_rule(receipt: dict):
    return (receipt.get("semantic_contract") or {}).get("fractional_rule")


def fractional_rule_failures(graph: dict) -> list[str]:
    """Sidecar layers carry fractional weights only if their receipt froze the layer's fractional rule."""
    try:
        receipt = read_receipt(graph)
    except ValueError as exc:
        return [str(exc)]
    if fractional_rule(receipt) in (None, "", {}):
        return [f"DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:{graph_layer(graph)}"]
    return []


def receipt_qa_failures(receipt: dict) -> list[str]:
    qa = receipt.get("qa") or {}
    return [f"NETWORK_RECEIPT_QA_FAIL:{k}" for k, v in sorted(qa.items()) if v is False]


# --------------------------------------------------------------------------------------------------- cohort N

def cohort_population(window_id: str, receipt: dict | None) -> dict:
    """ALL_UTILITY patent_count of the window from the hash-bound fingerprint CSV, cross-checked with the receipt."""
    if sha256_file(COHORT_CSV) != COHORT_CSV_SHA256:
        raise ValueError("DOMAIN_INPUT_SHA256_MISMATCH:COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv")
    with COHORT_CSV.open(encoding="utf-8-sig", newline="") as stream:
        hits = [r for r in csv.DictReader(stream) if r["cohort_id"] == COHORT_ID and r["window_id"] == window_id]
    if len(hits) != 1:
        raise ValueError(f"DOMAIN_INPUT_NOT_AVAILABLE:population_N:{window_id}")
    row = hits[0]
    n_pop = int(row["patent_count"])
    if receipt is not None:
        cohort = receipt.get("cohort") or {}
        if (cohort.get("cohort_id") != COHORT_ID
                or cohort.get("sorted_patent_id_sha256") != row["sorted_patent_id_sha256"]
                or int(cohort.get("patent_count", -1)) != n_pop):
            raise ValueError("DOMAIN_INPUT_COHORT_MISMATCH:receipt_vs_fingerprint_csv")
    return {"population_n": n_pop,
            "population_source": {"cohort_id": COHORT_ID, "path": str(COHORT_CSV), "sha256": COHORT_CSV_SHA256,
                                  "sorted_patent_id_sha256": row["sorted_patent_id_sha256"]}}


# --------------------------------------------------------------------------------------------------- sidecar tables

def read_nodes(graph: dict, receipt: dict) -> tuple[dict, dict]:
    """NODES.parquet columns as numpy arrays; node order must equal graph node_ids (node_index = rank)."""
    import numpy as np
    import pyarrow.parquet as pq

    rec = verified_output(graph, receipt, "NODES.parquet", "nodes")
    table = pq.read_table(rec["path"], columns=["node_index", "node_id", "membership_count", "strength_count"])
    index = table.column("node_index").to_numpy().astype(np.int64)
    if not np.array_equal(index, np.arange(len(index))) or table.column("node_id").to_pylist() != list(graph["node_ids"]):
        raise ValueError("DOMAIN_INPUT_NODE_ORDER_MISMATCH:NODES.parquet")
    cols = {name: table.column(name).to_numpy().astype(np.int64) for name in ("membership_count", "strength_count")}
    return cols, rec


def read_edges(graph: dict, receipt: dict, extra: Sequence[str] = ("shared_patent_count",)) -> tuple[dict, dict]:
    """EDGES.parquet as numpy arrays; rows must be unique u<v sorted by (u, v)."""
    import numpy as np
    import pyarrow.parquet as pq

    rec = verified_output(graph, receipt, "EDGES.parquet", "edges")
    schema = pq.read_schema(rec["path"])
    missing = [c for c in ("u", "v", *extra) if c not in schema.names]
    if missing:
        raise ValueError("DOMAIN_INPUT_NOT_AVAILABLE:EDGES.parquet[" + ",".join(missing) + "]")
    table = pq.read_table(rec["path"], columns=["u", "v", *extra])
    cols = {"u": table.column("u").to_numpy().astype(np.int64), "v": table.column("v").to_numpy().astype(np.int64)}
    for name in extra:
        cols[name] = table.column(name).to_numpy()
    u, v = cols["u"], cols["v"]
    if u.size and (np.any(u >= v) or np.any(u < 0) or np.any(v >= len(graph["node_ids"]))):
        raise ValueError("DOMAIN_INPUT_EDGE_ORDER_INVALID:u_lt_v")
    if u.size > 1:
        key = u * len(graph["node_ids"]) + v
        if np.any(np.diff(key) <= 0):
            raise ValueError("DOMAIN_INPUT_EDGE_ORDER_INVALID:sorted_unique")
    return cols, rec


def adjacency_csr(adjacency: Sequence[Sequence[int]]):
    import numpy as np

    lengths = np.fromiter((len(a) for a in adjacency), dtype=np.int64, count=len(adjacency))
    indptr = np.zeros(len(adjacency) + 1, dtype=np.int64)
    np.cumsum(lengths, out=indptr[1:])
    flat = np.fromiter(chain.from_iterable(adjacency), dtype=np.int64, count=int(indptr[-1]))
    return indptr, flat


def symmetric_csr(n: int, u, v, *values):
    """Both directions of the upper-triangle edge list, rows sorted, neighbours ascending."""
    import numpy as np

    src = np.concatenate([u, v])
    dst = np.concatenate([v, u])
    order = np.lexsort((dst, src))
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(src, minlength=n), out=indptr[1:])
    return indptr, dst[order], [np.concatenate([x, x])[order] for x in values]


def support_matches(graph: dict, indptr, dst) -> bool:
    import numpy as np

    a_ptr, a_flat = adjacency_csr(graph["adjacency"])
    return bool(np.array_equal(a_ptr, indptr) and np.array_equal(a_flat, dst))


def _tuples(indptr, values: list) -> tuple:
    return tuple(tuple(values[indptr[i]:indptr[i + 1]]) for i in range(len(indptr) - 1))


def sidecar_weight_payload(graph: dict, window_id: str, kind: str) -> dict:
    """Burt valued ties for a sidecar projection: kind 'tie_counts' or 'fractional_tie_weights'."""
    import numpy as np

    receipt = read_receipt(graph)
    if kind == "fractional_tie_weights":
        rule = fractional_rule(receipt)
        if rule in (None, "", {}):
            raise ValueError(f"DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:{graph_layer(graph)}")
        column = "fractional_weight"
        rule_text = json.dumps(rule, sort_keys=True) if not isinstance(rule, str) else rule
    else:
        column, rule_text = "shared_patent_count", "shared_patent_count (integer number of shared window patents)"
    edges, edge_rec = read_edges(graph, receipt, ("shared_patent_count",) + ((column,) if column != "shared_patent_count" else ()))
    nodes, node_rec = read_nodes(graph, receipt)
    n = len(graph["node_ids"])
    raw = edges[column].astype(np.float64)
    indptr, dst, (weights_flat,) = symmetric_csr(n, edges["u"], edges["v"], raw)
    if not support_matches(graph, indptr, dst):
        raise ValueError("DOMAIN_INPUT_PAIR_SUPPORT_MISMATCH:EDGES_vs_graph_adjacency")
    weights = _tuples(indptr, weights_flat.tolist())
    strength = tuple(math.fsum(w) for w in weights)
    counts = edges["shared_patent_count"].astype(np.int64)
    count_strength = np.zeros(n, dtype=np.int64)
    np.add.at(count_strength, edges["u"], counts)
    np.add.at(count_strength, edges["v"], counts)
    checks = {
        "count_strength_parity_with_NODES_strength_count": bool(np.array_equal(count_strength, nodes["strength_count"])),
        "receipt_qa_all_true": not receipt_qa_failures(receipt),
        "shared_patent_count_ge_1": bool(np.all(edges["shared_patent_count"] >= 1)),
    }
    return {"window_id": window_id, "kind": kind, "network_layer": graph_layer(graph), "weight_rule": rule_text,
            "files": [receipt_record(graph), edge_rec, node_rec], "pair_weight": None, "weights": weights,
            "strength": strength, "checks": checks, "synthetic_teams": None}


class UpperPairCounts(Mapping):
    """Read-only (i, j) -> shared_patent_count view (i < j) over sorted EDGES arrays; no 8M-entry dict."""

    def __init__(self, n: int, u, v, counts) -> None:
        import numpy as np

        self._u, self._v, self._c = u, v, counts
        self._ptr = np.searchsorted(u, np.arange(n + 1))
        self._row_i = -1
        self._row: dict[int, int] = {}

    def _load(self, i: int) -> dict[int, int]:
        if i != self._row_i:
            lo, hi = int(self._ptr[i]), int(self._ptr[i + 1])
            self._row = dict(zip(self._v[lo:hi].tolist(), self._c[lo:hi].tolist()))
            self._row_i = i
        return self._row

    def __getitem__(self, key: tuple[int, int]) -> int:
        i, j = key
        if not (0 <= i < len(self._ptr) - 1):
            raise KeyError(key)
        row = self._load(int(i))
        if j not in row:
            raise KeyError(key)
        return int(row[j])

    def __iter__(self) -> Iterator[tuple[int, int]]:
        return zip(self._u.tolist(), self._v.tolist())

    def __len__(self) -> int:
        return int(self._u.size)

    def arrays(self):
        return self._u, self._v, self._c


def sidecar_cooc_inputs(graph: dict, window_id: str) -> dict:
    """c_ij = EDGES.shared_patent_count, s_i = NODES.membership_count, N = ALL_UTILITY cohort patent_count."""
    import numpy as np

    receipt = read_receipt(graph)
    edges, edge_rec = read_edges(graph, receipt)
    nodes, node_rec = read_nodes(graph, receipt)
    pop = cohort_population(window_id, receipt)
    n = len(graph["node_ids"])
    counts = edges["shared_patent_count"].astype(np.int64)
    indptr, dst, _ = symmetric_csr(n, edges["u"], edges["v"])
    membership = nodes["membership_count"]
    lo = np.minimum(membership[edges["u"]], membership[edges["v"]]) if counts.size else counts
    checks = {
        "pair_support_matches_graph_adjacency": support_matches(graph, indptr, dst),
        "pair_count_ge_1": bool(np.all(counts >= 1)),
        "pair_count_le_min_marginal": bool(np.all(counts <= lo)),
        "marginal_ge_1": bool(np.all(membership >= 1)),
        "marginal_le_population": bool(np.all(membership <= pop["population_n"])),
        "receipt_qa_all_true": not receipt_qa_failures(receipt),
    }
    return {
        "window_id": window_id, "network_layer": graph_layer(graph), "population_n": pop["population_n"],
        "membership": tuple(int(x) for x in membership.tolist()),
        "pair_count": UpperPairCounts(n, edges["u"], edges["v"], counts),
        "incidence_path": None, "incidence_sha256": None, "population_source": pop["population_source"],
        "files": {"network_receipt": receipt_record(graph), "pair_counts": edge_rec, "marginals": node_rec,
                  "population": {"path": pop["population_source"]["path"], "sha256": COHORT_CSV_SHA256}},
        "checks": checks,
    }


def sidecar_cooc_failures(graph: dict, key: str) -> list[str]:
    inputs = graph.get(key)
    if inputs is None:
        return [f"DOMAIN_INPUT_NOT_AVAILABLE:shared_patent_count(EDGES.parquet)+membership_count(NODES.parquet)"
                f"+population_N(COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv):{graph_layer(graph)}"]
    failures = [f"DOMAIN_INPUT_CHECK_FAIL:{k}" for k, ok in sorted(inputs["checks"].items()) if not ok]
    if not isinstance(inputs.get("population_n"), int) or inputs["population_n"] < 1:
        failures.append("DOMAIN_INPUT_INVALID:population_n")
    if len(inputs["membership"]) != len(graph["node_ids"]):
        failures.append("DOMAIN_INPUT_INVALID:membership_alignment")
    if len(inputs["pair_count"]) != graph["edge_count"]:
        failures.append("DOMAIN_INPUT_PAIR_SUPPORT_MISMATCH")
    for role, rec in sorted(inputs["files"].items()):
        if sha256_file(rec["path"]) != rec["sha256"]:
            failures.append(f"DOMAIN_INPUT_SHA256_MISMATCH:{role}")
    return failures


def sidecar_pair_oracle(graph: dict, rows: list[dict], key: str, formula: Callable, tolerance: float = 1e-12) -> dict:
    """Independent re-read of the receipt-verified EDGES/NODES (numpy route), N re-read from the cohort CSV, direct
    van Eck & Waltman (2009) formula on every row.  Rows must be the EDGES list in (u, v) order."""
    import numpy as np

    inputs = graph[key]
    receipt = read_receipt(graph)
    edges, _ = read_edges(graph, receipt)
    nodes, _ = read_nodes(graph, receipt)
    population = cohort_population(inputs["window_id"], receipt)["population_n"]
    ids = graph["node_ids"]
    u, v, c = edges["u"].tolist(), edges["v"].tolist(), edges["shared_patent_count"].astype(np.int64).tolist()
    s = nodes["membership_count"].tolist()
    details: dict[str, Any] = {"population_n_independent": population, "pairs_reread": len(u),
                               "receipt_recount_check": (receipt.get("qa") or {}).get("recount_check")}
    status = "PASS"
    if population != inputs["population_n"]:
        status = "FAIL"
        details["population_mismatch"] = True
    if len(rows) != len(u):
        status = "FAIL"
        details["pair_support_mismatch"] = {"rows": len(rows), "edges": len(u)}
    max_err = max_pure = 0.0
    mismatches = 0
    for row, a, b, o in zip(rows, u, v, c):
        sa, sb = s[a], s[b]
        if (row["node_a"], row["node_b"]) != (ids[a], ids[b]) or (row["cooccurrence_count"], row["marginal_a"],
                                                                   row["marginal_b"], row["population_n"]) != (o, sa, sb, population):
            mismatches += 1
            continue
        if sa == 0 or sb == 0:
            mismatches += row["value"] is not None
            continue
        expected = formula(o, sa, sb, population)
        if row["value"] is None:
            max_err = math.inf
            continue
        diff = abs(float(row["value"]) - expected)
        max_pure = max(max_pure, diff)
        max_err = max(max_err, diff / max(1.0, abs(expected)))
    if mismatches:
        status = "FAIL"
        details["count_or_support_mismatches"] = mismatches
    if max_err > tolerance:
        status = "FAIL"
    details["max_pure_abs_error"] = max_pure
    return {"status": status, "checked_units": len(rows), "max_abs_error": max_err, "tolerance": tolerance,
            "method": "independent numpy re-read of receipt-verified EDGES.parquet/NODES.parquet (c_ij, s_i), N re-read "
                      "from the fingerprinted cohort CSV and cross-checked with the receipt, van Eck & Waltman 2009 "
                      "direct formula on all observed pairs (error relative to max(1,|expected|))",
            "details": details}


# --------------------------------------------------------------------------------------------------- id edge pairs

def edge_pairs_by_id(graph: dict):
    """Edge pairs as node-id pairs: P0 graphs carry them already; index pairs are mapped lazily."""
    pairs = graph["edge_pairs"]
    if not is_sidecar(graph) or not pairs or isinstance(pairs[0][0], str):
        return pairs
    ids = graph["node_ids"]
    return tuple((ids[a], ids[b]) for a, b in pairs)


# --------------------------------------------------------------------------------------------------- sparse reference

class SparseBurt:
    """Independent Burt / E&B20 reference: W (binary or valued) as scipy CSR, P = D^-1 W, indirect_i = P[i] @ P."""

    def __init__(self, adjacency: Sequence[Sequence[int]], weights: Sequence[Sequence[float]] | None = None) -> None:
        import numpy as np
        from scipy import sparse

        indptr, flat = adjacency_csr(adjacency)
        n = len(adjacency)
        data = np.ones(flat.size) if weights is None else np.fromiter(chain.from_iterable(weights), dtype=np.float64,
                                                                       count=flat.size)
        self.W = sparse.csr_matrix((data, flat, indptr), shape=(n, n))
        self.W.sort_indices()
        strength = np.asarray(self.W.sum(axis=1)).ravel()
        inv = np.zeros(n)
        np.divide(1.0, strength, out=inv, where=strength > 0)
        self.P = sparse.diags(inv).dot(self.W).tocsr()
        self.P.sort_indices()

    def ego(self, i: int) -> dict | None:
        import numpy as np

        lo, hi = self.P.indptr[i], self.P.indptr[i + 1]
        if lo == hi:
            return None
        alters = self.P.indices[lo:hi]
        direct = self.P.data[lo:hi]
        two = self.P[i].dot(self.P).toarray().ravel()
        indirect = two[alters]
        dyadic = (direct + indirect) ** 2
        return {"alters": alters, "direct": direct, "indirect": indirect, "dyadic": dyadic,
                "C_size": float(np.sum(direct * direct)), "C_density": float(2.0 * np.sum(direct * indirect)),
                "C_hierarchy": float(np.sum(indirect * indirect)), "total": float(np.sum(dyadic))}

    def ties_among_alters(self, i: int) -> int:
        lo, hi = self.W.indptr[i], self.W.indptr[i + 1]
        alters = self.W.indices[lo:hi]
        return int(self.W[alters][:, alters].nnz // 2)

    def degree(self, i: int) -> int:
        return int(self.W.indptr[i + 1] - self.W.indptr[i])


def native_local_cost(adjacency, degree, i) -> int:
    """Upper bound of python operations of the native dense E&B20 routine on ego i's exact local reduction."""
    k = degree[i]
    size = 2 * k + 1
    inner = k + sum(min(degree[j], k + 1) for j in adjacency[i])
    return inner * size


def egonet_cost(adjacency, degree, i) -> int:
    """Cost of building and evaluating the dense binary ego network of i (native redundancy/efficiency/inverse)."""
    k = degree[i]
    if k > EGONET_DENSE_MAX_DEGREE:
        return NATIVE_SIDECAR_COST_CAP + 1
    return k * k + sum(degree[j] for j in adjacency[i])


def native_local_eval(graph: dict, fn: Callable, weights=None, strength=None) -> Callable[[int], Any]:
    """fn applied to ego i's exact local reduction (binary graph -> valued stubs; valued graph -> valued stubs)."""
    import _burt_eb20_common as C

    adjacency, degree = graph["adjacency"], graph["degree"]

    def run(i: int):
        if weights is None:
            matrix, _ = C.native_local_valued_matrix(adjacency, degree, i)
        else:
            matrix = C.native_local_weighted_matrix(adjacency, weights, strength, i)
        return fn(matrix)

    return run


def choose_native(adjacency, degree, egos: Sequence[int], seed: int, *, cost=native_local_cost) -> list[int]:
    """Seeded, cost-capped subset of the oracle egos for the exact native local-reduction route."""
    rng = random.Random(seed + 7)
    pool = [i for i in egos if degree[i] > 0 and cost(adjacency, degree, i) <= NATIVE_SIDECAR_COST_CAP]
    rng.shuffle(pool)
    chosen, spent = [], 0
    for i in pool:
        c = cost(adjacency, degree, i)
        if len(chosen) >= NATIVE_SIDECAR_MAX_EGOS or spent + c > NATIVE_SIDECAR_TOTAL_BUDGET:
            continue
        chosen.append(i)
        spent += c
    return sorted(chosen)


def choose_nx(adjacency, degree, egos: Sequence[int]) -> list[int]:
    """Smallest two-hop egos with k <= 60 until the NetworkX edge budget is spent."""
    pool = sorted((sum(degree[j] for j in adjacency[i]) + degree[i], i) for i in egos
                  if 0 < degree[i] <= NX_SIDECAR_MAX_DEGREE)
    chosen, spent = [], 0
    for size, i in pool:
        if spent + size > NX_SIDECAR_EDGE_BUDGET:
            break
        chosen.append(i)
        spent += size
    return sorted(chosen)


def nx_reference_graph(adjacency, egos, weights=None):
    """Every edge incident to an ego or one of its alters (exact strengths for both), optionally weighted."""
    import networkx as nx

    keep = set()
    for i in egos:
        keep.add(i)
        keep.update(adjacency[i])
    G = nx.Graph()
    G.add_nodes_from(sorted(keep))
    for x in sorted(keep):
        if weights is None:
            G.add_edges_from((x, y) for y in adjacency[x])
        else:
            G.add_edges_from((x, y, {"weight": w}) for y, w in zip(adjacency[x], weights[x]))
    return G


def err(observed, expected) -> float:
    if observed is None and expected is None:
        return 0.0
    if observed is None or expected is None:
        return math.inf
    o, e = float(observed), float(expected)
    if math.isnan(o) and math.isnan(e):
        return 0.0
    return abs(o - e)


def node_oracle(graph: dict, rows: list[dict], *, sample_seed: int, tol: float, isolate_ok: Callable[[dict], bool],
                sparse_expect: Callable[[Any, int], dict], native_expect: Callable[[int], dict] | None = None,
                nx_expect: Callable[[Any, int], dict] | None = None, weights=None, method: str,
                native_cost=native_local_cost, native_all_up_to: int = 0,
                observed: Callable[[dict], dict] | None = None,
                row_check: Callable[[dict, int], bool] | None = None, extra_error: float = 0.0,
                extra_details: dict | None = None) -> dict:
    """Sidecar node-level oracle: sparse reference on every selected ego, native exact local reduction on a seeded
    cost-capped subset (plus every ego with degree <= native_all_up_to), NetworkX on a bounded subset.
    The P0 core_constraint parity check is skipped (sidecar graphs carry core_constraint None)."""
    import _burt_eb20_common as C

    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(0 if isolate_ok(by_index[i]) else 1 for i in isolates)
    view = observed or (lambda row: row)
    convention_bad = 0
    if row_check is not None:
        convention_bad = sum(0 if row_check(by_index[i], i) else 1 for i in egos)
    ref = SparseBurt(adjacency, weights)
    max_sparse = max_native = max_nx = 0.0
    for i in egos:
        obs = view(by_index[i])
        for key, value in sparse_expect(ref, i).items():
            max_sparse = max(max_sparse, err(obs[key], value))
    native_set: list[int] = []
    if native_expect is not None:
        native_set = sorted(set(choose_native(adjacency, degree, egos, sample_seed, cost=native_cost))
                            | {i for i in egos if 0 < degree[i] <= native_all_up_to})
        for i in native_set:
            obs = view(by_index[i])
            for key, value in native_expect(i).items():
                max_native = max(max_native, err(obs[key], value))
    nx_set: list[int] = []
    if nx_expect is not None:
        nx_set = choose_nx(adjacency, degree, egos)
        G = nx_reference_graph(adjacency, nx_set, weights) if nx_set else None
        for i in nx_set:
            obs = view(by_index[i])
            for key, value in nx_expect(G, i).items():
                max_nx = max(max_nx, err(obs[key], value))
    max_err = max(max_sparse, max_native, max_nx, extra_error)
    ok = max_err <= tol and isolate_bad == 0 and convention_bad == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, tol, method, {
        "selection": selection, "layer": graph_layer(graph), "sparse_checked": len(egos),
        "sparse_max_abs_error": max_sparse, "native_checked": len(native_set), "native_max_abs_error": max_native,
        "networkx_checked": len(nx_set), "networkx_max_abs_error": max_nx, "isolates_checked": len(isolates),
        "isolate_convention_failures": int(isolate_bad), "row_convention_failures": int(convention_bad),
        "extra_error": extra_error, **(extra_details or {}),
        "core_constraint_parity": "SKIPPED_CORE_CONSTRAINT_NONE" if graph.get("core_constraint") is None
        else "NOT_USED_ON_SIDECAR_LAYER"})


def dyad_oracle(graph: dict, rows: list[dict], value_key: str, *, sample_seed: int, tol: float,
                native_dyadic: Callable[[int], dict], weights=None, method: str,
                native_cost=native_local_cost) -> dict:
    """Sidecar oracle for ordered (ego, alter) rows: support + sparse c_ij on all selected egos, native dyadic
    matrix on a cost-capped subset, nx.local_constraint on a bounded subset."""
    import _burt_eb20_common as C
    import networkx as nx

    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    position = {node: i for i, node in enumerate(ids)}
    by_ego: dict[int, dict] = {}
    structure_bad = 0
    for row in rows:
        if row["ego_id"] not in position:
            raise ValueError(f"ORACLE_ROW_UNKNOWN_NODE:{row['ego_id']}")
        alters = by_ego.setdefault(position[row["ego_id"]], {})
        structure_bad += row["alter_id"] in alters
        alters[row["alter_id"]] = row
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_ego), sample_seed)
    isolate_bad = sum(1 for i in isolates if list(by_ego[i]) != [None] or by_ego[i][None][value_key] is not None
                      or not by_ego[i][None]["undefined_reason"])
    if len(by_ego) != len(ids):
        structure_bad += 1
    ref = SparseBurt(adjacency, weights)
    max_sparse = max_native = max_nx = 0.0
    units = 0
    good = []
    for i in egos:
        observed = by_ego[i]
        if set(observed) != {ids[j] for j in adjacency[i]}:
            structure_bad += 1
            continue
        good.append(i)
        units += len(observed)
        e = ref.ego(i)
        for j, c in zip(e["alters"].tolist(), e["dyadic"].tolist()):
            max_sparse = max(max_sparse, err(observed[ids[j]][value_key], c))
    native_set = choose_native(adjacency, degree, good, sample_seed, cost=native_cost)
    for i in native_set:
        for j, value in native_dyadic(i).items():
            max_native = max(max_native, err(by_ego[i][ids[j]][value_key], value))
    nx_set = choose_nx(adjacency, degree, good)
    if nx_set:
        G = nx_reference_graph(adjacency, nx_set, weights)
        for i in nx_set:
            for j in adjacency[i]:
                max_nx = max(max_nx, err(by_ego[i][ids[j]][value_key], nx.local_constraint(G, i, j)))
    max_err = max(max_sparse, max_native, max_nx)
    ok = max_err <= tol and isolate_bad == 0 and structure_bad == 0
    return C.oracle_result(ok, units + len(isolates), max_err, tol, method, {
        "selection": selection, "layer": graph_layer(graph), "egos_checked": len(good), "sparse_max_abs_error": max_sparse,
        "native_egos_checked": len(native_set), "native_max_abs_error": max_native,
        "networkx_egos_checked": len(nx_set), "networkx_max_abs_error": max_nx, "isolates_checked": len(isolates),
        "isolate_convention_failures": int(isolate_bad), "dyad_support_failures": int(structure_bad)})


def weights_reread_error(graph: dict, payload: dict) -> float:
    """Oracle-only: independent numpy re-read of the receipt-verified EDGES column vs the attached weights."""
    import numpy as np

    receipt = read_receipt(graph)
    column = "fractional_weight" if payload["kind"] == "fractional_tie_weights" else "shared_patent_count"
    edges, _ = read_edges(graph, receipt, (column,) if column == "shared_patent_count" else ("shared_patent_count", column))
    n = len(graph["node_ids"])
    indptr, dst, (vals,) = symmetric_csr(n, edges["u"], edges["v"], edges[column].astype(np.float64))
    a_ptr, a_flat = adjacency_csr(graph["adjacency"])
    attached = np.fromiter(chain.from_iterable(payload["weights"]), dtype=np.float64, count=int(a_ptr[-1]))
    if not (np.array_equal(a_ptr, indptr) and np.array_equal(a_flat, dst)) or attached.size != vals.size:
        return math.inf
    return float(np.max(np.abs(attached - vals) / np.maximum(1.0, np.abs(vals)))) if vals.size else 0.0


# --------------------------------------------------------------------------------------------------- binary stubs

def native_binary_stub_matrix(adjacency, degree, i):
    """Exact BINARY local reduction of ego i for natives that only accept 0/1 input (constraint_binary).

    Nodes: ego i, its alters N(i) (with every tie among them), and one leaf stub per tie of an alter that leaves
    {i} | N(i).  Every alter keeps its full-graph degree, so p_iq = 1/k_i and p_qj = 1/k_q are exact and row 0 of
    the native result is ego i's full-graph value.  Returns (float64 0/1 matrix, local node list)."""
    import numpy as np

    local = [i, *adjacency[i]]
    pos = {v: t for t, v in enumerate(local)}
    outside = [(pos[q], degree[q] - sum(1 for x in adjacency[q] if x in pos)) for q in adjacency[i]]
    size = len(local) + sum(o for _, o in outside)
    A = np.zeros((size, size), dtype=np.float64)
    for v in local:
        for x in adjacency[v]:
            if x in pos:
                A[pos[v], pos[x]] = 1.0
    nxt = len(local)
    for row, count in outside:
        for _ in range(count):
            A[row, nxt] = A[nxt, row] = 1.0
            nxt += 1
    return A, local


def binary_stub_cost(adjacency, degree, i) -> int:
    """Python-op bound of the native dense routine on the binary stub reduction (size^2 + E&B20 inner loops)."""
    k = degree[i]
    size = 1 + k + sum(degree[q] for q in adjacency[i])
    return 3 * (size * size + native_local_cost(adjacency, degree, i))


# --------------------------------------------------------------------------------------------------- resources

# calibrated 2026-12-08 on a heavy-tailed 600k-edge graph (max degree 33,691) and the CPC subgroup 2016 degree vector
SEC_PER_ALTER_DEGREE = 6.0e-8          # ego_dyads / ties_among_alters inner loop (binary)
SEC_PER_ALTER_DEGREE_WEIGHTED = 1.1e-7
SEC_PER_DYAD = 1.0e-6
SEC_PER_NODE = 4.0e-6
SEC_PER_OUTPUT_ROW = 8.0e-6            # validate + canonical JSON + merge read-back + parquet
SEC_PER_PAIR_NATIVE = 3.0e-6           # native van Eck call
BYTES_GRAPH_PER_EDGE = 260             # adjacency tuples (both directions) + edge_pairs
BYTES_GRAPH_PER_NODE = 250
BYTES_BASE = 300_000_000
ROW_PROFILE = {
    # in-memory dict bytes, canonical JSONL bytes, gz bytes, parquet bytes per output row
    "node": (420, 160, 35, 35),
    "pair": (470, 235, 55, 55),
    "dyad": (470, 215, 45, 50),
    "edge_list": (300, 90, 30, 40),
}


def degree_stats(graph: dict) -> dict:
    import numpy as np

    d = np.asarray(graph["degree"], dtype=np.int64)
    m = int(graph.get("edge_count", int(d.sum()) // 2))
    return {"n": int(d.size), "m": m, "sum_k2": int((d * d).sum()), "max_degree": int(d.max()) if d.size else 0,
            "isolates": int((d == 0).sum()), "d": d}


def oracle_seconds_burt(graph: dict, sample_seed: int, stats: dict, native_share: float = 1.0) -> tuple[float, int]:
    """Sidecar Burt oracle: sparse reference build + per-ego products + native subset + NetworkX budget."""
    import _burt_eb20_common as C

    egos, _, _ = C.select_oracle_egos(graph, range(stats["n"]), sample_seed)
    d = stats["d"]
    adjacency = graph.get("adjacency")
    if adjacency is not None:
        alter_work = sum(int(d[list(adjacency[i])].sum()) for i in egos)
    else:  # degree-only graph (estimate tables): size-biased mean alter degree
        mean_alter = stats["sum_k2"] / max(1, 2 * stats["m"])
        alter_work = int(sum(int(d[i]) for i in egos) * mean_alter)
    seconds = 4.0e-7 * 2 * stats["m"] + 2.0e-4 * len(egos) + 3.0e-8 * alter_work
    # calibrated 2026-12-09 on CPC_subclass_projection year_2016 (665 nodes, 42,309 edges, max degree 620):
    # native dense routines ~3.4e-7 s per cost unit (binary-stub costs carry a x3 factor), nx.constraint ~5.5e-5 s
    # per two-hop edge of the NetworkX reference graph
    native_ops = min(NATIVE_SIDECAR_TOTAL_BUDGET, NATIVE_SIDECAR_MAX_EGOS * 4 * (1 + stats["max_degree"]) ** 2)
    seconds += native_share * 3.4e-7 * native_ops + 5.5e-5 * min(NX_SIDECAR_EDGE_BUDGET, 2 * stats["m"] + stats["n"])
    return seconds, int(alter_work)


def estimate(graph: dict, *, compute: str, rows: float, row_kind: str = "node", weighted: bool = False,
             cooc: bool = False, oracle: str = "burt", extra_rss_per_edge: float = 0.0,
             sample_seed: int = 20261208) -> dict:
    """Realistic preflight for one cell on any one-mode layer: compute + domain check + row handling + oracle.

    compute: 'burt' (sum_j k_j over alters, i.e. sum k^2), 'egonet' (ties among alters, sum k^2), 'scalar', 'pair'
    (one native call per edge), 'tarjan'.  Returns work_units, est_seconds, est_peak_rss_bytes, est_output_bytes."""
    stats = degree_stats(graph)
    n, m, s2 = stats["n"], stats["m"], stats["sum_k2"]
    per = SEC_PER_ALTER_DEGREE_WEIGHTED if weighted else SEC_PER_ALTER_DEGREE
    if compute in ("burt", "egonet"):
        work = s2 + 2 * m + n
        seconds = per * s2 + SEC_PER_DYAD * 2 * m + SEC_PER_NODE * n
    elif compute == "pair":
        work = m + n
        seconds = (SEC_PER_PAIR_NATIVE + 2.0e-6) * m + SEC_PER_NODE * n
    elif compute == "tarjan":
        work = n + 2 * m
        seconds = 2.5e-6 * (n + m) + 9.0e-6 * m + 1.5e-6 * m  # native DFS + nx bridges/articulation + nx build
    else:
        work = n
        seconds = SEC_PER_NODE * n
    seconds += 8.0e-7 * 2 * m + 1.0                                  # domain_check walk of adjacency
    if weighted or cooc:
        seconds += 1.5e-6 * 2 * m                                    # parquet read, sha256, alignment, tuples
    dict_b, jsonl_b, gz_b, pq_b = ROW_PROFILE[row_kind]
    seconds += SEC_PER_OUTPUT_ROW * rows
    oracle_work = 0
    if oracle == "burt":
        extra, oracle_work = oracle_seconds_burt(graph, sample_seed, stats)
        seconds += extra
    elif oracle == "pair":
        seconds += 2.5e-6 * m
    elif oracle == "egonet":
        extra, oracle_work = oracle_seconds_burt(graph, sample_seed, stats, native_share=0.05)
        seconds += extra
    rss = BYTES_BASE + BYTES_GRAPH_PER_EDGE * m + BYTES_GRAPH_PER_NODE * n
    rss += rows * (dict_b + 2 * jsonl_b)                             # merged rows + JSONL bytes held by the harness
    if weighted:
        rss += 110 * m
    if cooc:
        rss += 60 * m
    if oracle in ("burt", "egonet"):
        rss += 70 * m + 8 * (2 * EGONET_DENSE_MAX_DEGREE + 1) ** 2 + 1100 * NX_SIDECAR_EDGE_BUDGET
    rss += int(extra_rss_per_edge * m)
    output_bytes = int(rows * (jsonl_b + 2 * (gz_b + pq_b)))       # attempt checkpoints + results + accepted copy
    return {"work_units": int(work + oracle_work), "est_seconds": float(round(seconds, 3)),
            "est_peak_rss_bytes": int(rss), "est_output_bytes": output_bytes,
            "model": {"n": n, "m": m, "sum_k2": s2, "max_degree": stats["max_degree"], "rows": int(rows),
                      "compute": compute, "oracle": oracle, "weighted": weighted, "cooc": cooc}}


def output_bytes(rows: float, row_kind: str = "node") -> int:
    _, jsonl_b, gz_b, pq_b = ROW_PROFILE[row_kind]
    return int(rows * (jsonl_b + 2 * (gz_b + pq_b)))
