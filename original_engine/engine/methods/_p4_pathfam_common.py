"""P4 lane "pathfam" shared helpers (NOT a plugin; no METHOD_ID) for the path-based methods governed by
RESEARCHER_DECISIONS_P4.md R1-Q1 (SHCE family, GH20), R1-Q3 (walk_discounted_quality, BCON26 App. B) and
R1-Q4 (shortest_bypass_rho, BCON26 App. B).

Native binding.  Every native file is sha256-verified (values = registry 88 columns) before use and imported
read-only from its original path with bytecode writing disabled (never copied, never modified):
  bypass_exclusivity.py      revision_20261203            BCON26 App. B shortest-bypass score (rho grid .25/.5/.75)
  walk_discounted_quality.py implementation_inventory     BCON26 App. B walk-discounted pair quality (exact resolvent)
  shce_geodesic.py           implementation_inventory     GH20 SHCE for arbitrary dmax (bounded exact enumeration)
  shce_two_step.py           revision_20261203            GH20 dmax=2 exact reduction + independent geodesic oracle

Scope: binary undirected loopless one-mode layers CPC_subclass_projection, CPC_group_projection, assignee_projection
(the layers on which the P4 gap register lists these methods as unlockable).  Nothing here changes a formula.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

REVISION_ROOT = C.INVENTORY_ROOT.parent
S_ROOT = C.INVENTORY_ROOT / "offline_engineering_20261207" / "offline_supervisor_20261208"
LANE_DIR = S_ROOT / "p4_impl" / "pathfam"
EVIDENCE_DIR = LANE_DIR / "evidence"
DECISIONS_PATH = S_ROOT / "p4_definitions" / "RESEARCHER_DECISIONS_P4.md"
CANDIDATE_STATUS = "CANDIDATE_PENDING_INDEPENDENT_AUDIT_P4_PATHFAM"

LAYERS = ("CPC_subclass_projection", "CPC_group_projection", "assignee_projection")

NATIVE = {
    "bypass_exclusivity": (REVISION_ROOT / "bypass_exclusivity.py",
                           "5529c12cc665455b52439b4839effb4249c078bf67e0670d416154234107fff3"),
    "walk_discounted_quality": (C.INVENTORY_ROOT / "walk_discounted_quality.py",
                                "1d913a58ee50fca8dad8944594d10e4de93ec1915b5c1a70ad8bb797ba941e6e"),
    "shce_geodesic": (C.INVENTORY_ROOT / "shce_geodesic.py",
                      "110a680a58f56c92800f86d8a32301711b6a79c78709f944edeb403d84ac806f"),
    "shce_two_step": (REVISION_ROOT / "shce_two_step.py",
                      "dd5dfb5913d18be3c3fbd935060b2b850a6dde8b8183dca868b7db86da345bf6"),
}
BCON26_PDF = ("borgatti-everett-2026-beyond-constraint-measuring-brokerage-opportunity-and-exclusivity.pdf",
              "7067f9c4ccc011b40ef0ccc1d786fb13c8f06d619de9b296b9d6d6d95f633612")
GH20_PDF = ("s40649-020-00079-4.pdf", "68b4b594e206c93c0c235f70484d3e937a9f5225d532fbac7ed75ceaebd0be12")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def canonical_sha256(value: Any) -> str:
    """Same canonical JSON hash as harness shb_io.canonical_sha256 (== the harness parameter_sha256)."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


HELPER_PATH = Path(__file__).resolve()
_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def _cached_sha(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _HASH_CACHE:
        _HASH_CACHE[key] = sha256_file(path)
    return _HASH_CACHE[key]


def native_failures(names: Sequence[str]) -> list[str]:
    out = []
    for name in names:
        path, sha = NATIVE[name]
        if not path.is_file():
            out.append(f"NATIVE_CODE_MISSING:{path.name}")
        elif _cached_sha(path) != sha:
            out.append(f"NATIVE_CODE_SHA256_MISMATCH:{path.name}")
    return out


_LOADED: dict[str, Any] = {}


def load_native(name: str):
    """Hash-verified, read-only import of a native module from its original path (no __pycache__ written)."""
    failures = native_failures([name])
    if failures:
        raise ImportError(";".join(failures))
    path = NATIVE[name][0]
    hit = _LOADED.get(name)
    if hit is not None and Path(hit.__file__).resolve() == path.resolve():
        return hit
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(f"p4pathfam_native_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != path.resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{name}:{module.__file__}")
    _LOADED[name] = module
    return module


def evidence_record(method_id: str) -> dict:
    path = EVIDENCE_DIR / f"P4_PATHFAM_EVIDENCE_{method_id}.json"
    return {"path": str(path), "sha256": sha256_file(path) if path.is_file() else "PENDING_EVIDENCE_BUILD"}


def source_block(method_id: str, natives: Sequence[str], formula_source_ids: str, locators: str, pdf: tuple[str, str],
                 decision: str, native_function: str, binding: str, notes: str) -> dict:
    return {
        "registry_row_method_id": method_id,
        "registry_path": str(C.REGISTRY_PATH),
        "registry_sha256": C.REGISTRY_SHA256,
        "registry_gate_original": "BASELINE_STATUS_CARRIED_OR_EXCEPTION (unchanged)",
        "candidate_status": CANDIDATE_STATUS,
        "researcher_decision": {"path": str(DECISIONS_PATH), "item": decision},
        "formula_source_ids": formula_source_ids,
        "formula_locators": locators,
        "source_pdf": {"file": pdf[0], "sha256": pdf[1]},
        "native_function": native_function,
        "native_binding": binding,
        "native_code_paths": [str(NATIVE[n][0]) for n in natives],
        "native_code_sha256": {str(NATIVE[n][0]): NATIVE[n][1] for n in natives},
        "plugin_helper_path": str(HELPER_PATH),
        "notes": notes,
    }


# ----------------------------------------------------------------------------------------------------- domain

def domain(layers: Sequence[str] = LAYERS) -> dict:
    return L.domain_block(dict(C.DOMAIN_BINARY), layers)


def domain_failures(graph: dict, dom: dict, natives: Sequence[str]) -> list[str]:
    failures = L.layer_failures(graph, dom)
    if failures:
        return failures
    return C.binary_graph_failures(graph, ()) + native_failures(natives)


# ----------------------------------------------------------------------------------------------------- graph caches

_CACHE: dict[str, Any] = {"adjacency": None}


def _cache(graph: dict) -> dict:
    adjacency = graph["adjacency"]
    if _CACHE.get("adjacency") is not adjacency:
        _CACHE.clear()
        _CACHE["adjacency"] = adjacency
    return _CACHE


def csr(graph: dict):
    """Binary symmetric CSR (float64 ones; rows sorted ascending, as the adjacency tuples); cached per graph."""
    cache = _cache(graph)
    if "csr" not in cache:
        import numpy as np
        from scipy import sparse

        indptr, flat = L.adjacency_csr(graph["adjacency"])
        n = len(graph["adjacency"])
        A = sparse.csr_matrix((np.ones(flat.size, dtype=np.float64), flat, indptr), shape=(n, n))
        A.sort_indices()
        cache["csr"] = A
    return cache["csr"]


def components(graph: dict):
    """(n_components, labels, members) for the whole window graph; members[c] = sorted node indices."""
    cache = _cache(graph)
    if "components" not in cache:
        import numpy as np
        from scipy.sparse import csgraph

        A = csr(graph)
        count, labels = csgraph.connected_components(A, directed=False)
        order = np.argsort(labels, kind="stable")
        bounds = np.searchsorted(labels[order], np.arange(count + 1))
        members = [order[bounds[c]:bounds[c + 1]] for c in range(count)]
        cache["components"] = (int(count), labels, members)
    return cache["components"]


def set_graph(graph: dict) -> list[set]:
    """g[i] = set of neighbour indices (the input shape of the natives' score functions); cached per graph."""
    cache = _cache(graph)
    if "sets" not in cache:
        cache["sets"] = [set(nbrs) for nbrs in graph["adjacency"]]
    return cache["sets"]


def gap_count(graph: dict, i: int) -> int:
    """P = C(k,2) - t (BCON26 Sec. 5): number of non-adjacent alter pairs of ego i."""
    g = set_graph(graph)
    alters = g[i]
    k = len(alters)
    if k < 2:
        return 0
    t = sum(len(g[j] & alters) for j in alters) // 2
    return math.comb(k, 2) - t


def rel_err(observed, expected) -> float:
    err = C.abs_err(observed, expected)
    if err in (0.0, math.inf) or expected is None:
        return err
    return err / max(1.0, abs(float(expected)))


# ----------------------------------------------------------------------------------------------------- features

def degree_features(graph: dict) -> dict:
    """Exact work features from the degree sequence and the largest component (numpy)."""
    import numpy as np

    A = csr(graph)
    k = np.diff(A.indptr).astype(np.int64)
    count, labels, members = components(graph)
    sizes = np.bincount(labels, minlength=count).astype(np.int64)
    comp_arcs = np.bincount(labels, weights=k, minlength=count).astype(np.int64)
    giant = int(sizes.argmax()) if count else 0
    # sum over egos of (component size) * k_i and of (component arcs) * k_i: BFS / solve cost drivers
    return {"n": int(k.size), "m": int(k.sum() // 2), "arcs": int(k.sum()), "max_degree": int(k.max(initial=0)),
            "isolates": int((k == 0).sum()), "components": int(count),
            "giant_nodes": int(sizes[giant]) if count else 0, "giant_arcs": int(comp_arcs[giant]) if count else 0,
            "sum_k2": int((k * k).sum()), "pairs": int((k * (k - 1) // 2).sum()),
            "sum_comp_size_sq": int((sizes * sizes).sum()), "sum_comp_size_arcs": int((sizes * comp_arcs).sum()),
            "sum_k_comp_arcs": int((k * comp_arcs[labels]).sum()), "sum_k_comp_size": int((k * sizes[labels]).sum())}
