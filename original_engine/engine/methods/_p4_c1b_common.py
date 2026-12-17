"""P4 Lane C1b shared helpers (NOT a plugin; no METHOD_ID) for the seven decision-free addendum candidates:

  one-mode (CPC_subclass_projection, CPC_group_projection; binary undirected loopless):
      P, Q, PQ                -> revision_20261203/metrics_v2.py::score  (Borgatti & Everett 2026 "Beyond Constraint", Sec. 5)
      JS_seven_binary_O1      -> revision_20261203/metrics_v2.py::score  (Johnson & Sasson 2026 Eq. (4) -> binary Eq. (5))
  two-mode (assignee_patent_incidence; actor = assignee side = NODES side, as in BC18):
      BC_effective_size_binary, BC_redundancy_binary -> revision_20261203/native_two_mode.py::optimized  (BC18 Eqs. (6)-(7))
      BC_constraint_dyadic                           -> implementation_inventory_20261204/bc18_constraint_dyadic.py (BC18 Eq. (8))

Native binding.  Every native file is sha256-verified before use and imported read-only from its original path with
bytecode writing disabled (never copied, never modified).  The two-mode plugins CALL the native functions.  The one-mode
plugins execute an EXACT PORT of the statements of ``metrics_v2.score`` that produce the requested key (same
expressions, same operand objects, same iteration and accumulation order), because ``score`` evaluates every family
quantity at once (P, PQ, the JS7 quadruple loop, hierarchy, ...) and would charge each single-quantity cell the cost of
all of them.  The port is checked bit-for-bit against ``score`` (tests: exhaustive small graphs and the full
CPC_subclass_projection year_2017 window; oracle: a seeded subset of every cell).  No formula, convention or parameter
differs from the native code.

Undefined values (``None`` + ``undefined_reason``) only where the source/native makes them undefined:
  Q at P = 0 (BCON26 Table 1 row k=7 prints "undefined"; metrics_v2 returns Q=None)  -> P_ZERO_NO_BROKERED_PAIRS
  JS7 terms at k = 0 (T1 = 1/k; metrics_v2 returns js*=None)                       -> ISOLATE_UNDEFINED
P = 0 and PQ = 0 for P = 0 (empty count / empty sum; Table 1 row k=7 prints P=0, PQ=0.0).  BC18 ES = 0 and
redundancy sum = 0 without same-class contacts (BC18 p. 15: ES "ranges from 0 (in the event of no same-class
contacts)"; native returns 0.0 for both).  BC18 Eq. (8) dyads exist only for alters sharing an eligible affiliation.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import sys
from itertools import combinations
from math import comb
from pathlib import Path
from typing import Any, Callable, Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

REVISION_ROOT = C.INVENTORY_ROOT.parent
S_ROOT = Path(_HERE).parent
EVIDENCE_DIR = S_ROOT / "p4_lane_c" / "methods" / "evidence"
CANDIDATE_ADDENDUM = S_ROOT / "methods_decisions" / "REGISTRY_ADDENDUM_P4_V3_CANDIDATE.csv"
CANDIDATE_STATUS = "CANDIDATE_PENDING_INDEPENDENT_AUDIT_P4_C1B"

ONE_MODE_LAYERS = ("CPC_subclass_projection", "CPC_group_projection")
TWO_MODE_LAYERS = ("assignee_patent_incidence",)
GT_TWO_MODE = "two_mode"

# native files: (path, sha256 recorded by the Lane C1 evidence bundles and the registry family columns)
NATIVE = {
    "metrics_v2": (REVISION_ROOT / "metrics_v2.py",
                   "a427f96c4c4509d680445f4b1133bd9617698547299a6afbfd5b0a8c9a37487d"),
    "native_two_mode": (REVISION_ROOT / "native_two_mode.py",
                        "1bf57695f32a195b491383d823172e0d47d010c194728c71d73cb51959d2def9"),
    "bc18_constraint_dyadic": (C.INVENTORY_ROOT / "bc18_constraint_dyadic.py",
                               "adbe7efd05faf0452854a26bdd187168333d92dff978425ab0adbab11c0952cc"),
}
BCON26_PDF = ("borgatti-everett-2026-beyond-constraint-measuring-brokerage-opportunity-and-exclusivity.pdf",
              "7067f9c4ccc011b40ef0ccc1d786fb13c8f06d619de9b296b9d6d6d95f633612")
JS26_PDF = ("johnson-sasson-2026-reassessing-constraint-s-meaning-a-framework-for-reinterpreting-structural-holes-findings.pdf",
            "79d42a97e7797bd85564aebbae61c2b69777c115bbf5d0b96ea25db68186d0ee")
BC18_PDF = ("1-s2.0-S0378873317302241-main.pdf", "568a0a83c08858e99836578113b41ebeac5f7884f7a657f34b7fd3f499111a8e")

TOL_ABS = 1e-12
# PQ / Q: the native accumulates up to C(k,2) positive terms left to right (relative error <= (P-1) * 2**-53);
# the independent reference uses math.fsum.  1e-10 relative covers P <= ~9e5 brokered pairs in the worst case and the
# observed error (2.5e-13 on CPC_subclass year_2017, P up to ~1.8e5) with margin.  Verification tolerance only.
TOL_REL_SUM = 1e-10
NATIVE_PARITY_MAX_EGOS = 60            # oracle: seeded subset re-evaluated by the native function itself
NATIVE_PARITY_MAX_DEGREE = 120
NATIVE_PARITY_SECONDS = 30.0           # wall budget of that subset (verification only; never a formula parameter)
DENSE_ORACLE_MAX_K = 2500              # dense k x k reference per ego up to this degree, row blocks above it
BLOCK_CELLS = 4_000_000


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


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
        spec = importlib.util.spec_from_file_location(f"p4c1b_native_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != path.resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{name}:{module.__file__}")
    _LOADED[name] = module
    return module


def evidence_record(method_id: str) -> dict:
    path = EVIDENCE_DIR / f"{method_id}.json"
    return {"path": str(path), "sha256": sha256_file(path) if path.is_file() else "MISSING"}


def source_block(method_id: str, natives: Sequence[str], formula_source_ids: str, locators: str, pdf: tuple[str, str],
                 native_function: str, binding: str, notes: str) -> dict:
    return {
        "registry_row_method_id": method_id,
        "registry_path": str(C.REGISTRY_PATH),
        "registry_sha256": C.REGISTRY_SHA256,
        "registry_gate_original": "BASELINE_STATUS_CARRIED_OR_EXCEPTION (unchanged)",
        "candidate_addendum_path": str(CANDIDATE_ADDENDUM),
        "candidate_addendum_status": CANDIDATE_STATUS,
        "formula_source_ids": formula_source_ids,
        "formula_locators": locators,
        "source_pdf": {"file": pdf[0], "sha256": pdf[1]},
        "lane_c1_evidence_bundle": evidence_record(method_id),
        "native_function": native_function,
        "native_binding": binding,
        "native_code_paths": [str(NATIVE[n][0]) for n in natives],
        "native_code_sha256": {str(NATIVE[n][0]): NATIVE[n][1] for n in natives},
        "plugin_helper_path": str(HELPER_PATH),
        "plugin_helper_sha256": sha256_file(HELPER_PATH),
        "notes": notes,
    }


# ----------------------------------------------------------------------------------------------------- domains

def one_mode_domain() -> dict:
    return L.domain_block({"directed": False, "weighted": False, "requires": []}, ONE_MODE_LAYERS)


def two_mode_domain() -> dict:
    return L.domain_block({"directed": False, "weighted": False, "requires": [],
                           "focal_mode": "NODES side (assignee actors); patents = affiliations (BC18 opposite class)"},
                          TWO_MODE_LAYERS, GT_TWO_MODE)


def one_mode_failures(graph: dict, domain: dict, natives: Sequence[str]) -> list[str]:
    failures = L.layer_failures(graph, domain)
    if failures:
        return failures
    return C.binary_graph_failures(graph, ()) + native_failures(natives)


TWO_MODE_KEYS = ("node_ids", "memberships", "patent_ids", "degree", "node_count", "edge_count")


def two_mode_failures(graph: dict, domain: dict, natives: Sequence[str]) -> list[str]:
    """Layer + receipt identity, then the binary simple incidence contract (sorted unique in-range patent indices,
    degree = membership size, edge_count = incidence rows); never coerces."""
    failures = L.layer_failures(graph, domain)
    if failures:
        return failures
    missing = [k for k in TWO_MODE_KEYS if k not in graph]
    if missing:
        return ["GRAPH_KEY_MISSING:" + ",".join(missing)]
    ids, members, degree = graph["node_ids"], graph["memberships"], graph["degree"]
    n, n_pat = len(ids), len(graph["patent_ids"])
    if len(members) != n or len(degree) != n or graph["node_count"] != n:
        return ["NODE_LENGTH_MISMATCH"]
    bad_order = bad_range = bad_degree = 0
    total = 0
    for i, row in enumerate(members):
        total += len(row)
        if len(row) != degree[i]:
            bad_degree += 1
        prev = -1
        for p in row:
            if p <= prev:
                bad_order += 1
            if not 0 <= p < n_pat:
                bad_range += 1
            prev = p
    if bad_degree:
        failures.append("DEGREE_MEMBERSHIP_MISMATCH")
    if bad_order:
        failures.append("INCIDENCE_NOT_SORTED_UNIQUE")
    if bad_range:
        failures.append("INCIDENCE_PATENT_INDEX_OUT_OF_RANGE")
    if total != graph["edge_count"]:
        failures.append("INCIDENCE_ROW_COUNT_MISMATCH")
    if any(graph.get(k) for k in ("weights", "edge_weights", "tie_weights", "directed")):
        failures.append("GRAPH_DECLARES_WEIGHTS_OR_DIRECTION_OUTSIDE_BINARY_TWO_MODE_DOMAIN")
    return failures + native_failures(natives)


# ----------------------------------------------------------------------------------------------------- one-mode

_SETS: dict[str, Any] = {"adjacency": None, "g": None}


def set_graph(graph: dict) -> list[set]:
    """g[i] = set of neighbour indices: the input shape metrics_v2.score expects; cached per adjacency object."""
    adjacency = graph["adjacency"]
    if _SETS["adjacency"] is adjacency:
        return _SETS["g"]
    g = [set(nbrs) for nbrs in adjacency]
    _SETS.update(adjacency=adjacency, g=g)
    return g


def port_P(g, i) -> int:
    """metrics_v2.score: alters = g[i]; k = len(alters); t = sum(len(g[j] & alters) for j in alters) // 2;
    P = comb(k, 2) - t  (k = 0 -> base P = 0)."""
    alters = g[i]
    k = len(alters)
    if not k:
        return 0
    t = sum(len(g[j] & alters) for j in alters) // 2
    return comb(k, 2) - t


def port_PQ(g, i) -> float:
    """metrics_v2.score: pq = 0.; for a, b in combinations(sorted(alters), 2): if b not in g[a]:
    c = len(g[a] & g[b]); pq += 1./c   (k = 0 -> base PQ = 0.)."""
    alters = g[i]
    if not len(alters):
        return 0.
    pq = 0.
    for a, b in combinations(sorted(alters), 2):
        if b not in g[a]:
            c = len(g[a] & g[b])
            pq += 1. / c
    return pq


def port_Q(g, i) -> float | None:
    """metrics_v2.score: Q = pq/P if P else None (base Q = None at k = 0)."""
    alters = g[i]
    if not len(alters):
        return None
    P = port_P(g, i)
    pq = port_PQ(g, i)
    return pq / P if P else None


def port_js(g, i) -> list | None:
    """metrics_v2.score JS terms: js1 = 1./k, js2 = 0., js3 = 0., js4..js7 from the alter loop (constraint/local
    accumulators of the same loop omitted: they do not feed js4..js7).  k = 0 -> None (base js* = None)."""
    alters = g[i]
    k = len(alters)
    if not k:
        return None
    t4 = t5 = t6 = t7 = 0.
    for j in alters:
        mids = g[j] & alters
        x = [1. / (k * len(g[q])) for q in mids]
        indirect = sum(x)
        t4 += 2. * indirect / k
        diag = sum(a * a for a in x)
        t5 += diag
        quad = 0.
        for q in mids:
            for r in g[q] & mids:
                if q < r:
                    quad += 2. / (k * k * len(g[q]) * len(g[r]))
        t7 += quad
        t6 += indirect * indirect - diag - quad
    return [1. / k, 0., 0., t4, t5, t6, t7]


def csr(graph: dict):
    import numpy as np
    from scipy import sparse

    indptr, flat = L.adjacency_csr(graph["adjacency"])
    n = len(graph["adjacency"])
    A = sparse.csr_matrix((np.ones(flat.size, dtype=np.int32), flat, indptr), shape=(n, n))
    A.sort_indices()
    return A


def reference_ego(A, degree, i: int, want: set[str]) -> dict:
    """Independent sparse-algebra evaluation of BCON26 Sec. 5 and JS26 Eq. (5) for ego i (numpy/scipy, no sets):
      t = nnz(A[N,N]) / 2, P = C(k,2) - t;  c_ab = (A[N] A[N]^T)[a,b] (whole-network common neighbours, ego included);
      PQ = sum over non-adjacent alter pairs a<b of 1/c_ab;  Q = PQ/P (None at P=0);
      X[q,j] = A[q,j]/(k k_q) on alters, T1 = 1/k, T2 = T3 = 0, T4 = 2/k sum X, T5 = sum X^2,
      T7 = sum X o (A[N,N] X), T6 = sum_j (sum_q X[q,j])^2 - T5 - T7."""
    import numpy as np

    lo, hi = A.indptr[i], A.indptr[i + 1]
    N = A.indices[lo:hi]
    k = int(N.size)
    out: dict[str, Any] = {"k": k}
    if k == 0:
        out.update(P=0, PQ=0.0, Q=None, js=None)
        return out
    sub = A[N][:, N].tocsr()
    t = int(sub.nnz) // 2
    P = k * (k - 1) // 2 - t
    out["P"] = P
    if want & {"PQ", "Q"}:
        rows = A[N].tocsr()
        inv = []
        step = max(1, min(k, BLOCK_CELLS // max(1, k)))
        for s in range(0, k, step):
            e = min(k, s + step)
            common = (rows[s:e] @ rows.T).toarray()
            adj = sub[s:e].toarray()
            for r in range(e - s):
                a = s + r
                cols = np.arange(a + 1, k)
                keep = cols[adj[r, a + 1:] == 0]
                vals = common[r, keep]
                if vals.size and vals.min() < 1:
                    raise ValueError("ORACLE_COMMON_NEIGHBOUR_BELOW_ONE")
                inv.extend((1.0 / vals).tolist())
        if len(inv) != P:
            raise ValueError("ORACLE_BROKERED_PAIR_COUNT_MISMATCH")
        pq = math.fsum(inv)
        out["PQ"] = pq
        out["Q"] = pq / P if P else None
    if "js" in want:
        kq = np.asarray([degree[q] for q in N], dtype=np.float64)
        X = sub.multiply(1.0 / (k * kq)[:, None]).tocsr().astype(np.float64)    # X[q, j] = 1/(k k_q) on alter ties
        col = np.asarray(X.sum(axis=0)).ravel()
        t5 = float(X.multiply(X).sum())
        t7 = float(X.multiply(sub.astype(np.float64) @ X).sum())
        out["js"] = [1.0 / k, 0.0, 0.0, 2.0 / k * float(col.sum()), t5, float((col * col).sum()) - t5 - t7, t7]
    return out


def native_parity_egos(degree, egos: Sequence[int], seed: int) -> list[int]:
    import random

    pool = [i for i in egos if degree[i] <= NATIVE_PARITY_MAX_DEGREE]
    rng = random.Random(seed + 41)
    rng.shuffle(pool)
    zero = [i for i in range(len(degree)) if degree[i] == 0][:3]
    return sorted(set(pool[:NATIVE_PARITY_MAX_EGOS]) | set(zero))


def native_score_parity(graph: dict, rows_by_index: dict, egos: Sequence[int], extract: Callable[[dict], dict],
                        observed: Callable[[dict], dict], seed: int) -> dict:
    """Run metrics_v2.score itself on a seeded subset (k <= 120, 30 s budget) and require EXACT equality with the
    rows (the plugin executes a port of score; this binds the port to the native at run time)."""
    import time

    native = load_native("metrics_v2")
    g = set_graph(graph)
    chosen = native_parity_egos(graph["degree"], egos, seed)
    mismatches, checked = 0, 0
    t0 = time.perf_counter()
    for i in chosen:
        if time.perf_counter() - t0 > NATIVE_PARITY_SECONDS:
            break
        expected = extract(native.score(g, i))
        got = observed(rows_by_index[i])
        checked += 1
        mismatches += int(expected != got)
    return {"native_parity_checked": checked, "native_parity_exact_mismatches": mismatches}


def one_mode_oracle(graph: dict, rows: list[dict], *, sample_seed: int, want: set[str],
                    compare: Callable[[dict, dict], float], extract: Callable[[dict], dict],
                    observed: Callable[[dict], dict], isolate_ok: Callable[[dict], bool], method: str,
                    tol: float = TOL_ABS) -> dict:
    """Coverage + independent sparse reference on the selected egos (all non-isolates up to 10,000, else seeded 2,000
    + top-25 degree) + exact native-score parity on a seeded subset."""
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(0 if isolate_ok(by_index[i]) else 1 for i in isolates)
    A = csr(graph)
    max_err = 0.0
    for i in egos:
        max_err = max(max_err, compare(by_index[i], reference_ego(A, degree, i, want)))
    parity = native_score_parity(graph, by_index, egos + isolates[:3], extract, observed, sample_seed)
    ok = (coverage_ok and isolate_bad == 0 and max_err <= tol and parity["native_parity_exact_mismatches"] == 0
          and parity["native_parity_checked"] > 0)
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, tol, method, {
        "selection": selection, "layer": L.graph_layer(graph), "reference_checked": len(egos),
        "isolates_checked": len(isolates), "isolate_convention_failures": int(isolate_bad),
        "row_coverage_and_degree_ok": bool(coverage_ok), **parity})


def rel_err(observed, expected) -> float:
    err = C.abs_err(observed, expected)
    if err in (0.0, math.inf) or expected is None:
        return err
    return err / max(1.0, abs(float(expected)))


# ----------------------------------------------------------------------------------------------------- two-mode

_MAPS: dict[str, Any] = {"memberships": None, "maps": None}


def incidence_maps(graph: dict) -> tuple[dict, dict]:
    """(L, R) as the natives expect: L[actor] = set(patent indices), R[patent] = set(actor indices); cached."""
    members = graph["memberships"]
    if _MAPS["memberships"] is members:
        return _MAPS["maps"]
    Lm = {a: set(ps) for a, ps in enumerate(members)}
    Rm: dict[int, set] = {}
    for a, ps in enumerate(members):
        for p in ps:
            Rm.setdefault(p, set()).add(a)
    _MAPS.update(memberships=members, maps=(Lm, Rm))
    return Lm, Rm


def incidence_matrix(graph: dict):
    """Independent sparse incidence B (actors x patents, int32 0/1) from the memberships tuples."""
    import numpy as np
    from scipy import sparse

    members = graph["memberships"]
    lengths = np.fromiter((len(m) for m in members), dtype=np.int64, count=len(members))
    indptr = np.zeros(len(members) + 1, dtype=np.int64)
    np.cumsum(lengths, out=indptr[1:])
    flat = np.fromiter((p for m in members for p in m), dtype=np.int64, count=int(indptr[-1]))
    B = sparse.csr_matrix((np.ones(flat.size, dtype=np.int32), flat, indptr),
                          shape=(len(members), len(graph["patent_ids"])))
    B.sum_duplicates()
    return B


def bc18_reference_ego(B, Bc, i: int) -> dict:
    """Independent linear-algebra reading of BC18 Eqs. (6)-(7) inside ego i's affiliation boundary:
    U = i's patents; Gamma(i) = actors on U minus i; S = B[Gamma, U]; M = S S^T (shared ego patents among alters);
    |Gamma_i(j) & Gamma(i)| = nnz(M[j]) - 1 (diagonal); redundancy = sum_j (nnz(M[j]) - 1)/|Gamma|; ES = |Gamma| - red."""
    import numpy as np

    U = B.indices[B.indptr[i]:B.indptr[i + 1]]
    if U.size == 0:
        return {"same_class_contacts": 0, "redundancy_sum": 0.0, "effective_size": 0.0}
    sub = Bc[:, U].tocsr()
    present = np.flatnonzero(np.diff(sub.indptr) > 0)
    gamma = present[present != i]
    k = int(gamma.size)
    if k == 0:
        return {"same_class_contacts": 0, "redundancy_sum": 0.0, "effective_size": 0.0}
    S = sub[gamma]
    M = (S @ S.T).tocsr()
    per = np.diff(M.indptr) - 1
    red = math.fsum((per / k).tolist())
    return {"same_class_contacts": k, "redundancy_sum": red, "effective_size": k - red}


def two_mode_node_oracle(graph: dict, rows: list[dict], *, sample_seed: int, column: str, ref_key: str,
                         native_key: str, tol: float) -> dict:
    """Node-level BC18 oracle: row coverage (every actor, harness order, affiliations = degree), independent sparse
    reference (bc18_reference_ego) on all non-isolates up to 10,000 actors else seeded 2,000 + top-25 degree, and
    the native's explicit-enumeration reference() on a seeded subset (<= 300 actors, 30 s budget)."""
    import random
    import time

    from scipy import sparse

    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = (len(by_index) == len(degree)
                   and all(by_index[i]["affiliations"] == degree[i] for i in by_index))
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(1 for i in isolates if by_index[i][column] != 0.0 or by_index[i]["same_class_contacts"] != 0)
    B = incidence_matrix(graph)
    Bc = sparse.csc_matrix(B)
    max_err, contact_bad = 0.0, 0
    for i in egos:
        ref = bc18_reference_ego(B, Bc, i)
        row = by_index[i]
        contact_bad += int(row["same_class_contacts"] != ref["same_class_contacts"])
        max_err = max(max_err, rel_err(row[column], ref[ref_key]))
    native = load_native("native_two_mode")
    Lm, Rm = incidence_maps(graph)
    pool = list(egos)
    random.Random(sample_seed + 43).shuffle(pool)
    t0, n_native, native_err = time.perf_counter(), 0, 0.0
    for i in pool[:300]:
        if time.perf_counter() - t0 > NATIVE_PARITY_SECONDS:
            break
        expected = native.reference(Lm, Rm, i)
        native_err = max(native_err, rel_err(by_index[i][column], expected[native_key]))
        n_native += 1
    max_err = max(max_err, native_err)
    ok = coverage_ok and isolate_bad == 0 and contact_bad == 0 and max_err <= tol and n_native > 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, tol,
                           "independent sparse BC18 Eq. (6)-(7) evaluation (S = B[Gamma,U], M = S S^T) on the selected "
                           "actors + native_two_mode.reference (explicit set enumeration) on a seeded subset", {
                               "selection": selection, "layer": L.graph_layer(graph), "reference_checked": len(egos),
                               "isolates_checked": len(isolates), "isolate_convention_failures": int(isolate_bad),
                               "same_class_contact_mismatches": int(contact_bad),
                               "native_reference_checked": n_native, "native_reference_max_rel_error": native_err,
                               "row_coverage_and_affiliations_ok": bool(coverage_ok)})


def dyadic_oracle(graph: dict, rows: list[dict], *, tol: float) -> dict:
    """Every row and every ego: G = B B^T (shared patents per actor pair), eligible(i) = B @ [colsum >= 2];
    expected dyads = {(i, j): j != i, G[i, j] > 0}, c_ij = (G[i, j] / eligible(i))^2.  Exact support equality."""
    import numpy as np

    ids = graph["node_ids"]
    position = {v: i for i, v in enumerate(ids)}
    B = incidence_matrix(graph)
    colsum = np.asarray(B.sum(axis=0)).ravel()
    eligible = np.asarray(B @ (colsum >= 2).astype(np.int64)).ravel()
    G = (B @ B.T).tocsr()
    G.setdiag(0)
    G.eliminate_zeros()
    G.sort_indices()
    expected_units = int(G.nnz)
    seen: set[tuple[int, int]] = set()
    structure_bad, max_err = 0, 0.0
    for row in rows:
        i, j = position.get(row["ego_id"]), position.get(row["alter_id"])
        if i is None or j is None or (i, j) in seen or row["unit_id"] != f"{row['ego_id']}|{row['alter_id']}":
            structure_bad += 1
            continue
        seen.add((i, j))
        lo, hi = G.indptr[i], G.indptr[i + 1]
        pos = lo + int(np.searchsorted(G.indices[lo:hi], j))
        if pos >= hi or G.indices[pos] != j or eligible[i] == 0:
            structure_bad += 1
            continue
        expected = (float(G.data[pos]) / float(eligible[i])) ** 2
        max_err = max(max_err, C.abs_err(row["c_ij"], expected))
    missing = expected_units - len(seen)
    ok = structure_bad == 0 and missing == 0 and len(rows) == expected_units and max_err <= tol
    return C.oracle_result(ok, len(rows), max_err, tol,
                           "independent sparse G = B B^T shared-patent counts and pendant-free denominators "
                           "B @ [colsum >= 2] on EVERY dyad; exact dyad support equality", {
                               "layer": L.graph_layer(graph), "expected_dyads": expected_units, "rows": len(rows),
                               "dyad_structure_failures": int(structure_bad), "missing_dyads": int(missing),
                               "egos_with_dyads": int(np.count_nonzero(np.diff(G.indptr))),
                               "egos_without_dyads": int(len(ids) - np.count_nonzero(np.diff(G.indptr)))})


def estimate_two_mode_features(graph: dict) -> dict:
    """Per-cell work features of the BC18 natives: sum over patents of team_size^2 * team_size (each team is visited
    once per member ego, and optimized() enumerates C(team-1, 2) pairs), number of ordered co-member dyads (upper
    bound: sum over patents of s(s-1)), alter-affiliation reads of the dyadic native."""
    import numpy as np

    B = incidence_matrix(graph)
    s = np.asarray(B.sum(axis=0)).ravel().astype(np.int64)
    team_pairs = int((s * (s - 1) * (s - 2) // 2).sum())
    dyads_upper = int((s * (s - 1)).sum())
    deg = np.asarray(graph["degree"], dtype=np.int64)
    member_visits = int(s.sum())
    # dyadic native: for each ego, each alter j copies L[j] -> upper bound sum_p (s_p - 1) * sum_{j in R(p)} deg(j)
    actor_of_incidence = np.repeat(np.arange(B.shape[0]), np.diff(B.indptr))
    team_degree = np.bincount(B.indices, weights=deg[actor_of_incidence], minlength=B.shape[1]) if B.nnz else s
    alter_reads = int((team_degree * np.maximum(s - 1, 0)).sum())
    return {"n": int(deg.size), "incidences": int(deg.sum()), "patents": int(s.size), "max_team": int(s.max(initial=0)),
            "team_pairs": team_pairs, "dyads_upper": dyads_upper, "member_visits": member_visits,
            "alter_reads_upper": alter_reads, "max_degree": int(deg.max(initial=0))}
