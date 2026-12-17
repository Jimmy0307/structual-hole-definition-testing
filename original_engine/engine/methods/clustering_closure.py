"""Plugin: clustering_closure = LOCAL CLUSTERING COEFFICIENT (descriptive CONTROL variable; decision R2-Q1).

Definition: cc(v) = 2 |E_N(v)| / (d(v) (d(v) - 1)) = t_v / C(d_v, 2), E_N(v) = links among v's neighbours
(Latapy, Magnien & Del Vecchio 2008, PDF p. 2, cc(v); "nothing but the density of the neighbourhood of v", p. 2-3).
d(v) < 2: undefined -> clustering_local None + undefined_reason; the NetworkX convention (0 for d < 2) is recorded ONLY
in the separate column clustering_networkx_convention (R2-Q1(3): null and real zero never mixed).
R2-Q1(2): equal to density.ego_density on simple undirected binary graphs (required parity, not a second construct).
Applies to: one-mode undirected binary projections (CPC_subclass_projection, CPC_group_projection; assignee rows are
REUSE_ACCEPTED).  Incidence layers NOT declared (bipartite graphs have no triangles; Latapy's bipartite cc variants
and Opsahl two-mode closure are different methods; R2-Q1(6)).  Analysis role: CONTROL VARIABLE.
Native: metrics_v2.score closure = t/comb(k, 2) if k > 1 else None (exact port); oracle adds nx.clustering.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_c1b_common as K  # noqa: E402
import _p4_descbetw_common as D  # noqa: E402

METHOD_ID = "clustering_closure"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
LAYERS = D.CPC_ONE_MODE
DOMAIN = D.one_mode_domain(LAYERS)
PARAMETERS = {
    "formula_version": "LOCAL_CLUSTERING_LATAPY08_CC_BULLET_T_OVER_C_K_2",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "degree_lt_2_semantics": "undefined_null; networkx_convention_zero_in_separate_column",
    "parity_field": "density.ego_density (required equal on simple undirected binary graphs)",
    "analysis_role": D.CONTROL_ROLE,
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Latapy et al. (2008) Sec. I, PDF p. 2 (cc(v)), p. 2-3 (local density); Wasserman & Faust (1994) "
                   "named anchor, no local copy; NetworkX clustering convention (0 for d < 2) recorded separately",
    definition="cc(v) = t_v / C(d_v, 2); d_v < 2 -> None (clustering_local) and 0.0 (clustering_networkx_convention)",
    applies_to="one_mode_undirected_binary projections only; incidence layers NOT declared (R2-Q1(6))",
    native_function="metrics_v2.score(g, i)['closure']", binding="EXACT_PORT:_p4_descbetw_common.descriptive_values",
    notes="Global transitivity is NOT computed (different quantity).")
OUTPUT_COLUMNS = ["node_id", "degree", "ties_among_alters", "clustering_local", "clustering_networkx_convention",
                  "undefined_reason"]
TOLERANCE = 0.0


def domain_check(graph: dict) -> list[str]:
    return D.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    D.load_native("metrics_v2")
    g = K.set_graph(graph)
    ids = graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        v = D.descriptive_values(g, i)
        defined = v["k"] > 1
        rows.append({"node_id": ids[i], "degree": v["k"], "ties_among_alters": v["t"], "clustering_local": v["ratio"],
                     "clustering_networkx_convention": v["ratio"] if defined else 0.0,
                     "undefined_reason": None if defined else D.K_LT2_REASON})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _check(row: dict, ref: dict, nxref) -> float:
    err = max(D.exact_err(row["degree"], ref["k"]), D.exact_err(row["ties_among_alters"], ref["t"]),
              D.exact_err(row["clustering_local"], ref["ratio"]),
              D.exact_err(row["clustering_networkx_convention"], ref["ratio"] if ref["k"] > 1 else 0.0))
    if nxref is not None:
        err = max(err, D.exact_err(row["clustering_networkx_convention"], nxref["clustering_nx"]),
                  D.exact_err(row["clustering_local"], nxref["alter_density_nx"]))
    reason_ok = (row["undefined_reason"] is None) == (ref["k"] > 1)
    return err if reason_ok else float("inf")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return D.descriptive_oracle(
        graph, rows, sample_seed=sample_seed, check_row=_check,
        isolate_ok=lambda r: (r["clustering_local"] is None and r["clustering_networkx_convention"] == 0.0
                              and r["undefined_reason"] == D.K_LT2_REASON),
        native_extract=lambda s: {"closure": s["closure"]},
        native_observed=lambda r: {"closure": r["clustering_local"]}, parity_name="density_clustering",
        method="scipy sparse t = nnz(A[N,N])/2 + NetworkX nx.clustering (and nx.density of the alter subgraph, "
               "required parity) + exact metrics_v2.score closure parity")


def estimate_work(graph: dict) -> dict:
    return D.estimate_descriptive(graph, METHOD_ID)
