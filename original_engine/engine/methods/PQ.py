"""Plugin: PQ (Borgatti & Everett 2026, "Beyond Constraint", Sec. 5; PDF p. 17): "PQ = sum over {i,j} of 1/c_ij, where
the sum is over ego's brokered pairs", c_ij = whole-network common neighbours (ego included, PDF p. 16).

PQ = 0.0 when ego has no brokered pair (empty sum; BCON26 Table 1 row k=7 prints PQ = 0.0); never undefined.
Layers: CPC_subclass_projection, CPC_group_projection (binary undirected loopless).
Native: revision_20261203/metrics_v2.py::score(g, i)['PQ'] (sha256 a427f96c...); compute_chunk executes the exact port
_p4_c1b_common.port_PQ (same combinations(sorted(alters), 2) loop and accumulation order).
Oracle: independent scipy common-neighbour counts over non-adjacent alter pairs (fsum) on the selected egos + exact
metrics_v2.score parity on a seeded subset.  Eligibility only through the P4 candidate addendum after audit.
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

METHOD_ID = "PQ"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
DOMAIN = K.one_mode_domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BORGATTI_EVERETT_2026_SEC5_PQ_SUM_INVERSE_WHOLE_NETWORK_COMMON_NEIGHBOURS",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "c_ij": "whole_network_common_neighbours_ego_included",
    "no_brokered_pair_semantics": "empty_sum_zero",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BCON26_P_Q_PQ",
    "Sec. 5 'Opportunity volume and brokerage exclusivity' (PDF pp. 16-17); Table 1 (PDF p. 30)",
    K.BCON26_PDF, "metrics_v2.score(g, i)['PQ']", "EXACT_PORT:_p4_c1b_common.port_PQ",
    "Binary CPC projections only.  PQ also equals ego two-step betweenness (BCON26 p. 14; checked in Lane C1).")
OUTPUT_COLUMNS = ["node_id", "degree", "PQ"]
TOLERANCE = K.TOL_REL_SUM


def domain_check(graph: dict) -> list[str]:
    return K.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    K.load_native("metrics_v2")
    g = K.set_graph(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    return [{"node_id": ids[i], "degree": degree[i], "PQ": K.port_PQ(g, i)}
            for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.one_mode_oracle(
        graph, rows, sample_seed=sample_seed, want={"PQ"}, tol=TOLERANCE,
        compare=lambda row, ref: K.rel_err(row["PQ"], ref["PQ"]),
        extract=lambda s: {"PQ": s["PQ"]}, observed=lambda row: {"PQ": row["PQ"]},
        isolate_ok=lambda row: row["PQ"] == 0.0,
        method="scipy sparse c_ab = (A[N] A[N]^T)[a,b] over non-adjacent alter pairs, PQ = fsum(1/c) on the selected "
               "egos (error relative to max(1,|PQ|)) + exact metrics_v2.score parity on a seeded subset")


def estimate_work(graph: dict) -> dict:
    return E.estimate_one_mode(graph, METHOD_ID)
