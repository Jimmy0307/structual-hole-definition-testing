"""Plugin: JS_seven_binary_O1 (Johnson & Sasson 2026, Strategy Science: seven-term decomposition Eq. (4) with O_j = 1,
binary simplification Eq. (5); Table 2 term definitions; Eqs. (1)-(2), endnotes 4-5).  Page numbers are advisory only
(JS26 page-integrity note); the anchors are the equations.

Binary undirected one-mode: p_ij = 1/k_i over each node's whole-network ties, so
  T1 = 1/k, T2 = 0, T3 = 0 (Eq. (5): no tie-strength variation, O_j = 1),
  T4 = 2 sum_{j != q} p_ij p_iq p_qj, T5 = sum_{j != q} p_ij^2 p_jq^2,
  T6 / T7 = sum over distinct (j, q, h) of p_iq p_qj p_ih p_hj with q, h non-adjacent / adjacent.
T1 + ... + T7 = Burt constraint (checked by the oracle against an independent sparse Burt evaluation).
Undefined only at k = 0 (T1 = 1/k; metrics_v2 returns js* = None) -> ISOLATE_UNDEFINED.
Layers: CPC_subclass_projection, CPC_group_projection.
Native: revision_20261203/metrics_v2.py::score(g, i)['js1'..'js7'] (sha256 a427f96c...); compute_chunk executes the
exact port _p4_c1b_common.port_js of the score alter loop (constraint accumulators of that loop omitted: they do not
feed js4..js7).  Oracle: independent scipy Eq. (5) terms + sum identity with a sparse Burt constraint + exact
metrics_v2.score parity on a seeded subset.  Eligibility only through the P4 candidate addendum after audit.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_c1b_common as K  # noqa: E402
import _p4_c1b_estimate as E  # noqa: E402

METHOD_ID = "JS_seven_binary_O1"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
DOMAIN = K.one_mode_domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")
PARAMETERS = {
    "formula_version": "JOHNSON_SASSON_2026_EQ4_O1_BINARY_EQ5_SEVEN_TERMS",
    "O_j": 1,
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "p_normalization": "whole_network_degree_1_over_k",
    "isolate_semantics": "undefined_null",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "JS26_constraint;JS26_seven_term",
    "Equation (4), Table 2, binary simplification Equation (5); Equations (1)-(2); endnotes 4-5 (page numbers advisory)",
    K.JS26_PDF, "metrics_v2.score(g, i)['js1'..'js7']", "EXACT_PORT:_p4_c1b_common.port_js",
    "Binary CPC projections only.  terms_sum = math.fsum(t1..t7) (= Burt constraint).")
OUTPUT_COLUMNS = ["node_id", "degree", *TERMS, "terms_sum", "undefined_reason"]
TOLERANCE = K.TOL_ABS


def domain_check(graph: dict) -> list[str]:
    return K.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    K.load_native("metrics_v2")
    g = K.set_graph(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        terms = K.port_js(g, i)
        if terms is None:
            rows.append({"node_id": ids[i], "degree": 0, **{t: None for t in TERMS}, "terms_sum": None,
                         "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        rows.append({"node_id": ids[i], "degree": degree[i], **dict(zip(TERMS, terms)), "terms_sum": math.fsum(terms),
                     "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    ref_burt = L.SparseBurt(graph["adjacency"])

    def compare(row: dict, ref: dict) -> float:
        if row["undefined_reason"] is not None:
            return math.inf
        terms = max(C.abs_err(row[t], e) for t, e in zip(TERMS, ref["js"]))
        total = ref_burt.ego(_position(graph)[row["node_id"]])["total"]
        return max(terms, C.abs_err(row["terms_sum"], total))

    return K.one_mode_oracle(
        graph, rows, sample_seed=sample_seed, want={"js"}, tol=TOLERANCE, compare=compare,
        extract=lambda s: {t: s[f"js{n}"] for n, t in enumerate(TERMS, start=1)},
        observed=lambda row: {t: row[t] for t in TERMS},
        isolate_ok=lambda row: all(row[t] is None for t in TERMS) and row["terms_sum"] is None
        and row["undefined_reason"] == "ISOLATE_UNDEFINED",
        method="scipy sparse Eq. (5) terms (X = A[N,N]/(k k_q); T4 = 2/k sum X, T5 = sum X^2, T7 = sum X o (A X), "
               "T6 = sum col^2 - T5 - T7) + terms_sum vs sparse Burt constraint (P = D^-1 A) on the selected egos + "
               "exact metrics_v2.score parity on a seeded subset")


_POS: dict = {"ids": None, "pos": None}


def _position(graph: dict) -> dict:
    if _POS["ids"] is not graph["node_ids"]:
        _POS.update(ids=graph["node_ids"], pos={v: i for i, v in enumerate(graph["node_ids"])})
    return _POS["pos"]


def estimate_work(graph: dict) -> dict:
    return E.estimate_one_mode(graph, METHOD_ID)
