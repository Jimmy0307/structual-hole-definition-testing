"""Plugin: BC_effective_size_binary (Burchard & Cornwell 2018, Social Networks 55, Sec. 3.2 Eq. (7), PDF p. 5):
ES_i = |Gamma(i)| - sum_{j in Gamma(i)} r_ij, with r_ij of Eq. (6) (Sec. 3.1, PDF p. 4) read inside ego i's affiliation
boundary (registry locator: Secs. 4.1 / 4.3).  "ranges from 0 (in the event of no same-class contacts) to |Gamma(i)|"
-> ES = 0.0 without same-class contacts (source-stated; native returns 0.0); never undefined.

Layer: assignee_patent_incidence ONLY (native two-mode incidence, no projection; actor = assignee = NODES side, as in
BC18 and the registry's native run).  CPC_patent_incidence is NOT declared (focal-mode decision pending).
Native: revision_20261203/native_two_mode.py::optimized(L, R, ego)['effective_size_native'] (sha256 1bf57695...),
CALLED per ego on L[actor] = set(patents), R[patent] = set(actors) built from the harness memberships.
Oracle: independent sparse linear algebra (S = B[Gamma, U], M = S S^T) on the selected egos + native reference()
(explicit set enumeration) on a seeded subset.  Eligibility only through the P4 candidate addendum after audit.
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

METHOD_ID = "BC_effective_size_binary"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("native_two_mode",)
VALUE_KEY = "effective_size_native"
DOMAIN = K.two_mode_domain()
PARAMETERS = {
    "formula_version": "BURCHARD_CORNWELL_2018_EQ7_BINARY_EGO_AFFILIATION_BOUNDARY",
    "focal_mode": "assignee_actor_side",
    "no_same_class_contact_semantics": "zero_per_source_text",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BC18_effective_size", "Sec. 3.2 Eq. (7) (PDF p. 5); Eq. (6) Sec. 3.1 (PDF p. 4); Secs. 4.1/4.3 ego boundary",
    K.BC18_PDF, "native_two_mode.optimized(L, R, ego)['effective_size_native']", "CALLED",
    "assignee_patent_incidence only; CPC_patent_incidence excluded until the focal mode is decided by the researcher.")
OUTPUT_COLUMNS = ["node_id", "affiliations", "same_class_contacts", "effective_size"]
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
                     "effective_size": s[VALUE_KEY]})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return K.two_mode_node_oracle(graph, rows, sample_seed=sample_seed, column="effective_size",
                                  ref_key="effective_size", native_key=VALUE_KEY, tol=TOLERANCE)


def estimate_work(graph: dict) -> dict:
    return E.estimate_two_mode(graph, METHOD_ID)
