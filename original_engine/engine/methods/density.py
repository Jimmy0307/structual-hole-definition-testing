"""Plugin: density = EGO DENSITY (descriptive CONTROL variable; researcher decision R2-Q1, 2026-12-09).

Definition: ego density of v = density of the subgraph induced by v's alters (ego excluded):
    density(v) = |E(N(v))| / C(d(v), 2) = 2 t_v / (d(v) (d(v) - 1)),
the graph density L / C(g, 2) of Latapy et al. (2008) PDF p. 2 applied to the neighbourhood N(v).  On simple
undirected binary graphs this is the same number as the local clustering coefficient (Latapy PDF p. 2-3: cc(v) "is
nothing but the density of the neighbourhood of v"); R2-Q1(2) keeps it as a SEPARATE registry field with REQUIRED
parity (the oracle checks NetworkX nx.density(alter subgraph) == nx.clustering), never a second construct.
d(v) < 2: the denominator C(d, 2) = 0 -> density None with undefined_reason (R2-Q1(3)); never 0.
Applies to: one-mode undirected binary projections (assignee_projection, CPC_subclass_projection, CPC_group_projection).
Not declared: incidence layers (alters are patents, which are never adjacent: the formula degenerates; R2-Q1(6)).
Analysis role: CONTROL VARIABLE (R2-Q1(8)).  Native: metrics_v2.score closure = t/comb(k, 2) if k > 1 else None.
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

METHOD_ID = "density"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
LAYERS = (D.ASSIGNEE, *D.CPC_ONE_MODE)
DOMAIN = D.one_mode_domain(LAYERS)
PARAMETERS = {
    "formula_version": "EGO_DENSITY_ALTERS_ONLY_T_OVER_C_K_2",
    "ego_included_in_ego_network": False,
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "degree_lt_2_semantics": "undefined_null_denominator_zero",
    "parity_field": "clustering_closure.clustering_local (required equal on simple undirected binary graphs)",
    "analysis_role": D.CONTROL_ROLE,
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Latapy et al. (2008) PDF p. 2 (density 2m/(n(n-1))) and p. 2-3 (cc(v) = density of N(v)); "
                   "Wasserman & Faust (1994) named anchor, no local copy",
    definition="density(v) = t_v / C(d_v, 2), t_v = ties among alters, ego excluded; d_v < 2 -> undefined (None)",
    applies_to="one_mode_undirected_binary projections only; incidence layers NOT declared (degenerate, R2-Q1(6))",
    native_function="metrics_v2.score(g, i)['closure']", binding="EXACT_PORT:_p4_descbetw_common.descriptive_values",
    notes="Mathematically equal to clustering_closure.clustering_local (R2-Q1(2) parity); not an independent construct.")
OUTPUT_COLUMNS = ["node_id", "degree", "ties_among_alters", "alter_pairs", "ego_density", "undefined_reason"]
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
        rows.append({"node_id": ids[i], "degree": v["k"], "ties_among_alters": v["t"], "alter_pairs": v["pairs"],
                     "ego_density": v["ratio"], "undefined_reason": None if v["k"] > 1 else D.K_LT2_REASON})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _check(row: dict, ref: dict, nxref) -> float:
    err = max(D.exact_err(row["degree"], ref["k"]), D.exact_err(row["ties_among_alters"], ref["t"]),
              D.exact_err(row["alter_pairs"], ref["pairs"]), D.exact_err(row["ego_density"], ref["ratio"]))
    if nxref is not None:
        err = max(err, D.exact_err(row["ego_density"], nxref["alter_density_nx"]))
    reason_ok = (row["undefined_reason"] is None) == (ref["k"] > 1)
    return err if reason_ok else float("inf")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return D.descriptive_oracle(
        graph, rows, sample_seed=sample_seed, check_row=_check,
        isolate_ok=lambda r: r["ego_density"] is None and r["undefined_reason"] == D.K_LT2_REASON,
        native_extract=lambda s: {"closure": s["closure"]}, native_observed=lambda r: {"closure": r["ego_density"]},
        parity_name="density_clustering",
        method="scipy sparse t = nnz(A[N,N])/2 + NetworkX nx.density(alter subgraph) with required parity to "
               "nx.clustering + exact metrics_v2.score closure parity")


def estimate_work(graph: dict) -> dict:
    return D.estimate_descriptive(graph, METHOD_ID)
