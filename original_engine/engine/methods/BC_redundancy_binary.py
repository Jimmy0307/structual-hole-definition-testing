"""Plugin: BC_redundancy_binary (Burchard & Cornwell 2018, Social Networks 55, Sec. 3.1 Eq. (6), PDF p. 4):
r_ij = |Gamma(j) & Gamma(i)| / |Gamma(i)|, Gamma = same-class contacts, Gamma(j) read inside ego i's affiliation boundary
(registry locator: Secs. 4.1 / 4.3).  Unit = ego: redundancy_sum = sum_{j in Gamma(i)} r_ij, the redundancy term that
Eq. (7) subtracts (ES_i = |Gamma(i)| - sum_j r_ij), exactly the native output 'redundancy_sum' that the registry's
native run (NATIVE_TWO_MODE_RECEIPT PASS_FULL_2016_ASSIGNEE_BINARY_NATIVE_EQ6_EQ7) and the Lane C1 bundle bind.
0.0 without same-class contacts (empty sum; consistent with ES = 0 of Sec. 3.2); never undefined.

Layer: assignee_patent_incidence ONLY (actor = assignee = NODES side).  CPC_patent_incidence NOT declared.
Native: revision_20261203/native_two_mode.py::optimized(L, R, ego)['redundancy_sum'] (sha256 1bf57695...), CALLED.
Oracle: independent sparse linear algebra on the selected egos + native reference() on a seeded subset.
Eligibility only through the P4 candidate addendum after audit.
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

METHOD_ID = "BC_redundancy_binary"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("native_two_mode",)
VALUE_KEY = "redundancy_sum"
DOMAIN = K.two_mode_domain()
PARAMETERS = {
    "formula_version": "BURCHARD_CORNWELL_2018_EQ6_BINARY_EGO_SUM_AS_IN_EQ7",
    "focal_mode": "assignee_actor_side",
    "unit": "ego_sum_of_eq6_r_ij",
    "no_same_class_contact_semantics": "zero_empty_sum",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BC18_redundancy_unweighted", "Sec. 3.1 Eq. (6), Figs. 3-4 (PDF p. 4); Eq. (7) (PDF p. 5); Secs. 4.1/4.3",
    K.BC18_PDF, "native_two_mode.optimized(L, R, ego)['redundancy_sum']", "CALLED",
    "assignee_patent_incidence only; CPC_patent_incidence excluded until the focal mode is decided by the researcher.")
OUTPUT_COLUMNS = ["node_id", "affiliations", "same_class_contacts", "redundancy_sum"]
TOLERANCE = K.TOL_ABS


def domain_check(graph: dict) -> list[str]:
    return K.two_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = K.load_native("native_two_mode")
    Lm, Rm = K.incidence_maps(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        s = native.optimized(Lm, Rm, i)
        rows.append({"node_id": ids[i], "affiliations": degree[i], "same_class_contacts": s["same_class_contacts"],
                     "redundancy_sum": s[VALUE_KEY]})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.two_mode_node_oracle(graph, rows, sample_seed=sample_seed, column="redundancy_sum",
                                  ref_key="redundancy_sum", native_key=VALUE_KEY, tol=TOLERANCE)


def estimate_work(graph: dict) -> dict:
    return E.estimate_two_mode(graph, METHOD_ID)
