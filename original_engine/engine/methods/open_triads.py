"""Plugin: open_triads = EGO-CENTRED OPEN WEDGES (descriptive CONTROL variable; researcher decision R2-Q1(5)).

Definition (R2-Q1(5), verbatim intent): the number of unconnected neighbour pairs of ego v,
    open_triads(v) = C(d_v, 2) - t_v,   t_v = |E(N(v))| (ties among alters).
Not a triad census quantity and not mixed with other triad definitions.  d_v < 2: there are no neighbour pairs, so
the count is 0 (an empty count, a real zero; not undefined).  Numerically equal to BCON26 P on one-mode layers, but no
cross-method substitution is made: this is a separate control-variable registry field.
Applies to: one-mode undirected binary projections (CPC_subclass_projection, CPC_group_projection; assignee rows are
REUSE_ACCEPTED).  Incidence layers NOT declared (alters = patents are never adjacent, the count degenerates to
C(d, 2); R2-Q1(6) requires a separately verified bipartite formula).  Analysis role: CONTROL VARIABLE.
Native: metrics_v2.score P = comb(k, 2) - t (exact port, k = 0 -> 0).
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

METHOD_ID = "open_triads"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
LAYERS = D.CPC_ONE_MODE
DOMAIN = D.one_mode_domain(LAYERS)
PARAMETERS = {
    "formula_version": "EGO_CENTRED_OPEN_WEDGES_C_K_2_MINUS_T",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "degree_lt_2_semantics": "count_zero_no_neighbour_pairs",
    "analysis_role": D.CONTROL_ROLE,
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Researcher decision R2-Q1(5) (definition); Latapy et al. (2008) PDF p. 2 (E_N(v), C(d,2) pairs); "
                   "Wasserman & Faust (1994) named anchor, no local copy",
    definition="open_triads(v) = C(d_v, 2) - t_v (unconnected alter pairs); d_v < 2 -> 0",
    applies_to="one_mode_undirected_binary projections only; incidence layers NOT declared (R2-Q1(6))",
    native_function="metrics_v2.score(g, i)['P'] (same count)", binding="EXACT_PORT:_p4_descbetw_common.descriptive_values",
    notes="Equal in value to BCON26 P on one-mode layers; kept as a separate control field, no substitution.")
OUTPUT_COLUMNS = ["node_id", "degree", "ties_among_alters", "open_triads"]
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
        rows.append({"node_id": ids[i], "degree": v["k"], "ties_among_alters": v["t"], "open_triads": v["open"]})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _check(row: dict, ref: dict, nxref) -> float:
    err = max(D.exact_err(row["degree"], ref["k"]), D.exact_err(row["ties_among_alters"], ref["t"]),
              D.exact_err(row["open_triads"], ref["open"]))
    if nxref is not None:
        err = max(err, D.exact_err(row["open_triads"], nxref["open_wedges"]))
    return err


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return D.descriptive_oracle(
        graph, rows, sample_seed=sample_seed, check_row=_check,
        isolate_ok=lambda r: r["open_triads"] == 0 and r["ties_among_alters"] == 0,
        native_extract=lambda s: {"P": s["P"]}, native_observed=lambda r: {"P": r["open_triads"]},
        parity_name="density_clustering",
        method="scipy sparse P = C(k,2) - nnz(A[N,N])/2 + NetworkX alter-subgraph edge count + exact metrics_v2.score "
               "P parity")


def estimate_work(graph: dict) -> dict:
    return D.estimate_descriptive(graph, METHOD_ID)
