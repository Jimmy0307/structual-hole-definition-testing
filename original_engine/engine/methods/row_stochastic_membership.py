"""V3.4 CANDIDATE_NOT_AUDITED staging plugin (lane b3b5_weights, R12-B5-M): row_stochastic_membership.
Registry method row_stochastic_membership (F11, Overlap26 = Everett & Borgatti 2026, Social Networks 85:80-88), Sec. 2 (journal p. 81, PDF p. 2): B row-stochastic non-negative; own-row heterogeneity via Eq. (1).
Membership variant M1 = OVERLAP26_MEMBERSHIP_M1_ASSIGNMENT_SHARE_V1 (PRIMARY).  M1/M2 are analyst-defined membership policies, not distinct
native methods; the paper specifies neither.  Layer: assignee_projection only (incidence / CPC layers stay BLOCKED).
Formula and status conventions: EXACT PORT of the 2016 precedent overlap/run_f11_overlap.py compute_values, see
_v34_overlap26_common.py.  Not eligible for production until independent audit + Release Gates (R12-B5-M item 4).
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _v34_overlap26_common as O  # noqa: E402

METHOD_ID = "row_stochastic_membership"
REGISTRY_METHOD_ID = "row_stochastic_membership"
PLUGIN_VERSION = "0.1.0-v34-candidate"
UNIT_LEVEL = "node"
VARIANT = "M1"
DOMAIN = O.domain("overlap26_membership:" + O.VARIANTS[VARIANT])
PARAMETERS = {
    "formula_version": "OVERLAP26_SEC2_SEC3_EQ1_PRECEDENT_F11_2016_PORT",
    "membership_variant_id": O.VARIANTS[VARIANT],
    "adjacency": "binary_P0_assignee_projection",
    "neighbour_coverage_rule": "defined_only_if_every_neighbour_has_membership_row",
    "missing_membership": "MEMBERSHIP_MISSING_not_imputed",
}
SOURCE = {"registry_method_id": REGISTRY_METHOD_ID, "formula_source_ids": "OVERLAP26_composition_heterogeneity",
          "formula_locators": "Sec. 2 (journal p. 81, PDF p. 2): B row-stochastic non-negative; own-row heterogeneity via Eq. (1)",
          "source_pdf": "C:/Users/user/Downloads/1-s2.0-S037887332500084X-main.pdf",
          "source_pdf_sha256": "d48cce431091df3a947c5be2ddcea4f9d07ae4ee98b60de331b57985cd37c6d0",
          "precedent_code": "revision_20261203/overlap/run_f11_overlap.py (sha256 bd8d10334cc617a61e6c54cc700dbedd92938e5b01c60c5e57f599d1d7a68b9d)"}
OUTPUT_COLUMNS = ["node_id", "degree", "own_membership_row_sum", "own_distinct_categories", "own_membership_H", "own_membership_status", "undefined_reason"]
TOLERANCE = 1e-12


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    return O.attach(graph, window_id, VARIANT)


def domain_check(graph: dict) -> list[str]:
    return O.failures(graph, VARIANT)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    if parameters != PARAMETERS:
        raise ValueError("PARAMETERS_MISMATCH")
    rows = []
    for v in O.node_values(graph, list(ego_indices)):
        r = {"node_id": graph["node_ids"][v["node_index"]], "degree": v["degree"]}
        r.update({c: v[c] for c in OUTPUT_COLUMNS[2:-1]})
        r["undefined_reason"] = None if r["own_membership_status"] == "DEFINED" else "MEMBERSHIP_MISSING"
        rows.append(r)
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261212) -> dict:
    return O.oracle(graph, rows, ('own_membership_H', 'own_membership_row_sum'), TOLERANCE, sample_seed)


def estimate_work(graph: dict) -> dict:
    n = len(graph["degree"])
    e = int(graph.get("edge_count", sum(graph["degree"]) // 2))
    # V3.4 integration fix: shb_plugin.validated_estimate requires work_units (lane file omitted it)
    return {"work_units": n + e, "est_seconds": 1.0 + 2e-6 * n + 1e-6 * e, "est_peak_rss_bytes": 300_000_000 + 2_000 * n + 200 * e,
            "est_output_bytes": 400 * n}
