"""V3.4 CANDIDATE helper (NOT a plugin): Overlap26 F11 node measures on assignee_projection with a hash-bound
membership matrix B (R12-B5-M).  Formula = 2016 precedent overlap/run_f11_overlap.py compute_values (EXACT PORT of the
scalar outputs), source Everett & Borgatti (2026) Social Networks 85:80-88:
  * B row-stochastic, non-negative (Sec. 2, journal p. 81 / PDF p. 2); rows without CPC stay zero = MEMBERSHIP_MISSING.
  * alter composition AB (Sec. 2, p. 81: "the product AB ... row sums of AB will equal the row sums of A").
  * alter heterogeneity H = 1 - sum_k p_k^2 with p = row-normalised AB (Sec. 3, Eq. (1), p. 81).
  * own membership heterogeneity 1 - sum_k B_ak^2 (precedent column own_membership_H; same Eq. (1) on B's row).
A = binary P0 assignee projection (unchanged).  Neighbour coverage rule (precedent): the alter proportions / H are
defined only if degree > 0 and EVERY neighbour has a membership row; a missing row is never imputed.
Membership input: OVERLAP26_MEMBERSHIP_BINDING.json (staging) -> per-window MEMBERSHIP_MANIFEST.json (sha256 pinned)
-> B_<variant>.npz, ROW_LABELS.parquet, COL_LABELS.parquet (sha256 re-verified at attach time).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
BINDING = HERE / "OVERLAP26_MEMBERSHIP_BINDING.json"
INPUT_KIND = "overlap26_membership"
LAYER = "assignee_projection"
TOL = 1e-12
VARIANTS = {"M1": "OVERLAP26_MEMBERSHIP_M1_ASSIGNMENT_SHARE_V1", "M2": "OVERLAP26_MEMBERSHIP_M2_PER_PATENT_FRACTIONAL_V1"}


def sha256_file(path) -> str:
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def domain(requires: str) -> dict:
    return {"network_layer": LAYER, "network_layers": [LAYER], "graph_type": "one_mode_undirected", "directed": False,
            "weighted": False, "requires": [requires]}


def attach(graph: dict, window_id: str, variant: str) -> dict:
    """NEW graph dict with the verified membership matrix aligned to graph node order under domain_inputs."""
    import numpy as np
    import pyarrow.parquet as pq
    import scipy.sparse as sp

    if not BINDING.is_file():
        return dict(graph)
    binding = json.loads(BINDING.read_text(encoding="utf-8"))
    entry = (binding.get("windows") or {}).get(window_id)
    if not entry:
        return dict(graph)
    mpath = Path(entry["manifest_path"])
    if not mpath.is_absolute():  # V3.4 R2 (AUDIT_V3_4 M-2): release-owned frozen copy below the sidecar root
        mpath = HERE.parent / mpath
    if sha256_file(mpath) != entry["manifest_sha256"]:
        raise ValueError("DOMAIN_INPUT_SHA256_MISMATCH:MEMBERSHIP_MANIFEST.json")
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    contract = manifest["contracts"][variant]
    if manifest.get("status") != "PASS" or contract["parameters"]["membership_variant_id"] != VARIANTS[variant]:
        raise ValueError("DOMAIN_INPUT_MEMBERSHIP_MANIFEST_NOT_PASS")
    files = {}
    for name in ("ROW_LABELS.parquet", "COL_LABELS.parquet", f"B_{variant}.npz"):
        rec = manifest["outputs"][name]
        path = mpath.parent / name
        if sha256_file(path) != rec["sha256"]:
            raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:{name}")
        files[name] = {"path": str(path), "sha256": rec["sha256"]}
    labels = pq.read_table(files["ROW_LABELS.parquet"]["path"], columns=["assignee_id"])["assignee_id"].to_pylist()
    cols = pq.read_table(files["COL_LABELS.parquet"]["path"], columns=["cpc_subclass"])["cpc_subclass"].to_pylist()
    z = np.load(files[f"B_{variant}.npz"]["path"])
    B = sp.csr_matrix((z["data"], z["indices"], z["indptr"]), shape=tuple(int(x) for x in z["shape"]))
    pos = {a: i for i, a in enumerate(labels)}
    missing = [n for n in graph["node_ids"] if n not in pos]
    if missing or len(labels) != len(graph["node_ids"]):
        raise ValueError(f"DOMAIN_INPUT_NODE_UNIVERSE_MISMATCH:missing={len(missing)}")
    B = B[[pos[n] for n in graph["node_ids"]]].tocsr()
    B.sort_indices()
    payload = {"kind": INPUT_KIND, "variant": variant, "membership_variant_id": VARIANTS[variant], "window_id": window_id,
               "B": B, "categories": tuple(cols), "parameter_hash": contract["parameter_hash"],
               "membership_input_hash": contract["membership_input_hash"],
               "files": [{"role": "membership_binding", "path": str(BINDING), "sha256": sha256_file(BINDING)},
                         {"role": "membership_manifest", "path": str(mpath), "sha256": entry["manifest_sha256"]},
                         *[{"role": k, **v} for k, v in files.items()]]}
    out = dict(graph)
    out["domain_inputs"] = {**(graph.get("domain_inputs") or {}), INPUT_KIND: payload}
    return out


def failures(graph: dict, variant: str) -> list[str]:
    import numpy as np

    if graph.get("network_layer", LAYER) != LAYER:
        return [f"DOMAIN_LAYER_NOT_APPLICABLE:{graph.get('network_layer')}"]
    payload = (graph.get("domain_inputs") or {}).get(INPUT_KIND)
    if payload is None:
        return [f"DOMAIN_INPUT_NOT_AVAILABLE:{INPUT_KIND}:{VARIANTS[variant]}"]
    if payload["variant"] != variant:
        return [f"DOMAIN_INPUT_VARIANT_MISMATCH:{payload['variant']}"]
    B = payload["B"]
    rs = np.asarray(B.sum(axis=1)).ravel()
    out = []
    if B.nnz and B.data.min() < 0:
        out.append("MEMBERSHIP_NEGATIVE_ENTRY")
    if np.any((rs > 0) & (np.abs(rs - 1) > TOL)):
        out.append("MEMBERSHIP_NOT_ROW_STOCHASTIC")
    if B.shape[0] != len(graph["node_ids"]):
        out.append("MEMBERSHIP_ROW_COUNT_MISMATCH")
    return out


def _adjacency_csr(graph: dict):
    import numpy as np
    import scipy.sparse as sp

    adj = graph["adjacency"]
    indptr = np.zeros(len(adj) + 1, dtype=np.int64)
    np.cumsum([len(a) for a in adj], out=indptr[1:])
    indices = np.fromiter((j for a in adj for j in a), dtype=np.int64, count=int(indptr[-1]))
    return sp.csr_matrix((np.ones(len(indices)), indices, indptr), shape=(len(adj), len(adj)))


def node_values(graph: dict, egos: list[int]) -> list[dict]:
    """Precedent scalar columns for the requested egos (vectorised sparse algebra, precedent compute_values)."""
    import numpy as np

    payload = graph["domain_inputs"][INPUT_KIND]
    B = payload["B"]
    cats = payload["categories"]
    rs = np.asarray(B.sum(axis=1)).ravel()
    valid = rs > 0
    A = _adjacency_csr(graph)[egos]
    AB = (A @ B).tocsr()
    AB.sort_indices()
    covered = np.asarray(A @ valid.astype(np.float64)).ravel()
    out = []
    for r, i in enumerate(egos):
        k = int(graph["degree"][i])
        b0, b1 = B.indptr[i], B.indptr[i + 1]
        own = B.data[b0:b1]
        a0, a1 = AB.indptr[r], AB.indptr[r + 1]
        vec = AB.data[a0:a1]
        mass = float(math.fsum(vec.tolist()))
        neighbor_valid = k > 0 and int(round(covered[r])) == k
        if k == 0:
            status = "UNDEFINED_ISOLATE"
        elif not neighbor_valid:
            status = "UNDEFINED_NEIGHBOR_MEMBERSHIP_MISSING"
        else:
            status = "DEFINED"
        p = vec / k if neighbor_valid else None
        out.append({
            "node_index": i, "degree": k,
            "own_membership_row_sum": float(math.fsum(own.tolist())),
            "own_distinct_categories": int(b1 - b0),
            "own_membership_H": (1.0 - float(math.fsum((own * own).tolist()))) if valid[i] else None,
            "own_membership_status": "DEFINED" if valid[i] else "MEMBERSHIP_MISSING",
            "neighbors_with_membership": int(round(covered[r])), "neighbors_missing_membership": k - int(round(covered[r])),
            "alter_composition_mass": mass, "alter_distinct_categories": int(a1 - a0),
            "alter_composition_vector": json.dumps({cats[c]: float(v) for c, v in zip(AB.indices[a0:a1].tolist(), vec.tolist())},
                                                   sort_keys=True),
            "alter_H": (1.0 - float(math.fsum((p * p).tolist()))) if p is not None else None,
            "alter_composition_status": status,
        })
    return out


def loop_reference(graph: dict, i: int) -> dict:
    """Independent scalar-loop reference for one ego (python dicts; no sparse algebra)."""
    payload = graph["domain_inputs"][INPUT_KIND]
    B = payload["B"]

    def row(v: int) -> dict:
        return dict(zip(B.indices[B.indptr[v]:B.indptr[v + 1]].tolist(), B.data[B.indptr[v]:B.indptr[v + 1]].tolist()))

    own = row(i)
    nbrs = list(graph["adjacency"][i])
    comp: dict = {}
    missing = 0
    for j in nbrs:
        rj = row(j)
        missing += not rj
        for c, v in rj.items():
            comp[c] = comp.get(c, 0.0) + v
    k = len(nbrs)
    valid = k > 0 and missing == 0
    return {"own_membership_H": (1.0 - sum(v * v for v in own.values())) if own else None,
            "own_membership_row_sum": sum(own.values()),
            "alter_composition_mass": sum(comp.values()),
            "alter_H": (1.0 - sum((v / k) ** 2 for v in comp.values())) if valid else None,
            "composition": comp}


def oracle(graph: dict, rows: list[dict], value_keys: tuple[str, ...], tol: float, sample_seed: int) -> dict:
    import random

    position = {n: i for i, n in enumerate(graph["node_ids"])}
    by_index = {position[r["node_id"]]: r for r in rows}
    idx = sorted(by_index)
    rng = random.Random(sample_seed)
    nonisolate = [i for i in idx if graph["degree"][i] > 0]
    pick = sorted(set(rng.sample(nonisolate, min(2000, len(nonisolate))))
                  | set(sorted(nonisolate, key=lambda i: -graph["degree"][i])[:25])
                  | set([i for i in idx if graph["degree"][i] == 0][:200]))
    worst, bad = 0.0, 0
    for i in pick:
        ref = loop_reference(graph, i)
        for key in value_keys:
            o, e = by_index[i].get(key), ref.get(key)
            if o is None or e is None:
                bad += (o is None) != (e is None)
                continue
            worst = max(worst, abs(float(o) - float(e)))
        h = by_index[i].get("alter_H")
        if h is not None and not (-tol <= h <= 1 + tol):
            bad += 1
    ok = worst <= tol and bad == 0
    return {"status": "PASS" if ok else "FAIL", "checked_units": len(pick), "max_abs_error": worst, "tolerance": tol,
            "method": "independent python-dict loop per ego (own row, neighbour composition, Eq. (1)) on a seeded sample "
                      "+ top-degree + isolates; H in [0,1]",
            "details": {"null_pattern_failures": int(bad), "sample_seed": sample_seed}}
