"""Discovery, loading and contract validation of method plugins (``S\\methods\\<method_id>.py``).

Plugins are imported from their own path (never copied). Helper modules that a plugin imports from the
methods directory (files starting with ``_``) and the plugin's declared native code are hash-bound too.

Optional hooks honoured in addition to the frozen interface (PLUGIN_INTERFACE.md):
  * ``prepare_graph(graph, window_id) -> dict``  returns a NEW graph dict with method-specific inputs attached;
  * ``required_inputs(window_id) -> list[{"path","sha256"}]``  extra frozen inputs to hash-bind into the manifest.
The harness always passes a copy of the P0 graph dict with two extra keys: ``window_id`` and
``network_fingerprint_sha256``.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from shb_io import GateFail, canonical_json, canonical_sha256, file_record, sha256_file

REQUIRED_ATTRS = ("METHOD_ID", "PLUGIN_VERSION", "DOMAIN", "PARAMETERS", "SOURCE", "OUTPUT_COLUMNS")
REQUIRED_FUNCS = ("domain_check", "compute_chunk", "oracle", "estimate_work")
UNIT_LEVELS = ("node", "edge_list", "pair")
EXPECTED_DOMAIN = {
    "network_layer": "assignee_projection",
    "graph_type": "one_mode_undirected_binary",
    "directed": False,
    "weighted": False,
}


def discover_plugins(methods_dir: Path) -> list[tuple[str, Path]]:
    """Plugin files are ``<method_id>.py`` not starting with ``_``; sorted for determinism."""
    if not methods_dir.is_dir():
        return []
    found = []
    for path in sorted(methods_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        found.append((path.stem, path))
    return found


def methods_dir_fingerprint(methods_dir: Path) -> str:
    entries = []
    if methods_dir.is_dir():
        for path in sorted(methods_dir.glob("*.py")):
            try:
                entries.append([path.name, sha256_file(path)])
            except OSError:
                entries.append([path.name, "UNREADABLE"])
    return canonical_sha256(entries)


def _purge_methods_modules(methods_dir: Path) -> None:
    base = methods_dir.resolve()
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if file and Path(file).resolve().parent == base:
            del sys.modules[name]


def _loaded_helpers(methods_dir: Path, plugin_path: Path) -> list[Path]:
    base = methods_dir.resolve()
    helpers = set()
    for module in list(sys.modules.values()):
        file = getattr(module, "__file__", None)
        if not file:
            continue
        p = Path(file).resolve()
        if p.parent == base and p != plugin_path.resolve():
            helpers.add(p)
    return sorted(helpers)


def load_plugin(plugin_path: Path, methods_dir: Path, expected_method_id: str | None = None) -> ModuleType:
    """Import a plugin from its path and validate the frozen interface. Raises GateFail with a code."""
    plugin_path = plugin_path.resolve()
    methods_dir = methods_dir.resolve()
    if str(methods_dir) not in sys.path:
        sys.path.insert(0, str(methods_dir))
    _purge_methods_modules(methods_dir)
    module_name = f"shb_plugin_{plugin_path.stem}_{sha256_file(plugin_path)[:12]}"
    spec = importlib.util.spec_from_file_location(module_name, plugin_path)
    if spec is None or spec.loader is None:
        raise GateFail("PLUGIN_IMPORT_FAILED", str(plugin_path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # plugin authoring errors must become a recorded BLOCKED code
        sys.modules.pop(module_name, None)
        raise GateFail("PLUGIN_IMPORT_FAILED", f"{type(exc).__name__}: {exc}") from exc
    validate_plugin(module, plugin_path.stem if expected_method_id is None else expected_method_id)
    return module


def validate_plugin(module: ModuleType, expected_method_id: str) -> None:
    for attr in REQUIRED_ATTRS:
        if not hasattr(module, attr):
            raise GateFail("PLUGIN_ATTRIBUTE_MISSING", attr)
    for func in REQUIRED_FUNCS:
        if not callable(getattr(module, func, None)):
            raise GateFail("PLUGIN_FUNCTION_MISSING", func)
    if module.METHOD_ID != expected_method_id:
        raise GateFail("PLUGIN_METHOD_ID_MISMATCH", f"{module.METHOD_ID!r} != {expected_method_id!r}")
    if not isinstance(module.PLUGIN_VERSION, str) or not module.PLUGIN_VERSION:
        raise GateFail("PLUGIN_VERSION_INVALID")
    for attr in ("DOMAIN", "PARAMETERS", "SOURCE"):
        value = getattr(module, attr)
        if not isinstance(value, dict):
            raise GateFail("PLUGIN_ATTRIBUTE_NOT_DICT", attr)
        try:
            canonical_json(value)
        except (TypeError, ValueError) as exc:
            raise GateFail("PLUGIN_ATTRIBUTE_NOT_JSON", f"{attr}: {exc}") from exc
    if "network_layers" in module.DOMAIN:  # P3: plugin declares the layers and the graph type it supports
        layers = module.DOMAIN["network_layers"]
        if not isinstance(layers, list) or not layers or not all(isinstance(x, str) and x for x in layers) or len(set(layers)) != len(layers):
            raise GateFail("PLUGIN_DOMAIN_NETWORK_LAYERS_INVALID", repr(layers))
        if module.DOMAIN.get("graph_type") not in GRAPH_TYPES_ACCEPTED:
            raise GateFail("PLUGIN_DOMAIN_GRAPH_TYPE_INVALID", repr(module.DOMAIN.get("graph_type")))
    else:  # pre-P3 plugins: exactly the original assignee lane domain
        for key, expected in EXPECTED_DOMAIN.items():
            if module.DOMAIN.get(key) != expected:
                raise GateFail("PLUGIN_DOMAIN_OUTSIDE_LANE", f"{key}={module.DOMAIN.get(key)!r}")
    if not isinstance(module.DOMAIN.get("requires", []), list):
        raise GateFail("PLUGIN_DOMAIN_REQUIRES_NOT_LIST")
    columns = module.OUTPUT_COLUMNS
    if (
        not isinstance(columns, (list, tuple))
        or not columns
        or columns[0] not in ("node_id", "unit_id")
        or len(set(columns)) != len(columns)
        or not all(isinstance(c, str) and c for c in columns)
    ):
        raise GateFail("PLUGIN_OUTPUT_COLUMNS_INVALID")
    graph_level = getattr(module, "graph_level", None)
    if graph_level is not None and not callable(graph_level):
        raise GateFail("PLUGIN_GRAPH_LEVEL_NOT_CALLABLE")
    level = getattr(module, "UNIT_LEVEL", None)
    if level is not None and level not in UNIT_LEVELS:
        raise GateFail("PLUGIN_UNIT_LEVEL_INVALID", repr(level))
    if level in ("edge_list", "pair") and graph_level is None:
        raise GateFail("PLUGIN_GRAPH_LEVEL_REQUIRED_FOR_UNIT_LEVEL", level)
    if level == "node" and columns[0] != "node_id" and columns[0] != "unit_id":
        raise GateFail("PLUGIN_OUTPUT_COLUMNS_INVALID")
    for hook in ("attach_domain_inputs", "prepare_graph", "required_inputs"):
        value = getattr(module, hook, None)
        if value is not None and not callable(value):
            raise GateFail("PLUGIN_HOOK_NOT_CALLABLE", hook)


GRAPH_TYPES_ACCEPTED = ("one_mode_undirected", "one_mode_undirected_binary", "one_mode_directed", "two_mode")


def declared_layers(module: ModuleType) -> list[str]:
    """DOMAIN["network_layers"]; a plugin without the key is treated as ["assignee_projection"]."""
    return list(module.DOMAIN.get("network_layers") or ["assignee_projection"])


def declared_graph_type(module: ModuleType) -> str:
    """Normalised graph type ("one_mode_undirected_binary" is an alias of "one_mode_undirected")."""
    value = module.DOMAIN.get("graph_type", "one_mode_undirected")
    return "one_mode_undirected" if value == "one_mode_undirected_binary" else value


def layer_domain_block(module: ModuleType, layer: str, layer_graph_type: str) -> tuple[str, str] | None:
    """(status, code) when the (method, layer) pair is outside the plugin's declared domain, else None."""
    if layer not in declared_layers(module):
        return "BLOCKED_DOMAIN_LAYER_NOT_DECLARED", f"BLOCKED_DOMAIN_LAYER_NOT_DECLARED:{layer}"
    if declared_graph_type(module) != layer_graph_type:
        return ("BLOCKED_DOMAIN_GRAPH_TYPE_MISMATCH",
                f"BLOCKED_DOMAIN_GRAPH_TYPE_MISMATCH:plugin={declared_graph_type(module)}:layer={layer_graph_type}")
    return None


def unit_level(module: ModuleType) -> str:
    """Declared UNIT_LEVEL, or "auto" (graph_level decides) when the optional attribute is absent."""
    return getattr(module, "UNIT_LEVEL", None) or "auto"


def plugin_code_records(module: ModuleType, plugin_path: Path, methods_dir: Path, native_base: Path) -> list[dict[str, Any]]:
    """Plugin file + helper modules loaded from methods_dir + SOURCE native code (verified now).

    Relative native paths follow the registry convention and are resolved against ``native_base``
    (revision_20261203, i.e. shb_config INVENTORY.parent), never against the process working directory.
    """
    records = [file_record(plugin_path)]
    for helper in _loaded_helpers(methods_dir, plugin_path):
        records.append(file_record(helper))
    native = module.SOURCE.get("native_code_sha256") or {}
    if not isinstance(native, dict):
        raise GateFail("PLUGIN_SOURCE_NATIVE_SHA_NOT_DICT")
    for path_text, expected in sorted(native.items()):
        path = Path(path_text)
        if not path.is_absolute():
            path = Path(native_base) / path
        if not path.is_file():
            raise GateFail("PLUGIN_NATIVE_CODE_MISSING", f"{path_text} -> {path}")
        record = file_record(path)
        if record["sha256"] != str(expected).lower():
            raise GateFail("PLUGIN_NATIVE_CODE_SHA256_MISMATCH", path_text)
        records.append(record)
    seen: set[str] = set()
    unique = []
    for record in records:
        key = str(Path(record["path"]).resolve()).lower()
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


def plugin_required_inputs(module: ModuleType, window_id: str) -> list[dict[str, Any]]:
    hook = getattr(module, "required_inputs", None)
    if hook is None:
        return []
    raw = hook(window_id)
    records = []
    for item in raw or []:
        path = Path(item["path"])
        if not path.is_file():
            raise GateFail("DOMAIN_INPUT_NOT_AVAILABLE", str(path))
        record = file_record(path)
        if item.get("sha256") and record["sha256"] != str(item["sha256"]).lower():
            raise GateFail("DOMAIN_INPUT_SHA256_MISMATCH", str(path))
        records.append(record)
    return records


def plugin_graph(module: ModuleType, base_graph: dict[str, Any], window_id: str, network_fp: str) -> dict[str, Any]:
    """Copy of the P0 graph (+window_id, network fingerprint), then the plugin's optional input hooks.

    ``attach_domain_inputs`` runs right after load and before ``domain_check``. A hook that cannot find its
    frozen input raises; the message (e.g. DOMAIN_INPUT_NOT_AVAILABLE:...) becomes the BLOCKED code.
    """
    graph = {**base_graph, "window_id": window_id, "network_fingerprint_sha256": network_fp}
    for hook_name in ("attach_domain_inputs", "prepare_graph"):
        hook = getattr(module, hook_name, None)
        if hook is None:
            continue
        try:
            prepared = hook(graph, window_id)
        except (KeyError, ValueError, FileNotFoundError) as exc:
            text = str(exc).strip("'\"")
            code = text.split(":", 1)[0] if text.startswith("DOMAIN_INPUT") else f"DOMAIN_INPUT_NOT_AVAILABLE:{hook_name}"
            raise GateFail(code, text[:2000]) from exc
        if not isinstance(prepared, dict):
            raise GateFail("PLUGIN_HOOK_RETURN_NOT_DICT", hook_name)
        graph = prepared
    return graph


def attached_input_records(graph: dict[str, Any], base_keys: set[str]) -> list[dict[str, Any]]:
    """Collect every {"path","sha256"} record the plugin attached under new graph keys; re-hash each file."""
    found: dict[str, str] = {}

    def walk(value: Any, depth: int) -> None:
        if depth > 6:
            return
        if isinstance(value, dict):
            path, sha = value.get("path"), value.get("sha256")
            if isinstance(path, str) and isinstance(sha, str) and len(sha) == 64:
                found[str(Path(path))] = sha.lower()
            for child in value.values():
                if isinstance(child, (dict, list)):
                    walk(child, depth + 1)
        elif isinstance(value, list) and len(value) <= 10000:
            for child in value:
                if isinstance(child, (dict, list)):
                    walk(child, depth + 1)

    for key in sorted(set(graph) - base_keys):
        walk(graph[key], 0)
    records = []
    for path_text, sha in sorted(found.items()):
        path = Path(path_text)
        if not path.is_file():
            raise GateFail("DOMAIN_INPUT_NOT_AVAILABLE", path_text)
        record = file_record(path)
        if record["sha256"] != sha:
            raise GateFail("DOMAIN_INPUT_SHA256_MISMATCH", path_text)
        records.append(record)
    return records


GRAPH_BASE_KEYS = {"window_id", "network_fingerprint_sha256", "network_layer", "graph_type", "network_dir"}


def run_domain_check(module: ModuleType, graph: dict[str, Any]) -> list[str]:
    failures = module.domain_check(graph)
    if not isinstance(failures, (list, tuple)) or not all(isinstance(f, str) for f in failures):
        raise GateFail("PLUGIN_DOMAIN_CHECK_RETURN_INVALID")
    return list(failures)


def validated_estimate(module: ModuleType, graph: dict[str, Any]) -> dict[str, Any]:
    estimate = module.estimate_work(graph)
    if not isinstance(estimate, dict):
        raise GateFail("PLUGIN_ESTIMATE_INVALID", "not a dict")
    out = {}
    for key, kind in (("work_units", int), ("est_seconds", float), ("est_peak_rss_bytes", int)):
        value = estimate.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value < 0:
            raise GateFail("PLUGIN_ESTIMATE_INVALID", f"{key}={value!r}")
        out[key] = kind(value)
    extra = {k: v for k, v in estimate.items() if k not in out}
    try:
        json.dumps(extra, allow_nan=False)
    except (TypeError, ValueError):
        extra = {"unserialisable_extra_keys": sorted(extra)}
    out["extra"] = extra
    return out


def parameter_sha256(module: ModuleType) -> str:
    return canonical_sha256(module.PARAMETERS)
