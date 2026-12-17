"""V3.4 CANDIDATE_NOT_AUDITED staging plugin (lane b3b5_weights, R12-B5-T): tie_concentration_effect, COUNT = PRIMARY.

Researcher decision R12-B5-T (Option 1): Count is the primary weight contract of the registry row
tie_concentration_effect (EB20 Eq. (2) first term, p. 51; verified native formula).  This file binds the queue rows
F02|tie_concentration_effect|<layer>|<window> to the count definition (QUEUE_BINDING) -- something the P3 variant file
tie_concentration_effect__count.py deliberately did not do.  Formula, assignee loader and assignee oracle are the
P3 ones unchanged (S\\methods\\_tie_concentration_common.py, _burt_eb20_common.load_tie_counts).
Layers: assignee_projection (24 base rows) + CPC_subclass_projection / CPC_group_projection DRAFT (34 rows; wait for
independent audit; the 15 CPC_group rolling/pooled rows stay BLOCKED_RESOURCE -- nothing here lifts the 12 GiB cap).
CPC weights = pinned EDGES.shared_patent_count via _layer_sidecar_p3 (receipt-verified).  Isolates: None.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _v34_tc_layer_common as TL  # noqa: E402

C, L, T = TL.C, TL.L, TL.T

METHOD_ID = "tie_concentration_effect"
REGISTRY_METHOD_ID = "tie_concentration_effect"
WEIGHT_CONTRACT = "COUNT_PRIMARY_R12_B5_T"
QUEUE_BINDING = "F02|tie_concentration_effect|<assignee_projection|CPC_subclass_projection|CPC_group_projection>|<window>"
PLUGIN_VERSION = "2.0.0-v34-candidate"
UNIT_LEVEL = "node"
NATIVE_MODULES = T.NATIVE_MODULES
NATIVE_FUNCTION = T.NATIVE_FUNCTION
INPUT_KIND = "tie_counts"
INPUT_WHAT = "tie_counts:shared_patent_count(PROJECTION_EDGES.parquet | sidecar EDGES.parquet)"
NETWORK_LAYERS = (L.ASSIGNEE, *TL.CPC_LAYERS)
DOMAIN = L.domain_block({**C.DOMAIN_BINARY, "requires": [INPUT_WHAT], "tie_weight_source": "shared_patent_count"}, NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ2_C_SIZE_HERFINDAHL",
    "tie_weight": "shared_patent_count_integer_unrescaled",
    "isolate_semantics": "undefined_null",
}
SOURCE = {**C.source_block(
    REGISTRY_METHOD_ID, NATIVE_MODULES, T.TEST_EVIDENCE,
    "Count weight = primary contract per RESEARCHER_DECISIONS_P4.md R12-B5-T; fractional is a separate sensitivity variant.",
), "weight_contract": WEIGHT_CONTRACT}
OUTPUT_COLUMNS = T.OUTPUT_COLUMNS
TOLERANCE = T.TOLERANCE


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    return TL.attach(graph, window_id, INPUT_KIND)


def domain_check(graph: dict) -> list[str]:
    return TL.failures(graph, DOMAIN, INPUT_KIND, INPUT_WHAT)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    return T.compute(graph, ego_indices, parameters, PARAMETERS, INPUT_KIND)


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    return TL.oracle(graph, rows, INPUT_KIND, sample_seed)


def estimate_work(graph: dict) -> dict:
    return TL.estimate(graph)
