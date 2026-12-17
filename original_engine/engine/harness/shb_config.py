"""Configuration and path policy for the offline plugin harness.

Production defaults are pinned here (paths and SHA-256 of the frozen P1 queue and the registry).
Tests pass ``--config <json>`` (or env ``SHB_OFFLINE_CONFIG``) to point every input at a temp tree.
All writes must go through ``ensure_under_root``: the sidecar root is the only writable location.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

from shb_io import GateFail, canonical_sha256

HARNESS_DIR = Path(__file__).resolve().parent
SIDECAR = HARNESS_DIR.parent
OFFLINE_ENG = SIDECAR.parent
INVENTORY = OFFLINE_ENG.parent
P0 = OFFLINE_ENG / "p0_execution_unlock_20261207"
P1 = OFFLINE_ENG / "p1_multi_method_expansion_20261207"
P0_SRC = P0 / "src"

GiB = 1024 ** 3

DEFAULTS: dict[str, Any] = {
    "root": str(SIDECAR),
    "methods_dir": str(SIDECAR / "methods"),
    # P4 V3.2 (researcher gate R6-2): Base Queue + Additive Extension Queue. The first 12,997 rows of the merged file are
    # byte-identical to the canonical P1 queue (sha af04f64e...); 812 extension rows follow (450 SHCE parameter variants,
    # 362 gate-resolution rows). Provenance: queue_v3_2/EXTENSION_PROVENANCE_V3_2.csv, QUEUE_V3_2_MANIFEST.json.
    "queue_path": str(SIDECAR / "queue_v3_2" / "MERGED_QUEUE_V3_2.csv"),
    "queue_sha256": "164f8cecd6e3443bb354203a3823875120f0b5fd7b06e8b4118884d6ae984fc4",
    "base_queue_path": str(P1 / "evidence" / "UPDATED_RUN_QUEUE_P1_POST_RSH_V3C_12997.csv"),
    "base_queue_sha256": "af04f64e145414e92a2a637d986f82109ee74ac33faf55ba4a9c0c46de8fdc43",
    "registry_path": str(INVENTORY / "closure_20261207_data_preflight" / "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv"),
    "registry_sha256": "0581ec541f97a0fe84f52fcbd018fa68b4bedbcd102b44164856bea524c5eb83",
    "p0_root": str(P0),
    "p0_src": str(P0_SRC),
    "native_code_base": str(INVENTORY.parent),  # base of relative SOURCE native_code_sha256 paths (registry convention)
    "pilot_window": "year_2016",
    "lane": {
        "current_blocking_gates": "RESOURCE;EXECUTOR",
        "status_after_p1": "BLOCKED",
        "network_layer": "assignee_projection",
    },
    # P3 lanes: a BLOCKED queue row is admitted by the FIRST lane whose gates/layers match (order matters).
    # ASSIGNEE_P0_GRAPH is the original lane (P0 frozen assignee graph); SIDECAR_NETWORK_P3 admits any layer
    # only when S\networks holds a verified PASS network for (layer, window) (see shb_graph_sidecar).
    "lanes": [
        {"lane_id": "ASSIGNEE_P0_GRAPH", "network_source": "p0_assignee_graph", "status_after_p1": "BLOCKED",
         "current_blocking_gates": ["RESOURCE;EXECUTOR"], "network_layers": ["assignee_projection"]},
        {"lane_id": "SIDECAR_NETWORK_P3", "network_source": "sidecar_network", "status_after_p1": "BLOCKED",
         "current_blocking_gates": ["NETWORK;RESOURCE;EXECUTOR", "RESOURCE;EXECUTOR"], "network_layers": None},
    ],
    "networks_dir": "",  # "" = <root>\networks
    "network_manifest_glob": "NETWORK_MANIFEST*.csv",
    "cohort_csv_path": str(OFFLINE_ENG / "production_cohort_window_fingerprints_20261207" / "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv"),
    "cohort_id": "ALL_UTILITY",
    # P4: V3.1 = P3_V2 rows byte-identical + 6 methods adopted by ADDENDUM_INDEPENDENT_AUDIT_P4_V3.md
    # (BC_redundancy_binary rejected; see REGISTRY_ADDENDUM_P4_V3_1_BUILD_RECEIPT.json)
    # P4 V3.2 = V3.1 rows byte-identical + 24 rows adopted by ADDENDUM_INDEPENDENT_AUDIT_P4_V3_2.json (R1).
    # P4 V3.3 R2 = V3.2 rows byte-identical + 2 CPC strength rows + 12 SHCE_GH20 rows adopted by
    # ADDENDUM_INDEPENDENT_AUDIT_P4_V3_3(.json, _R2.json); SHCE_GH20_* are parameter variants, not distinct methods.
    # P4 V3.4 (CANDIDATE, not released) = V3.3 R2 rows byte-identical + re-grant rows for plugins whose sha256 changed
    # (layer extension only; compute path unchanged) + new candidate rows (R12-B2 citation, R12-B3 N-15, R12-B5-M M1,
    # R12-B4 Opsahl).  Release requires ADDENDUM_INDEPENDENT_AUDIT_P4_V3_4.json PASS for this exact file sha.
    "registry_addendum_path": str(SIDECAR / "methods_decisions" / "REGISTRY_ADDENDUM_P4_V3_4.csv"),
    # pin; empty, missing file or a different sha => no addendum grant on any lane (fail closed)
    "registry_addendum_sha256": "3c7aeb8723f4a2e96d44a45efa3e7ae1aa4528917d6cd6ca81c80c18dd467b8a",
    "registry_addendum_status": "PASS_METHOD_SPECIFIC_P3_ADDENDUM",
    "addendum_method_allowlist": ["ego_betweenness", "ISH_degree_weighted", "RSH_binary_sociocentric", "JS_seven_count_O1",
                                  "P", "Q", "PQ", "JS_seven_binary_O1", "BC_effective_size_binary", "BC_constraint_dyadic",
                                  "HIS", "MaxD_objective_restricted", "shortest_bypass_rho", "walk_discounted_quality",
                                  "degree", "density", "clustering_closure", "open_triads", "strength",
                                  "covariance_variance_attribution", "hierarchy",
                                  "SHCE_GH20_dmax10_eta0_gamma0", "SHCE_GH20_dmax10_eta0_gamma05", "SHCE_GH20_dmax10_eta0_gamma1", "SHCE_GH20_dmax10_eta05_gamma0", "SHCE_GH20_dmax10_eta05_gamma05", "SHCE_GH20_dmax10_eta05_gamma1",
                                  # V3.4 candidates (R12-B5-M M1 primary; R12-B4 Opsahl x assignee_patent_incidence)
                                  "row_stochastic_membership", "alter_composition", "alter_heterogeneity",
                                  "Opsahl_native_closure"],
    # V3.4 (R12-B2 OQ-V34-01, R12-B3 OQ1): pinned input-layer bindings (shb_input_binding); a defective file blocks
    # every sidecar row (fail closed).  Absent key = V3.3 behaviour (no binding).
    "input_layer_bindings": {"path": str(SIDECAR / "methods_decisions" / "INPUT_LAYER_BINDINGS_P4_V3_4.csv"),
                             "sha256": "0e751d895fe47aed16f80a942998475becbd389181f96bfd72bef9be577d6bd5"},
    # V3.4 (R12-RES Q5 default): measured prepare-process RSS above the supervisor prepare budget -> stays blocked
    "prepare_rss_risk_blocks": [
        {"method_id": "strength", "network_layer": "CPC_group_projection", "window_classes": ["rolling3", "rolling5", "pooled"],
         "evidence": "p4_r11/resource/v34_candidate sandbox prepare peak 8444940288B>6GiB(OPEN_QUESTIONS_v34 Q5)"},
        {"method_id": "tie_concentration_effect", "network_layer": "CPC_group_projection",
         "window_classes": ["rolling3", "rolling5", "pooled"], "code": "DECISION_R12_B5_T_ITEM4",
         "evidence": "RESEARCHER_DECISIONS_P4 R12-B5-T item 4 resource-blocked 15 cells stay BLOCKED"},
    ],
    # V3.4 R2 (AUDIT_V3_4 H-1 / H-2): no CPC_group rolling/pooled prepare loads its graph unless that exact
    # (method, layer, window) prepare was measured under the prepare budget minus the precheck headroom
    # (``prepare_measured_under_budget``: {"method_id", "network_layer", "window_id", "peak_rss_bytes", "evidence_path",
    # "evidence_sha256"}).  No cap is changed; the refused cells are listed in the R2 re-prepare reconciliation.
    "prepare_unmeasured_blocks": [
        {"network_layer": "CPC_group_projection", "window_classes": ["rolling3", "rolling5", "pooled"],
         "code": "PREPARE_RSS_UNMEASURED",
         "evidence": "AUDIT_V3_4 H-1/H-2 full re-prepare peak 8646725632B>6GiB wall>7200s (p4_r11/v34_audit/AUDIT_V3_4.json)"},
    ],
    "prepare_measured_under_budget": [],
    # V3.4 R2 (AUDIT_V3_4 M-1): layers each registry-PASS method had in V3.3 (live V3.3 plugin DOMAIN network_layers;
    # assignee_projection always).  A registry-PASS method on any other sidecar layer key (bound input key, else queue
    # layer) needs a RECORD_ONLY_REGISTRY_PASS_NEW_LAYER addendum row (shb_bindings.registry_new_layer_record).
    "registry_pass_v33_layers": {"Jaccard": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "O_over_E_independence": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "articulation": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "association_strength": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "bridges": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "category_specific_brokerage": ["assignee_projection"], "constraint_binary": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "constraint_count": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "constraint_directed_symmetrized": ["assignee_projection", "citation_directed"], "constraint_fractional": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "constraint_maximum_conjecture_binary": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "constraint_minimum_binary": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "consultant": ["assignee_projection"], "coordinator": ["assignee_projection"], "cosine": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "dyadic_component": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "efficiency": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "expected_brokerage": ["assignee_projection"], "fractional_brokerage": ["assignee_projection"], "gatekeeper": ["assignee_projection"], "inclusion_index": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "inverse_degree_effect": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "liaison": ["assignee_projection"], "local_constraint": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "normalized_constraint_binary": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "raw_directed_brokerage": ["assignee_projection"], "redundancy": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "representative": ["assignee_projection"], "three_term_decomposition": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"], "tie_concentration_effect": ["assignee_projection"], "triadic_quadratic_components": ["CPC_group_projection", "CPC_subclass_projection", "assignee_projection", "inventor_projection"]},
    # lanes that may use addendum grants; on ASSIGNEE_P0_GRAPH the grant replaces only the method gate (every P0
    # graph / cohort / release / queue-row binding is enforced exactly as for registry-gated methods)
    "addendum_lanes": ["SIDECAR_NETWORK_P3", "ASSIGNEE_P0_GRAPH"],
    # M2 (round 9): explicit state precedence. Pinned, immutable V3.3 R2 view + sidecar; any defect blocks every row.
    "m2_effective_status": {
        "view_path": str(SIDECAR / "p4_staging_m2" / "EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv"),
        "view_sha256": "f3ec1f206bfbfbdcc00acf64dea3a3685f21ab063b94ffa40595e2d8308457af",
        "sidecar_path": str(SIDECAR / "p4_staging_m2" / "ADJUDICATION_SIDECAR_V3_3_R2.csv"),
        "sidecar_sha256": "d1c87d0f32e9b52dd01ac2c7b2bf8eb21f341426c4387816cd90dd43b048b89b",
        "queue_sha256": "164f8cecd6e3443bb354203a3823875120f0b5fd7b06e8b4118884d6ae984fc4",
    },
    "window_label_map": {"2016": "year_2016"},
    "disk_reserve_bytes": 12 * GiB,
    "default_output_bytes_per_row": 400,
    # V3.4 (R12-RES): per_edge recalibrated for the compact one-mode undirected loader (shb_graph_sidecar._undirected):
    # measured peak 1,784,958,976 B at 40,529,143 edges / 226,433 nodes and 494,608,384 B at 8,339,697 edges (CPC_group
    # pooled_2016_2025 / year_2016; v34_candidate runs); 64 B/edge keeps >= 1.8x margin on the measured slope.
    # per_arc / per_incidence unchanged (directed and two-mode loaders unchanged).
    "graph_load_bytes": {"base": 300 * 1024 * 1024, "per_node": 300, "per_edge": 64, "per_arc": 420, "per_incidence": 260},
    # V3.4 (R12-RES point 4): the pre-load precheck in prepare_cells refuses to load a graph whose load estimate exceeds
    # the largest cap the cell could ever get (default or layer tier) or the prepare process budget minus this headroom
    # (domain inputs + plugin estimate are built in the same prepare process).
    "graph_load_precheck": {"prepare_headroom_bytes": 2 * GiB},
    # V3.4 (R12-RES points 1-3): exact streaming graph mode for these pair-level plugins (sha256-pinned) on sidecar
    # lanes; their pair_rows / sidecar oracle helpers are pinned too.  See shb_streaming.py.
    "streaming_graph_mode": {
        "rows_per_chunk": 262144,
        "network_sources": ["sidecar_network"],
        "methods": {
            "Jaccard": "d9e2ee080050be41cf3dd30c0f00e5dcceb0c1e14850d53d689ddd523e93f60e",
            "O_over_E_independence": "4cfcf080c639cbdddbe30872d3a5ff11657a12cb5c9bdb28d14c4c0783612231",
            "association_strength": "65dbaf853d0f16824d681719f617bb01d3a2ec441e14571264ef4e2b669767bf",
            "cosine": "b34e52caf38a81226fa70be2ddc2aefc061ca804b6a640b18a805829c3455a34",
            "inclusion_index": "9f2967e650bb52d9b84156e161ae17e5e66c0484ec7a2b5cab65577ffae23a98",
        },
        "helpers": {
            "_bridge_cooc_common.py": "caf8390b804f65739f1f6da0996b2a4f3ba57865f51c90d80d56657e99731c48",
            "_layer_sidecar_p3.py": "886dda66a24434e2cdad9a51c68923589fd7faee62cd5490c6bfcb31eb3e3f33",
        },
    },
    "registry_gate": {
        "inventory_status": "IMPLEMENTED_VALIDATED",
        "formula_status": "VERIFIED",
        "closure_validation_status": "PASS_METHOD_SPECIFIC",
    },
    "release_expectation": {
        "status": "PASS_FOR_ARCHIVE_SOURCE_AND_DATA_CUTOFF",
        "release_date": "2026-04-14",
        "data_as_of": "2025-12-31",
    },
    "caps": {
        "max_rss_bytes": 4 * GiB,
        "max_wall_seconds": 1800,
        "max_cpu_seconds": 1800,
        "parallel_workers": 1,
    },
    # P4 resource tiers: a cell whose ONLY preflight failure is the default RSS cap may run under a higher, explicitly
    # authorised cap on the listed layers. Such cells are exclusive (nothing else runs beside them), need a system
    # RAM + commit margin at launch and during the run (else BLOCKED_RESOURCE), and the first one is a tier pilot:
    # no other tier cell starts before it is accepted with its memory trace inside the margin. Wall/CPU caps unchanged.
    "resource_tiers": [
        {
            "tier_id": "P4_CPC_GROUP_12GIB_SINGLE_WORKER",
            "network_layers": ["CPC_group_projection"],
            "max_rss_bytes": 12 * GiB,
            "exclusive": True,
            "system_available_margin_bytes": 6 * GiB,
            "commit_headroom_margin_bytes": 6 * GiB,
            "tier_pilot_required": True,
        },
    ],
    "checkpoint_chunk_nodes": 4096,
    "oracle_sample_seed": 20261208,
    "oracle_min_units": 2000,
    "production_graph": True,
    "supervisor": {
        "max_parallel": 4,
        "ram_fraction": 0.6,
        "poll_seconds": 2.0,
        "heartbeat_seconds": 10.0,
        "plan_seconds": 60.0,
        "transient_max_retries": 3,
        "backoff_base_seconds": 30.0,
        "snapshot_min_interval_seconds": 600.0,
        "wall_margin_seconds": 120.0,
        "prepare_wall_seconds": 7200.0,
        "prepare_rss_bytes": 6 * GiB,
        "accept_wall_seconds": 900.0,
        "accept_rss_bytes": 2 * GiB,
        "min_reservation_bytes": 512 * 1024 * 1024,
        "tier_settle_seconds": 15.0,  # idle time after the last child ends before a tier cell's margin is evaluated
        "child_priority": "below_normal",
        "python_exe": "",
    },
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Defaults, optionally overridden by a JSON file (arg first, then env SHB_OFFLINE_CONFIG)."""
    source = path or os.environ.get("SHB_OFFLINE_CONFIG") or None
    cfg = copy.deepcopy(DEFAULTS)
    if source:
        override = json.loads(Path(source).read_text(encoding="utf-8-sig"))
        cfg = _merge(cfg, override)
        cfg["config_path"] = str(Path(source).resolve())
    else:
        cfg["config_path"] = None
    cfg["config_sha256"] = canonical_sha256({k: v for k, v in cfg.items() if k != "config_path"})
    return cfg


_EXTENDED_PREFIX = "\\\\?\\"
_EXTENDED_UNC_PREFIX = "\\\\?\\UNC\\"


def real_path(path: str | os.PathLike[str]) -> Path:
    """Path.resolve() without the Windows extended-length prefix.

    On Windows, realpath() can return an extended-length (backslash-backslash-?-backslash) prefixed path when a
    parent directory is being created concurrently by another process (observed with two parallel attempts of one
    cell); the prefix is stripped so containment checks compare like with like.
    """
    text = str(Path(path).resolve())
    if text.startswith(_EXTENDED_UNC_PREFIX):
        text = "\\\\" + text[len(_EXTENDED_UNC_PREFIX):]
    elif text.startswith(_EXTENDED_PREFIX):
        text = text[len(_EXTENDED_PREFIX):]
    return Path(text)


def root(cfg: dict[str, Any]) -> Path:
    return real_path(cfg["root"])


def ensure_under_root(cfg: dict[str, Any], path: str | os.PathLike[str]) -> Path:
    """Refuse any write target outside the sidecar root (protects P0, P1 and all older folders)."""
    resolved = real_path(path)
    base = root(cfg)
    norm_resolved, norm_base = os.path.normcase(str(resolved)), os.path.normcase(str(base))
    if norm_resolved != norm_base and not norm_resolved.startswith(norm_base.rstrip("\\/") + os.sep):
        raise GateFail("WRITE_OUTSIDE_SIDECAR_ROOT_REFUSED", str(resolved))
    return resolved


def ensure_p0_importable(cfg: dict[str, Any]) -> None:
    src = str(Path(cfg["p0_src"]).resolve())
    if src not in sys.path:
        sys.path.insert(0, src)


def cells_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "cells"


def attempts_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "attempts"


def accepted_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "accepted"


def state_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "state"


def logs_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "logs"


def evidence_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "evidence"


def registry_out_dir(cfg: dict[str, Any]) -> Path:
    return root(cfg) / "registry"


def networks_dir(cfg: dict[str, Any]) -> Path:
    return Path(cfg["networks_dir"]) if cfg.get("networks_dir") else root(cfg) / "networks"


def registry_addendum_path(cfg: dict[str, Any]) -> Path:
    if cfg.get("registry_addendum_path"):
        return Path(cfg["registry_addendum_path"])
    return root(cfg) / "methods_decisions" / "REGISTRY_ADDENDUM_P3_V2.csv"


def harness_code_paths() -> list[Path]:
    """Harness files whose hashes are bound into every cell manifest."""
    names = ("shb_io.py", "shb_config.py", "shb_plugin.py", "shb_bindings.py", "shb_graph_sidecar.py", "shb_cells.py", "shb_prune.py",
             "cell_exec.py", "accept_cells.py", "shb_effective_status.py", "shb_streaming.py", "shb_resource_calibration.py",
             "shb_input_binding.py")
    return [HARNESS_DIR / name for name in names]


def p0_code_paths(cfg: dict[str, Any]) -> list[Path]:
    src = Path(cfg["p0_src"])
    return [src / name for name in ("cell_runner.py", "production_graph.py", "sparse_local_constraint.py", "benchmark_executor.py")]


def safe_component(value: str) -> str:
    """Path component for a method/window/run id; rejects separators and traversal."""
    if not value or any(ch in value for ch in '\\/:*?"<>|') or value in (".", "..") or value.strip() != value:
        raise GateFail("UNSAFE_PATH_COMPONENT", repr(value))
    return value
