"""Pilot contract and pilot-window selection (audit finding C1; researcher decision round 8, 2026-12-11). Pure, no I/O
except the cells read by the callers.

Whether a group needs a fresh twice-run pilot is decided by four hashes, never by the release / run-version string:
method code hash, parameter hash, binding contract hash (window-independent) and the pilot window's network input hash.

Classification of the cell-manifest core (``binding_sha256 = canonical_sha256(core)``):

CONTRACT (window-independent; any change => fresh pilot on the first unaccepted legal window):
  method code      plugin.sha256, plugin.plugin_version, code_hashes (plugin, helpers, native code, P0 code AND every
                   harness file incl. shb_config.py: that file mixes config pins with executable code, so a change of it
                   cannot be proven version-only at hash level and is treated as contract)
  parameters       parameters, parameter_sha256
  binding contract schema, method_id, cell_group, network_layer, graph_type, lane_id, domain, source, unit_level,
                   output_columns, resource_limits (caps, chunking, workers, tier-policy sha), oracle_sample_seed,
                   oracle_min_units, production_graph, release, registry_binding WITHOUT the addendum file identity
                   (registry file sha + gate statuses + addendum ROW + its sha + verified grant files are contract),
                   network builder identity (network_binding builder_id / graph_type / network_layer / status)
NETWORK INPUT (pilot window only; compared with what prepare would bind for that window now):
  network_fingerprint_sha256, cohort_fingerprint_sha256, cohort_binding, graph_expectation, network_binding
  receipt_sha256 + fingerprint, every input_hashes record except the queue CSV (network files, cohort CSV, registry CSV,
  release receipt, P0 cell manifest, plugin-required inputs, addendum grant files), and (R3, conservative default) EVERY
  other network_binding key that is not listed as version-only below (e.g. P0 result / manifest sha, graph fingerprint
  row status, release binding source; a key added in future counts as contract until it is classified)
VERSION / CONFIG IDENTITY (never forces a pilot on its own):
  queue_binding.source_queue_path / source_queue_sha256 and the queue CSV record in input_hashes (queue release;
  the window's own row is bound per window by queue_binding.row_sha256), registry_binding.addendum.addendum_path /
  addendum_sha256 (addendum release file: the method's own row is contract via addendum_row + addendum_row_sha256),
  plugin.path (location; content is plugin.sha256), network_binding.built_utc / manifest_shard / manifest_row_index /
  note / queue_network_fingerprint_sha256 (index bookkeeping), network_binding.receipt_path / p0_cell_manifest_path /
  p0_accepted_result_path (locations; contents are bound by their *_sha256 companions), network_binding.
  m2_effective_status_binding (M2 adjudication-view pins: admission only, same class as the queue release; the view
  is re-verified at exec and accept), pilot_selection (the choice being made)
WINDOW IDENTITY (differs between windows by construction): window_id, cell_kind, queue_binding row fields.
V3.4: execution_mode (streaming pair mode, R12-RES Q3) and input_layer_binding (bound input network row, R12-B2
OQ-V34-01 / R12-B3 OQ1; file path + sha256 version-only) are explicit CONTRACT keys, contributed only when present.
UNCLASSIFIED (R3, conservative default): any other top-level core key is CONTRACT (binding_contract.unclassified) until
it is classified here; manifest-only keys written after the binding (MANIFEST_EXTRA_KEYS) are not part of the core.
"""
from __future__ import annotations

import re
from typing import Any

import shb_cells as cells
from shb_io import canonical_sha256

SELECTION_RULE = "C1_FIRST_UNACCEPTED_QUEUE_ROW_WINDOW/2"  # /2: queue-row windows only (R2)
REASON_ANNUAL = "C1_EARLIEST_UNACCEPTED_GATE_PASS_ANNUAL_WINDOW"
REASON_ROLLING_POOLED = "C1_NO_ANNUAL_CANDIDATE;EARLIEST_UNACCEPTED_GATE_PASS_ROLLING_OR_POOLED_WINDOW"

ANNUAL_RE = re.compile(r"^year_(\d{4})$")
ROLLING_RE = re.compile(r"^rolling(\d+)_(\d{4})_(\d{4})$")
POOLED_RE = re.compile(r"^pooled_(\d{4})_(\d{4})$")

ADDENDUM_VERSION_KEYS = ("addendum_path", "addendum_sha256")
NETWORK_BUILDER_KEYS = ("builder_id", "graph_type", "network_layer", "status")
CORE_KEY_CLASSES = {
    "method_code": ("plugin", "code_hashes"),
    "parameters": ("parameters", "parameter_sha256"),
    "binding_contract": ("schema", "method_id", "cell_group", "network_layer", "graph_type", "lane_id", "domain", "source",
                         "unit_level", "output_columns", "resource_limits", "oracle_sample_seed", "oracle_min_units",
                         "production_graph", "release", "registry_binding", "execution_mode", "input_layer_binding"),
    "network_input": ("network_fingerprint_sha256", "cohort_fingerprint_sha256", "cohort_binding", "graph_expectation",
                      "network_binding", "input_hashes"),
    "window_or_version_identity": ("window_id", "cell_kind", "queue_binding", "pilot_selection"),
}
CLASSIFIED_CORE_KEYS = frozenset(k for keys in CORE_KEY_CLASSES.values() for k in keys)
MANIFEST_EXTRA_KEYS = frozenset({"binding_sha256", "manifest_version", "run_ids", "resource_estimate", "attached_domain_inputs",
                                 "resource_preflight", "pre_run_contract", "effective_resource_limits", "gates", "created_utc"})


def unclassified_core_keys(record: dict[str, Any]) -> list[str]:
    return sorted(k for k in record if k not in CLASSIFIED_CORE_KEYS and k not in MANIFEST_EXTRA_KEYS)


NETWORK_VERSION_KEYS = frozenset({"built_utc", "manifest_shard", "manifest_row_index", "note", "queue_network_fingerprint_sha256",
                                  "receipt_path", "p0_cell_manifest_path", "p0_accepted_result_path",
                                  "m2_effective_status_binding"})


# ---------------------------------------------------------------------------------------------------------------
# contract hashes
# ---------------------------------------------------------------------------------------------------------------

def _registry_contract(registry_binding: dict[str, Any]) -> dict[str, Any]:
    rb = dict(registry_binding or {})
    addendum = rb.get("addendum")
    if isinstance(addendum, dict):
        rb["addendum"] = {k: v for k, v in addendum.items() if k not in ADDENDUM_VERSION_KEYS}
    return rb


def _binding_contract(binding: dict[str, Any]) -> dict[str, Any]:
    """Input-layer binding row identity (CONTRACT); the bindings file path / sha256 are version identity."""
    return {k: v for k, v in binding.items() if k not in ("bindings_path", "bindings_sha256")}


def contract_components(record: dict[str, Any]) -> dict[str, Any]:
    """Window-independent contract content of a manifest or core (see module docstring)."""
    network_binding = record.get("network_binding") or {}
    return {
        "method_code": {"plugin_sha256": record["plugin"]["sha256"], "plugin_version": record["plugin"].get("plugin_version"),
                        "code_hashes_sha256": cells.code_hashes_sha256(record)},
        "parameters": {"parameter_sha256": record["parameter_sha256"], "parameters": record["parameters"]},
        "binding_contract": {
            "schema": record.get("schema"), "method_id": record["method_id"], "cell_group": cells.group_of(record),
            "network_layer": cells.layer_of(record), "graph_type": record.get("graph_type"), "lane_id": record.get("lane_id"),
            "domain": record.get("domain"), "source": record.get("source"), "unit_level": record.get("unit_level"),
            "output_columns": record.get("output_columns"), "resource_limits": record.get("resource_limits"),
            "oracle_sample_seed": record.get("oracle_sample_seed"), "oracle_min_units": record.get("oracle_min_units"),
            "production_graph": record.get("production_graph"), "release": record.get("release"),
            "registry_binding": _registry_contract(record.get("registry_binding")),
            "network_builder": {k: network_binding.get(k) for k in NETWORK_BUILDER_KEYS},
            # V3.4 (R12-RES Q3, R12-B2/B3): explicit CONTRACT keys, present only when set (V3.3 hashes unchanged)
            **({"execution_mode": record["execution_mode"]} if "execution_mode" in record else {}),
            **({"input_layer_binding": _binding_contract(record["input_layer_binding"])}
               if record.get("input_layer_binding") else {}),
            **({"unclassified": {k: record[k] for k in unclassified_core_keys(record)}} if unclassified_core_keys(record) else {}),
        },
    }


def contract_key(record: dict[str, Any]) -> dict[str, str]:
    """{method_code_sha256, parameter_sha256, binding_contract_sha256}: equal keys = same pilot contract."""
    parts = contract_components(record)
    return {"method_code_sha256": canonical_sha256(parts["method_code"]),
            "parameter_sha256": canonical_sha256(parts["parameters"]),
            "binding_contract_sha256": canonical_sha256(parts["binding_contract"])}


def network_input(record: dict[str, Any]) -> dict[str, Any]:
    queue_path = str((record.get("queue_binding") or {}).get("source_queue_path", "")).lower()
    network_binding = record.get("network_binding") or {}
    return {
        "network_fingerprint_sha256": record.get("network_fingerprint_sha256"),
        "cohort_fingerprint_sha256": record.get("cohort_fingerprint_sha256"),
        "cohort_binding": record.get("cohort_binding"),
        "graph_expectation": record.get("graph_expectation"),
        "network_receipt_sha256": network_binding.get("receipt_sha256"),
        "network_binding_fingerprint_sha256": network_binding.get("network_fingerprint_sha256"),
        # R3: every other network_binding key is contract unless explicitly version-only (conservative default)
        "network_binding_other": {k: v for k, v in sorted(network_binding.items())
                                  if k not in NETWORK_VERSION_KEYS and k not in NETWORK_BUILDER_KEYS
                                  and k not in ("receipt_sha256", "network_fingerprint_sha256")},
        "input_hashes": sorted([str(r["path"]).lower(), r["sha256"]] for r in record.get("input_hashes", [])
                               if str(r["path"]).lower() != queue_path),
    }


def network_input_sha256(record: dict[str, Any]) -> str:
    return canonical_sha256(network_input(record))


def contract_mismatch(record: dict[str, Any], pilot: dict[str, Any]) -> list[str]:
    """Contract components on which ``record`` differs from ``pilot`` (empty list = identical contract)."""
    mine, theirs = contract_key(record), contract_key(pilot)
    out = [name for name in mine if mine[name] != theirs[name]]
    if cells.pilot_key(record) != cells.pilot_key(pilot) and not out:
        out.append("pilot_key")  # defence in depth: the accept gate's own identity must agree too
    return out


def reuse_mismatch(current_core: dict[str, Any], pilot_manifest: dict[str, Any]) -> list[str]:
    """Why an accepted pilot cannot validate the current contract for its own window ([] = reusable)."""
    out = contract_mismatch(current_core, pilot_manifest)
    if network_input_sha256(current_core) != network_input_sha256(pilot_manifest):
        out.append("network_input_sha256")
    if current_core.get("window_id") != pilot_manifest.get("window_id"):
        out.append("window_id")
    return out


def contract_report(record: dict[str, Any]) -> dict[str, str]:
    """The four hashes that decide pilot necessity (for receipts and dry-run reports)."""
    return {**contract_key(record), "network_input_sha256": network_input_sha256(record)}


# ---------------------------------------------------------------------------------------------------------------
# candidate windows
# ---------------------------------------------------------------------------------------------------------------

def window_rank(window_id: str) -> tuple[int, int, int, str] | None:
    """Pilot order: annual windows by year, then rolling (narrow first, then start year), then pooled; else None."""
    if m := ANNUAL_RE.match(window_id):
        return (0, int(m.group(1)), 0, window_id)
    if m := ROLLING_RE.match(window_id):
        return (1, int(m.group(1)), int(m.group(2)), window_id)
    if m := POOLED_RE.match(window_id):
        return (2, int(m.group(2)) - int(m.group(1)), int(m.group(1)), window_id)
    return None


def order_candidates(windows: set[str] | list[str]) -> list[str]:
    return sorted((w for w in windows if window_rank(w) is not None), key=window_rank)


def selection_for(window_id: str, layer: str, legacy: dict[str, Any] | None) -> dict[str, Any]:
    """pilot_selection for ``window_id``; the legacy dict is kept byte-identical when it names the same window, so an
    unchanged choice never changes any cell's binding."""
    if legacy and legacy.get("pilot_window") == window_id:
        return legacy
    reason = REASON_ANNUAL if ANNUAL_RE.match(window_id) else REASON_ROLLING_POOLED
    return {"pilot_window": window_id, "reason": reason, "network_layer": layer, "selection_rule": SELECTION_RULE}


__all__ = ["contract_components", "contract_key", "contract_mismatch", "contract_report", "network_input",
           "network_input_sha256", "order_candidates", "reuse_mismatch", "selection_for", "window_rank", "SELECTION_RULE"]
