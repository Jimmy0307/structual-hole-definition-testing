"""Create hash-bound cell manifests, resource preflight and pre-run contract receipts for every plugin cell.

For each plugin in S\\methods (importable, METHOD_ID == file stem) whose method passes the exact registry gate
and has rows in the lane (PLUGIN_INTERFACE.md §1), one cell is prepared per lane window plus the pilot window.
Idempotent: a cell whose binding (plugin/code/input hashes, parameters, caps, upstream bindings) is unchanged keeps
its latest version; a changed binding creates v(n+1); nothing is ever overwritten.

Pilot selection (audit C1, researcher decision round 8): an ACCEPTED cell is never re-prepared (the pilot window
included). Per group, an accepted pilot whose four contract hashes (method code, parameters, binding contract, network
input; shb_pilot_contract) equal the current ones and whose window has a queue row is reused: its window stays the
pilot and no new pilot is prepared. Otherwise the pilot is the first unaccepted QUEUE-ROW annual window that passes
every prepare gate (then rolling / pooled); its twice-run acceptance is also its production result. A pilot-only
window (no queue row, e.g. a configured pilot_window absent from the queue) is never a pilot (coordinator ruling R2).
No unaccepted queue-row window -> NO_NEW_WORK; pending windows without any gate-passing candidate ->
BLOCKED_BINDING_VALIDATION (fail closed).

Usage:  python -B prepare_cells.py [--config cfg.json] [--method M ...] [--window W ...]
Exit:   0 done (individual cells may be BLOCKED, see receipts); 3 global gate fail; 5 transient I/O.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shb_io import (  # noqa: E402
    EXIT_PASS, GateFail, canonical_sha256, classify_exception, emit, file_record, install_offline_guard,
    limit_native_threads, sha256_bytes, sha256_file, utc_now, utc_stamp, verify_records, write_once_bytes, write_once_json,
)

limit_native_threads()
install_offline_guard()

import psutil  # noqa: E402

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_graph_sidecar as sidecar  # noqa: E402
import shb_input_binding as inbind  # noqa: E402  (V3.4 R12-B2 OQ-V34-01 / R12-B3 OQ1)
import shb_pilot_contract as contract  # noqa: E402
import shb_pilot_gates as gates  # noqa: E402
import shb_plugin as plug  # noqa: E402
import shb_resource_calibration as calib  # noqa: E402  (V3.4 R12-RES point 5)
import shb_streaming as stream  # noqa: E402  (V3.4 R12-RES points 1-3)
from shb_config import (  # noqa: E402
    ensure_under_root, harness_code_paths, load_config, logs_dir, p0_code_paths, registry_addendum_path, registry_out_dir, root,
)


def _queue_binding(cfg: dict[str, Any], queue_sha: str, row: dict[str, str] | None, method_id: str, window_id: str,
                   lane: dict[str, Any], mapping: dict[str, Any] | None) -> dict[str, Any]:
    base = {"source_queue_path": str(Path(cfg["queue_path"])), "source_queue_sha256": queue_sha}
    sidecar_extra = {"lane_id": lane["lane_id"], "window_label_mapping": mapping} if bind.is_sidecar(lane) else {}
    if row is None:
        return {
            **base,
            "queue_row_present": False,
            "queue_cell_id": None,
            "reason": "PILOT_WINDOW_HAS_NO_LANE_ROW_FOR_METHOD; pilot result is never counted in the queue",
            "method_id": method_id,
            "window_label_in_queue": window_id,
            **sidecar_extra,
        }
    return {
        **base,
        "queue_row_present": True,
        "queue_cell_id": row[bind.QUEUE_ID_FIELD],
        "row_sha256": canonical_sha256(row),
        "method_id": row["method_id"],
        "window_label_in_queue": row["window"],
        "network_layer": row["network_layer"],
        "method_validation_gate": row["method_validation_gate"],
        "current_blocking_gates": row["current_blocking_gates"],
        "status_after_p1": row["status_after_p1"],
        **sidecar_extra,
    }


def _resource_limits(cfg: dict[str, Any]) -> dict[str, Any]:
    caps = cfg["caps"]
    return {
        "max_rss_bytes": int(caps["max_rss_bytes"]),
        "max_wall_seconds": float(caps["max_wall_seconds"]),
        "max_cpu_seconds": float(caps["max_cpu_seconds"]),
        "parallel_workers": int(caps["parallel_workers"]),
        "checkpoint_chunk_nodes": int(cfg["checkpoint_chunk_nodes"]),
        "transient_io_retry_owner": "supervisor (max 3, exit code 5 only)",
        # binds the tier policy into every cell: a tier change re-prepares cells instead of keeping stale decisions
        "resource_tiers_sha256": canonical_sha256(cfg.get("resource_tiers") or []),
    }


def _applicable_tier(cfg: dict[str, Any], core: dict[str, Any], estimate: dict[str, Any], reasons: list[str]) -> dict[str, Any] | None:
    """The configured tier for this cell, if the default RSS cap is its ONLY preflight failure and the estimate fits."""
    if not reasons or not all(r.startswith("BLOCKED_RESOURCE:RSS:") for r in reasons):
        return None
    tier = cells.tier_for_layer(cfg, core["network_layer"])
    if tier is None or int(estimate["est_peak_rss_bytes"]) > int(tier["max_rss_bytes"]):
        return None
    return tier


def build_core(cfg, group, window_id, module, plugin_path, code_records, extra_inputs, context, queue_binding, registry_binding, base_inputs):
    kind = cells.KIND_PILOT if window_id == group["pilot_selection"]["pilot_window"] else cells.KIND_PRODUCTION
    core = {
        "schema": cells.MANIFEST_SCHEMA,
        "method_id": group["method_id"],
        "window_id": window_id,
        "cell_kind": kind,
        "queue_binding": queue_binding,
        "registry_binding": registry_binding,
        "plugin": {"path": str(plugin_path), "sha256": sha256_file(plugin_path), "plugin_version": module.PLUGIN_VERSION},
        "parameters": module.PARAMETERS,
        "parameter_sha256": plug.parameter_sha256(module),
        "domain": module.DOMAIN,
        "source": module.SOURCE,
        "unit_level": plug.unit_level(module),
        "output_columns": list(module.OUTPUT_COLUMNS),
        "code_hashes": code_records,
        "input_hashes": base_inputs + context["input_records"] + extra_inputs,
        "resource_limits": _resource_limits(cfg),
        "oracle_sample_seed": int(cfg["oracle_sample_seed"]),
        "oracle_min_units": int(cfg["oracle_min_units"]),
        "production_graph": bool(cfg["production_graph"]),
        **bind.context_core(context),
        "cell_group": group["group"],
        "network_layer": group["layer"],
        "graph_type": group["graph_type"],
        "lane_id": group["lane"]["lane_id"],
        "pilot_selection": group["pilot_selection"],
    }
    # V3.4: authorised pair-level plugins run in the exact streaming graph mode; the mode record is part of the core
    # (binding_sha256; pilot contract: unclassified core key = CONTRACT).  Absent key = V3.3 execution.
    mode = stream.execution_mode_for(cfg, core["method_id"], core["plugin"]["sha256"], core["unit_level"],
                                     (core.get("graph_expectation") or {}).get("source"))
    if mode is not None:
        core["execution_mode"] = mode
    # V3.4: the queue layer stays the cell's network_layer / group; a bound input network is recorded explicitly
    # (absent key = unbound, V3.3 core).  Pilot contract: CONTRACT (shb_pilot_contract).
    if group.get("input_binding"):
        core[inbind.CORE_KEY] = group["input_binding"]
    return core


class GraphCache:
    """One frozen graph in memory at a time (prepare walks (layer, window) in order)."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.key: tuple[str, str, str] | None = None
        self.graph: dict[str, Any] | None = None
        self.load_seconds = 0.0

    def get(self, core: dict[str, Any]) -> dict[str, Any]:
        expectation = core["graph_expectation"]
        # V3.4.1: the key is the WHOLE verified expectation (not only source + fingerprint), so a graph loaded and
        # verified for one expectation is never handed to a cell that expects another (same network, e.g. a different
        # graph layer / type).  Real cells sharing one network have identical expectations: hits are unchanged.
        key = (str(expectation.get("source", "p0")), core["network_fingerprint_sha256"], canonical_sha256(expectation))
        if self.key != key:
            self.graph = None
            start = time.perf_counter()
            self.graph = bind.load_graph(self.cfg, expectation, core["window_id"])
            self.load_seconds = time.perf_counter() - start
            self.key = key
        assert self.graph is not None
        return self.graph


class DiskModel:
    """Per-cell disk preflight: est_output_bytes = rows x bytes/row (plugin estimate_work extra keys first, else a
    factor measured on the accepted assignee outputs, else the configured default)."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self._factor: tuple[float | None, dict[str, Any]] | None = None

    def free_bytes(self) -> int:
        return int(psutil.disk_usage(str(root(self.cfg))).free)

    def measured_factor(self) -> tuple[float | None, dict[str, Any]]:
        """max over accepted assignee cells of (2 x (gz + parquet) + uncompressed rows) / rows (attempt + accepted copy)."""
        if self._factor is None:
            best, used = None, 0
            for path in sorted((root(self.cfg) / "accepted").glob(f"*/*/{cells.ACCEPTED_NAME}")):
                if "@" in path.parent.parent.name:
                    continue
                try:
                    outputs = {o["kind"]: o for o in bind.read_json(path).get("accepted_outputs", [])}
                    gz, pq_ = outputs["rows_jsonl_gz"], outputs["result_parquet"]
                    rows = int(gz["rows"])
                    with open(gz["path"], "rb") as stream:
                        stream.seek(-4, 2)
                        isize = int.from_bytes(stream.read(4), "little")
                except (OSError, KeyError, ValueError, TypeError):
                    continue
                if rows <= 0:
                    continue
                used += 1
                ratio = (2 * (int(gz["bytes"]) + int(pq_["bytes"])) + isize) / rows
                best = ratio if best is None else max(best, ratio)
            self._factor = (best, {"accepted_assignee_cells_measured": used})
        return self._factor

    def estimate(self, estimate: dict[str, Any], graph: dict[str, Any], level: str) -> dict[str, Any]:
        extra = estimate.get("extra") or {}
        if isinstance(extra.get("est_output_bytes"), (int, float)) and not isinstance(extra.get("est_output_bytes"), bool):
            return {"est_output_bytes": int(extra["est_output_bytes"]), "source": "plugin.estimate_work.est_output_bytes"}
        if isinstance(extra.get("est_output_rows"), int):
            rows, rows_source = int(extra["est_output_rows"]), "plugin.estimate_work.est_output_rows"
        elif level in ("node", "auto"):
            rows, rows_source = int(graph["node_count"]), "graph.node_count"
        elif level == "edge_list":
            rows, rows_source = int(graph["edge_count"]), "graph.edge_count"
        else:
            rows, rows_source = int(estimate["work_units"]), "estimate.work_units"
        if isinstance(extra.get("est_output_bytes_per_row"), (int, float)) and not isinstance(extra.get("est_output_bytes_per_row"), bool):
            per_row, per_source = float(extra["est_output_bytes_per_row"]), "plugin.estimate_work.est_output_bytes_per_row"
        else:
            factor, info = self.measured_factor()
            if factor is not None:
                per_row, per_source = factor, f"measured_accepted_assignee_outputs:{info['accepted_assignee_cells_measured']}"
            else:
                per_row, per_source = float(self.cfg["default_output_bytes_per_row"]), "config.default_output_bytes_per_row"
        return {"est_output_bytes": int(rows * per_row), "rows": rows, "rows_source": rows_source,
                "bytes_per_row": round(per_row, 3), "bytes_per_row_source": per_source}


def _cell_result(core_or_ids: dict[str, Any], action: str, version: int | None, state: str, **extra: Any) -> dict[str, Any]:
    return {"method_id": core_or_ids["method_id"], "cell_group": core_or_ids.get("cell_group", core_or_ids["method_id"]),
            "window_id": core_or_ids["window_id"], "action": action, "version": version, "state": state, **extra}


def _blocked(cfg, vdir: Path, core: dict[str, Any], status: str, codes: list[str], detail: dict[str, Any]) -> None:
    receipt = {
        "schema": "shb-offline-cell-blocked-receipt/1",
        "status": status,
        "codes": codes,
        "method_id": core["method_id"],
        "window_id": core["window_id"],
        "cell_group": core["cell_group"],
        "network_layer": core["network_layer"],
        "lane_id": core["lane_id"],
        "cell_kind": core["cell_kind"],
        "queue_cell_id": core["queue_binding"].get("queue_cell_id"),
        "binding_sha256": cells.binding_sha256(core),
        "plugin_sha256": core["plugin"]["sha256"],
        "created_utc": utc_now(),
        "detail": detail,
        "never_retried_automatically": True,
    }
    write_once_json(ensure_under_root(cfg, vdir / cells.BLOCKED_NAME), receipt)


def block_simple_cell(cfg, ids: dict[str, Any], status: str, code: str, binding_payload: dict[str, Any],
                      detail: dict[str, Any]) -> dict[str, Any]:
    """BLOCKED cell without a manifest core (invalid plugin, layer/graph-type outside the plugin domain).

    Idempotent: keyed on a small binding (no harness code for domain blocks), so unchanged refusals are KEPT.
    ``ids`` = {method_id, cell_group, window_id, network_layer, lane_id, cell_kind}.
    """
    root_dir = root(cfg)
    group, window_id = ids["cell_group"], ids["window_id"]
    binding = canonical_sha256({"kind": status, **binding_payload, "cell_group": group, "window_id": window_id})
    latest = cells.latest_complete(root_dir, group, window_id)
    if latest is not None and latest[2] == "BLOCKED" and bind.read_json(latest[1] / cells.BLOCKED_NAME).get("binding_sha256") == binding:
        return _cell_result(ids, "KEPT", latest[0], "BLOCKED", codes=[code])
    version = cells.next_version(root_dir, group, window_id)
    vdir = ensure_under_root(cfg, cells.version_dir(root_dir, group, window_id, version))
    vdir.mkdir(parents=True, exist_ok=False)
    write_once_json(ensure_under_root(cfg, vdir / cells.BLOCKED_NAME), {
        "schema": "shb-offline-cell-blocked-receipt/1", "status": status, "codes": [code], **ids,
        "binding_sha256": binding, "created_utc": utc_now(), "detail": {**binding_payload, **detail},
        "never_retried_automatically": True,
    })
    return _cell_result(ids, "CREATED", version, "BLOCKED", codes=[code])


def _disk_block_cleared(cfg, record: dict[str, Any], disk: DiskModel) -> bool:
    """Disk refusals are not sticky: re-evaluated at every prepare against the recorded output estimate."""
    codes = record.get("codes") or []
    if record.get("status") != "BLOCKED_RESOURCE_PREFLIGHT" or not codes or not all(c.startswith("BLOCKED_RESOURCE:DISK") for c in codes):
        return False
    est = int((record.get("detail") or {}).get("disk_estimate", {}).get("est_output_bytes", 0))
    return disk.free_bytes() - est >= int(cfg["disk_reserve_bytes"])


def _resource_reasons(cfg, limits: dict[str, Any], estimate: dict[str, Any], disk_estimate: dict[str, Any], free: int) -> list[str]:
    reasons = []
    if estimate["est_peak_rss_bytes"] > limits["max_rss_bytes"]:
        reasons.append(f"BLOCKED_RESOURCE:RSS:est={estimate['est_peak_rss_bytes']},cap={limits['max_rss_bytes']}")
    if estimate["est_seconds"] > limits["max_wall_seconds"]:
        reasons.append(f"BLOCKED_RESOURCE:WALL:est_seconds={estimate['est_seconds']:.1f},cap={limits['max_wall_seconds']:.0f}")
    if estimate["est_seconds"] > limits["max_cpu_seconds"]:
        reasons.append(f"BLOCKED_RESOURCE:CPU:est_seconds={estimate['est_seconds']:.1f},cap={limits['max_cpu_seconds']:.0f}")
    reserve = int(cfg["disk_reserve_bytes"])
    if free - disk_estimate["est_output_bytes"] < reserve:
        reasons.append(f"BLOCKED_RESOURCE:DISK:free={free},est_output={disk_estimate['est_output_bytes']},reserve={reserve}")
    return reasons


def _graph_load_precheck(cfg, core: dict[str, Any], load_estimate: int) -> dict[str, Any]:
    """V3.4 pre-load precheck: never load a graph that cannot fit any cap of this cell or the prepare budget."""
    cap_any = gates.max_cap_now(cfg, core["network_layer"])
    budget = int(cfg["supervisor"]["prepare_rss_bytes"]) - int(cfg["graph_load_precheck"]["prepare_headroom_bytes"])
    reasons = []
    if load_estimate > cap_any:
        reasons.append(f"BLOCKED_RESOURCE:GRAPH_LOAD_RSS:est={load_estimate},cap={cap_any}")
    if load_estimate > budget:
        reasons.append(f"BLOCKED_RESOURCE:GRAPH_LOAD_RSS_PREPARE:est={load_estimate},prepare_budget={budget}")
    return {"graph_load_estimate_bytes": int(load_estimate), "largest_cap_bytes": int(cap_any),
            "prepare_budget_bytes": budget, "coefficients": dict(cfg["graph_load_bytes"]), "reasons": reasons}


def _prepare_rss_risk(cfg, core: dict[str, Any]) -> str | None:
    """V3.4: (method, layer, window class) combinations that researcher decisions keep resource-blocked stay blocked
    before any graph load (config ``prepare_rss_risk_blocks``): R12-RES Q5 (PREPARE process measured above the
    supervisor prepare budget; default code PREPARE_PROCESS_RSS_RISK) and R12-B5-T item 4 / OQ3 (entry ``code``)."""
    wclass = core["window_id"].split("_")[0]
    for entry in cfg.get("prepare_rss_risk_blocks", []):
        if (entry["method_id"] == core["method_id"] and entry["network_layer"] == core["network_layer"]
                and wclass in entry["window_classes"]):
            return f"BLOCKED_RESOURCE:{entry.get('code') or 'PREPARE_PROCESS_RSS_RISK'}:{entry['evidence']}"
    return None


UNMEASURED_DEFAULT_CODE = "PREPARE_RSS_UNMEASURED"


MEASURED_EVIDENCE_FIELDS = ("method_id", "network_layer", "window_id", "peak_rss_bytes", "plugin_sha256")


def _measured_evidence_ok(cfg, entry: dict[str, Any], core: dict[str, Any]) -> bool:
    """V3.4.1 (AUDIT_V3_4 R2-L-1): an allowlist entry counts only if its evidence file resolves under S, has exactly the
    entry's ``evidence_sha256``, and records the same method / layer / window / peak / plugin sha256 as the entry, and
    that plugin sha256 is the cell's current plugin.  Anything else keeps the refusal (fail closed, no exception)."""
    path_text, want = str(entry.get("evidence_path") or ""), str(entry.get("evidence_sha256") or "")
    plugin_now = (core.get("plugin") or {}).get("sha256")
    if not path_text or len(want) != 64 or not plugin_now or entry.get("plugin_sha256") != plugin_now:
        return False
    path = Path(path_text)
    try:
        resolved = ensure_under_root(cfg, path if path.is_absolute() else root(cfg) / path)
        if not resolved.is_file() or sha256_file(resolved) != want:
            return False
        record = bind.read_json(resolved)
    except (GateFail, OSError, ValueError):
        return False
    return isinstance(record, dict) and all(record.get(k) == entry.get(k) for k in MEASURED_EVIDENCE_FIELDS)


def _measured_under_budget(cfg, core: dict[str, Any]) -> bool:
    """True if this exact (method, layer, window) prepare has a recorded measurement under the prepare budget minus the
    precheck headroom (config ``prepare_measured_under_budget``; each entry names its evidence file and sha256, both
    verified by ``_measured_evidence_ok``)."""
    budget = int(cfg["supervisor"]["prepare_rss_bytes"]) - int(cfg["graph_load_precheck"]["prepare_headroom_bytes"])
    return any(e.get("method_id") == core["method_id"] and e.get("network_layer") == core["network_layer"]
               and e.get("window_id") == core["window_id"] and type(e.get("peak_rss_bytes")) is int
               and e["peak_rss_bytes"] <= budget and _measured_evidence_ok(cfg, e, core)
               for e in cfg.get("prepare_measured_under_budget", []))


def _prepare_unmeasured(cfg, core: dict[str, Any]) -> str | None:
    """V3.4 R2 (audit H-1 / H-2): on the (layer, window class) pairs of config ``prepare_unmeasured_blocks`` no graph is
    loaded unless that exact prepare was measured under budget.  Their full prepare (graph load + plugin_graph +
    estimate_work) was measured at up to 8.65 GB process RSS (> the 6 GiB prepare budget) and 20-40 s per cell (full
    re-prepare > the 7,200 s prepare wall); the refusal is decided from config + window id only (no file read)."""
    wclass = core["window_id"].split("_")[0]
    for entry in cfg.get("prepare_unmeasured_blocks", []):
        if core["network_layer"] == entry["network_layer"] and wclass in entry["window_classes"]:
            if _measured_under_budget(cfg, core):
                return None
            return f"BLOCKED_RESOURCE:{entry.get('code') or UNMEASURED_DEFAULT_CODE}:{entry['evidence']}"
    return None


def _preload_blocks(cfg, core: dict[str, Any]) -> list[str]:
    """Config-decided pre-load refusals of a sidecar cell (researcher decisions + R2 unmeasured prepare rule)."""
    return [code for code in (_prepare_rss_risk(cfg, core), _prepare_unmeasured(cfg, core)) if code]


def _preload_block_cleared(cfg, record: dict[str, Any], core: dict[str, Any]) -> bool:
    """A pre-load refusal is re-evaluated when the config rules that produced it changed (e.g. a new
    ``prepare_measured_under_budget`` entry); receipts without recorded pre-load codes are never re-opened here."""
    recorded = (record.get("detail") or {}).get("preload_blocks")
    if record.get("status") != "BLOCKED_RESOURCE_PREFLIGHT" or not recorded:
        return False
    return sorted(recorded) != sorted(_preload_blocks(cfg, core))


def _write_preflight(cfg, vdir: Path, core: dict[str, Any], binding: str, estimate: dict[str, Any] | None,
                     disk_estimate: dict[str, Any] | None, free: int | None, reasons: list[str], graph_seconds: float,
                     graph_load_estimate: int | None, effective: dict[str, Any] | None = None,
                     graph_load_precheck: dict[str, Any] | None = None, calibration: dict[str, Any] | None = None) -> Path:
    memory = psutil.Process().memory_info()
    preflight = {
        "schema": "shb-offline-resource-preflight/1",
        "status": "PASS_BOUNDED_RESOURCE_PREFLIGHT" if not reasons else "FAIL_RESOURCE_PREFLIGHT",
        "method_id": core["method_id"],
        "cell_group": core["cell_group"],
        "network_layer": core["network_layer"],
        "window_id": core["window_id"],
        "queue_cell_id": core["queue_binding"].get("queue_cell_id"),
        "binding_sha256": binding,
        "network_fingerprint_sha256": core["network_fingerprint_sha256"],
        "plugin_sha256": core["plugin"]["sha256"],
        "estimate_source": ("harness calibration (shb_resource_calibration) of plugin.estimate_work"
                            if (calibration or {}).get("applied") else "plugin.estimate_work(graph) on the real frozen graph"),
        "resource_calibration": calibration,
        "graph_load_precheck": graph_load_precheck,
        "work_estimate": estimate,
        "disk_estimate": disk_estimate,
        "disk_free_bytes": free,
        "disk_reserve_bytes": int(cfg["disk_reserve_bytes"]),
        "graph_load_estimate_bytes": graph_load_estimate,
        "caps": core["resource_limits"],
        "effective_caps": effective or core["resource_limits"],
        "resource_tier_applied": (effective or {}).get("resource_tier", {}).get("tier_id"),
        "caps_never_raised": effective is None,
        "fail_reasons": reasons,
        "graph_contract": {k: core["graph_expectation"].get(k) for k in ("node_count", "edge_count", "isolate_count", "max_degree")},
        "prepare_process": {
            "graph_load_seconds": graph_seconds,
            "rss_bytes": memory.rss,
            "peak_rss_bytes": max(memory.rss, getattr(memory, "peak_wset", memory.rss)),
        },
        "created_utc": utc_now(),
    }
    path = ensure_under_root(cfg, vdir / cells.PREFLIGHT_NAME)
    write_once_json(path, preflight)
    return path


def _manifest_refuted_at_runtime(cfg, manifest: dict[str, Any]) -> bool:
    """C1 round 10: a kept manifest whose resource estimate runtime evidence now refutes is re-prepared (-> BLOCKED)."""
    estimate = (manifest.get("resource_estimate") or {}).get("est_peak_rss_bytes")
    limits = manifest.get("effective_resource_limits") or manifest.get("resource_limits") or {}
    if estimate is None or limits.get("max_rss_bytes") is None:
        return False
    return gates.runtime_block(_evidence(cfg, cells.group_of(manifest)), manifest["window_id"], int(estimate),
                               int(limits["max_rss_bytes"])) is not None


def prepare_cell(cfg, module, core, graph_cache: GraphCache, disk: DiskModel) -> dict[str, Any]:
    root_dir = root(cfg)
    group, window_id = core["cell_group"], core["window_id"]
    binding = cells.binding_sha256(core)
    latest = cells.latest_complete(root_dir, group, window_id)
    if latest is not None:
        version, vdir, kind = latest
        record = bind.read_json(vdir / (cells.MANIFEST_NAME if kind == "MANIFEST" else cells.BLOCKED_NAME))
        if (record.get("binding_sha256") == binding and not (kind == "BLOCKED" and _disk_block_cleared(cfg, record, disk))
                and not (kind == "BLOCKED" and _preload_block_cleared(cfg, record, core))
                and not (kind == "MANIFEST" and _manifest_refuted_at_runtime(cfg, record))):
            return _cell_result(core, "KEPT", version, kind)
    version = cells.next_version(root_dir, group, window_id)
    vdir = ensure_under_root(cfg, cells.version_dir(root_dir, group, window_id, version))
    vdir.mkdir(parents=True, exist_ok=False)
    limits = core["resource_limits"]
    load_estimate = None
    precheck = None
    if core["graph_expectation"].get("source") == bind.SIDECAR_LANE_SOURCE:
        # V3.4 (R12-RES point 4): lightweight pre-load precheck from receipt counts (no file read).  The graph is never
        # loaded when it could not fit the LARGEST cap this cell can get (default or layer tier) or the prepare
        # process budget; the cap decision itself is taken after tier evaluation (GRAPH_LOAD gate below).
        load_estimate = bind.sidecar.estimate_load_bytes(cfg, core["graph_expectation"])
        precheck = _graph_load_precheck(cfg, core, load_estimate)
        preload = _preload_blocks(cfg, core)
        if preload:
            precheck = {**precheck, "reasons": [*precheck["reasons"], *preload]}
        if precheck["reasons"]:
            reasons = precheck["reasons"]
            path = _write_preflight(cfg, vdir, core, binding, None, None, None, reasons, 0.0, load_estimate,
                                    graph_load_precheck=precheck)
            _blocked(cfg, vdir, core, "BLOCKED_RESOURCE_PREFLIGHT", reasons,
                     {"resource_preflight": file_record(path), **({"preload_blocks": preload} if preload else {})})
            return _cell_result(core, "CREATED", version, "BLOCKED", codes=reasons)
    try:
        base_graph = graph_cache.get(core)
        graph = plug.plugin_graph(module, base_graph, window_id, core["network_fingerprint_sha256"])
        attached = plug.attached_input_records(graph, set(base_graph) | plug.GRAPH_BASE_KEYS)
        failures = plug.run_domain_check(module, graph)
        if failures:
            _blocked(cfg, vdir, core, "BLOCKED_DOMAIN", failures, {"domain": core["domain"], "attached_domain_inputs": attached})
            return _cell_result(core, "CREATED", version, "BLOCKED", codes=failures)
        estimate = plug.validated_estimate(module, graph)
        # V3.4 (R12-RES point 5): measured models replace the plugin's RSS / wall estimate for identified cells only
        estimate, calibration = calib.apply(core, estimate, graph)
        if load_estimate is not None and load_estimate > estimate["est_peak_rss_bytes"]:
            # a cell can never peak below its own graph load: gating uses the larger of the two
            estimate = {**estimate, "est_peak_rss_bytes": int(load_estimate)}
            calibration = {**calibration, "floored_by_graph_load_estimate": int(load_estimate)}
        disk_estimate = disk.estimate(estimate, graph, core["unit_level"])
    except GateFail as exc:
        if exc.code.startswith("SIDECAR_"):
            status = "BLOCKED_NETWORK_CONTRACT"  # network artefact defect (bound by receipt sha; a rebuild re-prepares)
        else:
            status = "BLOCKED_DOMAIN" if exc.code.startswith("DOMAIN_INPUT") else "BLOCKED_PLUGIN"
        _blocked(cfg, vdir, core, status, [exc.code], {"detail": exc.detail})
        return _cell_result(core, "CREATED", version, "BLOCKED", codes=[exc.code])
    except Exception as exc:  # plugin exception during domain_check/estimate/prepare_graph -> recorded, isolated
        code = f"PLUGIN_EXCEPTION:{type(exc).__name__}"
        _blocked(cfg, vdir, core, "BLOCKED_PLUGIN", [code], {"message": str(exc)[:2000], "traceback": traceback.format_exc()[-4000:]})
        return _cell_result(core, "CREATED", version, "BLOCKED", codes=[code])

    free = disk.free_bytes()
    reasons = _resource_reasons(cfg, limits, estimate, disk_estimate, free)
    effective = None
    tier = _applicable_tier(cfg, core, estimate, reasons)
    if tier is not None:
        effective = cells.tiered_limits(limits, tier)
        reasons = _resource_reasons(cfg, effective, estimate, disk_estimate, free)
    # C1 round 10: runtime evidence (RESOURCE_EXCEEDED failures of this cell group) can refute a passing estimate
    runtime = gates.runtime_block(_evidence(cfg, core["cell_group"]), core["window_id"], int(estimate["est_peak_rss_bytes"]),
                                  int((effective or limits)["max_rss_bytes"]))
    if runtime:
        reasons = [*reasons, f"BLOCKED_RESOURCE:RUNTIME_EVIDENCE:{runtime.split(':', 1)[1]}"]
    # V3.4 (R12-RES point 4): GRAPH_LOAD gate after tier evaluation, against the cap the cell will actually run under
    cap_after_tier = int((effective or limits)["max_rss_bytes"])
    if load_estimate is not None and load_estimate > cap_after_tier:
        reasons = [*reasons, f"BLOCKED_RESOURCE:GRAPH_LOAD_RSS:est={load_estimate},cap={cap_after_tier}"]
    preflight_path = _write_preflight(cfg, vdir, core, binding, estimate, disk_estimate, free, reasons, graph_cache.load_seconds,
                                      load_estimate, effective, graph_load_precheck=precheck, calibration=calibration)
    if reasons:
        _blocked(cfg, vdir, core, "BLOCKED_RESOURCE_PREFLIGHT", reasons,
                 {"resource_preflight": file_record(preflight_path), "disk_estimate": disk_estimate})
        return _cell_result(core, "CREATED", version, "BLOCKED", codes=reasons)

    sidecar_lane = core["network_binding"].get("status") == bind.sidecar.BINDING_STATUS
    pre_run = {
        "schema": "shb-offline-pre-run-contract/1",
        "status": "PASS_PRE_RUN_CONTRACT",
        "method_id": core["method_id"],
        "cell_group": group,
        "window_id": window_id,
        "queue_cell_id": core["queue_binding"].get("queue_cell_id"),
        "binding_sha256": binding,
        "resource_preflight_path": str(preflight_path),
        "resource_preflight_sha256": sha256_file(preflight_path),
        "checks": {
            "source_release_2026_04_14_asof_2025_12_31": "PASS",
            "cohort_window_fingerprint": "PASS",
            ("sidecar_network_receipt_and_outputs_sha256" if sidecar_lane else "p0_assignee_graph_fingerprint_and_acceptance"): "PASS",
            "method_registry_exact_gate": "PASS",
            "queue_lane_binding": "PASS",
            "plugin_identity_and_code_hashes": "PASS",
            "plugin_layer_domain": "PASS",
            "plugin_domain_check": "PASS",
            "bounded_resource_preflight": "PASS",
            "writes_confined_to_sidecar_root": "PASS",
            "no_network_offline_guard": "PASS",
        },
        "created_utc": utc_now(),
    }
    pre_run_path = ensure_under_root(cfg, vdir / cells.PRE_RUN_NAME)
    write_once_json(pre_run_path, pre_run)
    manifest = {
        **core,
        "binding_sha256": binding,
        "manifest_version": version,
        "run_ids": cells.run_ids_for(core["cell_kind"], version),
        "resource_estimate": {**{k: estimate[k] for k in ("work_units", "est_seconds", "est_peak_rss_bytes")},
                              "est_output_bytes": disk_estimate["est_output_bytes"]},
        "attached_domain_inputs": attached,
        "resource_preflight": {"path": str(preflight_path), "sha256": sha256_file(preflight_path)},
        "pre_run_contract": {"path": str(pre_run_path), "sha256": sha256_file(pre_run_path)},
        **({"effective_resource_limits": effective} if effective else {}),
        "gates": {gate: "PASS" for gate in cells.REQUIRED_GATES},
        "created_utc": utc_now(),
    }
    write_once_json(ensure_under_root(cfg, vdir / cells.MANIFEST_NAME), manifest)
    return _cell_result(core, "CREATED", version, "MANIFEST", est_seconds=estimate["est_seconds"])


def _write_decisions(cfg, name: str, fieldnames: list[str], rows: list[dict[str, Any]]) -> Path:
    """Content-addressed, write-once decision table under S\\registry."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = out.getvalue().encode("utf-8")
    path = ensure_under_root(cfg, registry_out_dir(cfg) / f"{name}_{sha256_bytes(payload)[:12]}.csv")
    write_once_bytes(path, payload)
    return path


def _admit(cfg, queue_rows, index) -> tuple[dict[str, dict[str, Any]], Counter]:
    """Group admitted queue rows by cell group; rows a lane matches but cannot admit are counted by reason."""
    groups: dict[str, dict[str, Any]] = {}
    refused: Counter = Counter()
    bindings = inbind.load_bindings(cfg)
    for row in queue_rows:
        lane = bind.lane_of(cfg, row)
        if lane is None:
            continue
        method_id, layer = row["method_id"], row["network_layer"]
        sidecar_lane = bind.is_sidecar(lane)
        window_id = bind.queue_window(cfg, row, lane)
        mapping = None
        input_binding = None
        if sidecar_lane:
            try:
                mapping = bind.window_label_mapping(cfg, row, lane)
                input_binding = inbind.resolve(cfg, method_id, layer, bindings)
            except GateFail as exc:
                refused[exc.code] += 1
                continue
            key = inbind.network_key(input_binding, layer)
            if index.pass_row(key, window_id) is None:
                refused[f"NETWORK_NOT_PASS:{index.status(key, window_id)}"] += 1
                continue
        group_id = cells.cell_group(method_id, layer, sidecar_lane)
        group = groups.setdefault(group_id, {"group": group_id, "method_id": method_id, "layer": layer, "lane": lane, "rows": {},
                                             "duplicates": {}, "input_binding": input_binding,
                                             "input_key": inbind.network_key(input_binding, layer)})
        if window_id in group["duplicates"] or window_id in group["rows"]:
            # ambiguous queue binding: only this (group, window) is blocked; the rest of the prepare continues
            first = group["rows"].pop(window_id, None)
            group["duplicates"].setdefault(window_id, [first[0][bind.QUEUE_ID_FIELD]] if first else []).append(row[bind.QUEUE_ID_FIELD])
            continue
        group["rows"][window_id] = (row, mapping)
    for group in groups.values():
        refused["LANE_QUEUE_ROW_NOT_UNIQUE"] += sum(len(v) for v in group["duplicates"].values())
    return groups, refused


def _select_pilot(cfg, group: dict[str, Any], index) -> dict[str, Any] | None:
    if not bind.is_sidecar(group["lane"]):
        return {"pilot_window": cfg["pilot_window"], "reason": "CONFIG_PILOT_WINDOW_P0_ASSIGNEE_GRAPH", "network_layer": group["layer"]}
    window, reason = index.pilot_window(group.get("input_key") or group["layer"], cfg["pilot_window"])
    if window is None:
        return None
    return {"pilot_window": window, "reason": reason, "network_layer": group["layer"]}


def _load_plugins(cfg, plugins, wanted: set[str], only_methods, common_code) -> tuple[dict[str, Any], dict[str, Any]]:
    status: dict[str, Any] = {}
    loaded: dict[str, tuple[Any, list[dict[str, Any]]]] = {}
    for method_id, path in sorted(plugins.items()):
        if only_methods and method_id not in only_methods:
            continue
        if method_id not in wanted:
            status[method_id] = {"status": "NOT_IN_LANE_OR_NO_GATED_GROUP"}
            continue
        try:
            module = plug.load_plugin(path, Path(cfg["methods_dir"]), method_id)
            code = plug.plugin_code_records(module, path, Path(cfg["methods_dir"]), Path(cfg["native_code_base"])) + common_code
            loaded[method_id] = (module, code)
            status[method_id] = {"status": "LOADED", "sha256": sha256_file(path), "plugin_version": module.PLUGIN_VERSION,
                                 "network_layers": plug.declared_layers(module), "graph_type": plug.declared_graph_type(module)}
        except GateFail as exc:
            status[method_id] = {"status": "BLOCKED_PLUGIN_INVALID", "code": exc.code, "detail": exc.detail[:2000]}
    return status, loaded


def _ids(group: dict[str, Any], window_id: str) -> dict[str, Any]:
    selection = group.get("pilot_selection") or {}
    kind = cells.KIND_PILOT if window_id == selection.get("pilot_window") else cells.KIND_PRODUCTION
    return {"method_id": group["method_id"], "cell_group": group["group"], "window_id": window_id,
            "network_layer": group["layer"], "lane_id": group["lane"]["lane_id"], "cell_kind": kind}


def binding_identity(binding: dict[str, Any] | None) -> str | None:
    """V3.4.1: method-specific identity of an input-layer binding (sha256 of its contract view, i.e. schema + row +
    row_sha256); None when the group is unbound.  Two methods bound to the same input network have different rows
    (method_id is a row column), hence different identities."""
    view = inbind.contract_view(binding)
    return None if view is None else canonical_sha256(view)


def _context_binding_identity(context: dict[str, Any]) -> str | None:
    return binding_identity((context.get("network_binding") or {}).get(inbind.CORE_KEY))


class ContextCache:
    """Per-prepare-run cache of window contexts.

    V3.4.1 hotfix (production defect WINDOW_BINDING_CHANGED_SINCE_PREPARE): a sidecar context embeds the group's input
    binding row (network_binding.input_layer_binding: method_id, row_sha256, ...), which is per METHOD.  The V3.4 key
    (sidecar_lane, input_key, window) let every method bound to the same input network (citation S_OR) reuse the
    context built for the first group prepared, so their manifests recorded a foreign binding (HIS) and failed closed
    at exec.  The key now carries the binding identity, and every returned context is checked to carry exactly the
    group's binding (fail closed: CONTEXT_CACHE_FOREIGN_BINDING, never expected)."""

    def __init__(self, cfg, index) -> None:
        self.cfg, self.index, self.cache = cfg, index, {}
        self.hits = 0
        self.misses = 0

    def get(self, group: dict[str, Any], window_id: str) -> dict[str, Any]:
        sidecar_lane = bind.is_sidecar(group["lane"])
        input_key = group.get("input_key") or group["layer"]
        identity = binding_identity(group.get("input_binding")) if sidecar_lane else None
        key = (sidecar_lane, input_key if sidecar_lane else "", window_id, identity)
        if key in self.cache:
            self.hits += 1
        else:
            self.misses += 1
            try:
                if sidecar_lane:
                    self.cache[key] = bind.build_sidecar_context(self.cfg, self.index, input_key, window_id,
                                                                 group.get("input_binding"))
                else:
                    self.cache[key] = bind.build_window_context(self.cfg, window_id, None)
            except GateFail as exc:
                self.cache[key] = exc
        value = self.cache[key]
        if isinstance(value, GateFail):
            raise value
        if _context_binding_identity(value) != identity:
            raise GateFail("CONTEXT_CACHE_FOREIGN_BINDING", f"{group['group']}/{window_id}")
        return value


class _Ctx:
    """Shared caches and inputs for building cell cores (pilot selection and the production pass)."""

    def __init__(self, cfg, index, loaded, plugins, queue_sha: str, base_inputs) -> None:
        self.cfg, self.index, self.loaded, self.plugins = cfg, index, loaded, plugins
        self.queue_sha, self.base_inputs = queue_sha, base_inputs
        self.contexts, self.graph_cache, self.disk = ContextCache(cfg, index), GraphCache(cfg), DiskModel(cfg)

    def module(self, group: dict[str, Any]) -> Any:
        return self.loaded[group["method_id"]][0]

    def core(self, group: dict[str, Any], window_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """(core, None) or (None, GATE_FAIL result) for ``window_id`` under ``group['pilot_selection']``."""
        ids = _ids(group, window_id)
        try:
            context = self.contexts.get(group, window_id)
        except GateFail as exc:
            return None, _cell_result(ids, "WINDOW_GATE_FAIL", None, "GATE_FAIL", code=exc.code, detail=exc.detail[:2000])
        module, code = self.loaded[group["method_id"]]
        row, mapping = group["rows"].get(window_id, (None, None))
        try:
            cell_context = bind.bind_row_to_context(context, row)
            if row is not None:
                bind.verify_lane_row(self.cfg, row, group["method_id"], window_id, group["lane"]["lane_id"], group["layer"])
                bind.check_queue_row_against_context(row, cell_context)
            extra = plug.plugin_required_inputs(module, window_id)
            grant_files = (group["registry_binding"].get("addendum") or {}).get("verified_files", [])
            grant_inputs = [{k: f[k] for k in ("path", "bytes", "sha256")} for f in grant_files]
            return build_core(self.cfg, group, window_id, module, self.plugins[group["method_id"]], code, extra + grant_inputs,
                              cell_context, _queue_binding(self.cfg, self.queue_sha, row, group["method_id"], window_id,
                                                           group["lane"], mapping),
                              group["registry_binding"], self.base_inputs), None
        except GateFail as exc:
            return None, _cell_result(ids, "CELL_GATE_FAIL", None, "GATE_FAIL", code=exc.code, detail=exc.detail[:2000])


def _group_result(group: dict[str, Any], action: str, **extra: Any) -> dict[str, Any]:
    return {"method_id": group["method_id"], "cell_group": group["group"], "window_id": "", "action": action,
            "version": None, "state": action, **extra}


def _known_blocked(cfg, core: dict[str, Any], disk: DiskModel) -> bool:
    """True if some version of this cell already holds a BLOCKED receipt for exactly this binding (no re-trial)."""
    binding = cells.binding_sha256(core)
    for _version, vdir in cells.version_dirs(root(cfg), core["cell_group"], core["window_id"]):
        path = vdir / cells.BLOCKED_NAME
        if not path.is_file():
            continue
        try:
            record = bind.read_json(path)
        except (OSError, ValueError):
            continue
        if (record.get("binding_sha256") == binding and not _disk_block_cleared(cfg, record, disk)
                and not _preload_block_cleared(cfg, record, core)):
            return True
    return False


_EVIDENCE: dict[tuple[str, str], list[dict[str, Any]]] = {}  # per prepare run: (root, group) -> runtime evidence


def _evidence(cfg, gid: str) -> list[dict[str, Any]]:
    key = (str(root(cfg)), gid)
    if key not in _EVIDENCE:
        _EVIDENCE[key] = gates.runtime_evidence(cfg, gid)
    return _EVIDENCE[key]


def _pilot_candidates(cfg, gid: str, group: dict[str, Any], ctx: _Ctx, accepted,
                      rejected: dict[str, str] | None = None) -> list[str]:
    """Windows passing every pre-prepare candidate gate (shb_pilot_gates: queue row, not accepted, not reuse,
    effective status, domain network), in pilot order. A pilot-only window (no lane queue row) is never a candidate
    (round-8 rules 2 + 3, R2). Failing windows are reported in ``rejected`` (window -> gate code)."""
    windows = set(group["rows"]) | set(group["duplicates"])
    out = set()
    for window_id in windows:
        code = gates.candidate_gate(cfg, gid, group, window_id, ctx.index, accepted)
        if code is None:
            out.add(window_id)
        elif rejected is not None:
            rejected[window_id] = code
    return contract.order_candidates(out)


def _reusable_pilot(cfg, gid: str, group: dict[str, Any], ctx: _Ctx, results: list[dict[str, Any]]):
    """(selection, window, record path) of an accepted pilot whose contract equals the current one, else None."""
    base = root(cfg) / "accepted" / gid / "_pilot"
    found = []
    for path in sorted(base.glob(f"*/{cells.PILOT_ACCEPTED_NAME}")) if base.is_dir() else []:
        try:
            record = bind.read_json(path)
            window_id = record.get("window_id")
            latest = cells.latest_complete(root(cfg), gid, window_id) if record.get("status") == "ACCEPTED_PILOT_REPRODUCIBILITY" else None
            if latest is None or latest[2] != "MANIFEST":
                continue
            manifest = cells.load_manifest(latest[1] / cells.MANIFEST_NAME)
            exact = cells.pilot_accepted(root(cfg), manifest)
        except (GateFail, OSError, ValueError, KeyError, TypeError):
            continue
        if exact is None or os.path.normcase(str(exact)) != os.path.normcase(str(path)):
            continue  # this record does not belong to the window's latest manifest: the accept gate would refuse it
        if not manifest.get("pilot_selection") or cells.pilot_window_of(manifest, "") != window_id:
            continue
        if not manifest["queue_binding"].get("queue_row_present"):
            continue  # a pilot-only (no queue row) acceptance never validates other windows (R2)
        found.append((str(record.get("accepted_utc", "")), str(path), window_id, manifest))
    for _utc, path, window_id, manifest in sorted(found, reverse=True):  # newest acceptance first
        current, failed = ctx.core({**group, "pilot_selection": manifest["pilot_selection"]}, window_id)
        why = [failed["code"]] if failed else contract.reuse_mismatch(current, manifest)
        if not why:
            try:
                verify_records(manifest.get("attached_domain_inputs", []), "ATTACHED_DOMAIN_INPUT")
            except (GateFail, OSError) as exc:
                why = [f"ATTACHED_DOMAIN_INPUT_CHANGED:{getattr(exc, 'code', type(exc).__name__)}"]
        if not why:
            return manifest["pilot_selection"], window_id, Path(path)
        results.append(_group_result(group, "PILOT_REUSE_REJECTED", pilot_window=window_id, pilot_acceptance=path, mismatch=why))
    return None


def _select_pilot_and_windows(cfg, gid: str, group: dict[str, Any], ctx: _Ctx, results: list[dict[str, Any]],
                              only_windows: set[str] | None, accepted) -> list[str]:
    """Fix the group's pilot (reuse or fresh trial) and return the windows left for the production pass."""
    in_filter = lambda w: not only_windows or w in only_windows  # noqa: E731
    rows = [w for w in group["rows"] if w not in group["duplicates"]]
    rejected: dict[str, str] = {}
    candidates = _pilot_candidates(cfg, gid, group, ctx, accepted, rejected)
    for window_id, code in sorted(rejected.items()):
        if code != "ALREADY_ACCEPTED":
            # group-level record (window_id ""): the window's own cell result, if any, stays the per-cell record
            results.append({**_group_result(group, "PILOT_CANDIDATE_REJECTED"), "rejected_window": window_id, "gate": code})
    # a row failing a queue-row gate (not accepted / not reuse / effective status) is no work at all, pilot or not;
    # a window failing only the network gate stays pending so the production pass records its gate failure
    pending = [w for w in rows if not accepted(gid, w) and not gates.is_row_gate_code(rejected.get(w))]
    report = [w for w in rows if accepted(gid, w) and in_filter(w)]  # reported ALREADY_ACCEPTED, never re-prepared
    legacy = group["pilot_selection"]
    group["pilot_selection"] = None
    if not pending:
        results.append(_group_result(group, "NO_NEW_WORK"))
        return report
    reuse = _reusable_pilot(cfg, gid, group, ctx, results)
    if reuse is not None:
        group["pilot_selection"] = reuse[0]
        results.append(_group_result(group, "PILOT_REUSED_IDENTICAL_CONTRACT", pilot_window=reuse[1], pilot_acceptance=str(reuse[2])))
        return report + [w for w in pending if in_filter(w)]
    tried: dict[str, str] = {}
    cap_now = gates.max_cap_now(cfg, group["layer"])
    for window_id in candidates:
        runtime = gates.runtime_block(_evidence(cfg, gid), window_id, None, cap_now)
        if runtime:  # the window's own run already exceeded a cap >= any cap it can get now: never re-run as is
            ids = {**_ids(group, window_id), "cell_kind": cells.KIND_PRODUCTION}
            results.append({**block_simple_cell(cfg, ids, gates.RUNTIME_BLOCK_STATUS, "RUNTIME_RSS_EXCEEDED_SAME_WINDOW",
                                                {"method_id": group["method_id"], "code": gates.RUNTIME_BLOCK_STATUS,
                                                 "cap_now": cap_now,
                                                 "evidence": sorted([e["window_id"], e["run_id"], e["cap_bytes"]]
                                                                    for e in _evidence(cfg, gid) if e["window_id"] == window_id)},
                                                {"runtime_block": runtime}), "pilot_candidate": True})
            tried[window_id] = "BLOCKED"
            continue
        trial = {**group, "pilot_selection": contract.selection_for(window_id, group["layer"], legacy)}
        core, failed = ctx.core(trial, window_id)
        if failed is not None:
            results.append({**failed, "pilot_candidate": True})
            tried[window_id] = "GATE_FAIL"
            continue
        if _known_blocked(cfg, core, ctx.disk):
            results.append({**_cell_result(core, "KEPT_BLOCKED_PILOT_CANDIDATE", None, "BLOCKED"), "pilot_candidate": True})
            tried[window_id] = "BLOCKED"
            continue
        result = prepare_cell(cfg, ctx.module(group), core, ctx.graph_cache, ctx.disk)
        results.append({**result, "pilot_candidate": True})
        if result["state"] == "MANIFEST":
            group["pilot_selection"] = trial["pilot_selection"]
            return report + [w for w in pending if w != window_id and in_filter(w)]
        tried[window_id] = result["state"]
    # no unaccepted legal window passes every gate: pending work that cannot be validated stays fail-closed
    plugin_sha = sha256_file(ctx.plugins[group["method_id"]])
    for window_id in sorted(pending):
        if tried.get(window_id) == "BLOCKED":
            continue  # blocked by its own gate, receipt already written
        ids = {**_ids(group, window_id), "cell_kind": cells.KIND_PRODUCTION}
        results.append(block_simple_cell(cfg, ids, "BLOCKED_BINDING_VALIDATION", "NO_LEGAL_UNACCEPTED_PILOT_WINDOW",
                                         {"method_id": group["method_id"], "plugin_sha256": plugin_sha,
                                          "code": "NO_LEGAL_UNACCEPTED_PILOT_WINDOW",
                                          "pilot_candidates_tried": sorted([w, s] for w, s in tried.items())}, {}))
    return report


def run(cfg: dict[str, Any], only_methods: set[str] | None, only_windows: set[str] | None) -> dict[str, Any]:
    _EVIDENCE.clear()  # runtime evidence is re-read on every prepare run
    queue_rows, queue_sha = bind.load_queue(cfg)
    registry, registry_sha = bind.load_registry(cfg)
    addendum = bind.load_addendum(cfg)
    index = sidecar.NetworkIndex(cfg)
    groups, refused = _admit(cfg, queue_rows, index)
    plugins = dict(plug.discover_plugins(Path(cfg["methods_dir"])))
    base_inputs = [file_record(cfg["queue_path"]), file_record(cfg["registry_path"])]
    common_code = [file_record(p) for p in harness_code_paths() + p0_code_paths(cfg)]

    group_rows = []
    for group in groups.values():
        binding, reason = bind.method_gate(cfg, registry, registry_sha, addendum, group["method_id"], group["lane"], group["layer"],
                                           group.get("input_key") if bind.is_sidecar(group["lane"]) else None)
        group["registry_binding"], group["gate"] = binding, reason
        group["pilot_selection"] = _select_pilot(cfg, group, index) if binding else None
        if binding is None:
            refused[reason] += len(group["rows"])
        elif group["method_id"] not in plugins:
            refused["NO_PLUGIN"] += len(group["rows"])
        elif group["pilot_selection"] is None and not contract.order_candidates(set(group["rows"])):
            refused["NO_PASS_ANNUAL_PILOT_WINDOW"] += len(group["rows"])
        group_rows.append({"cell_group": group["group"], "method_id": group["method_id"], "network_layer": group["layer"],
                           "lane_id": group["lane"]["lane_id"], "admitted_rows": len(group["rows"]), "method_gate": reason,
                           "gate_source": (binding or {}).get("gate_source", "REGISTRY" if binding else ""),
                           "plugin_present": "YES" if group["method_id"] in plugins else "NO",
                           "pilot_window": (group["pilot_selection"] or {}).get("pilot_window", "")})
    p0_methods = sorted({g["method_id"] for g in groups.values() if not bind.is_sidecar(g["lane"])})
    decisions_path = _write_decisions(cfg, f"LANE_METHOD_DECISIONS_{queue_sha[:12]}_{registry_sha[:12]}",
                                      ["method_id", "registry_gate", "plugin_present", "round_status"],
                                      [{"method_id": m, "registry_gate": "PASS" if bind.registry_gate_pass(cfg, registry.get(m)) else "FAIL",
                                        "plugin_present": "YES" if m in plugins else "NO",
                                        "round_status": "ELIGIBLE" if bind.registry_gate_pass(cfg, registry.get(m)) else "BLOCKED_REQUIRING_METHOD_DECISION"}
                                       for m in p0_methods])
    group_decisions_path = _write_decisions(cfg, f"LANE_GROUP_DECISIONS_P3_{queue_sha[:12]}", list(group_rows[0]) if group_rows else ["cell_group"],
                                            sorted(group_rows, key=lambda r: r["cell_group"]))
    runnable = {gid: g for gid, g in groups.items() if g["registry_binding"] and g["method_id"] in plugins
                and (g["pilot_selection"] or contract.order_candidates(set(g["rows"])))}
    plugin_status, loaded = _load_plugins(cfg, plugins, {g["method_id"] for g in runnable.values()}, only_methods, common_code)

    results: list[dict[str, Any]] = []
    accepted = lambda gid, w: (cells.accepted_cell_dir(root(cfg), gid, w) / cells.ACCEPTED_NAME).is_file()  # noqa: E731
    for gid, group in sorted(groups.items()):
        if only_methods and group["method_id"] not in only_methods:
            continue
        plugin_sha = sha256_file(plugins[group["method_id"]]) if group["method_id"] in plugins else "ABSENT"
        blocks = [(w, "BLOCKED_QUEUE_ROW_NOT_UNIQUE", "LANE_QUEUE_ROW_NOT_UNIQUE", {"queue_cell_ids": sorted(ids)})
                  for w, ids in group["duplicates"].items()]
        if group["registry_binding"] is None and group["gate"].startswith(bind.ADDENDUM_STATUS_PREFIX):
            blocks += [(w, "BLOCKED_METHOD_GATE", group["gate"], {"addendum_path": str(registry_addendum_path(cfg)),
                                                                  "addendum_sha256": bind.addendum_file_sha256(cfg),
                                                                  "addendum_pin": cfg.get("registry_addendum_sha256", "")})
                       for w in group["rows"]]
        for window_id, status, code, payload in sorted(blocks):
            if (only_windows and window_id not in only_windows) or accepted(gid, window_id):
                continue  # accepted cells are never touched
            ids = {"method_id": group["method_id"], "cell_group": gid, "window_id": window_id, "network_layer": group["layer"],
                   "lane_id": group["lane"]["lane_id"], "cell_kind": cells.KIND_PRODUCTION}
            results.append(block_simple_cell(cfg, ids, status, code, {"method_id": group["method_id"], "plugin_sha256": plugin_sha,
                                                                      "code": code, **payload}, {}))
    selecting: list[str] = []  # groups whose pilot is fixed before the production pass
    for gid, group in sorted(runnable.items()):
        method_id = group["method_id"]
        if method_id not in plugin_status:
            continue  # filtered by --method
        windows = [w for w in sorted(group["rows"]) if (not only_windows or w in only_windows) and w not in group["duplicates"]]
        info = plugin_status[method_id]
        if info["status"] == "BLOCKED_PLUGIN_INVALID":
            for window_id in windows:
                results.append(block_simple_cell(cfg, _ids(group, window_id), "BLOCKED_PLUGIN_INVALID", info.get("code"),
                                                 {"method_id": method_id, "plugin_sha256": sha256_file(plugins[method_id]),
                                                  "code": info.get("code"), "harness_code": sorted([r["path"], r["sha256"]] for r in common_code)},
                                                 {"plugin_path": str(plugins[method_id]), "detail": info.get("detail", "")}))
            continue
        module = loaded[method_id][0]
        type_window = (group["pilot_selection"] or {}).get("pilot_window") or contract.order_candidates(set(group["rows"]))[0]
        sidecar_group = bind.is_sidecar(group["lane"])
        input_key = group.get("input_key") or group["layer"]
        layer_type = index.layer_graph_type(input_key, type_window) if sidecar_group else "one_mode_undirected"
        group["graph_type"] = layer_type
        # V3.4: the plugin's declared layers are checked against the layer the loaded graph will carry (bound input)
        graph_layer = index.graph_layer(input_key, type_window) if sidecar_group else group["layer"]
        domain_block = plug.layer_domain_block(module, graph_layer, layer_type)
        if domain_block is not None:
            status, code = domain_block
            for window_id in sorted(w for w in group["rows"] if not only_windows or w in only_windows):
                results.append(block_simple_cell(cfg, _ids(group, window_id), status, code,
                                                 {"method_id": method_id, "plugin_sha256": sha256_file(plugins[method_id]),
                                                  "network_layer": group["layer"], "layer_graph_type": layer_type,
                                                  "declared_layers": plug.declared_layers(module),
                                                  "declared_graph_type": plug.declared_graph_type(module)}, {}))
            continue
        selecting.append(gid)

    ctx = _Ctx(cfg, index, loaded, plugins, queue_sha, base_inputs)
    work: list[tuple[str, str, str]] = []  # (layer, window, group) so one graph is loaded per (layer, window)
    for gid in sorted(selecting, key=lambda g: (runnable[g]["layer"], g)):
        group = runnable[gid]
        work.extend((group["layer"], w, gid) for w in _select_pilot_and_windows(cfg, gid, group, ctx, results, only_windows, accepted))
    for layer, window_id, gid in sorted(work):
        group = runnable[gid]
        ids = _ids(group, window_id)
        if accepted(gid, window_id):
            results.append(_cell_result(ids, "ALREADY_ACCEPTED", None, "ACCEPTED"))  # never re-prepared (C1 rule 1)
            continue
        core, failed = ctx.core(group, window_id)
        results.append(failed if failed is not None else prepare_cell(cfg, ctx.module(group), core, ctx.graph_cache, ctx.disk))

    summary = {
        "schema": "shb-offline-prepare-summary/2",
        "created_utc": utc_now(),
        "queue_sha256": queue_sha,
        "registry_sha256": registry_sha,
        "registry_addendum_sha256": bind.addendum_file_sha256(cfg),
        "registry_addendum": {k: addendum[k] for k in ("path", "sha256", "status")},
        "registry_addendum_pin": cfg.get("registry_addendum_sha256", ""),
        "network_manifest_union_sha256": sidecar.manifest_union_digest(cfg),
        "lane_rows": sum(1 for row in queue_rows if bind.is_lane_row(cfg, row)),
        "admitted_rows": sum(len(g["rows"]) for g in groups.values()),
        "lane_methods": len({g["method_id"] for g in groups.values()}),
        "groups": len(groups),
        "runnable_groups": sorted(runnable),
        "rows_not_admitted_by_reason": dict(sorted(refused.items())),
        "eligible_methods": sorted({g["method_id"] for g in groups.values() if g["registry_binding"]}),
        "eligible_methods_awaiting_plugin": sorted({g["method_id"] for g in groups.values() if g["registry_binding"] and g["method_id"] not in plugins}),
        "lane_method_decisions": str(decisions_path),
        "lane_group_decisions": str(group_decisions_path),
        "plugins": plugin_status,
        "pilot_selection_by_group": {gid: runnable[gid]["pilot_selection"] for gid in sorted(selecting)},
        "effective_status_source": "M2 shb_effective_status + lane" if gates.m2_deployed() else "raw lane status (M2 module absent)",
        "context_cache": {"hits": ctx.contexts.hits, "misses": ctx.contexts.misses,
                          "key": "sidecar_lane,input_key,window_id,input_binding_identity (V3.4.1)"},
        "cells": results,
        "counts": {
            "created": sum(1 for r in results if r.get("action") == "CREATED"),
            "kept": sum(1 for r in results if r.get("action") == "KEPT"),
            "already_accepted": sum(1 for r in results if r.get("action") == "ALREADY_ACCEPTED"),
            "blocked_new": sum(1 for r in results if r.get("action") == "CREATED" and r.get("state") == "BLOCKED"),
            "blocked_total": sum(1 for r in results if r.get("state") == "BLOCKED"),
            "plugins_invalid": sum(1 for v in plugin_status.values() if v["status"] == "BLOCKED_PLUGIN_INVALID"),
            "gate_fail": sum(1 for r in results if r.get("action") in ("CELL_GATE_FAIL", "WINDOW_GATE_FAIL")),
            "rows_not_admitted": sum(refused.values()),
            "no_new_work_groups": sum(1 for r in results if r.get("action") == "NO_NEW_WORK"),
            "pilots_reused_identical_contract": sum(1 for r in results if r.get("action") == "PILOT_REUSED_IDENTICAL_CONTRACT"),
            "pilot_reuse_rejected": sum(1 for r in results if r.get("action") == "PILOT_REUSE_REJECTED"),
            "pilot_candidates_tried": sum(1 for r in results if r.get("pilot_candidate")),
            "blocked_binding_validation": sum(1 for r in results if r.get("codes") == ["NO_LEGAL_UNACCEPTED_PILOT_WINDOW"]),
            "pilot_candidates_rejected": sum(1 for r in results if r.get("action") == "PILOT_CANDIDATE_REJECTED"),
            "blocked_runtime_resource_evidence": sum(1 for r in results if r.get("state") == "BLOCKED" and any(
                gates.RUNTIME_BLOCK_STATUS in c for c in r.get("codes") or [])),
        },
    }
    summary_path = ensure_under_root(cfg, logs_dir(cfg) / "prepare" / f"PREPARE_SUMMARY_{utc_stamp()}.json")
    write_once_json(summary_path, summary)
    summary["summary_path"] = str(summary_path)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config")
    parser.add_argument("--method", action="append")
    parser.add_argument("--window", action="append")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        summary = run(cfg, set(args.method or []) or None, set(args.window or []) or None)
        emit({"status": "PASS_PREPARE", "counts": summary["counts"], "summary_path": summary["summary_path"],
              "awaiting_plugin": summary["eligible_methods_awaiting_plugin"]})
        return EXIT_PASS
    except Exception as exc:  # noqa: BLE001  global failures are classified, never masked
        code, status, reason = classify_exception(exc)
        emit({"status": status, "code": reason, "message": str(exc)[:2000], "traceback": traceback.format_exc()[-4000:]})
        return code


if __name__ == "__main__":
    raise SystemExit(main())
