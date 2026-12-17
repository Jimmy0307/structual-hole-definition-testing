"""V3.4 CANDIDATE plugin (R12-B4; NOT installed in S\\methods; CANDIDATE_NOT_AUDITED): Opsahl_native_closure.

Formula (R3-Q4 anchor = local draft "Draft date: May 6, 2011", R07_opsahl_2013.pdf sha256 ca9833f8...):
  local two-mode clustering coefficient  c*_i = tau*_i,closed / tau*_i          (PDF p. 10, local coefficient)
  tau*_i        = number of 4-paths a-p-i-q-b centred on focal i (a, i, b of the focal node set; p, q of the other
                  set; five DISTINCT nodes; each unordered path counted once; PDF p. 10 + footnote 3 on PDF p. 7)
  tau*_i,closed = those whose end nodes a and b share a common node that is not part of the 4-path, i.e. the path is
                  part of at least one 6-cycle (PDF p. 10; global definition PDF p. 8)
  tau*_i = 0    -> undefined: native_closure = None + undefined_reason (R3-Q4 / R11-B4; source PDF p. 14: "undefined
                  for nodes with a two-mode degree less than two and a projected one-mode degree less than two").
NO one-mode projection is formed or used; the computation runs on the binary two-mode incidence only.

Focal side: assignee_patent_incidence NODES side (assignee) = Opsahl's primary node set (first/last/centre nodes of the
4-paths); patents = secondary node set.  CPC_patent_incidence is NOT declared (focal side not decided; see
B4_CPC_FOCAL_FEASIBILITY.json).

Native binding (CALLED): revision_20261203/opsahl_native.py::local(L, R, i) (sha256 01a8f19a...), validated by the
existing exhaustive oracle (closure_20261206_final/test_opsahl_closure_oracle.py, R3-Q4 "沿用先前已通過的 exhaustive
oracle").  opsahl_native imports metrics_v2 (sha256 a427f96c...); both are hash-verified and imported read-only from
their original paths with bytecode writing disabled, never copied or modified.

Oracle (does NOT call compute_chunk or the native): independent sparse algebra on G = B B^T:
  * every node: tau*_i = ((sum_a x_a)^2 - sum_a x_a^2)/2 - sum_{p in U_i} C(s_p, 2), x_a = G[i, a], s_p = |R[p]| - 1;
    same_class_contacts = nnz(G[i]) - 1; None iff tau*_i = 0;
  * selected egos (all non-isolates <= 10,000, else seeded 2,000 + top-25 degree): closed count by explicit path
    enumeration (closed iff G[a, b] - [p in L(b)] - [q in L(a)] >= 1) when tau*_i <= PATH_ENUM_CAP, otherwise by the
    pair-class algebra open_i = sum_{a<b} x_a x_b - sum_{G_ab>=1} x_a x_b + sum_{G_ab=K_ab=1} (x_a + x_b - 2)
    + 2 #{G_ab=K_ab=2}, K = S S^T with S = B[N_i, U_i] (shared patents inside i's affiliations).
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import random
import sys
from pathlib import Path

S_ROOT = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
              r"\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208")
_METHODS = str(S_ROOT / "methods")
# Helper modules imported from S\\methods are pinned here (R12-B4 V3.4 candidate): when the plugin is loaded from a
# staging folder the harness (shb_plugin.plugin_code_records) records only helpers that live in the plugin's own
# methods_dir, so the pins below are the binding record.  Verified BEFORE import (ImportError -> PLUGIN_IMPORT_FAILED)
# and again in domain_check (HELPER_CODE_* failure codes).
HELPERS = {
    "_burt_eb20_common.py": "796b9270f619bb98d7b07ab2d7bc357c5d8fe9a57333ee513149b04f742f2738",
    "_layer_sidecar_p3.py": "886dda66a24434e2cdad9a51c68923589fd7faee62cd5490c6bfcb31eb3e3f33",
    "_p4_c1b_common.py": "c42bf3a77af16b3fe5726cc2adeafa5325c4a552f0f39f36886bf38a2a8546d9",
}


def helper_failures() -> list[str]:
    out = []
    for name, expected in HELPERS.items():
        path = Path(_METHODS) / name
        if not path.is_file():
            out.append(f"HELPER_CODE_MISSING:{name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            out.append(f"HELPER_CODE_SHA256_MISMATCH:{name}")
    return out


_HELPER_FAIL = helper_failures()
if _HELPER_FAIL:
    raise ImportError(";".join(_HELPER_FAIL))
if _METHODS not in sys.path:
    sys.path.append(_METHODS)
import _burt_eb20_common as C  # noqa: E402  (read-only helper: parameter / ego-index checks, oracle result shape)
import _layer_sidecar_p3 as L  # noqa: E402  (read-only helper: layer + receipt identity)
import _p4_c1b_common as K  # noqa: E402  (read-only helper: binary two-mode incidence contract, incidence maps)

REVISION_ROOT = S_ROOT.parents[2]
METHOD_ID = "Opsahl_native_closure"
PLUGIN_VERSION = "0.2.0-v34-candidate"
UNIT_LEVEL = "node"
TWO_MODE_LAYERS = ("assignee_patent_incidence",)

NATIVE = {
    "opsahl_native": (REVISION_ROOT / "opsahl_native.py",
                      "01a8f19a8976d48b808456cd566263a48a2145ac3636cb5f23ee7817160abadb"),
    "metrics_v2": (REVISION_ROOT / "metrics_v2.py",
                   "a427f96c4c4509d680445f4b1133bd9617698547299a6afbfd5b0a8c9a37487d"),
}
SOURCE_PDF = (r"C:\NTUST_PAPER\data\structural_hole_literature_20261202\fulltext\R07_opsahl_2013.pdf",
              "ca9833f83c92befad1720a5ded8c0bd9a4fdbe22e806a0945edf854d5231d03c")
LANE_C_EVIDENCE = S_ROOT / "p4_lane_c" / "methods" / "evidence" / "Opsahl_native_closure.json"
EXISTING_ORACLE_TEST = (REVISION_ROOT / "implementation_inventory_20261204" / "closure_20261206_final"
                        / "test_opsahl_closure_oracle.py",
                        "9ef64e1212f30f566ab788e6e4f5c3c1cb8fabf5f6371ff49ec28b1f7af3affa")

DOMAIN = L.domain_block({"directed": False, "weighted": False, "requires": [],
                         "focal_mode": "NODES side (assignee) = Opsahl primary node set; patents = secondary set"},
                        TWO_MODE_LAYERS, "two_mode")
PARAMETERS = {
    "formula_version": "OPSAHL_2011_DRAFT_LOCAL_BINARY_4PATH_6CYCLE_CLOSURE",
    "focal_mode": "assignee_actor_side",
    "path_counting": "unordered_endpoints_once_five_distinct_nodes",
    "zero_four_paths_semantics": "null_with_undefined_reason",
}
SOURCE = {
    "registry_row_method_id": METHOD_ID,
    "registry_path": str(C.REGISTRY_PATH),
    "registry_sha256": C.REGISTRY_SHA256,
    "formula_source_ids": "Opsahl2013_native_local_4path_closure (R3-Q4: 2011 preprint accepted as anchor)",
    "formula_locators": ("local coefficient: PDF p. 10 (prose + equation image); global 4-path/6-cycle definition: PDF "
                         "p. 8; Fig. 3a worked example footnote 3: PDF p. 7; Davis Table 2 two-mode LCC: PDF p. 19; "
                         "Flora 31 paths / 18 closed: PDF p. 13; undefined cases + primary-set designation: PDF p. 14"),
    "source_pdf": {"file": SOURCE_PDF[0], "sha256": SOURCE_PDF[1], "version": "Draft date: May 6, 2011 (20 pp.)",
                   "journal_version_verified": False},
    "researcher_decision": "R3-Q4 Option 1; R11-B4; R12-B4 Option 1",
    "native_function": "opsahl_native.local(L, R, i) -> four_paths, closed_four_paths, native_closure",
    "native_binding": "CALLED",
    "native_code_paths": [str(NATIVE[n][0]) for n in NATIVE],
    "native_code_sha256": {str(NATIVE[n][0]): NATIVE[n][1] for n in NATIVE},
    "existing_exhaustive_oracle": {"path": str(EXISTING_ORACLE_TEST[0]), "sha256": EXISTING_ORACLE_TEST[1]},
    "lane_c1_evidence_bundle": K.evidence_record(METHOD_ID),
    "helper_code_paths": [str(Path(_METHODS) / n) for n in HELPERS],
    "helper_code_sha256": {str(Path(_METHODS) / n): s for n, s in HELPERS.items()},
    "candidate_status": "CANDIDATE_NOT_AUDITED (R12-B4 Option 1: 24 Opsahl x assignee cells to independent audit + release gates)",
    "notes": "assignee_patent_incidence only; CPC_patent_incidence excluded until the researcher fixes the focal set.",
}
OUTPUT_COLUMNS = ["node_id", "affiliations", "same_class_contacts", "four_paths", "closed_four_paths",
                  "native_closure", "undefined_reason"]
TOLERANCE = 1e-12
PATH_ENUM_CAP = 200_000          # oracle: explicit path enumeration up to this many 4-paths per ego (verification only)
NATIVE_SEC_PER_ALTER_PAIR = 1.0e-5   # max measured 8.8e-6 on pooled hub egos (B4_OPSAHL_PILOT.json hub_timing_pooled)
NATIVE_SEC_PER_INCIDENCE = 6.0e-6    # graph maps + oracle passes per incidence (year_2017 pilot)
RSS_BASE_BYTES = 300 * 2**20         # measured: year_2017 peak 0.33 GB; pooled ~1.8 GB (load + maps + oracle)
RSS_BYTES_PER_INCIDENCE = 550
SAFETY = 1.5


# ---------------------------------------------------------------------------------------------------- native

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def native_failures() -> list[str]:
    out = []
    for name, (path, sha) in NATIVE.items():
        if not path.is_file():
            out.append(f"NATIVE_CODE_MISSING:{path.name}")
        elif _sha256(path) != sha:
            out.append(f"NATIVE_CODE_SHA256_MISMATCH:{path.name}")
    return out


_NATIVE: dict = {}


def _exec_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_native():
    """Hash-verified read-only import of opsahl_native (its ``from metrics_v2 import ...`` is satisfied by the
    hash-verified metrics_v2 module, registered under that name only for the duration of the import)."""
    hit = _NATIVE.get("m")
    if hit is not None:
        return hit
    failures = native_failures()
    if failures:
        raise ImportError(";".join(failures))
    previous_bytecode = sys.dont_write_bytecode
    previous_metrics = sys.modules.get("metrics_v2")
    sys.dont_write_bytecode = True
    try:
        metrics = _exec_module("b4_native_metrics_v2", NATIVE["metrics_v2"][0])
        sys.modules["metrics_v2"] = metrics
        module = _exec_module("b4_native_opsahl", NATIVE["opsahl_native"][0])
    finally:
        sys.dont_write_bytecode = previous_bytecode
        if previous_metrics is None:
            sys.modules.pop("metrics_v2", None)
        else:
            sys.modules["metrics_v2"] = previous_metrics
    if Path(module.__file__).resolve() != NATIVE["opsahl_native"][0].resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{module.__file__}")
    _NATIVE["m"] = module
    return module


# ---------------------------------------------------------------------------------------------------- interface

def domain_check(graph: dict) -> list[str]:
    """Layer + receipt identity, binary simple two-mode incidence contract (never coerces), native hashes."""
    return helper_failures() + K.two_mode_failures(graph, DOMAIN, ()) + native_failures()


def _undefined_reason(degree: int, contacts: int) -> str:
    if degree < 2:
        return "ZERO_FOUR_PATHS:TWO_MODE_DEGREE_LT2"
    if contacts < 2:
        return "ZERO_FOUR_PATHS:SAME_CLASS_CONTACTS_LT2"
    return "ZERO_FOUR_PATHS:NO_SIMPLE_4PATH"


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = load_native()
    Lm, Rm = K.incidence_maps(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        s = native.local(Lm, Rm, i)
        contacts = len(set().union(*(Rm[p] for p in Lm[i])) - {i}) if Lm[i] else 0
        value = s["native_closure"]
        rows.append({"node_id": ids[i], "affiliations": degree[i], "same_class_contacts": contacts,
                     "four_paths": int(s["four_paths"]), "closed_four_paths": int(s["closed_four_paths"]),
                     "native_closure": None if value is None else float(value),
                     "undefined_reason": None if value is not None else _undefined_reason(degree[i], contacts)})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


# ---------------------------------------------------------------------------------------------------- oracle

def shared_matrix(graph: dict):
    """(B, G) with B = actor x patent 0/1 CSR (independent of the native maps) and G = B B^T (int64 CSR)."""
    B = K.incidence_matrix(graph).astype("int64")
    G = (B @ B.T).tocsr()
    G.sort_indices()
    return B, G


def tau_all(graph: dict, B, G) -> tuple:
    """Closed-form tau*_i and same-class contact counts for every node (vectorised)."""
    import numpy as np

    s = np.asarray(B.sum(axis=0)).ravel().astype(np.int64) - 1          # alters per patent, excluding the focal
    s = np.maximum(s, 0)
    sum_x = np.asarray(B @ s).ravel()                                     # sum_a x_a
    diag = G.diagonal().astype(np.int64)
    sq = G.multiply(G)
    sum_x2 = np.asarray(sq.sum(axis=1)).ravel().astype(np.int64) - diag * diag
    pairs_within = np.asarray(B @ (s * (s - 1) // 2)).ravel()             # sum_{p in U} C(s_p, 2)
    tau = (sum_x * sum_x - sum_x2) // 2 - pairs_within
    contacts = np.diff(G.indptr).astype(np.int64) - (diag > 0)
    return tau, contacts


def _g(G, a: int, b: int) -> int:
    import numpy as np

    lo, hi = G.indptr[a], G.indptr[a + 1]
    pos = lo + int(np.searchsorted(G.indices[lo:hi], b))
    return int(G.data[pos]) if pos < hi and G.indices[pos] == b else 0


def closed_by_enumeration(B, Bc, G, i: int) -> tuple[int, int]:
    """Explicit 4-path enumeration a-p-i-q-b (ordered tuples, halved); closure via global shared counts G."""
    members = {}
    for p in B.indices[B.indptr[i]:B.indptr[i + 1]].tolist():
        alters = [a for a in Bc.indices[Bc.indptr[p]:Bc.indptr[p + 1]].tolist() if a != i]
        if alters:  # patents without a co-member start no 4-path; skipping them keeps the loop O(tau + |U'|^2)
            members[p] = alters
    U = list(members)
    rowset: dict[int, set] = {}

    def row(a: int) -> set:
        if a not in rowset:
            rowset[a] = set(B.indices[B.indptr[a]:B.indptr[a + 1]].tolist())
        return rowset[a]

    paths = closed = 0
    for p in U:
        for q in U:
            if p == q:
                continue
            for a in members[p]:
                for b in members[q]:
                    if a == b:
                        continue
                    paths += 1
                    rest = _g(G, a, b) - (p in row(b)) - (q in row(a))
                    closed += rest >= 1
    return paths // 2, closed // 2


def closed_by_pair_classes(B, Bc, G, i: int) -> tuple[int, int]:
    """Pair-class algebra on the alters N_i (sparse; no path enumeration)."""
    import numpy as np
    from scipy import sparse

    U = B.indices[B.indptr[i]:B.indptr[i + 1]]
    sub = Bc[:, U].tocsr()
    present = np.flatnonzero(np.diff(sub.indptr) > 0)
    N = present[present != i]
    if N.size < 2:
        return 0, 0
    S = sub[N].astype(np.int64)
    x = np.asarray(S.sum(axis=1)).ravel().astype(np.int64)
    Kloc = sparse.triu(S @ S.T, k=1).tocoo()                    # shared patents inside U_i
    Gn = sparse.triu(G[N][:, N], k=1).tocsr()                   # shared patents anywhere
    Gc = Gn.tocoo()
    total_xx = (int(x.sum()) ** 2 - int((x * x).sum())) // 2
    tau = total_xx - int(Kloc.data.sum())
    coaff_xx = int((x[Gc.row] * x[Gc.col]).sum())
    kmap = dict(zip(zip(Kloc.row.tolist(), Kloc.col.tolist()), Kloc.data.tolist()))
    open_extra = 0
    for a, b, g in zip(Gc.row.tolist(), Gc.col.tolist(), Gc.data.tolist()):
        if g > 2:
            continue
        k = kmap.get((a, b), 0)
        if g == 1 and k == 1:
            open_extra += int(x[a]) + int(x[b]) - 2
        elif g == 2 and k == 2:
            open_extra += 2
    open_paths = total_xx - coaff_xx + open_extra
    return tau, tau - open_paths


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import numpy as np
    from scipy import sparse

    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["affiliations"] == degree[i] for i in by_index)
    B, G = shared_matrix(graph)
    Bc = sparse.csc_matrix(B)
    tau, contacts = tau_all(graph, B, G)
    tau_bad = contacts_bad = null_bad = 0
    for i, row in by_index.items():
        tau_bad += int(row["four_paths"] != int(tau[i]))
        contacts_bad += int(row["same_class_contacts"] != int(contacts[i]))
        undefined = row["native_closure"] is None
        null_bad += int(undefined != (int(tau[i]) == 0) or undefined != (row["undefined_reason"] is not None))
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    enumerated = algebraic = closed_bad = 0
    max_err = 0.0
    for i in egos:
        if int(tau[i]) <= PATH_ENUM_CAP:
            paths, closed = closed_by_enumeration(B, Bc, G, i)
            enumerated += 1
        else:
            paths, closed = closed_by_pair_classes(B, Bc, G, i)
            algebraic += 1
        row = by_index[i]
        closed_bad += int(paths != row["four_paths"] or closed != row["closed_four_paths"])
        expected = closed / paths if paths else None
        max_err = max(max_err, C.abs_err(row["native_closure"], expected))
    # pair-class algebra cross-checked against enumeration on a seeded subset (two independent routes agree)
    rng = random.Random(sample_seed + 11)
    small = [i for i in egos if 0 < int(tau[i]) <= 5_000]
    cross = rng.sample(small, min(200, len(small)))
    cross_bad = sum(int(closed_by_pair_classes(B, Bc, G, i) != closed_by_enumeration(B, Bc, G, i)) for i in cross)
    ok = (coverage_ok and tau_bad == 0 and contacts_bad == 0 and null_bad == 0 and closed_bad == 0
          and cross_bad == 0 and max_err <= TOLERANCE)
    return C.oracle_result(ok, len(by_index), max_err, TOLERANCE,
                           "closed-form tau*_i and same-class contacts on EVERY node from G = B B^T; closed 4-paths on "
                           "selected egos by explicit path enumeration (tau <= cap) or pair-class algebra (above cap); "
                           "never calls compute_chunk or the native", {
                               "selection": selection, "layer": L.graph_layer(graph),
                               "tau_checked_all_nodes": len(by_index), "tau_mismatches": int(tau_bad),
                               "contact_mismatches": int(contacts_bad), "null_semantics_mismatches": int(null_bad),
                               "closed_checked_egos": len(egos), "closed_by_enumeration": enumerated,
                               "closed_by_pair_class_algebra": algebraic, "closed_mismatches": int(closed_bad),
                               "route_cross_check_egos": len(cross), "route_cross_check_mismatches": int(cross_bad),
                               "isolates": len(isolates), "row_coverage_and_affiliations_ok": bool(coverage_ok)})


# ---------------------------------------------------------------------------------------------------- estimate

def work_features(graph: dict) -> dict:
    """Native work: sum_i C(|N_i|, 2) alter pairs visited by opsahl_native.local (plus incidence passes)."""
    import numpy as np

    _, G = shared_matrix(graph)
    diag = G.diagonal()
    contacts = np.diff(G.indptr).astype(np.int64) - (diag > 0)
    pairs = contacts * (contacts - 1) // 2
    return {"n": int(contacts.size), "incidences": int(graph["edge_count"]), "alter_pairs": int(pairs.sum()),
            "max_alter_pairs_one_ego": int(pairs.max(initial=0)), "max_contacts": int(contacts.max(initial=0)),
            "g_nnz": int(G.nnz)}


def estimate_work(graph: dict) -> dict:
    f = work_features(graph)
    seconds = SAFETY * (NATIVE_SEC_PER_ALTER_PAIR * f["alter_pairs"] + NATIVE_SEC_PER_INCIDENCE * f["incidences"] + 5.0)
    rss = int(RSS_BASE_BYTES + RSS_BYTES_PER_INCIDENCE * f["incidences"] + 300 * f["n"] + 40 * f["g_nnz"])
    return {"work_units": int(f["alter_pairs"] + f["incidences"]), "est_seconds": float(round(seconds, 3)),
            "est_peak_rss_bytes": int(1.25 * rss), "est_output_bytes": int(f["n"] * 200), "features": f,
            "calibration": "v34_candidate/evidence/V34_OPSAHL_PILOT.json (year_2017 + pooled measured); not yet harness-tested"}
