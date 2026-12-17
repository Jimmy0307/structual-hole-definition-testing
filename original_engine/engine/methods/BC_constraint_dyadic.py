"""Plugin: BC_constraint_dyadic (Burchard & Cornwell 2018, Social Networks 55, Sec. 3.3 Eq. (8), PDF p. 5):
c_ij = (|Ups(i) & Ups(j)| / |Ups*(i)|)^2, Ups = opposite-class contacts (patents), Ups*(i) = Ups(i) minus pendants
(patents whose only member is i).  Unit = ordered dyad (ego, alter) for every alter sharing an eligible affiliation;
an ego without such an alter has no dyad (no row; nothing is undefined).  The node-level sum of c_ij is an
analyst-derived aggregation (BC_constraint_sum_derived, RESEARCHER_DECISION) and is NOT produced here.
(The native module docstring says "Eq. 7"; the dyadic constraint is BC18 Eq. (8): label defect only.)

Layer: assignee_patent_incidence ONLY (actor = assignee = NODES side).  CPC_patent_incidence NOT declared.
Native: implementation_inventory_20261204/bc18_constraint_dyadic.py::dyadic_constraint(actor_affiliations,
affiliation_actors, ego) (sha256 adbe7efd...), CALLED per ego.
Oracle: every row and every ego checked against an independent sparse evaluation G = B B^T (shared patents),
|Ups*(i)| = B (colsum >= 2); exact dyad support equality.  Eligibility only through the P4 candidate addendum after audit.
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

METHOD_ID = "BC_constraint_dyadic"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "pair"
NATIVES = ("bc18_constraint_dyadic",)
DOMAIN = K.two_mode_domain()
PARAMETERS = {
    "formula_version": "BURCHARD_CORNWELL_2018_EQ8_BINARY_DYADIC",
    "focal_mode": "assignee_actor_side",
    "unit": "ordered_ego_alter_dyad_over_alters_sharing_an_eligible_affiliation",
    "pendant_rule": "exclude_affiliations_whose_only_member_is_ego",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BC18_constraint_dyadic", "Sec. 3.3 Eq. (8) (PDF p. 5)",
    K.BC18_PDF, "bc18_constraint_dyadic.dyadic_constraint(actor_affiliations, affiliation_actors, ego)", "CALLED",
    "assignee_patent_incidence only; dyad rows only (no node-level sum).  Native docstring 'Eq. 7' = label defect (Eq. 8).")
OUTPUT_COLUMNS = ["unit_id", "ego_id", "alter_id", "c_ij"]
TOLERANCE = K.TOL_ABS


def domain_check(graph: dict) -> list[str]:
    return K.two_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = K.load_native("bc18_constraint_dyadic")
    Lm, Rm = K.incidence_maps(graph)
    ids = graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        ego = ids[i]
        for j, c in native.dyadic_constraint(Lm, Rm, i).items():
            rows.append({"unit_id": f"{ego}|{ids[j]}", "ego_id": ego, "alter_id": ids[j], "c_ij": c})
    return rows


def graph_level(graph: dict, parameters: dict) -> list[dict]:
    """UNIT_LEVEL "pair": every ego's dyads at once, ego-index order, alters ascending (native sorted order)."""
    return compute_chunk(graph, list(range(len(graph["node_ids"]))), parameters)


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.dyadic_oracle(graph, rows, tol=TOLERANCE)


def estimate_work(graph: dict) -> dict:
    return E.estimate_two_mode(graph, METHOD_ID)
