"""Shared helpers for the P3 addendum plugins (ego_betweenness, ISH_degree_weighted, RSH_binary_sociocentric,
JS_seven_count_O1).  NOT a plugin (no METHOD_ID).

These methods have registry status BASELINE_STATUS_CARRIED_OR_EXCEPTION; their eligibility comes only from
methods_decisions/REGISTRY_ADDENDUM_P3.csv (closure_validation_status PASS_METHOD_SPECIFIC_P3_ADDENDUM), never
from the original 88-row registry, which is not edited.  Native code is the registry-hashed family code in the
revision root (metrics_v2.py, extended_measures.py, weighted_projection.py, weighted_js.py).  It is imported read
only from its original path after sha256 verification, with bytecode writing disabled; it is never copied or
modified.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402

REVISION_ROOT = C.INVENTORY_ROOT.parent
ADDENDUM_PATH = Path(_HERE).parent / "methods_decisions" / "REGISTRY_ADDENDUM_P3.csv"
ADDENDUM_STATUS = "PASS_METHOD_SPECIFIC_P3_ADDENDUM"

# sha256 exactly as recorded in the registry column native_code_sha256_json (family candidates) of each row
ROOT_NATIVE_SHA256 = {
    "metrics_v2": "a427f96c4c4509d680445f4b1133bd9617698547299a6afbfd5b0a8c9a37487d",
    "extended_measures": "5c1aff4ca8b18f32d260baaddc0810292d778f6805ee687adfee9b0455e4d7e6",
    "weighted_projection": "ef8f25193099fcd28dc32a8005c1322141773cdf471c889480a7d81955498550",
    "weighted_js": "7ea0d213d7fa530d840484eb6a06a05b77c071b48de699b540eb761609daed17",
}
ROOT_NATIVE_DEPENDS = {
    "metrics_v2": (),
    "weighted_projection": (),
    "extended_measures": ("weighted_projection",),
    "weighted_js": ("weighted_projection",),
}


def root_native_path(name: str) -> Path:
    return REVISION_ROOT / f"{name}.py"


def root_hash_failures(names) -> list[str]:
    failures, seen = [], set()
    for name in names:
        for dep in (name, *ROOT_NATIVE_DEPENDS[name]):
            if dep in seen:
                continue
            seen.add(dep)
            path = root_native_path(dep)
            if not path.is_file():
                failures.append(f"NATIVE_CODE_MISSING:{dep}.py")
            elif C.sha256_file(path) != ROOT_NATIVE_SHA256[dep]:
                failures.append(f"NATIVE_CODE_SHA256_MISMATCH:{dep}.py")
    return failures


def load_root_native(name: str):
    failures = root_hash_failures([name])
    if failures:
        raise ImportError(";".join(failures))
    root = str(REVISION_ROOT)
    if root not in sys.path:
        sys.path.append(root)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # never write __pycache__ into the protected revision folder
    try:
        module = importlib.import_module(name)
        for dep in ROOT_NATIVE_DEPENDS[name]:
            dep_mod = importlib.import_module(dep)
            if Path(dep_mod.__file__).resolve() != root_native_path(dep).resolve():
                raise ImportError(f"NATIVE_MODULE_SHADOWED:{dep}:{dep_mod.__file__}")
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != root_native_path(name).resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{name}:{module.__file__}")
    return module


def source_block(method_id: str, native_names, formula_source_id: str, locators: str, notes: str,
                 native_function: str) -> dict:
    return {
        "registry_row_method_id": method_id,
        "registry_path": str(C.REGISTRY_PATH),
        "registry_sha256": C.REGISTRY_SHA256,
        "registry_gate_original": "BASELINE_STATUS_CARRIED_OR_EXCEPTION (unchanged)",
        "addendum_path": str(ADDENDUM_PATH),
        "addendum_closure_validation_status": ADDENDUM_STATUS,
        "formula_source_ids": formula_source_id,
        "formula_locators": locators,
        "native_function": native_function,
        "native_code_paths": [str(root_native_path(n)) for n in native_names],
        "native_code_sha256": {str(root_native_path(n)): ROOT_NATIVE_SHA256[n] for n in native_names},
        "plugin_helper_path": str(Path(__file__).resolve()),
        "plugin_helper_sha256": C.sha256_file(Path(__file__).resolve()),
        "notes": notes,
    }


_SET_CACHE: dict[int, tuple[object, dict]] = {}


def set_graph(graph: dict) -> dict[int, set[int]]:
    """Read-only dict-of-sets view of the binary adjacency (index -> set of neighbour indices), cached per graph."""
    adjacency = graph["adjacency"]
    hit = _SET_CACHE.get(id(adjacency))
    if hit is not None and hit[0] is adjacency:
        return hit[1]
    g = {i: set(nbrs) for i, nbrs in enumerate(adjacency)}
    _SET_CACHE.clear()
    _SET_CACHE[id(adjacency)] = (adjacency, g)
    return g


def binary_domain_failures(graph: dict, native_names) -> list[str]:
    failures = C.binary_graph_failures(graph, ())
    return failures + root_hash_failures(native_names)


def undefined_row(node_id, degree: int, columns: dict, reason: str) -> dict:
    return {"node_id": node_id, "degree": degree, **{k: None for k in columns}, "undefined_reason": reason}


def rel_err(observed, expected) -> float:
    """Scale-aware error |obs - exp| / max(1, |exp|): ego-level sums over up to ~10^5 alter pairs carry
    summation-order noise proportional to their magnitude; values <= 1 keep the absolute criterion."""
    err = C.abs_err(observed, expected)
    if err in (0.0, float("inf")) or expected is None:
        return err
    return err / max(1.0, abs(float(expected)))
