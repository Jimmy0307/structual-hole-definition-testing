"""Queue / registry / source / cohort / network bindings (generalised from P1 rsh_executor_v3).

Every binding is derived from frozen, hash-recorded upstream files and re-verified at execution time:
  * queue lane row (P1 V3C queue, pinned SHA-256) — exact lane predicate of PLUGIN_INTERFACE.md §1;
  * method registry gate (same predicate P0 execute_cell.py enforces);
  * official release receipt, cohort window fingerprint, P0 graph fingerprint manifest, P0 accepted
    production result for the window (network gate PASS), graph execution receipt;
  * the frozen assignee binary graph, loaded with P0 ``production_graph.load_assignee_binary_graph``.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import shb_effective_status as m2_status
import shb_graph_sidecar as sidecar
import shb_input_binding as inbind
from shb_config import ensure_p0_importable, registry_addendum_path
from shb_io import GateFail, canonical_sha256, file_record, read_json, sha256_file

QUEUE_ID_FIELD = "queue_id"


# ---------------------------------------------------------------------------------------------------------------
# Queue and registry
# ---------------------------------------------------------------------------------------------------------------

def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_queue(cfg: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
    path = Path(cfg["queue_path"])
    if not path.is_file():
        raise GateFail("SOURCE_QUEUE_MISSING", str(path))
    actual = sha256_file(path)
    pinned = cfg.get("queue_sha256")
    if pinned and actual != pinned:
        raise GateFail("SOURCE_QUEUE_SHA256_MISMATCH", f"{actual} != pinned {pinned}")
    return read_csv_rows(path), actual


P0_LANE_SOURCE = "p0_assignee_graph"
SIDECAR_LANE_SOURCE = "sidecar_network"
DEFAULT_LANE_ID = "ASSIGNEE_P0_GRAPH"  # manifests written before P3 carry no lane_id


def lane_of(cfg: dict[str, Any], row: dict[str, str]) -> dict[str, Any] | None:
    """First configured lane admitting this queue row (status, blocking gates, layer), or None.
    M2 (round 9): rows whose effective research status is not BLOCKED are never in a lane; pinned-artefact defects
    raise GateFail (M2_EFFECTIVE_STATUS_*), which stops admission of every row."""
    if not m2_status.is_admissible(cfg, row):
        return None
    return _lane_predicate(cfg, row)


def _lane_predicate(cfg: dict[str, Any], row: dict[str, str]) -> dict[str, Any] | None:
    for lane in cfg["lanes"]:
        if row.get("status_after_p1") != lane["status_after_p1"]:
            continue
        if row.get("current_blocking_gates") not in lane["current_blocking_gates"]:
            continue
        layers = lane.get("network_layers")
        if layers is not None and row.get("network_layer") not in layers:
            continue
        return lane
    return None


def lane_by_id(cfg: dict[str, Any], lane_id: str | None) -> dict[str, Any]:
    wanted = lane_id or DEFAULT_LANE_ID
    for lane in cfg["lanes"]:
        if lane["lane_id"] == wanted:
            return lane
    raise GateFail("LANE_NOT_CONFIGURED", repr(wanted))


def is_sidecar(lane: dict[str, Any]) -> bool:
    return lane["network_source"] == SIDECAR_LANE_SOURCE


def is_lane_row(cfg: dict[str, Any], row: dict[str, str]) -> bool:
    return lane_of(cfg, row) is not None


def lane_rows(cfg: dict[str, Any], rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows if is_lane_row(cfg, row)]


def queue_window(cfg: dict[str, Any], row: dict[str, str], lane: dict[str, Any]) -> str:
    """Window id of a queue row: legacy labels (e.g. "2016") map via cfg window_label_map on the sidecar lane only."""
    label = row.get("window", "")
    return cfg["window_label_map"].get(label, label) if is_sidecar(lane) else label


def load_registry(cfg: dict[str, Any]) -> tuple[dict[str, dict[str, str]], str]:
    path = Path(cfg["registry_path"])
    if not path.is_file():
        raise GateFail("METHOD_REGISTRY_MISSING", str(path))
    actual = sha256_file(path)
    pinned = cfg.get("registry_sha256")
    if pinned and actual != pinned:
        raise GateFail("METHOD_REGISTRY_SHA256_MISMATCH", actual)
    by_method: dict[str, dict[str, str]] = {}
    for row in read_csv_rows(path):
        if row["method_id"] in by_method:
            raise GateFail("METHOD_REGISTRY_ROW_NOT_UNIQUE", row["method_id"])
        by_method[row["method_id"]] = row
    return by_method, actual


def registry_gate_pass(cfg: dict[str, Any], row: dict[str, str] | None) -> bool:
    if row is None:
        return False
    return all(row.get(key) == value for key, value in cfg["registry_gate"].items())


def verify_lane_row(cfg: dict[str, Any], row: dict[str, str], method_id: str, window_id: str,
                    lane_id: str | None = None, layer: str | None = None, *,
                    existing_acceptance: bool = False) -> dict[str, Any]:
    # M2 guard first (explicit code). existing_acceptance=True is only for re-verifying an already accepted record
    # (queue_snapshot): it tolerates effective ACCEPTED_PRODUCTION_RESULT and nothing else.
    m2_status.assert_admissible(cfg, row, allow_accepted=existing_acceptance)
    lane = _lane_predicate(cfg, row)
    if lane is None or lane["lane_id"] != (lane_id or DEFAULT_LANE_ID):
        raise GateFail("QUEUE_ROW_NOT_IN_LANE", row.get(QUEUE_ID_FIELD, ""))
    if row.get("method_id") != method_id or queue_window(cfg, row, lane) != window_id:
        raise GateFail("QUEUE_ROW_SCOPE_MISMATCH", row.get(QUEUE_ID_FIELD, ""))
    if layer is not None and row.get("network_layer") != layer:
        raise GateFail("QUEUE_ROW_SCOPE_MISMATCH", row.get(QUEUE_ID_FIELD, ""))
    if row.get("method_validation_gate") != "PASS":
        raise GateFail("QUEUE_METHOD_VALIDATION_GATE_NOT_PASS", row.get(QUEUE_ID_FIELD, ""))
    if row.get("p1_accepted_result_path"):
        raise GateFail("QUEUE_ROW_ALREADY_ACCEPTED_UPSTREAM", row.get(QUEUE_ID_FIELD, ""))
    return lane


# ---------------------------------------------------------------------------------------------------------------
# Method gate: registry (all lanes) or P3 registry addendum (sidecar lane only)
# ---------------------------------------------------------------------------------------------------------------

ADDENDUM_STATUS_PREFIX = "ADDENDUM_"


def addendum_lane_allowed(cfg: dict[str, Any], lane: dict[str, Any]) -> bool:
    """Lanes that may use P3 addendum grants (config ``addendum_lanes``; default the sidecar lane only)."""
    return lane["lane_id"] in cfg.get("addendum_lanes", [])


def load_addendum(cfg: dict[str, Any]) -> dict[str, Any]:
    """The pinned addendum: {"rows", "path", "sha256", "status"}. Fails closed: no pin, a missing file or a sha that
    differs from ``registry_addendum_sha256`` yields no rows and a status code that every grant reports."""
    path = registry_addendum_path(cfg)
    pin = (cfg.get("registry_addendum_sha256") or "").lower()
    if not path.is_file():
        return {"rows": [], "path": str(path), "sha256": None, "status": "ADDENDUM_MISSING"}
    actual = sha256_file(path)
    if not pin:
        return {"rows": [], "path": str(path), "sha256": actual, "status": "ADDENDUM_SHA_NOT_PINNED"}
    if actual != pin:
        return {"rows": [], "path": str(path), "sha256": actual, "status": "ADDENDUM_SHA_MISMATCH"}
    return {"rows": read_csv_rows(path), "path": str(path), "sha256": actual, "status": "PASS"}


def addendum_file_sha256(cfg: dict[str, Any]) -> str:
    path = registry_addendum_path(cfg)
    return sha256_file(path) if path.is_file() else "ABSENT"


def _addendum_file(cfg: dict[str, Any], text: str, addendum_dir: Path) -> Path | None:
    """Absolute paths as given; relative paths against the addendum folder, then the sidecar root."""
    path = Path(text)
    if path.is_absolute():
        return path if path.is_file() else None
    from shb_config import root  # noqa: PLC0415

    for base in (addendum_dir, root(cfg)):
        if (base / path).is_file():
            return base / path
    return None


def _verify_addendum_files(cfg: dict[str, Any], row: dict[str, str], method_id: str, addendum_dir: Path) -> tuple[list[dict[str, Any]] | None, str]:
    checks = [("EVIDENCE", row.get("evidence_path", ""), row.get("evidence_sha256", "")),
              ("PLUGIN", row.get("plugin_path", ""), row.get("plugin_sha256", "")),
              ("TEST", row.get("test_path", ""), row.get("test_sha256", ""))]
    def split(column: str) -> list[str]:
        return [x.strip() for x in row.get(column, "").split(";") if x.strip()]

    natives, native_shas = split("native_code_path"), split("native_code_sha256")
    if not natives or len(natives) != len(native_shas):
        return None, "ADDENDUM_NATIVE_SHA256_MISMATCH"
    if row.get("native_sha256"):  # optional JSON {basename: sha} must list exactly the same native files
        try:
            listed = {k: str(v).lower() for k, v in json.loads(row["native_sha256"]).items()}
        except (ValueError, AttributeError):
            return None, "ADDENDUM_NATIVE_SHA256_MISMATCH"
        if listed != {Path(p).name: s.lower() for p, s in zip(natives, native_shas)}:
            return None, "ADDENDUM_NATIVE_SHA256_MISMATCH"
    extra_tests, extra_test_shas = split("additional_test_paths"), split("additional_test_sha256")
    if len(extra_tests) != len(extra_test_shas):
        return None, "ADDENDUM_TEST_SHA256_MISMATCH"
    checks += [("TEST", p, s) for p, s in zip(extra_tests, extra_test_shas)]
    checks += [("NATIVE", p, s) for p, s in zip(natives, native_shas)]
    records = []
    for kind, text, expected in checks:
        path = _addendum_file(cfg, text, addendum_dir) if text else None
        if path is None or len(expected) != 64:
            return None, f"ADDENDUM_{kind}_MISSING"
        record = file_record(path)
        if record["sha256"] != expected.lower():
            return None, f"ADDENDUM_{kind}_SHA256_MISMATCH"
        records.append({**record, "kind": kind.lower()})
    plugin = Path(records[1]["path"]).resolve()
    if plugin != (Path(cfg["methods_dir"]) / f"{method_id}.py").resolve():
        return None, "ADDENDUM_PLUGIN_PATH_NOT_CELL_PLUGIN"
    return records, "PASS"


def addendum_grant(cfg: dict[str, Any], addendum: dict[str, Any], method_id: str, layer: str) -> tuple[dict[str, Any] | None, str]:
    """Grant for (method, layer) from exactly ONE pinned addendum row with an exact layer match, the PASS status, an
    allow-listed method and verified evidence / plugin / test / native / base-registry hashes; else (None, code)."""
    if method_id not in cfg.get("addendum_method_allowlist", []):
        return None, "METHOD_GATE_NOT_PASS"
    if addendum["status"] != "PASS":
        return None, addendum["status"]
    matches = [r for r in addendum["rows"] if r.get("method_id") == method_id and r.get("network_layer", "") == layer and layer]
    if not matches:
        return None, "ADDENDUM_NO_ROW_FOR_LAYER"
    # V3.4: a re-granted plugin (new sha256) keeps its superseded rows byte-identical in the addendum; only rows naming
    # the CURRENT plugin file's sha256 are candidates, and exactly one must remain (V3.3 files: identical outcome, since
    # every V3.3 (method, layer) has exactly one row and a sha mismatch still yields ADDENDUM_PLUGIN_SHA256_MISMATCH).
    plugin_file = Path(cfg["methods_dir"]) / f"{method_id}.py"
    current = sha256_file(plugin_file) if plugin_file.is_file() else ""
    live = [r for r in matches if (r.get("plugin_sha256") or "").lower() == current]
    if len(matches) > 1:
        if not live:
            return None, "ADDENDUM_PLUGIN_SHA256_MISMATCH"
        if len(live) != 1:
            return None, "ADDENDUM_ROW_AMBIGUOUS"
        matches = live
    row = matches[0]
    if row.get("closure_validation_status") != cfg["registry_addendum_status"]:
        return None, "ADDENDUM_STATUS_NOT_PASS"
    if (row.get("base_registry_sha256") or "").lower() != sha256_file(Path(cfg["registry_path"])):
        return None, "ADDENDUM_BASE_REGISTRY_SHA256_MISMATCH"
    files, reason = _verify_addendum_files(cfg, row, method_id, Path(addendum["path"]).parent)
    if files is None:
        return None, reason
    return {"addendum_path": addendum["path"], "addendum_sha256": addendum["sha256"], "addendum_row": dict(row),
            "addendum_row_sha256": canonical_sha256(row), "verified_files": files,
            "evidence": next(f for f in files if f["kind"] == "evidence")}, "PASS"


RECORD_ONLY_STATUS = "RECORD_ONLY_REGISTRY_PASS_NEW_LAYER"


def registry_new_layer_record(cfg: dict[str, Any], addendum: dict[str, Any], method_id: str,
                              gate_key: str) -> tuple[dict[str, Any] | None, str]:
    """V3.4 R2 (audit M-1): a registry-PASS method on a sidecar layer key (bound input key, else queue layer) outside
    its V3.3 admitted set (config ``registry_pass_v33_layers``) needs exactly one pinned RECORD-ONLY addendum row for
    (method, key) whose plugin sha256 is the current plugin and whose evidence / test files verify.  The row grants
    nothing (the registry stays the gate source); without it the cell is refused.  (None, "PASS") = no record needed
    (key inside the V3.3 set, or the key is not configured = V3.3 behaviour).  The configured map lists EVERY
    registry-PASS method of the pinned registry (methods without a V3.3 plugin: ["assignee_projection"]); a method that
    is not listed is not registry-PASS in that registry and never reaches this check in production."""
    v33 = cfg.get("registry_pass_v33_layers")
    if v33 is None or method_id not in v33 or gate_key in v33[method_id]:
        return None, "PASS"
    if addendum["status"] != "PASS":
        return None, addendum["status"]
    rows = [r for r in addendum["rows"] if r.get("method_id") == method_id and r.get("network_layer") == gate_key
            and r.get("closure_validation_status") == RECORD_ONLY_STATUS]
    if not rows:
        return None, "ADDENDUM_NO_RECORD_ROW_FOR_NEW_LAYER"
    if len(rows) != 1:
        return None, "ADDENDUM_RECORD_ROW_AMBIGUOUS"
    row = rows[0]
    plugin_file = Path(cfg["methods_dir"]) / f"{method_id}.py"
    if not plugin_file.is_file() or (row.get("plugin_sha256") or "").lower() != sha256_file(plugin_file):
        return None, "ADDENDUM_RECORD_PLUGIN_SHA256_MISMATCH"
    records = []
    for kind, text, expected in (("EVIDENCE", row.get("evidence_path", ""), row.get("evidence_sha256", "")),
                                 ("TEST", row.get("test_path", ""), row.get("test_sha256", ""))):
        path = _addendum_file(cfg, text, Path(addendum["path"]).parent) if text else None
        if path is None or len(expected) != 64:
            return None, f"ADDENDUM_RECORD_{kind}_MISSING"
        record = file_record(path)
        if record["sha256"] != expected.lower():
            return None, f"ADDENDUM_RECORD_{kind}_SHA256_MISMATCH"
        records.append({**record, "kind": kind.lower()})
    return {"addendum_path": addendum["path"], "addendum_sha256": addendum["sha256"], "gate_key": gate_key,
            "addendum_row_sha256": canonical_sha256(row), "verified_files": records}, "PASS"


def method_gate(cfg: dict[str, Any], registry: dict[str, dict[str, str]], registry_sha: str, addendum: dict[str, Any],
                method_id: str, lane: dict[str, Any], layer: str,
                input_key: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """Registry binding for a cell, recording which source granted the method gate; (None, reason) if refused.
    ``input_key``: the bound input network key of a sidecar group (shb_input_binding), if any."""
    row = registry.get(method_id) or {}
    binding = {"path": str(Path(cfg["registry_path"])), "sha256": registry_sha, "method_id": method_id,
               **{key: row.get(key) for key in cfg["registry_gate"]}}
    registry_pass = registry_gate_pass(cfg, registry.get(method_id))
    if registry_pass:  # original lane keeps exactly the pre-P3 registry binding
        if not is_sidecar(lane):
            return binding, "PASS"
        record, reason = registry_new_layer_record(cfg, addendum, method_id, input_key or layer)
        if reason != "PASS":
            return None, reason
        out = {**binding, "gate_source": "REGISTRY", "addendum": None}
        return ({**out, "addendum_record": record} if record is not None else out), "PASS"
    if not addendum_lane_allowed(cfg, lane):
        return None, "METHOD_GATE_NOT_PASS"
    grant, reason = addendum_grant(cfg, addendum, method_id, layer)
    if grant is None:
        return None, reason
    return {**binding, "gate_source": "P3_REGISTRY_ADDENDUM", "addendum": grant}, "PASS"


def verify_method_gate(cfg: dict[str, Any], manifest: dict[str, Any]) -> None:
    """Re-derive the method gate now (prepare, exec, accept); same source, same pinned addendum row and files.

    M2 (round 10 item 5): first, the effective-status view/sidecar recorded in the manifest at prepare must be the one
    pinned now (single config source); otherwise M2_EFFECTIVE_STATUS_VIEW_CHANGED_SINCE_PREPARE / _BINDING_MISSING."""
    m2_status.verify_manifest_binding(cfg, manifest)
    registry, registry_sha = load_registry(cfg)
    lane = lane_by_id(cfg, manifest.get("lane_id"))
    addendum = load_addendum(cfg) if addendum_lane_allowed(cfg, lane) else {"rows": [], "status": "LANE_NOT_ALLOWED"}
    recorded_input = manifest.get(inbind.CORE_KEY)
    current, reason = method_gate(cfg, registry, registry_sha, addendum, manifest["method_id"], lane,
                                  manifest.get("network_layer", "assignee_projection"),
                                  recorded_input.get("input_network_key") if isinstance(recorded_input, dict) else None)
    rb = manifest["registry_binding"]
    if current is None or rb.get("sha256") != registry_sha or rb.get("method_id") != manifest["method_id"]:
        raise GateFail("METHOD_REGISTRY_GATE_FAIL", f"{manifest['method_id']}: {reason}")
    if canonical_sha256(current) != canonical_sha256(rb):
        raise GateFail("METHOD_REGISTRY_GATE_FAIL", f"{manifest['method_id']}: gate source or evidence changed")


# ---------------------------------------------------------------------------------------------------------------
# Window context (source / cohort / network)
# ---------------------------------------------------------------------------------------------------------------

def _unique(rows: list[dict[str, str]], code: str, **match: str) -> dict[str, str]:
    found = [row for row in rows if all(row.get(k) == v for k, v in match.items())]
    if len(found) != 1:
        raise GateFail(code, repr(match))
    return found[0]


def verify_release(cfg: dict[str, Any], release: dict[str, Any]) -> Path:
    """The official release receipt P0 binds (sha256 + release date / data cutoff expectations)."""
    release_receipt_path = Path(release.get("source_receipt_path", ""))
    if not release_receipt_path.is_file():
        raise GateFail("RELEASE_RECEIPT_MISSING", str(release_receipt_path))
    if sha256_file(release_receipt_path) != release.get("source_receipt_sha256"):
        raise GateFail("RELEASE_RECEIPT_SHA256_MISMATCH", str(release_receipt_path))
    release_receipt = read_json(release_receipt_path)
    for key, value in cfg["release_expectation"].items():
        if release.get(key) != value or release_receipt.get(key) != value:
            raise GateFail("OFFICIAL_RELEASE_BINDING_FAIL", key)
    return release_receipt_path


def build_window_context(cfg: dict[str, Any], window_id: str, queue_row: dict[str, str] | None) -> dict[str, Any]:
    """Derive and cross-check every binding for one window from P0's frozen, accepted artefacts."""
    p0 = Path(cfg["p0_root"])
    p0_manifest_path = p0 / "cell_manifests" / f"{window_id}.json"
    p0_accepted_path = p0 / "accepted" / window_id / "ACCEPTED_PRODUCTION_RESULT.json"
    for path, code in ((p0_manifest_path, "P0_CELL_MANIFEST_MISSING"), (p0_accepted_path, "P0_ACCEPTED_GRAPH_RESULT_MISSING")):
        if not path.is_file():
            raise GateFail(code, str(path))
    p0_manifest = read_json(p0_manifest_path)
    p0_accepted = read_json(p0_accepted_path)
    network_fp = p0_manifest.get("network_fingerprint_sha256")
    graph_exp = p0_manifest.get("graph_expectation", {})
    if graph_exp.get("network_fingerprint_sha256") != network_fp or not network_fp:
        raise GateFail("P0_MANIFEST_NETWORK_FINGERPRINT_INCONSISTENT", window_id)
    if (
        p0_accepted.get("status") != "ACCEPTED_PRODUCTION_RESULT"
        or p0_accepted.get("production_graph") is not True
        or p0_accepted.get("window_id") != window_id
        or p0_accepted.get("network_fingerprint_sha256") != network_fp
    ):
        raise GateFail("P0_ACCEPTED_GRAPH_BINDING_FAIL", window_id)

    release = p0_manifest.get("release", {})
    release_receipt_path = verify_release(cfg, release)

    cohort = p0_manifest.get("cohort_binding", {})
    cohort_csv = Path(cohort.get("fingerprint_manifest_path", ""))
    if not cohort_csv.is_file():
        raise GateFail("COHORT_FINGERPRINT_MANIFEST_MISSING", str(cohort_csv))
    cohort_row = _unique(read_csv_rows(cohort_csv), "COHORT_FINGERPRINT_ROW_NOT_UNIQUE",
                         window_id=window_id, cohort_id=cohort.get("cohort_id", ""))
    cohort_fp = cohort_row.get("sorted_patent_id_sha256")
    if (
        cohort_fp != p0_manifest.get("cohort_fingerprint_sha256")
        or cohort_fp != cohort.get("fingerprint_sha256")
        or int(cohort_row.get("patent_count", -1)) != int(cohort.get("patent_count", -2))
        or cohort_row.get("status") != "PASS"
    ):
        raise GateFail("COHORT_FINGERPRINT_CONTENT_MISMATCH", window_id)

    graph_manifest_path = Path(graph_exp.get("graph_manifest_path", ""))
    if not graph_manifest_path.is_file():
        raise GateFail("GRAPH_FINGERPRINT_MANIFEST_MISSING", str(graph_manifest_path))
    graph_row = _unique(read_csv_rows(graph_manifest_path), "GRAPH_FINGERPRINT_ROW_NOT_UNIQUE",
                        window_id=window_id, network_layer=cfg["lane"]["network_layer"])
    if graph_row.get("historical_network_fingerprint") != network_fp or graph_row.get("status") != "NETWORK_PASS_REBOUND_ACCEPTED_CORE":
        raise GateFail("GRAPH_FINGERPRINT_STATUS_FAIL", window_id)
    if graph_row.get("cohort_fingerprint") != cohort_fp:
        raise GateFail("GRAPH_COHORT_FINGERPRINT_MISMATCH", window_id)
    graph_receipt_path = Path(graph_exp.get("graph_execution_receipt_path", ""))
    if not graph_receipt_path.is_file() or read_json(graph_receipt_path).get("fingerprint_sha256") != network_fp:
        raise GateFail("GRAPH_EXECUTION_RECEIPT_FINGERPRINT_FAIL", window_id)

    graph_files = [
        Path(graph_exp["node_file"]),
        Path(graph_exp["edge_file"]),
        graph_receipt_path,
    ]
    input_records = [file_record(p) for p in (
        p0_manifest_path, p0_accepted_path, release_receipt_path, cohort_csv, graph_manifest_path, *graph_files,
    )]
    context = {
        "window_id": window_id,
        "network_fingerprint_sha256": network_fp,
        "cohort_fingerprint_sha256": cohort_fp,
        "release": {k: release.get(k) for k in ("product", "release_date", "data_as_of", "status", "source_receipt_path", "source_receipt_sha256")},
        "cohort_binding": {
            "cohort_id": cohort.get("cohort_id"),
            "window_id": window_id,
            "fingerprint_manifest_path": str(cohort_csv),
            "cohort_fingerprint_sha256": cohort_fp,
            "patent_count": int(cohort.get("patent_count")),
        },
        "network_binding": {
            "status": "PASS_P0_ASSIGNEE_GRAPH_REBOUND_FOR_OFFLINE_PLUGIN",
            "p0_cell_manifest_path": str(p0_manifest_path),
            "p0_cell_manifest_sha256": sha256_file(p0_manifest_path),
            "p0_accepted_result_path": str(p0_accepted_path),
            "p0_accepted_result_sha256": sha256_file(p0_accepted_path),
            "graph_fingerprint_row_status": graph_row.get("status"),
            "network_fingerprint_sha256": network_fp,
            # M2 (round 10 item 5): the pinned effective-status view/sidecar the cell is prepared under. Lives inside the
            # manifest core (network_binding, so binding_sha256 covers it) and is re-verified at exec and accept.
            m2_status.MANIFEST_KEY: m2_status.manifest_binding(cfg),
        },
        "graph_expectation": {
            "node_file": str(graph_exp["node_file"]),
            "edge_file": str(graph_exp["edge_file"]),
            "graph_manifest_path": str(graph_manifest_path),
            "graph_execution_receipt_path": str(graph_receipt_path),
            "node_count": int(graph_exp["node_count"]),
            "edge_count": int(graph_exp["edge_count"]),
            "isolate_count": int(graph_exp["isolate_count"]),
            "max_degree": int(graph_exp["max_degree"]),
            "network_fingerprint_sha256": network_fp,
        },
        "input_records": input_records,
    }
    if queue_row is not None:
        check_queue_row_against_context(queue_row, context)
    return context


def check_queue_row_against_context(queue_row: dict[str, str], context: dict[str, Any]) -> None:
    """Queue row fingerprints must equal the context's. On the sidecar lane an EMPTY queue network fingerprint is
    allowed: the row binds to the sidecar network and the binding records ``queue_network_fingerprint_was_missing``."""
    queue_id = queue_row.get(QUEUE_ID_FIELD, "")
    queue_network = queue_row.get("network_fingerprint_sha256_post_correction", "")
    sidecar_lane = context["network_binding"].get("status") == sidecar.BINDING_STATUS
    if not (sidecar_lane and queue_network == "") and queue_network != context["network_fingerprint_sha256"]:
        raise GateFail("QUEUE_NETWORK_FINGERPRINT_MISMATCH", queue_id)
    if queue_row.get("cohort_fingerprint_sha256_post_correction") != context["cohort_fingerprint_sha256"]:
        raise GateFail("QUEUE_COHORT_FINGERPRINT_MISMATCH", queue_id)
    if queue_row.get("cohort_id_post_correction") != context["cohort_binding"]["cohort_id"]:
        raise GateFail("QUEUE_COHORT_ID_MISMATCH", queue_id)


def context_core(context: dict[str, Any]) -> dict[str, Any]:
    """The part of a window context that must be identical between prepare time and execution time."""
    return {k: v for k, v in context.items() if k != "input_records"}


# ---------------------------------------------------------------------------------------------------------------
# Sidecar network window context (P3)
# ---------------------------------------------------------------------------------------------------------------

def cohort_row(cfg: dict[str, Any], window_id: str) -> dict[str, str]:
    path = Path(cfg["cohort_csv_path"])
    if not path.is_file():
        raise GateFail("COHORT_FINGERPRINT_MANIFEST_MISSING", str(path))
    row = _unique(read_csv_rows(path), "COHORT_FINGERPRINT_ROW_NOT_UNIQUE", window_id=window_id, cohort_id=cfg["cohort_id"])
    if row.get("status") != "PASS" or not row.get("sorted_patent_id_sha256"):
        raise GateFail("COHORT_FINGERPRINT_ROW_NOT_PASS", window_id)
    return row


def window_label_mapping(cfg: dict[str, Any], row: dict[str, str], lane: dict[str, Any]) -> dict[str, Any] | None:
    """Record of a legacy label mapping ("2016" -> year_2016); only granted if the cohort row matches the queue row."""
    label = row.get("window", "")
    window_id = queue_window(cfg, row, lane)
    if window_id == label:
        return None
    crow = cohort_row(cfg, window_id)
    if crow["sorted_patent_id_sha256"] != row.get("cohort_fingerprint_sha256_post_correction"):
        raise GateFail("WINDOW_LABEL_MAPPING_COHORT_MISMATCH", f"{label}->{window_id}")
    return {"queue_label": label, "window_id": window_id, "rule": "config window_label_map",
            "cohort_csv": str(Path(cfg["cohort_csv_path"])), "cohort_id": cfg["cohort_id"],
            "cohort_sorted_patent_id_sha256": crow["sorted_patent_id_sha256"], "status": "PASS_COHORT_ROW_MATCH"}


def build_sidecar_context(cfg: dict[str, Any], index: "sidecar.NetworkIndex", layer: str, window_id: str,
                          binding: dict[str, Any] | None = None) -> dict[str, Any]:
    """Window context from the verified sidecar receipt (not from P0 cell manifests); release = P0's official receipt.

    ``layer`` is the NetworkIndex key.  V3.4: with an input-layer ``binding`` (shb_input_binding) the key is the bound
    network; the graph then carries the receipt's layer (base layer for a network variant), and the network binding
    records the index key + binding row.  Without a binding the context is byte-identical to V3.3."""
    verified = index.verified(layer, window_id)  # receipt sha + every output sha256/bytes verified here
    graph_layer = verified["receipt"]["network_layer"] if binding else layer
    if binding and graph_layer != binding["input_graph_layer"]:
        raise GateFail("INPUT_LAYER_BINDING_GRAPH_LAYER_MISMATCH", f"{layer}/{window_id}:{graph_layer}")
    receipt = verified["receipt"]
    cohort = receipt["cohort"]
    crow = cohort_row(cfg, window_id)
    if crow["sorted_patent_id_sha256"] != cohort["sorted_patent_id_sha256"]:
        raise GateFail("SIDECAR_RECEIPT_COHORT_FINGERPRINT_MISMATCH", f"{layer}/{window_id}")
    if cohort.get("patent_count") is not None and int(cohort["patent_count"]) != int(crow["patent_count"]):
        raise GateFail("SIDECAR_RECEIPT_COHORT_PATENT_COUNT_MISMATCH", f"{layer}/{window_id}")
    p0_manifest_path = Path(cfg["p0_root"]) / "cell_manifests" / f"{window_id}.json"
    if not p0_manifest_path.is_file():
        raise GateFail("P0_CELL_MANIFEST_MISSING_FOR_RELEASE_BINDING", str(p0_manifest_path))
    release = read_json(p0_manifest_path).get("release", {})
    release_receipt_path = verify_release(cfg, release)
    row = verified["row"]
    counts = verified["counts"]
    files = {name: {k: rec[k] for k in ("path", "sha256", "bytes")} for name, rec in sorted(verified["files"].items())}
    fp = receipt["network_fingerprint_sha256"]
    graph_expectation = {
        "source": SIDECAR_LANE_SOURCE, "network_layer": graph_layer, "window_id": window_id, "graph_type": verified["graph_type"],
        "network_dir": verified["network_dir"], "receipt_path": verified["receipt_path"],
        "receipt_sha256": verified["receipt_sha256"], "files": files,
        **{key: (None if counts.get(key) is None else int(counts[key]))
           for key in ("node_count", "edge_count", "isolate_count", "max_degree", "arc_count", "incidence_rows")},
        "network_fingerprint_sha256": fp,
    }
    return {
        "window_id": window_id,
        "network_fingerprint_sha256": fp,
        "cohort_fingerprint_sha256": crow["sorted_patent_id_sha256"],
        "release": {k: release.get(k) for k in ("product", "release_date", "data_as_of", "status", "source_receipt_path", "source_receipt_sha256")},
        "cohort_binding": {
            "cohort_id": cfg["cohort_id"], "window_id": window_id, "fingerprint_manifest_path": str(Path(cfg["cohort_csv_path"])),
            "cohort_fingerprint_sha256": crow["sorted_patent_id_sha256"], "patent_count": int(crow["patent_count"]),
        },
        "network_binding": {
            "status": sidecar.BINDING_STATUS, "network_layer": graph_layer, "graph_type": verified["graph_type"],
            "receipt_path": verified["receipt_path"], "receipt_sha256": verified["receipt_sha256"],
            "network_fingerprint_sha256": fp, "manifest_shard": row["_shard"], "manifest_row_index": row["_row_index"],
            "built_utc": row.get("built_utc", ""), "builder_id": row.get("builder_id", ""),
            "release_binding_source": str(p0_manifest_path),
            m2_status.MANIFEST_KEY: m2_status.manifest_binding(cfg),  # M2 (round 10 item 5), see build_window_context
            **({"network_index_key": layer, inbind.CORE_KEY: inbind.contract_view(binding)} if binding else {}),
        },
        "graph_expectation": graph_expectation,
        "input_records": [file_record(p) for p in (Path(cfg["cohort_csv_path"]), p0_manifest_path, release_receipt_path,
                                                    Path(verified["receipt_path"]))]
                         + [{"path": rec["path"], "sha256": rec["sha256"], "bytes": rec["bytes"]} for rec in files.values()],
    }


def bind_row_to_context(context: dict[str, Any], queue_row: dict[str, str] | None) -> dict[str, Any]:
    """NEW context whose sidecar network binding records how the queue row's network fingerprint was bound."""
    if context["network_binding"].get("status") != sidecar.BINDING_STATUS:
        return context
    if queue_row is None:
        note, queue_fp = "pilot_cell_without_queue_row", None
    else:
        queue_fp = queue_row.get("network_fingerprint_sha256_post_correction", "")
        note = "queue_network_fingerprint_was_missing" if queue_fp == "" else "queue_network_fingerprint_matches_sidecar"
    return {**context, "network_binding": {**context["network_binding"], "note": note, "queue_network_fingerprint_sha256": queue_fp}}


def verify_window_context(cfg: dict[str, Any], manifest: dict[str, Any], queue_row: dict[str, str] | None) -> dict[str, Any]:
    m2_status.verify_manifest_binding(cfg, manifest)  # M2 (round 10 item 5): clear code before the generic binding check
    lane = lane_by_id(cfg, manifest.get("lane_id"))
    if is_sidecar(lane):
        binding = inbind.verify_unchanged(cfg, manifest)  # V3.4: same bound input network as at prepare
        layer = inbind.network_key(binding, manifest["network_layer"])
        index = sidecar.NetworkIndex(cfg)
        latest = index.pass_row(layer, manifest["window_id"])
        if latest is None or latest.get("receipt_sha256") != manifest["network_binding"].get("receipt_sha256"):
            raise GateFail("SIDECAR_NETWORK_SUPERSEDED_BY_REBUILD", f"{layer}/{manifest['window_id']}")
        current = bind_row_to_context(build_sidecar_context(cfg, index, layer, manifest["window_id"], binding), queue_row)
        if queue_row is not None:
            check_queue_row_against_context(queue_row, current)
    else:
        current = build_window_context(cfg, manifest["window_id"], queue_row)
    recorded = {
        "window_id": manifest["window_id"],
        "network_fingerprint_sha256": manifest["network_fingerprint_sha256"],
        "cohort_fingerprint_sha256": manifest["cohort_fingerprint_sha256"],
        "release": manifest["release"],
        "cohort_binding": manifest["cohort_binding"],
        "network_binding": manifest["network_binding"],
        "graph_expectation": manifest["graph_expectation"],
    }
    if canonical_sha256(context_core(current)) != canonical_sha256(recorded):
        raise GateFail("WINDOW_BINDING_CHANGED_SINCE_PREPARE", manifest["window_id"])
    return current


# ---------------------------------------------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------------------------------------------

def load_graph(cfg: dict[str, Any], graph_expectation: dict[str, Any], window_id: str | None = None) -> dict[str, Any]:
    """Sidecar layers: generic loader (shb_graph_sidecar). Assignee P0 graph: P0's loader + layer/type keys (NEW dict)."""
    if graph_expectation.get("source") == SIDECAR_LANE_SOURCE:
        return sidecar.load_sidecar_graph(graph_expectation)
    ensure_p0_importable(cfg)
    from production_graph import load_assignee_binary_graph  # noqa: PLC0415  (P0 original path)

    try:
        graph = load_assignee_binary_graph(
            graph_expectation["node_file"],
            graph_expectation["edge_file"],
            expected_nodes=int(graph_expectation["node_count"]),
            expected_edges=int(graph_expectation["edge_count"]),
        )
    except ValueError as exc:
        raise GateFail("GRAPH_LOAD_CONTRACT_FAIL", str(exc)) from exc
    if graph["isolate_count"] != int(graph_expectation["isolate_count"]) or graph["max_degree"] != int(graph_expectation["max_degree"]):
        raise GateFail("GRAPH_DEGREE_OR_ISOLATE_CONTRACT_FAIL")
    return {**graph, "network_layer": "assignee_projection", "window_id": window_id, "graph_type": "one_mode_undirected",
            "network_dir": None}
