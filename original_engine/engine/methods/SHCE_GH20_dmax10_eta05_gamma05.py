"""Plugin: SHCE_GH20_dmax10_eta05_gamma05 -- GH20 SHCE primary execution ID (RESEARCHER_DECISIONS_P4.md round 5 A1 + R1-Q1).

ONE parameter set per cell (never combined): dmax = 10, delta = 0.9, b = equal, eta = 0.5, gamma = 0.5.
  SHCE(delta, dmax, b, gamma, eta) = (A + gamma S + (1 - gamma) H) b - eta [1'(A + S) b / 1'A1] A1   (GH20 PDF p. 13)
  s_wv, h_wv with delta^(l-1) weights (PDF p. 11; displayed form, Table 1 prose delta^l not used); 1'S = 1'H (p. 12).
  Empirical setting dmax = 10, delta = 0.9, eta in {0, 0.5}, b^equal: PDF pp. 18-19, Figs. 6-7.  gamma in {0, 0.5, 1}
  per researcher decision (the paper's gamma = 0.7 panel is not adopted).
PARAMETER VARIANT of the SHCE family (F09): family = SHCE, variant_of = GH20 SHCE formula (F09), counted_as_distinct_
method = False.  The registry IDs SHCE_longer_distance / SHCE_dmax2_scenarios / bonding_utility_scenario /
bridging_utility_scenario / cost_gamma_delta_sensitivity and their queue rows are NOT overwritten (additive extension).
Engine: _p4_pathfam_shce (batched BFS + Brandes dependency accumulation, exact); oracle and estimate:
_p4_pathfam_shce_cell (csgraph Sb for every node, pure-Python Brandes, GH20 identity, native shce_geodesic on small
components, NetworkX).  Natives: shce_geodesic.py (110a680a...), shce_two_step.py (dd5dfb59...), hash-verified.
Binary undirected one-mode layers only.  Eligibility only through a V3.2 candidate addendum after independent audit.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402,F401
import _p4_pathfam_common as K  # noqa: E402
import _p4_pathfam_shce as SH  # noqa: E402
import _p4_pathfam_shce_cell as SC  # noqa: E402

METHOD_ID = "SHCE_GH20_dmax10_eta05_gamma05"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = SC.NATIVES
DOMAIN = K.domain()
PARAMETERS = {
    "formula_version": "GH20_SHCE_DISPLAYED_DERIVATION_DELTA_POW_L_MINUS_1",
    "delta": 0.9,
    "dmax": 10,
    "b": "equal",
    "gamma": 0.5,
    "eta": 0.5,
    "benefit_normalisation": "b <- n b / sum(b) (GH20 PDF p. 12); equal -> all ones",
    "cost_normaliser": "1^T (A+S) b / 1^T A 1 (GH20 PDF p. 13)",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "role": "PRIMARY_GH20_EMPIRICAL_R1Q1"
}
VARIANT = {"family": "SHCE", "registry_family": "F09", "variant_of": "GH20 SHCE(delta, dmax, b, gamma, eta) formula (F09)",
           "counted_as_distinct_method": False, "parameter_set_label": "GH20_primary_dmax10_delta0.9_eta0.5_gamma0.5",
           "decision": "RESEARCHER_DECISIONS_P4.md round 5 A1; R1-Q1"}
SOURCE = {**K.source_block(
    METHOD_ID, NATIVES, "GH20_SHCE", SH.GH20_LOCATORS, K.GH20_PDF, "R1-Q1 + round 5 A1",
    "shce_geodesic.shce_geodesic_payoff(adjacency, benefit, delta, dmax, gamma, eta)['scores']",
    "EXACT_ALGORITHMIC_EQUIVALENT:_p4_pathfam_shce (BFS + Brandes); native executed in oracle on small components",
    "GH20 primary empirical parameter set; parameter variant, not a distinct method."), "variant": VARIANT}
OUTPUT_COLUMNS = list(SH.OUTPUT_COLUMNS)
TOLERANCE = SC.TOLERANCE


def domain_check(graph: dict) -> list[str]:
    return SC.domain_check(graph)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    return SC.compute_chunk(graph, ego_indices, parameters, PARAMETERS)


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    C.check_parameters(parameters, PARAMETERS)
    return SC.oracle(graph, rows, PARAMETERS, sample_seed=sample_seed)


def estimate_work(graph: dict) -> dict:
    return SC.estimate_work(graph, PARAMETERS)
