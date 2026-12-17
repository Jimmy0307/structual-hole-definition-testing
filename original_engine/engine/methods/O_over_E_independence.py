"""Plugin: O_over_E_independence (F12 co-occurrence control, van Eck & Waltman 2009) on assignee_projection.

Unit = observed co-assigned assignee pair (i<j in node_ids order); zero-overlap pairs are implicit (not materialised),
following the accepted 2016 control run (revision_20261203/association_controls.py, CONTROL_RECEIPT.json).
Counts: c_ij = PROJECTION_EDGES.shared_patent_count, s_i = NODE_LEVEL_CORE.membership_count, N = ALL_UTILITY cohort
patent_count of the same window (all hash-bound; see _bridge_cooc_window_inputs.py). Binary edges are never used as
counts: without attached inputs domain_check fails with DOMAIN_INPUT_NOT_AVAILABLE.

Harness hook: graph = attach_domain_inputs(graph, window_id) before domain_check/compute.
P3 (2026-12-08): layer-aware.  DOMAIN["network_layers"] lists every one-mode undirected layer on which the registry
and the queue apply this method; sidecar layers are read through their hash-verified NETWORK_RECEIPT.json.  The
assignee_projection code path (compute, oracle, estimate) is unchanged; sidecar oracles skip the P0 core_constraint
parity (core_constraint is None there) and use independent sparse / native / NetworkX references instead.
Sidecar layers: c_ij = EDGES.parquet shared_patent_count, s_i = NODES.parquet membership_count, N = ALL_UTILITY
cohort patent_count of the window (cross-checked against the receipt cohort block); all files receipt-verified.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import _bridge_cooc_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "O_over_E_independence"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "pair"
_NATIVE_KEY = "O_over_E_independence"
_WITH_EXPECTED = True

DOMAIN = {
    "network_layer": "assignee_projection",
    "graph_type": L.GT_UNDIRECTED,
    "network_layers": [L.ASSIGNEE, *L.PROJECTION_LAYERS],
    "directed": False,
    "weighted": False,
    "requires": [
        {"input": "c_ij shared_patent_count", "file": "temporal_assignee/windows/<window>/PROJECTION_EDGES.parquet",
         "column": "shared_patent_count", "sha256_source": "P1 manifest input_hashes (frozen in _bridge_cooc_window_inputs.py)",
         "year_2016": {"path": r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\temporal_assignee\windows\year_2016\PROJECTION_EDGES.parquet",
                       "sha256": "e8759eff21e6e2764b2964a317d5cf3d201df09febc10dfec71cdd91cf1872e2"}},
        {"input": "s_i membership_count (distinct patents per assignee)", "file": "temporal_assignee/windows/<window>/NODE_LEVEL_CORE.parquet",
         "column": "membership_count", "sha256_source": "P1 manifest input_hashes (frozen in _bridge_cooc_window_inputs.py)",
         "year_2016": {"path": r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\temporal_assignee\windows\year_2016\NODE_LEVEL_CORE.parquet",
                       "sha256": "d4f031781664372dd2328614258e81d5ec5343da83e552951b71ba7f0c5a10f2"}},
        {"input": "N population (ALL_UTILITY cohort patent_count)", "file": "production_cohort_window_fingerprints_20261207/COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv",
         "sha256": "5e3d8144830a449805fc684fb78cc0aac734e7795e85cba59f906219fa6b9f38", "year_2016_value": 303049},
        {"input": "oracle only: assignee-patent incidence", "file": "temporal_assignee/windows/<window>/INCIDENCE.parquet",
         "year_2016": {"path": r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\temporal_assignee\windows\year_2016\INCIDENCE.parquet",
                       "sha256": "817c6e306376779ab8d82afc0154302d832fa47435eaf58bca0ac2da5298539f"}},
    ],
}

PARAMETERS = {
    "formula": "c_ij/(s_i*s_j/N)",
    "formula_version": "OBSERVED_OVER_MARGINAL_INDEPENDENCE_EXPECTATION",
    "count_definition": "c_ij=#distinct patents jointly assigned to i and j; s_i=#distinct patents of i (window incidence)",
    "population_n": "ALL_UTILITY cohort patent_count of the window (2016: 303049, as in the accepted 2016 control run)",
    "pair_population": "observed co-assigned pairs only; zero-overlap pairs implicit (value 0 for positive marginals)",
    "zero_marginal": "None with undefined_reason=ZERO_MARGINAL (native returns NaN)",
    "randomness": "none",
}

SOURCE = {
    "registry_row_method_id": "O_over_E_independence",
    "formula_source_ids": "vanEck09_unreviewed_measurement",
    "formula_locators": "van Eck & Waltman (2009), JASIST doi:10.1002/asi.21075, Eqs. (6)-(10) and independence interpretation",
    "native_code_paths": [C.VANECK_REL],
    "native_code_sha256": {C.VANECK_REL: C.VANECK_SHA256},
    "native_function": "native_vaneck_controls.cooccurrence_pair_controls -> key 'O_over_E_independence'",
    "native_test_sha256": C.VANECK_TEST_SHA256,
    "closure_receipt_id": "NATIVE-F12-O_over_E_independence-20261206",
    "notes": "Native function imported from original path after sha256 check; plugin only feeds frozen counts.",
}

OUTPUT_COLUMNS = ["unit_id", "node_a", "node_b", "cooccurrence_count", "marginal_a", "marginal_b", "population_n"] + ["expected_independence"] + [
    "value", "undefined_reason"]


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    """Return a new graph dict with hash-verified frozen co-occurrence inputs for ``window_id``."""
    if L.is_sidecar(graph):
        return C.attach_cooccurrence_inputs(graph, L.sidecar_cooc_inputs(graph, window_id))
    return C.attach_cooccurrence_inputs(graph, C.load_cooccurrence_inputs(window_id, graph["node_ids"]))


def domain_check(graph: dict) -> list[str]:
    failures = L.layer_failures(graph, DOMAIN)
    if failures:
        return failures
    failures = C.base_domain_failures(graph) + C.native_hash_failures(C.VANECK_PATH, C.VANECK_SHA256)
    if failures:
        return failures
    if L.is_sidecar(graph):
        return L.sidecar_cooc_failures(graph, C.COOC_KEY)
    return C.cooccurrence_failures(graph)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    """Rows for observed pairs whose lower node index is in ego_indices (chunks partition all pairs)."""
    return C.pair_rows(graph, ego_indices, _NATIVE_KEY, _WITH_EXPECTED)


def graph_level(graph: dict, parameters: dict) -> list[dict] | None:
    """All observed pairs (pair-level method)."""
    return C.pair_rows(graph, range(len(graph["node_ids"])), _NATIVE_KEY, _WITH_EXPECTED)


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return L.sidecar_pair_oracle(graph, rows, C.COOC_KEY, C.DIRECT_FORMULAS[_NATIVE_KEY])
    return C.pair_oracle(graph, rows, _NATIVE_KEY)


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="pair", rows=graph["edge_count"], row_kind="pair", cooc=True, oracle="pair")
    return {**C.pair_estimate(graph), "est_output_bytes": L.output_bytes(graph["edge_count"], "pair")}
