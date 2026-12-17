"""P3 estimate_work of every layer-aware plugin on CPC_group_projection (CPC subgroup) cells.

annual: the receipt-verified degree vector of every built CPC_group_projection annual sidecar whose receipt still
verifies at run time (NODES.parquet sha256 checked against NETWORK_RECEIPT.json, receipt sha checked against the
latest PASS manifest row); windows being rebuilt are skipped and listed.  If the year_2016 sidecar is not
verifiable at run time, year_2016 is taken from the frozen 2016 CPC subgroup artifact
revision_20261203/cpc/group/NODE_LEVEL_BINARY_CORE.parquet (sha256 1275875d..., same 163,939 nodes / 8,339,697 edges
as the sidecar receipt) and labelled FROZEN_2016_ARTIFACT_DEGREE_VECTOR.
pooled_2016_2025: not built yet; a degree-only model graph scaled to the VALIDATED_NETWORK_INPUT_MANIFEST upper bounds
(<= 226,433 nodes, <= 97,468,800 edges): the first verified annual degree vector multiplied by m_pooled / m_annual
(capped at n-1), new nodes filled by resampling the scaled degrees, then trimmed so that sum(degree) = 2 m.  This is an upper-bound model,
not a measured graph.

Plugins are called on degree-only graph dicts (no adjacency), which is the documented estimate_work input shape
(size-biased mean alter degree replaces the per-ego alter sums).  Writes only S\\registry\\ESTIMATE_WORK_CPC_GROUP_P3.json.
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

S = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(S / "methods"))
sys.dont_write_bytecode = True
OUT = S / "registry" / "ESTIMATE_WORK_CPC_GROUP_P3.json"
LAYER = "CPC_group_projection"
POOLED_N, POOLED_M = 226_433, 97_468_800
METHODS = [
    "Jaccard", "O_over_E_independence", "articulation", "association_strength", "bridges", "constraint_count",
    "constraint_fractional", "constraint_maximum_conjecture_binary", "constraint_minimum_binary", "cosine",
    "dyadic_component", "inclusion_index", "inverse_degree_effect", "normalized_constraint_binary", "redundancy",
    "three_term_decomposition", "triadic_quadratic_components", "constraint_binary", "efficiency", "local_constraint",
]
CAP_RSS, CAP_WALL = 4 * 1024 ** 3, 1800
FROZEN_2016 = S.parents[2] / "cpc" / "group" / "NODE_LEVEL_BINARY_CORE.parquet"
FROZEN_2016_SHA256 = "1275875d0a2af3c5b87504492ab8fab039fceac990c3885728e2cdc89a3b523d"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pass_row(window: str) -> dict:
    rows = []
    for shard in sorted((S / "networks").glob("NETWORK_MANIFEST*.csv")):
        with shard.open(encoding="utf-8", newline="") as f:
            rows += [r for r in csv.DictReader(f) if r["network_layer"] == LAYER and r["window_id"] == window
                     and r["status"] == "NETWORK_PASS_BUILT_SIDECAR"]
    if not rows:
        raise LookupError(f"no PASS row for {LAYER}/{window}")
    return sorted(rows, key=lambda r: r["built_utc"])[-1]


def annual_degree(window: str) -> tuple[np.ndarray, dict]:
    row = pass_row(window)
    receipt_path = Path(row["receipt_path"])
    if not receipt_path.is_file() or sha256(receipt_path) != row["receipt_sha256"]:
        raise LookupError(f"receipt missing or superseded: {receipt_path}")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    nodes = next(o for o in receipt["outputs"] if Path(o["path"]).name == "NODES.parquet")
    path = receipt_path.parent / "NODES.parquet"
    if sha256(path) != nodes["sha256"]:
        raise LookupError("NODES sha mismatch")
    degree = pq.read_table(path, columns=["degree"]).column("degree").to_numpy().astype(np.int64)
    return degree, {"receipt_path": str(receipt_path), "receipt_sha256": row["receipt_sha256"],
                    "nodes_sha256": nodes["sha256"], "counts": receipt["counts"]}


def pooled_degree(d2016: np.ndarray) -> np.ndarray:  # d2016: the base annual degree vector
    rng = np.random.default_rng(20261209)
    m2016 = int(d2016.sum()) // 2
    scaled = np.minimum(POOLED_N - 1, np.round(d2016 * (POOLED_M / m2016))).astype(np.int64)
    extra = rng.choice(scaled, size=POOLED_N - scaled.size, replace=True)
    d = np.concatenate([scaled, extra])
    excess = int(d.sum()) - 2 * POOLED_M
    if excess > 0:  # trim proportionally to keep sum(degree) == 2m
        d = np.floor(d * (2 * POOLED_M / d.sum())).astype(np.int64)
    d[: (2 * POOLED_M - int(d.sum()))] += 1
    return d


def graph_of(degree: np.ndarray, window: str) -> dict:
    n = int(degree.size)
    return {"node_ids": tuple(f"c{i}" for i in range(n)), "degree": tuple(int(x) for x in degree), "node_count": n,
            "edge_count": int(degree.sum()) // 2, "isolate_count": int((degree == 0).sum()),
            "max_degree": int(degree.max()), "network_layer": LAYER, "window_id": window,
            "graph_type": "one_mode_undirected", "core_constraint": None}


def estimates(graph: dict) -> list[dict]:
    out = []
    for name in METHODS:
        est = importlib.import_module(name).estimate_work(graph)
        out.append({"method_id": name, **{k: est[k] for k in ("work_units", "est_seconds", "est_peak_rss_bytes",
                                                                "est_output_bytes")},
                    "over_rss_cap_4GiB": est["est_peak_rss_bytes"] > CAP_RSS,
                    "over_wall_cap_1800s": est["est_seconds"] > CAP_WALL, "model": est.get("model")})
    return out


def main() -> int:
    plan, skipped = [], {}
    for year in range(2016, 2026):
        window = f"year_{year}"
        try:
            degree, provenance = annual_degree(window)
        except (LookupError, SystemExit) as exc:
            skipped[window] = str(exc)
            if window == "year_2016" and sha256(FROZEN_2016) == FROZEN_2016_SHA256:
                degree = pq.read_table(FROZEN_2016, columns=["degree"]).column("degree").to_numpy().astype(np.int64)
                plan.append((window, degree, {"kind": "FROZEN_2016_ARTIFACT_DEGREE_VECTOR", "path": str(FROZEN_2016),
                                              "sha256": FROZEN_2016_SHA256}))
            continue
        plan.append((window, degree, {"kind": "MEASURED_SIDECAR_DEGREE_VECTOR", **provenance}))
    if not plan:
        raise SystemExit("no verifiable annual CPC_group_projection sidecar")
    base_window, base_degree, _ = plan[0]
    plan.append(("pooled_2016_2025", pooled_degree(base_degree),
                 {"kind": f"UPPER_BOUND_MODEL_SCALED_FROM_{base_window}",
                  "upper_bounds": {"node_count": POOLED_N, "edge_count": POOLED_M}}))
    result = {"layer": LAYER, "harness_caps": {"max_rss_bytes": CAP_RSS, "max_wall_seconds": CAP_WALL},
              "annual_windows_skipped": skipped, "windows": []}
    for window, degree, source in plan:
        graph = graph_of(degree, window)
        result["windows"].append({"window_id": window, "source": source,
                                  "n": graph["node_count"], "m": graph["edge_count"], "max_degree": graph["max_degree"],
                                  "sum_k2": int((degree * degree).sum()), "estimates": estimates(graph)})
    OUT.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    for w in result["windows"]:
        print(w["window_id"], w["n"], w["m"], w["max_degree"], w["sum_k2"])
        for e in w["estimates"]:
            print(f"  {e['method_id']:38s} s={e['est_seconds']:>12.0f} rss={e['est_peak_rss_bytes']/2**30:8.1f}GiB "
                  f"out={e['est_output_bytes']/2**30:8.2f}GiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
