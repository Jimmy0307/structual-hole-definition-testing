"""Plugin: Q (Borgatti & Everett 2026, "Beyond Constraint", Sec. 5; PDF p. 17): "Let Q be the mean of 1/c_ij over all
brokered pairs in the ego network", c_ij = number of common neighbours of i and j in the WHOLE network (ego included,
PDF p. 16).  Q_i = PQ_i / P_i.

Undefined exactly where the source makes it undefined: P = 0 (no brokered pair; BCON26 Table 1 row k=7 prints
"undefined"; metrics_v2 returns Q = None) -> Q = None, undefined_reason P_ZERO_NO_BROKERED_PAIRS (this covers
isolates, k = 1 and complete ego networks alike).
Layers: CPC_subclass_projection, CPC_group_projection (binary undirected loopless).
Native: revision_20261203/metrics_v2.py::score(g, i)['Q'] (sha256 a427f96c...); compute_chunk executes the exact port
_p4_c1b_common.port_Q (P statements + PQ loop + `pq/P if P else None`).
Oracle: independent scipy common-neighbour counts (A[N] A[N]^T) over non-adjacent alter pairs on the selected egos +
exact metrics_v2.score parity on a seeded subset.  Eligibility only through the P4 candidate addendum after audit.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_c1b_common as K  # noqa: E402
import _p4_c1b_estimate as E  # noqa: E402

METHOD_ID = "Q"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
DOMAIN = K.one_mode_domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
UNDEFINED_P_ZERO = "P_ZERO_NO_BROKERED_PAIRS"
PARAMETERS = {
    "formula_version": "BORGATTI_EVERETT_2026_SEC5_Q_MEAN_INVERSE_WHOLE_NETWORK_COMMON_NEIGHBOURS",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "c_ij": "whole_network_common_neighbours_ego_included",
    "p_zero_semantics": "undefined_null_per_source_table1",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BCON26_P_Q_PQ",
    "Sec. 5 'Opportunity volume and brokerage exclusivity' (PDF pp. 16-17); Table 1 (PDF p. 30, k=7 'undefined')",
    K.BCON26_PDF, "metrics_v2.score(g, i)['Q']", "EXACT_PORT:_p4_c1b_common.port_Q",
    "Binary CPC projections only.  Q = None only at P = 0, as printed by the source.")
OUTPUT_COLUMNS = ["node_id", "degree", "Q", "undefined_reason"]
TOLERANCE = K.TOL_REL_SUM


def domain_check(graph: dict) -> list[str]:
    return K.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    K.load_native("metrics_v2")
    g = K.set_graph(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        q = K.port_Q(g, i)
        rows.append({"node_id": ids[i], "degree": degree[i], "Q": q,
                     "undefined_reason": UNDEFINED_P_ZERO if q is None else None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _compare(row: dict, ref: dict) -> float:
    if ref["Q"] is None:
        return 0.0 if (row["Q"] is None and row["undefined_reason"] == UNDEFINED_P_ZERO) else float("inf")
    if row["undefined_reason"] is not None:
        return float("inf")
    return K.rel_err(row["Q"], ref["Q"])


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.one_mode_oracle(
        graph, rows, sample_seed=sample_seed, want={"Q"}, tol=TOLERANCE, compare=_compare,
        extract=lambda s: {"Q": s["Q"]}, observed=lambda row: {"Q": row["Q"]},
        isolate_ok=lambda row: row["Q"] is None and row["undefined_reason"] == UNDEFINED_P_ZERO,
        method="scipy sparse c_ab = (A[N] A[N]^T)[a,b] over non-adjacent alter pairs, Q = fsum(1/c)/P (None at P=0) "
               "on the selected egos (error relative to max(1,|Q|)) + exact metrics_v2.score parity on a seeded subset")


def estimate_work(graph: dict) -> dict:
    return E.estimate_one_mode(graph, METHOD_ID)
