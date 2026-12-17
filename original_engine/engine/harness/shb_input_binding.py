"""V3.4 input-layer binding (R12-B2 OQ-V34-01, R12-B3 OQ1): queue IDs never change, so a queue row of layer X may be
computed on a DIFFERENT, separately audited network input:

  * citation_directed  -> citation_directed__R1_internal_window   (T0: constraint_directed_symmetrized, ARCS)
  * citation_directed  -> citation_undirected__R1_sym_binary_or   (T1: binary undirected S_OR projection of R1)
  * CPC_*_projection   -> CPC_*_projection__frac_s_minus_1_v1      (B3: constraint_fractional on the fractional variant)

The mapping is a pinned CSV (config ``input_layer_bindings`` = {path, sha256}); one row per (method_id,
queue_network_layer); ``input_network_key`` is the NetworkIndex key (manifest ``network_layer`` column) of the bound
network.  Rules (fail closed, never a fallback to the queue layer):
  * no ``input_layer_bindings`` config, or an empty path        -> no binding at all (V3.3 behaviour);
  * configured but file missing / sha256 differs / bad row      -> GateFail for EVERY sidecar lookup;
  * (method, layer) listed more than once                       -> GateFail INPUT_LAYER_BINDING_NOT_UNIQUE;
  * bound key absent / not PASS in the NetworkIndex             -> the normal NETWORK_NOT_PASS path (no fallback).
The binding record is written into the cell core (``input_layer_binding``; pilot contract: CONTRACT) and re-derived at
exec / accept (INPUT_LAYER_BINDING_CHANGED_SINCE_PREPARE).
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from shb_io import GateFail, canonical_sha256, sha256_file

SCHEMA = "shb-input-layer-binding/1"
COLUMNS = ("method_id", "queue_network_layer", "input_network_key", "input_graph_layer", "input_graph_type",
           "binding_kind", "decision_ref")
CORE_KEY = "input_layer_binding"


def _config(cfg: dict[str, Any]) -> dict[str, Any] | None:
    spec = cfg.get("input_layer_bindings")
    if not spec or not spec.get("path"):
        return None
    return spec


def load_bindings(cfg: dict[str, Any]) -> dict[str, Any]:
    """{"status", "path", "sha256", "rows": {(method, layer): row}}; status PASS / NOT_CONFIGURED / a failure code."""
    spec = _config(cfg)
    if spec is None:
        return {"status": "NOT_CONFIGURED", "path": "", "sha256": "", "rows": {}}
    path = Path(spec["path"])
    pin = str(spec.get("sha256") or "").lower()
    if not path.is_file():
        return {"status": "INPUT_LAYER_BINDINGS_MISSING", "path": str(path), "sha256": "", "rows": {}}
    actual = sha256_file(path)
    if not pin or actual != pin:
        return {"status": "INPUT_LAYER_BINDINGS_SHA256_MISMATCH", "path": str(path), "sha256": actual, "rows": {}}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            return {"status": "INPUT_LAYER_BINDINGS_COLUMNS_INVALID", "path": str(path), "sha256": actual, "rows": {}}
        rows: dict[tuple[str, str], dict[str, str]] = {}
        for row in reader:
            key = (row["method_id"], row["queue_network_layer"])
            if key in rows or not all(row.get(c) for c in COLUMNS):
                return {"status": "INPUT_LAYER_BINDING_NOT_UNIQUE_OR_INCOMPLETE", "path": str(path), "sha256": actual, "rows": {}}
            rows[key] = dict(row)
    return {"status": "PASS", "path": str(path), "sha256": actual, "rows": rows}


def resolve(cfg: dict[str, Any], method_id: str, queue_layer: str, bindings: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Binding record for a sidecar (method, queue layer), or None if the pair is not bound.  Raises on a defective file."""
    bindings = load_bindings(cfg) if bindings is None else bindings
    if bindings["status"] == "NOT_CONFIGURED":
        return None
    if bindings["status"] != "PASS":
        raise GateFail(bindings["status"], bindings["path"])
    row = bindings["rows"].get((method_id, queue_layer))
    if row is None:
        return None
    return {"schema": SCHEMA, **{c: row[c] for c in COLUMNS}, "row_sha256": canonical_sha256(row),
            "bindings_path": bindings["path"], "bindings_sha256": bindings["sha256"]}


def network_key(binding: dict[str, Any] | None, queue_layer: str) -> str:
    return binding["input_network_key"] if binding else queue_layer


def contract_view(binding: dict[str, Any] | None) -> dict[str, Any] | None:
    """Window-independent identity of a binding (file location/sha are version identity; the row is contract)."""
    if not binding:
        return None
    return {k: binding[k] for k in ("schema", *COLUMNS, "row_sha256")}


def verify_unchanged(cfg: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any] | None:
    """Re-derive the binding now; it must equal the record written at prepare (row content, not file location)."""
    recorded = manifest.get(CORE_KEY)
    current = resolve(cfg, manifest["method_id"], manifest.get("network_layer", ""))
    if contract_view(current) != contract_view(recorded):
        raise GateFail("INPUT_LAYER_BINDING_CHANGED_SINCE_PREPARE", f"{manifest['method_id']}/{manifest.get('network_layer')}")
    return current
