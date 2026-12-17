"""Plugin: degree (descriptive CONTROL variable; researcher decision R2-Q1, 2026-12-09).

Definition: d(v) = |N(v)|, the number of distinct neighbours of v in the simple undirected binary one-mode projection
(Latapy, Magnien & Del Vecchio 2008, Social Networks 30, Sec. I, PDF p. 2: "d(v) = |N(v)|").  Isolates: d = 0 (a
real zero, never undefined).  Applies to: one-mode undirected binary projections only (CPC_subclass_projection,
CPC_group_projection).  The incidence layers (degree = number of patents, Latapy PDF pp. 8-9) need a two_mode plugin
domain that the harness cannot combine with a one-mode domain under one method id (see
p4_impl/descbetw/CONFIG_OR_HARNESS_CHANGE_PROPOSAL.json); assignee_projection rows are REUSE_ACCEPTED already.
Analysis role: CONTROL VARIABLE, not a structural-hole measure (R2-Q1(8)); hash-bound in PARAMETERS.
Native: metrics_v2.score base degree = k = len(g[i]) (exact port); oracle: scipy sparse row length + NetworkX degree
+ exact metrics_v2.score parity on a seeded subset.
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

METHOD_ID = "degree"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
LAYERS = D.CPC_ONE_MODE
DOMAIN = D.one_mode_domain(LAYERS)
PARAMETERS = {
    "formula_version": "DEGREE_DISTINCT_NEIGHBOURS_LATAPY08_P2",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "isolate_semantics": "zero_real_count",
    "analysis_role": D.CONTROL_ROLE,
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Latapy, Magnien & Del Vecchio (2008) Social Networks 30:31-48, Sec. I 'Classical notions', PDF p. 2; "
                   "Wasserman & Faust (1994) descriptive anchor named by the lane brief (no local copy found)",
    definition="d(v) = |N(v)| (distinct neighbours); isolates 0",
    applies_to="one_mode_undirected_binary projections; NOT directed, NOT weighted (strength is separate), NOT two-mode",
    native_function="metrics_v2.score(g, i)['degree']", binding="EXACT_PORT:_p4_descbetw_common.port_degree",
    notes="Incidence-layer degree blocked by the harness single-graph-type domain (proposal filed).")
OUTPUT_COLUMNS = ["node_id", "degree"]
TOLERANCE = 0.0


def domain_check(graph: dict) -> list[str]:
    return D.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    D.load_native("metrics_v2")
    g = K.set_graph(graph)
    ids = graph["node_ids"]
    return [{"node_id": ids[i], "degree": D.port_degree(g, i)} for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _check(row: dict, ref: dict, nxref) -> float:
    return D.exact_err(row["degree"], ref["k"])


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return D.descriptive_oracle(
        graph, rows, sample_seed=sample_seed, check_row=_check, isolate_ok=lambda r: r["degree"] == 0,
        native_extract=lambda s: {"degree": s["degree"]}, native_observed=lambda r: {"degree": r["degree"]},
        parity_name="density_clustering",
        method="scipy sparse row length + NetworkX closed-neighbourhood degree + exact metrics_v2.score parity")


def estimate_work(graph: dict) -> dict:
    return D.estimate_descriptive(graph, METHOD_ID, with_t=False)
