"""V3.4 CANDIDATE (staging, round 12 R12-RES point 5): measured resource models that replace a plugin's own
``estimate_work`` peak-RSS / wall estimate for exactly identified cells.

A calibration applies only when ALL of these hold (otherwise the plugin estimate is used unchanged):
  * method_id and the plugin file sha256 equal the entry (any plugin edit voids the calibration);
  * the cell's network layer is listed and its execution mode equals the entry (streaming or legacy);
  * the graph's edge count lies inside the MEASURED range of the entry (no extrapolation).
The model is an upper envelope of the measured points (line through the two extreme points, intercept raised so every
measured point lies on or below it), multiplied by a safety factor; work_units and output-size keys of the plugin
estimate are kept.  Every entry names the measurement receipts it was fitted from (sha256), so the auditor can
recompute it.  This module is hash-bound into every cell manifest (shb_config.harness_code_paths).
"""
from __future__ import annotations

from typing import Any

SCHEMA = "shb-v34-resource-calibration/1"
LEGACY = "LEGACY"

# Filled from v34_candidate/runs measurement receipts (see CALIBRATION_FIT.json); empty = no calibration.
CALIBRATIONS: dict[str, dict[str, Any]] = {'F12_STREAM_Jaccard@CPC_group_projection': {'edge_range': [8339697, 40529143],
                                             'execution_mode': 'STREAMING_PAIR_CHUNKS/1',
                                             'fitted_from': 'v34_candidate/CALIBRATION_FIT.json (union envelope of '
                                                            'all F12 streaming measurements)',
                                             'method_factor': {'rss': 1.0, 'seconds': 1.0},
                                             'method_id': 'Jaccard',
                                             'network_layers': ['CPC_group_projection'],
                                             'plugin_sha256': 'd9e2ee080050be41cf3dd30c0f00e5dcceb0c1e14850d53d689ddd523e93f60e',
                                             'rss_model': {'intercept': 1111578009.7216353,
                                                           'per_edge': 177.12737274198506,
                                                           'per_node': 0.0},
                                             'safety_rss': 1.25,
                                             'safety_seconds': 1.5,
                                             'seconds_model': {'intercept': -60.09884398752922,
                                                               'per_edge': 5.899042189169704e-05,
                                                               'per_node': 0.0}},
 'F12_STREAM_O_over_E_independence@CPC_group_projection': {'edge_range': [8339697, 40529143],
                                                           'execution_mode': 'STREAMING_PAIR_CHUNKS/1',
                                                           'fitted_from': 'v34_candidate/CALIBRATION_FIT.json (union '
                                                                          'envelope of all F12 streaming '
                                                                          'measurements)',
                                                           'method_factor': {'rss': 1.0, 'seconds': 1.0},
                                                           'method_id': 'O_over_E_independence',
                                                           'network_layers': ['CPC_group_projection'],
                                                           'plugin_sha256': '4cfcf080c639cbdddbe30872d3a5ff11657a12cb5c9bdb28d14c4c0783612231',
                                                           'rss_model': {'intercept': 1111578009.7216353,
                                                                         'per_edge': 177.12737274198506,
                                                                         'per_node': 0.0},
                                                           'safety_rss': 1.25,
                                                           'safety_seconds': 1.5,
                                                           'seconds_model': {'intercept': -60.09884398752922,
                                                                             'per_edge': 5.899042189169704e-05,
                                                                             'per_node': 0.0}},
 'F12_STREAM_association_strength@CPC_group_projection': {'edge_range': [8339697, 40529143],
                                                          'execution_mode': 'STREAMING_PAIR_CHUNKS/1',
                                                          'fitted_from': 'v34_candidate/CALIBRATION_FIT.json (union '
                                                                         'envelope of all F12 streaming '
                                                                         'measurements)',
                                                          'method_factor': {'rss': 1.0, 'seconds': 1.0},
                                                          'method_id': 'association_strength',
                                                          'network_layers': ['CPC_group_projection'],
                                                          'plugin_sha256': '65dbaf853d0f16824d681719f617bb01d3a2ec441e14571264ef4e2b669767bf',
                                                          'rss_model': {'intercept': 1111578009.7216353,
                                                                        'per_edge': 177.12737274198506,
                                                                        'per_node': 0.0},
                                                          'safety_rss': 1.25,
                                                          'safety_seconds': 1.5,
                                                          'seconds_model': {'intercept': -60.09884398752922,
                                                                            'per_edge': 5.899042189169704e-05,
                                                                            'per_node': 0.0}},
 'F12_STREAM_cosine@CPC_group_projection': {'edge_range': [8339697, 40529143],
                                            'execution_mode': 'STREAMING_PAIR_CHUNKS/1',
                                            'fitted_from': 'v34_candidate/CALIBRATION_FIT.json (union envelope of '
                                                           'all F12 streaming measurements)',
                                            'method_factor': {'rss': 1.0, 'seconds': 1.0},
                                            'method_id': 'cosine',
                                            'network_layers': ['CPC_group_projection'],
                                            'plugin_sha256': 'b34e52caf38a81226fa70be2ddc2aefc061ca804b6a640b18a805829c3455a34',
                                            'rss_model': {'intercept': 1111578009.7216353,
                                                          'per_edge': 177.12737274198506,
                                                          'per_node': 0.0},
                                            'safety_rss': 1.25,
                                            'safety_seconds': 1.5,
                                            'seconds_model': {'intercept': -60.09884398752922,
                                                              'per_edge': 5.899042189169704e-05,
                                                              'per_node': 0.0}},
 'F12_STREAM_inclusion_index@CPC_group_projection': {'edge_range': [8339697, 40529143],
                                                     'execution_mode': 'STREAMING_PAIR_CHUNKS/1',
                                                     'fitted_from': 'v34_candidate/CALIBRATION_FIT.json (union '
                                                                    'envelope of all F12 streaming measurements)',
                                                     'method_factor': {'rss': 1.0, 'seconds': 1.0},
                                                     'method_id': 'inclusion_index',
                                                     'network_layers': ['CPC_group_projection'],
                                                     'plugin_sha256': '9f2967e650bb52d9b84156e161ae17e5e66c0484ec7a2b5cab65577ffae23a98',
                                                     'rss_model': {'intercept': 1111578009.7216353,
                                                                   'per_edge': 177.12737274198506,
                                                                   'per_node': 0.0},
                                                     'safety_rss': 1.25,
                                                     'safety_seconds': 1.5,
                                                     'seconds_model': {'intercept': -60.09884398752922,
                                                                       'per_edge': 5.899042189169704e-05,
                                                                       'per_node': 0.0}}}


def _mode(core: dict[str, Any]) -> str:
    record = core.get("execution_mode")
    return record["mode"] if isinstance(record, dict) else LEGACY


def entry_for(core: dict[str, Any], edge_count: int) -> tuple[str, dict[str, Any]] | None:
    for entry_id, entry in sorted(CALIBRATIONS.items()):
        if (entry["method_id"] == core["method_id"] and entry["plugin_sha256"] == core["plugin"]["sha256"]
                and core["network_layer"] in entry["network_layers"] and entry["execution_mode"] == _mode(core)
                and int(entry["edge_range"][0]) <= int(edge_count) <= int(entry["edge_range"][1])):
            return entry_id, entry
    return None


def _linear(model: dict[str, float], n: int, m: int) -> float:
    return float(model["intercept"]) + float(model["per_edge"]) * m + float(model.get("per_node", 0.0)) * n


def apply(core: dict[str, Any], estimate: dict[str, Any], graph: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(estimate used for gating, calibration record for the preflight receipt)."""
    if not CALIBRATIONS or "node_count" not in graph or "edge_count" not in graph:  # P0 graphs: never calibrated
        return estimate, {"schema": SCHEMA, "applied": False, "estimate_source": "plugin.estimate_work"}
    n, m = int(graph["node_count"]), int(graph["edge_count"])
    hit = entry_for(core, m)
    if hit is None:
        return estimate, {"schema": SCHEMA, "applied": False, "estimate_source": "plugin.estimate_work"}
    entry_id, entry = hit
    rss = int(_linear(entry["rss_model"], n, m) * float(entry["safety_rss"]))
    seconds = round(_linear(entry["seconds_model"], n, m) * float(entry["safety_seconds"]), 3)
    calibrated = {**estimate, "est_peak_rss_bytes": rss, "est_seconds": float(seconds)}
    record = {"schema": SCHEMA, "applied": True, "entry_id": entry_id, "estimate_source": "harness calibration",
              "plugin_estimate": {k: estimate[k] for k in ("work_units", "est_seconds", "est_peak_rss_bytes")},
              "calibrated": {"est_seconds": calibrated["est_seconds"], "est_peak_rss_bytes": rss},
              "n": n, "m": m, "entry": entry}
    return calibrated, record
