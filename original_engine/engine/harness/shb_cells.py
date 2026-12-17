"""Cell layout shared by prepare / exec / accept and the supervisor planner (pure, no plugin import).

A cell group is the method id on the original assignee lane and ``<method>@<layer>`` on the sidecar network lane
(P3); every path below uses the group in place of <method>. Pilots are per group (method, layer).

Layout under the sidecar root S:
  cells\\<method>\\<window>\\v###\\{RESOURCE_PREFLIGHT.json, PRE_RUN_CONTRACT.json, CELL_MANIFEST.json}
  cells\\<method>\\<window>\\v###\\BLOCKED_RECEIPT.json                 (domain / resource / plugin refusal)
  attempts\\<method>\\<window>\\<run_id>\\...                            (checkpoints, results, receipts)
  accepted\\<method>\\<window>\\ACCEPTED_PRODUCTION_RESULT.json          (queue cells; write-once)
  accepted\\<method>\\_pilot\\<window>-<plugin12>-<param12>-<code12>-<binding12>\\PILOT_ACCEPTANCE.json (pilot reproducibility; write-once)
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from shb_io import GateFail, canonical_sha256, read_json, read_recorded_json

MANIFEST_SCHEMA_V1 = "shb-offline-plugin-cell-manifest/1"
MANIFEST_SCHEMA = "shb-offline-plugin-cell-manifest/2"
MANIFEST_NAME = "CELL_MANIFEST.json"
BLOCKED_NAME = "BLOCKED_RECEIPT.json"
PREFLIGHT_NAME = "RESOURCE_PREFLIGHT.json"
PRE_RUN_NAME = "PRE_RUN_CONTRACT.json"
EXEC_RECEIPT_NAME = "EXECUTION_RECEIPT.json"
ACCEPTED_NAME = "ACCEPTED_PRODUCTION_RESULT.json"
PILOT_ACCEPTED_NAME = "PILOT_ACCEPTANCE.json"

KIND_PILOT = "PILOT"
KIND_PRODUCTION = "PRODUCTION"

CORE_KEYS = (
    "schema", "method_id", "window_id", "cell_kind", "queue_binding", "registry_binding", "plugin",
    "parameters", "parameter_sha256", "domain", "source", "unit_level", "output_columns", "code_hashes", "input_hashes",
    "resource_limits", "oracle_sample_seed", "oracle_min_units", "production_graph",
    "network_fingerprint_sha256", "cohort_fingerprint_sha256", "release", "cohort_binding",
    "network_binding", "graph_expectation",
)
CORE_KEYS_V1 = CORE_KEYS
CORE_KEYS = CORE_KEYS_V1 + ("cell_group", "network_layer", "graph_type", "lane_id", "pilot_selection")
CORE_KEYS_BY_SCHEMA = {MANIFEST_SCHEMA_V1: CORE_KEYS_V1, MANIFEST_SCHEMA: CORE_KEYS}
# V3.4: optional core keys written by prepare only when they apply (streaming execution mode, R12-RES Q3; bound input
# network, R12-B2/B3).  When present they are part of the core and therefore of binding_sha256; when absent the core is
# exactly the V3.3 core (V3.3 manifests hash identically).
OPTIONAL_CORE_KEYS = ("execution_mode", "input_layer_binding")
DEFAULT_LAYER = "assignee_projection"
REQUIRED_GATES = ("source", "cohort", "network", "method", "domain", "resource", "pre_run", "queue")

_VERSION_RE = re.compile(r"^v(\d{3,})$")


def core_of(manifest: dict[str, Any]) -> dict[str, Any]:
    keys = CORE_KEYS_BY_SCHEMA.get(manifest.get("schema"), CORE_KEYS)
    missing = [key for key in keys if key not in manifest]
    if missing:
        raise GateFail("MANIFEST_CORE_KEYS_MISSING", ",".join(missing))
    core = {key: manifest[key] for key in keys}
    if manifest.get("schema") == MANIFEST_SCHEMA:
        core.update({key: manifest[key] for key in OPTIONAL_CORE_KEYS if key in manifest})
    elif any(key in manifest for key in OPTIONAL_CORE_KEYS):
        # V3.4 R2 (AUDIT_V3_4 L-6): the optional V3.4 core keys exist only under the current schema; a schema /1
        # manifest carrying them would leave them outside binding_sha256 -> refused instead of silently ignored
        raise GateFail("MANIFEST_OPTIONAL_CORE_KEY_UNDER_OLD_SCHEMA",
                       ",".join(key for key in OPTIONAL_CORE_KEYS if key in manifest))
    return core


def cell_group(method_id: str, layer: str, sidecar_lane: bool) -> str:
    return f"{method_id}@{layer}" if sidecar_lane else method_id


def group_of(record: dict[str, Any]) -> str:
    """Cell group of a manifest / accepted record (pre-P3 records: the method id)."""
    return record.get("cell_group") or record["method_id"]


def layer_of(record: dict[str, Any]) -> str:
    return record.get("network_layer") or DEFAULT_LAYER


def pilot_window_of(record: dict[str, Any], default: str) -> str:
    return (record.get("pilot_selection") or {}).get("pilot_window") or default


def binding_sha256(core: dict[str, Any]) -> str:
    return canonical_sha256(core)


def cell_dir(root: Path, method_id: str, window_id: str) -> Path:
    return root / "cells" / method_id / window_id


def version_dirs(root: Path, method_id: str, window_id: str) -> list[tuple[int, Path]]:
    base = cell_dir(root, method_id, window_id)
    if not base.is_dir():
        return []
    found = []
    for child in base.iterdir():
        match = _VERSION_RE.match(child.name)
        if child.is_dir() and match:
            found.append((int(match.group(1)), child))
    return sorted(found)


def latest_complete(root: Path, method_id: str, window_id: str) -> tuple[int, Path, str] | None:
    """Return (version, dir, 'MANIFEST'|'BLOCKED') for the newest version holding a terminal record."""
    for version, path in reversed(version_dirs(root, method_id, window_id)):
        if (path / MANIFEST_NAME).is_file():
            return version, path, "MANIFEST"
        if (path / BLOCKED_NAME).is_file():
            return version, path, "BLOCKED"
    return None


def next_version(root: Path, method_id: str, window_id: str) -> int:
    versions = version_dirs(root, method_id, window_id)
    return (versions[-1][0] + 1) if versions else 1


def version_dir(root: Path, method_id: str, window_id: str, version: int) -> Path:
    return cell_dir(root, method_id, window_id) / f"v{version:03d}"


def run_ids_for(cell_kind: str, version: int) -> list[str]:
    if cell_kind == KIND_PILOT:
        return [f"pilot-a-v{version:03d}", f"pilot-b-v{version:03d}"]
    return [f"prod-v{version:03d}"]


def attempt_dir(root: Path, method_id: str, window_id: str, run_id: str) -> Path:
    return root / "attempts" / method_id / window_id / run_id


def accepted_cell_dir(root: Path, method_id: str, window_id: str) -> Path:
    return root / "accepted" / method_id / window_id


def code_hashes_sha256(manifest: dict[str, Any]) -> str:
    """Digest of every code file bound by the manifest (plugin, helpers, harness, P0 code, native code)."""
    return canonical_sha256(sorted([str(r["path"]).lower(), r["sha256"]] for r in manifest["code_hashes"]))


def attached_inputs_sha256(manifest: dict[str, Any]) -> str:
    return canonical_sha256(sorted([str(r["path"]).lower(), r["sha256"]] for r in manifest.get("attached_domain_inputs", [])))


def pilot_key(manifest: dict[str, Any]) -> dict[str, str]:
    """Identity a production window must share with the accepted pilot (window-independent parts)."""
    return {"plugin_sha256": manifest["plugin"]["sha256"], "parameter_sha256": manifest["parameter_sha256"],
            "code_hashes_sha256": code_hashes_sha256(manifest), "network_layer": layer_of(manifest)}


def pilot_accept_dir(root: Path, group: str, pilot_manifest: dict[str, Any]) -> Path:
    """One write-once directory per pilot binding: window + plugin/parameter/code + the pilot's binding sha (which
    covers the network fingerprint). A fallback pilot window, a later year_2016 pilot or a network rebuild therefore
    each get a fresh twice-run pilot in a new directory; older pilot records are kept, never overwritten."""
    key = pilot_key(pilot_manifest)
    name = (f"{pilot_manifest['window_id']}-{key['plugin_sha256'][:12]}-{key['parameter_sha256'][:12]}-"
            f"{key['code_hashes_sha256'][:12]}-{pilot_manifest['binding_sha256'][:12]}")
    return root / "accepted" / group / "_pilot" / name


def iter_cells(root: Path) -> list[tuple[str, str]]:
    base = root / "cells"
    if not base.is_dir():
        return []
    cells = []
    for method_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for window_dir in sorted(p for p in method_dir.iterdir() if p.is_dir()):
            cells.append((method_dir.name, window_dir.name))
    return cells


def load_manifest(path: Path) -> dict[str, Any]:
    manifest = read_json(path)
    if manifest.get("schema") not in CORE_KEYS_BY_SCHEMA:
        raise GateFail("UNSUPPORTED_CELL_MANIFEST_SCHEMA", str(path))
    if binding_sha256(core_of(manifest)) != manifest.get("binding_sha256"):
        raise GateFail("MANIFEST_BINDING_SHA256_MISMATCH", str(path))
    return manifest


def latest_pilot_manifest(root: Path, method_id: str, pilot_window: str) -> dict[str, Any] | None:
    latest = latest_complete(root, method_id, pilot_window)
    if latest is None or latest[2] != "MANIFEST":
        return None
    return load_manifest(latest[1] / MANIFEST_NAME)


def pilot_accepted(root: Path, manifest: dict[str, Any], pilot_manifest: dict[str, Any] | None = None) -> Path | None:
    """Path of the pilot acceptance that covers ``manifest``, or None.

    The record must match the *current* pilot manifest exactly: plugin, parameters and all code hashes (harness and
    native), the pilot cell's binding_sha256 and its attached-input hash set. Any change therefore forces a fresh
    twice-run pilot before other windows are enqueued or accepted. ``pilot_manifest`` defaults to ``manifest``
    (pilot cells); production callers must pass the latest pilot manifest of the method.
    """
    pilot = manifest if pilot_manifest is None else pilot_manifest
    if pilot.get("cell_kind") != KIND_PILOT or group_of(pilot) != group_of(manifest):
        return None
    key = pilot_key(pilot)
    if pilot_key(manifest) != key:
        return None
    path = pilot_accept_dir(root, group_of(manifest), pilot) / PILOT_ACCEPTED_NAME
    if not path.is_file():
        return None
    record = read_json(path)
    if (
        record.get("status") != "ACCEPTED_PILOT_REPRODUCIBILITY"
        or any(record.get(k) != v for k, v in key.items())
        or record.get("binding_sha256") != pilot["binding_sha256"]
        or record.get("attached_domain_inputs_sha256") != attached_inputs_sha256(pilot)
    ):
        return None
    return path


# ---------------------------------------------------------------------------------------------------------------
# P4 resource tiers
# ---------------------------------------------------------------------------------------------------------------

def tier_config(cfg: dict[str, Any], tier_id: str) -> dict[str, Any] | None:
    return next((t for t in cfg.get("resource_tiers") or [] if t.get("tier_id") == tier_id), None)


def tier_for_layer(cfg: dict[str, Any], layer: str) -> dict[str, Any] | None:
    """The configured resource tier covering ``layer`` (at most one tier per layer is allowed)."""
    tiers = [t for t in cfg.get("resource_tiers") or [] if layer in (t.get("network_layers") or [])]
    if len(tiers) > 1:
        raise GateFail("RESOURCE_TIER_AMBIGUOUS", layer)
    return tiers[0] if tiers else None


def tiered_limits(base_limits: dict[str, Any], tier: dict[str, Any]) -> dict[str, Any]:
    """Base limits with only the RSS cap raised to the tier cap (wall/CPU/workers/chunking unchanged)."""
    return {**base_limits, "max_rss_bytes": int(tier["max_rss_bytes"]), "resource_tier": dict(tier)}


def effective_limits(cfg: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Limits a cell runs under: ``resource_limits`` (bound in the core), or the validated tier limits.

    A tier record is honoured only if it equals the currently configured tier exactly, the tier covers the cell's
    layer, the effective limits differ from the core limits in the RSS cap (raised to the tier cap) alone, the cell's
    estimate lies above the default cap and within the tier cap, and the hash-recorded resource preflight (bound to
    the cell's binding_sha256) states that this tier was applied with exactly these caps.
    """
    base = manifest["resource_limits"]
    eff = manifest.get("effective_resource_limits")
    if not eff:
        return base
    tier = eff.get("resource_tier") or {}
    current = tier_config(cfg, tier.get("tier_id", ""))
    if current is None or current != tier or layer_of(manifest) not in (current.get("network_layers") or []):
        raise GateFail("RESOURCE_TIER_NOT_CONFIGURED", str(tier.get("tier_id")))
    if eff != tiered_limits(base, current) or int(current["max_rss_bytes"]) <= int(base["max_rss_bytes"]):
        raise GateFail("RESOURCE_TIER_LIMITS_MISMATCH", str(tier.get("tier_id")))
    est = int((manifest.get("resource_estimate") or {}).get("est_peak_rss_bytes", -1))
    if not int(base["max_rss_bytes"]) < est <= int(current["max_rss_bytes"]):
        raise GateFail("RESOURCE_TIER_ESTIMATE_OUTSIDE_TIER", f"est={est}")
    record = manifest.get("resource_preflight") or {}
    preflight = read_recorded_json(record.get("path", ""), record.get("sha256", ""), "RESOURCE_PREFLIGHT")
    if (preflight.get("binding_sha256") != manifest.get("binding_sha256")
            or preflight.get("resource_tier_applied") != current["tier_id"] or preflight.get("effective_caps") != eff):
        raise GateFail("RESOURCE_TIER_PREFLIGHT_MISMATCH", str(tier.get("tier_id")))
    return eff
