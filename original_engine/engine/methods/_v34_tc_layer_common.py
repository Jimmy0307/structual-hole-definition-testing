"""V3.4 CANDIDATE helper (NOT a plugin): layer-aware tie_concentration_effect (R12-B5-T).

Formula unchanged (EB20 Sec. 2 Eq. (2) first term, p. 51; S\\methods\\_tie_concentration_common.py):
    H_i = sum_{j in N(i)} (w_ij / s_i)^2 ,  s_i = sum_x w_ix ,  isolates -> None (ISOLATE_UNDEFINED).
Assignee layer: the existing hash-verified loaders (_burt_eb20_common.load_tie_counts / load_fractional_weights) and
the existing oracle (_tie_concentration_common.oracle) -- byte-for-byte the P3 code path.
CPC sidecar layers: weights through _layer_sidecar_p3.sidecar_weight_payload (receipt + EDGES/NODES sha256 verified;
'tie_counts' = pinned EDGES.shared_patent_count; 'fractional_tie_weights' only from a network receipt that froze
semantic_contract.fractional_rule, i.e. the R12-B3 variant directory).  Sidecar oracle (every ego, not a sample):
  (1) independent re-read of EDGES with pyarrow + numpy bincount of w and w^2 per node -> H = sum w^2 / s^2;
  (2) native tie_concentration_effect on the exact ego-star reduction for egos with degree <= NATIVE_STAR_MAX;
  (3) closed form 1/k + k Var_pop(p) (Johnson & Sasson 2026, O_j = 1) on every ego.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_S_METHODS = r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208\methods"
if not (_HERE / "_burt_eb20_common.py").is_file() and _S_METHODS not in sys.path:
    sys.path.append(_S_METHODS)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _tie_concentration_common as T  # noqa: E402

NATIVE_STAR_MAX = 1500
CPC_LAYERS = ("CPC_subclass_projection", "CPC_group_projection")


def attach(graph: dict, window_id: str, kind: str) -> dict:
    if L.is_sidecar(graph):
        try:
            payload = L.sidecar_weight_payload(graph, window_id, kind)
        except ValueError as exc:
            if "fractional_rule_not_frozen" in str(exc):
                return dict(graph)
            raise
        return C.attach_weights(graph, payload)
    loader = C.load_tie_counts if kind == "tie_counts" else C.load_fractional_weights
    try:
        payload = loader(graph, window_id)
    except KeyError:
        return dict(graph)
    return C.attach_weights(graph, payload)


def failures(graph: dict, domain: dict, kind: str, what: str) -> list[str]:
    fails = L.layer_failures(graph, domain) or C.binary_graph_failures(graph, T.NATIVE_MODULES)
    if fails:
        return fails
    if L.is_sidecar(graph) and kind == "fractional_tie_weights":
        fails = L.fractional_rule_failures(graph)
        if fails:
            return fails
    return C.weighted_failures(graph, kind, what)


def sidecar_oracle(graph: dict, rows: list[dict], kind: str) -> dict:
    import numpy as np
    import pyarrow.parquet as pq

    native = C.load_native("native_eb20_constraint_decomposition")
    payload = graph[C.DOMAIN_INPUTS_KEY][kind]
    weights, strength, degree = payload["weights"], payload["strength"], graph["degree"]
    column = "fractional_weight" if kind == "fractional_tie_weights" else "shared_patent_count"
    edges = pq.read_table(Path(graph["network_dir"]) / "EDGES.parquet", columns=["u", "v", column])
    u, v = edges["u"].to_numpy().astype(np.int64), edges["v"].to_numpy().astype(np.int64)
    w = edges[column].to_numpy().astype(np.float64)
    n = len(graph["node_ids"])
    s = np.bincount(u, weights=w, minlength=n) + np.bincount(v, weights=w, minlength=n)
    s2 = np.bincount(u, weights=w * w, minlength=n) + np.bincount(v, weights=w * w, minlength=n)
    ref = np.divide(s2, s * s, out=np.full(n, np.nan), where=s > 0)
    by_index = C.index_rows(graph, rows, "node_id")
    reread = L.weights_reread_error(graph, payload)
    max_ref = max_native = max_identity = 0.0
    n_native = bad = 0
    for i, row in by_index.items():
        obs = row["tie_concentration"]
        if degree[i] == 0:
            bad += obs is not None or row["undefined_reason"] != "ISOLATE_UNDEFINED"
            continue
        max_ref = max(max_ref, abs(obs - float(ref[i])))
        p = np.asarray(weights[i], dtype=np.float64) / strength[i]
        max_identity = max(max_identity, abs(obs - (1.0 / degree[i] + degree[i] * float(np.var(p)))))
        if degree[i] <= NATIVE_STAR_MAX:
            max_native = max(max_native, C.abs_err(obs, float(native.tie_concentration_effect(T._native_star(weights[i]))[0])))
            n_native += 1
    max_err = max(max_ref, max_native, max_identity, reread)
    ok = max_err <= T.TOLERANCE and bad == 0 and len(by_index) == n
    return C.oracle_result(ok, len(by_index), max_err, T.TOLERANCE,
                           "independent pyarrow/numpy re-read of EDGES (sum w^2 / s^2) on every node + native "
                           "tie_concentration_effect on exact ego-star (deg <= %d) + 1/k + k Var(p) identity" % NATIVE_STAR_MAX,
                           {"edges_column": column, "reference_max_abs_error": max_ref, "native_checked": n_native,
                            "native_max_abs_error": max_native, "identity_max_abs_error": max_identity,
                            "weights_reread_max_rel_error": reread, "isolate_convention_failures": int(bad),
                            "coverage": "ALL_ROWS" if len(by_index) == n else f"{len(by_index)}_OF_{n}"})


def oracle(graph: dict, rows: list[dict], kind: str, sample_seed: int) -> dict:
    if L.is_sidecar(graph):
        return sidecar_oracle(graph, rows, kind)
    return T.oracle(graph, rows, kind, sample_seed)


def estimate(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=len(graph["degree"]), weighted=True)
    return T.estimate(graph)


def herfindahl(weights_i, s_i: float) -> float:
    return math.fsum((w / s_i) ** 2 for w in weights_i)
