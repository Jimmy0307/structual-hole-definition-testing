"""Plugin: P (Borgatti & Everett 2026, "Beyond Constraint", Sec. 5 Opportunity volume; PDF p. 16):
"Let P be the number of absent alter-alter ties", i.e. P_i = C(k_i, 2) - t_i with t_i = ties among i's alters.

Binary undirected loopless one-mode projections only: CPC_subclass_projection and CPC_group_projection (P4 Lane C1b
scope; Lane C1 evidence bundle p4_lane_c/methods/evidence/P.json).  P is a count: 0 for k <= 1 (empty set; BCON26
Table 1 row k=7 prints P = 0), never undefined.
Native: revision_20261203/metrics_v2.py::score(g, i)['P'] (sha256 a427f96c...).  compute_chunk executes the exact port
_p4_c1b_common.port_P of the two score statements that produce P (t = sum(len(g[j] & alters) for j in alters) // 2;
P = comb(k, 2) - t) on the same set-graph input shape.
Oracle: independent scipy count t = nnz(A[N,N])/2 on the selected egos + exact metrics_v2.score parity on a seeded
subset.  Eligibility only through the P4 candidate addendum after independent audit (registry row unchanged).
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

METHOD_ID = "P"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
DOMAIN = K.one_mode_domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BORGATTI_EVERETT_2026_SEC5_P_ABSENT_ALTER_ALTER_TIES",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "k_le_1_semantics": "count_zero_empty_set",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BCON26_P_Q_PQ", "Sec. 5 'Opportunity volume and brokerage exclusivity' (PDF p. 16); Table 1 (PDF p. 30)",
    K.BCON26_PDF, "metrics_v2.score(g, i)['P']", "EXACT_PORT:_p4_c1b_common.port_P",
    "Binary CPC projections only; assignee_projection, inventor_projection and two-mode layers are not declared.")
OUTPUT_COLUMNS = ["node_id", "degree", "P"]
TOLERANCE = 0.0


def domain_check(graph: dict) -> list[str]:
    return K.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    K.load_native("metrics_v2")  # hash gate on every call path
    g = K.set_graph(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    return [{"node_id": ids[i], "degree": degree[i], "P": K.port_P(g, i)} for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.one_mode_oracle(
        graph, rows, sample_seed=sample_seed, want=set(), tol=TOLERANCE,
        compare=lambda row, ref: 0.0 if (isinstance(row["P"], int) and row["P"] == ref["P"]) else float("inf"),
        extract=lambda s: {"P": s["P"]}, observed=lambda row: {"P": row["P"]},
        isolate_ok=lambda row: row["P"] == 0,
        method="scipy sparse t = nnz(A[N,N])/2, P = C(k,2) - t (exact integers) on the selected egos + exact "
               "metrics_v2.score parity on a seeded subset")


def estimate_work(graph: dict) -> dict:
    return E.estimate_one_mode(graph, METHOD_ID)
