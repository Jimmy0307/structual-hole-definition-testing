"""Plugin VARIANT: tie_concentration_effect__fractional (P3 method decision, 2026-12-08).

H_i = sum_j (w_ij / s_i)^2 (Everett & Borgatti 2020, Eq. (2) first term, p. 51; registry native_output_contract
"Herfindahl sum_j p_ij^2 for weighted ties") with w_ij = sum over shared patents p of 1/(s_p - 1), s_p = distinct assignees on p (weighted_projection.py rule).
Weight file: derived from window INCIDENCE.parquet exactly as constraint_fractional.attach_domain_inputs; bit-identical to materializations/assignee_fractional/<window>/FRACTIONAL_EDGES.parquet (hash-bound derivation, not a pre-existing file).
This is ONE of two registry-compatible definitions of tie_concentration_effect.  The registry row does not say
which tie weight the assignee layer uses, so this variant id is NOT bound to the queue row
F02|tie_concentration_effect|assignee_projection|<window>; see methods_decisions/TIE_CONCENTRATION_EFFECT_DECISION.md.
Native: closure_20261204/native_eb20_constraint_decomposition.py::tie_concentration_effect.  Isolates: None.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _tie_concentration_common as T  # noqa: E402

METHOD_ID = "tie_concentration_effect__fractional"
REGISTRY_METHOD_ID = "tie_concentration_effect"
VARIANT_STATUS = "READY_VARIANT_NOT_BOUND_TO_QUEUE_ROW"
QUEUE_BINDING = None  # the registry does not select a tie-weight semantics; a researcher decision is required
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = T.NATIVE_MODULES
NATIVE_FUNCTION = T.NATIVE_FUNCTION
INPUT_KIND = "fractional_tie_weights"
INPUT_WHAT = "fractional_tie_weights:INCIDENCE.parquet(1/(team_size-1))+PROJECTION_EDGES.parquet(support)"
DOMAIN = {**C.DOMAIN_BINARY, "requires": [INPUT_WHAT], "tie_weight_source": "sum_p 1/(team_size_p - 1)"}
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ2_C_SIZE_HERFINDAHL",
    "tie_weight": "sum_over_shared_patents_1_over_team_size_minus_1_unrescaled",
    "isolate_semantics": "undefined_null",
}
SOURCE = {**C.source_block(
    REGISTRY_METHOD_ID, NATIVE_MODULES, T.TEST_EVIDENCE,
    "Variant of registry method tie_concentration_effect; weight semantics chosen by variant id, not by the registry.",
), "variant_id": METHOD_ID, "source_text": "EB20 p. 51: 'C-size ... is a Herfindal index measuring the extent to which "
   "manager i's relations are concentrated in a single contact' (quoting Burt 1998 fn. 14); p_ij from valued A."}
OUTPUT_COLUMNS = T.OUTPUT_COLUMNS
TOLERANCE = T.TOLERANCE


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    try:
        payload = C.load_fractional_weights(graph, window_id)
    except KeyError:
        return dict(graph)
    return C.attach_weights(graph, payload)


def domain_check(graph: dict) -> list[str]:
    failures = C.binary_graph_failures(graph, NATIVE_MODULES)
    return failures or C.weighted_failures(graph, INPUT_KIND, INPUT_WHAT)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    return T.compute(graph, ego_indices, parameters, PARAMETERS, INPUT_KIND)


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return T.oracle(graph, rows, INPUT_KIND, sample_seed)


def estimate_work(graph: dict) -> dict:
    return T.estimate(graph)
