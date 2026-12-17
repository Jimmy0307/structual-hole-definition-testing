"""Shared, read-only helpers for the articulation/bridges (F06) and van Eck co-occurrence (F12) plugins.

Native code is imported from its original, registry-hashed path after a sha256 check; it is never copied.
Co-occurrence inputs are read from the hash-bound per-window files listed in ``_bridge_cooc_window_inputs``.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

INVENTORY = Path(
    r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
    r"\implementation_inventory_20261204"
)
REGISTRY_CSV = INVENTORY / "closure_20261207_data_preflight" / "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv"

TARJAN_REL = "implementation_inventory_20261204/closure_20261207_final/tarjan_articulation_bridges.py"
TARJAN_PATH = INVENTORY / "closure_20261207_final" / "tarjan_articulation_bridges.py"
TARJAN_SHA256 = "dd2f9fd38bc2ff3e0cf328044c4c1e76fbf5c859cdf8abb0a429f3528a239c3c"
TARJAN_TEST_SHA256 = "330a6dc9281da00b740551722f50141eda1e184ab0b60fcabadaf646a9a9ef88"

VANECK_REL = "implementation_inventory_20261204/closure_20261204/native_vaneck_controls.py"
VANECK_PATH = INVENTORY / "closure_20261204" / "native_vaneck_controls.py"
VANECK_SHA256 = "9473f5dd832b94063d785fee2f861bb3eaa81e214346cab2f1b6c022dcc7803b"
VANECK_TEST_SHA256 = "1cd158447a23ac2b80b8b3b290e5b18989be57c6a6d4f61213306a468645be6e"

COOC_KEY = "cooccurrence_inputs"
GRAPH_KEYS = ("node_ids", "adjacency", "degree", "edge_pairs", "node_count", "edge_count")

_SHA_CACHE: dict[tuple[str, int, int], str] = {}
_NATIVE_CACHE: dict[str, Any] = {}


def sha256_file(path: str | Path) -> str:
    p = Path(path)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _SHA_CACHE:
        h = hashlib.sha256()
        with p.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        _SHA_CACHE[key] = h.hexdigest()
    return _SHA_CACHE[key]


def load_native(path: Path, expected_sha256: str, attr: str, module_name: str) -> Callable[..., Any]:
    """Import ``attr`` from the native file at its original path after verifying its sha256."""
    cache_key = f"{path}::{attr}"
    if cache_key in _NATIVE_CACHE:
        return _NATIVE_CACHE[cache_key]
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise RuntimeError(f"NATIVE_CODE_SHA256_MISMATCH:{path}:{actual}")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"NATIVE_CODE_IMPORT_FAIL:{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    fn = getattr(module, attr)
    _NATIVE_CACHE[cache_key] = fn
    return fn


def tarjan_native() -> Callable[..., Any]:
    return load_native(TARJAN_PATH, TARJAN_SHA256, "articulation_bridges", "shb_native_tarjan_articulation_bridges")


def vaneck_native() -> Callable[..., Any]:
    return load_native(VANECK_PATH, VANECK_SHA256, "cooccurrence_pair_controls", "shb_native_vaneck_controls")


def native_hash_failures(path: Path, expected: str) -> list[str]:
    try:
        actual = sha256_file(path)
    except OSError:
        return [f"NATIVE_CODE_MISSING:{path}"]
    return [] if actual == expected else [f"NATIVE_CODE_SHA256_MISMATCH:{path}"]


def base_domain_failures(graph: dict) -> list[str]:
    """Structural checks for a binary, loopless, undirected one-mode graph dict (P0 loader shape). Never coerces."""
    missing = [k for k in GRAPH_KEYS if k not in graph]
    if missing:
        return [f"GRAPH_KEY_MISSING:{k}" for k in missing]
    failures: list[str] = []
    n = len(graph["node_ids"])
    if not (n == graph["node_count"] == len(graph["adjacency"]) == len(graph["degree"])):
        failures.append("NODE_COUNT_INCONSISTENT")
    if len(set(graph["node_ids"])) != n:
        failures.append("DUPLICATE_NODE_ID")
    if len(graph["edge_pairs"]) != graph["edge_count"]:
        failures.append("EDGE_COUNT_INCONSISTENT")
    if graph.get("directed") is True:
        failures.append("DIRECTED_GRAPH_NOT_IN_DOMAIN")
    if graph.get("weighted") is True:
        failures.append("WEIGHTED_GRAPH_NOT_IN_DOMAIN")
    if failures:
        return failures
    if sum(graph["degree"]) != 2 * graph["edge_count"]:
        failures.append("UNDIRECTED_DEGREE_SUM_FAIL")
    for i, nbrs in enumerate(graph["adjacency"]):
        if len(nbrs) != graph["degree"][i]:
            failures.append("ADJACENCY_DEGREE_MISMATCH")
            break
        if i in nbrs:
            failures.append("SELF_LOOP_NOT_IN_DOMAIN")
            break
    return failures


# ----------------------------------------------------------------------------------------------------------------
# F12 co-occurrence inputs
# ----------------------------------------------------------------------------------------------------------------

def load_cooccurrence_inputs(window_id: str, node_ids: Sequence[str]) -> dict[str, Any]:
    """Read and hash-verify the frozen per-window counts and align them to ``node_ids`` (index space)."""
    import pyarrow.parquet as pq

    from _bridge_cooc_window_inputs import WINDOW_INPUTS

    if window_id not in WINDOW_INPUTS:
        raise KeyError(f"DOMAIN_INPUT_NOT_AVAILABLE:no frozen co-occurrence inputs for window {window_id}")
    spec = WINDOW_INPUTS[window_id]
    for role, rec in spec["files"].items():
        if sha256_file(rec["path"]) != rec["sha256"]:
            raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:{role}:{rec['path']}")
    src = spec["population_source"]
    if sha256_file(src["path"]) != src["sha256"]:
        raise ValueError(f"DOMAIN_INPUT_SHA256_MISMATCH:population:{src['path']}")

    position = {node: i for i, node in enumerate(node_ids)}
    node_rows = pq.read_table(spec["files"]["marginals"]["path"], columns=["node_id", "membership_count"]).to_pylist()
    if [r["node_id"] for r in node_rows] != list(node_ids):
        raise ValueError("DOMAIN_INPUT_NODE_ORDER_MISMATCH")
    membership = tuple(int(r["membership_count"]) for r in node_rows)
    edge_rows = pq.read_table(
        spec["files"]["pair_counts"]["path"], columns=["node_u", "node_v", "shared_patent_count", "binary_edge"]
    ).to_pylist()
    pair_count: dict[tuple[int, int], int] = {}
    for r in edge_rows:
        i, j = position[r["node_u"]], position[r["node_v"]]
        key = (i, j) if i < j else (j, i)
        if key in pair_count:
            raise ValueError("DOMAIN_INPUT_DUPLICATE_PAIR")
        pair_count[key] = int(r["shared_patent_count"])
    return {
        "window_id": window_id,
        "population_n": int(spec["population_n"]),
        "membership": membership,
        "pair_count": pair_count,
        "incidence_path": spec["files"]["incidence"]["path"],
        "incidence_sha256": spec["files"]["incidence"]["sha256"],
        "population_source": dict(src),
        "files": {role: dict(rec) for role, rec in spec["files"].items()},
    }


def attach_cooccurrence_inputs(graph: dict, inputs: dict) -> dict:
    """Return a NEW graph dict carrying the co-occurrence inputs (the input graph is not mutated)."""
    return {**graph, COOC_KEY: inputs}


def cooccurrence_failures(graph: dict) -> list[str]:
    inputs = graph.get(COOC_KEY)
    if inputs is None:
        return ["DOMAIN_INPUT_NOT_AVAILABLE:shared_patent_count(PROJECTION_EDGES.parquet)+"
                "membership_count(NODE_LEVEL_CORE.parquet)+population_N(COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv)"]
    failures: list[str] = []
    n_pop = inputs.get("population_n")
    membership = inputs.get("membership")
    pair_count = inputs.get("pair_count")
    if not isinstance(n_pop, int) or n_pop < 1:
        failures.append("DOMAIN_INPUT_INVALID:population_n")
    if membership is None or len(membership) != len(graph["node_ids"]):
        failures.append("DOMAIN_INPUT_INVALID:membership_alignment")
    if pair_count is None:
        failures.append("DOMAIN_INPUT_INVALID:pair_count")
    if failures:
        return failures
    edge_keys = set()
    for i, nbrs in enumerate(graph["adjacency"]):
        for j in nbrs:
            if j > i:
                edge_keys.add((i, j))
    if edge_keys != set(pair_count):
        failures.append("DOMAIN_INPUT_PAIR_SUPPORT_MISMATCH")
    for s in membership:
        if not isinstance(s, int) or s < 0 or s > n_pop:
            failures.append("DOMAIN_INPUT_MARGINAL_OUT_OF_BOUNDS")
            break
    for (i, j), c in pair_count.items():
        if not isinstance(c, int) or c < 1 or c > min(membership[i], membership[j]):
            failures.append("DOMAIN_INPUT_PAIR_COUNT_OUT_OF_BOUNDS")
            break
    return failures


def pair_rows(graph: dict, ego_indices: Sequence[int], native_key: str, with_expected: bool) -> list[dict]:
    """One row per observed co-assigned pair (i<j) whose lower index is in ``ego_indices``; zero pairs implicit."""
    fn = vaneck_native()
    inputs = graph[COOC_KEY]
    n_pop, membership, pair_count = inputs["population_n"], inputs["membership"], inputs["pair_count"]
    node_ids, adjacency = graph["node_ids"], graph["adjacency"]
    rows: list[dict] = []
    for i in ego_indices:
        for j in adjacency[i]:
            if j <= i:
                continue
            c, si, sj = pair_count[(i, j)], membership[i], membership[j]
            out = fn(c, si, sj, n_pop)
            value = out[native_key]
            undefined = value is None or (isinstance(value, float) and math.isnan(value))
            row = {
                "unit_id": f"{node_ids[i]}|{node_ids[j]}",
                "node_a": node_ids[i],
                "node_b": node_ids[j],
                "cooccurrence_count": c,
                "marginal_a": si,
                "marginal_b": sj,
                "population_n": n_pop,
            }
            if with_expected:
                exp = out["expected_independence"]
                row["expected_independence"] = None if undefined else float(exp)
            row["value"] = None if undefined else float(value)
            row["undefined_reason"] = "ZERO_MARGINAL" if undefined else None
            rows.append(row)
    return rows


def _independent_counts(inputs: dict, node_ids: Sequence[str]) -> tuple[dict, dict, int, int]:
    """Recount marginals and pair co-occurrences from raw incidence (independent of the frozen projection).

    Real windows: distinct (patent_id, entity_id) rows via Arrow group-by (bounded memory); pair counts are enumerated
    only over patents with >= 2 distinct entities.
    """
    from collections import Counter
    from itertools import combinations

    if inputs.get("incidence_sets") is not None:  # synthetic test incidence: tuple of entity-id tuples
        marg: Counter = Counter()
        pairs: Counter = Counter()
        patents = [set(s) for s in inputs["incidence_sets"]]
        for members in patents:
            marg.update(members)
            pairs.update(combinations(sorted(members), 2))
        return marg, pairs, _independent_population(inputs), len(patents)

    import numpy as np
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    if sha256_file(inputs["incidence_path"]) != inputs["incidence_sha256"]:
        raise ValueError("ORACLE_INCIDENCE_SHA256_MISMATCH")
    table = pq.read_table(inputs["incidence_path"], columns=["patent_id", "entity_id"])
    p_enc = pc.dictionary_encode(table.column("patent_id").combine_chunks())
    e_enc = pc.dictionary_encode(table.column("entity_id").combine_chunks())
    del table
    entity_names = e_enc.dictionary.to_pylist()
    n_ent = len(entity_names)
    keys = p_enc.indices.to_numpy().astype(np.int64) * n_ent + e_enc.indices.to_numpy().astype(np.int64)
    del p_enc, e_enc
    distinct = np.unique(keys)  # distinct (patent, entity) rows, sorted by patent then entity index
    del keys
    pat, ent = distinct // n_ent, distinct % n_ent
    ent_count = np.bincount(ent, minlength=n_ent)
    marg = {entity_names[k]: int(c) for k, c in enumerate(ent_count) if c > 0}
    team = np.bincount(pat)
    covered = int(np.count_nonzero(team))
    mask = team[pat] > 1
    mpat, ment = pat[mask], ent[mask]
    pairs = Counter()
    if mpat.size:
        cuts = np.flatnonzero(np.diff(mpat)) + 1
        for group in np.split(ment, cuts):
            names = sorted(entity_names[k] for k in group.tolist())
            pairs.update(combinations(names, 2))
    return marg, pairs, _independent_population(inputs), covered


def _independent_population(inputs: dict) -> int:
    src = inputs.get("population_source")
    if not src or not src.get("path"):
        return int(inputs["population_n"])  # synthetic tests declare N directly
    import csv

    if sha256_file(src["path"]) != src["sha256"]:
        raise ValueError("ORACLE_POPULATION_SOURCE_SHA256_MISMATCH")
    with open(src["path"], encoding="utf-8", newline="") as f:
        hits = [r for r in csv.DictReader(f) if r["cohort_id"] == src["cohort_id"] and r["window_id"] == inputs["window_id"]]
    if len(hits) != 1:
        raise ValueError("ORACLE_POPULATION_ROW_NOT_UNIQUE")
    return int(hits[0]["patent_count"])


DIRECT_FORMULAS: dict[str, Callable[[int, int, int, int], float]] = {
    # van Eck & Waltman (2009) Eqs. (6)-(10) written out directly, independent of the native module.
    "association_strength": lambda o, a, b, n: o / (a * b),
    "cosine": lambda o, a, b, n: o / math.sqrt(a * b),
    "inclusion_index": lambda o, a, b, n: o / min(a, b),
    "jaccard": lambda o, a, b, n: o / (a + b - o),
    "O_over_E_independence": lambda o, a, b, n: o / (a * b / n),
}


def pair_oracle(graph: dict, rows: list[dict], native_key: str, tolerance: float = 1e-12) -> dict:
    inputs = graph[COOC_KEY]
    node_ids = graph["node_ids"]
    marg, pairs, population, covered = _independent_counts(inputs, node_ids)
    formula = DIRECT_FORMULAS[native_key]
    details: dict[str, Any] = {"population_n_independent": population, "covered_patents": covered}
    status = "PASS"
    if population != inputs["population_n"] or covered > population:
        status = "FAIL"
        details["population_mismatch"] = True
    row_keys = [tuple(sorted((r["node_a"], r["node_b"]))) for r in rows]
    if len(set(row_keys)) != len(row_keys) or set(row_keys) != set(pairs):
        status = "FAIL"
        details["pair_support_mismatch"] = {"rows": len(set(row_keys)), "independent_pairs": len(pairs)}
    max_err = 0.0
    max_pure_abs = 0.0
    for r in rows:
        a, b = r["node_a"], r["node_b"]
        o, sa, sb = pairs.get(tuple(sorted((a, b))), 0), marg.get(a, 0), marg.get(b, 0)
        if (o, sa, sb, population) != (r["cooccurrence_count"], r["marginal_a"], r["marginal_b"], r["population_n"]):
            status = "FAIL"
            details.setdefault("count_mismatches", 0)
            details["count_mismatches"] += 1
        if sa == 0 or sb == 0:
            if r["value"] is not None:
                status = "FAIL"
            continue
        expected = formula(o, sa, sb, population)
        if r["value"] is None:
            status = "FAIL"
            max_err = math.inf
            continue
        diff = abs(float(r["value"]) - expected)
        max_pure_abs = max(max_pure_abs, diff)
        max_err = max(max_err, diff / max(1.0, abs(expected)))
    if max_err > tolerance:
        status = "FAIL"
    details["max_pure_abs_error"] = max_pure_abs
    return {
        "status": status,
        "checked_units": len(rows),
        "max_abs_error": max_err,
        "tolerance": tolerance,
        "method": "independent recount of c_ij and s_i from hash-verified INCIDENCE.parquet (distinct patent-entity "
                  "rows), N re-read from the fingerprinted cohort CSV, and van Eck & Waltman 2009 direct formula "
                  "(error relative to max(1,|expected|)); all observed pairs checked; zero pairs implicit",
        "details": details,
    }


def pair_estimate(graph: dict) -> dict:
    m = int(graph["edge_count"])
    n = int(graph["node_count"])
    return {"work_units": m, "est_seconds": 2.0 + 1.5e-5 * m + 2.0e-6 * n,
            "est_peak_rss_bytes": int(250_000_000 + 1500 * m + 600 * n)}
