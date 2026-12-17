"""F11: overlapping CPC-subclass composition, restricted to the supplied 2016 pilot.
Only this script's directory is written. Run with python -B run_f11_overlap.py.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import platform
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import scipy
from scipy import sparse


OUT = Path(__file__).resolve().parent
DATA = Path(r"C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016")
LITERATURE = OUT.parent / "literature"
SUBCLASS = re.compile(r"^([A-HY][0-9]{2}[A-Z])(?:[0-9].*)?$")
TOL = 1e-11


def sha256(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def subclass_of(value):
    value = value.strip().upper()
    match = SUBCLASS.fullmatch(value)
    if not match:
        raise ValueError(f"Cannot map CPC group to four-character subclass: {value!r}")
    return match.group(1)


def deduplicate(reader, entity_transform):
    by_patent = defaultdict(set)
    populations = {}
    stats = Counter()
    for row in reader:
        stats["input_rows"] += 1
        if row.get("year") != "2016":
            raise ValueError("Input contains a non-2016 or missing year")
        patent, entity = row["patent_id"].strip(), row["entity_id"].strip()
        if not patent or not entity:
            raise ValueError("Blank patent or entity ID; membership was not invented")
        population = row["population"]
        if population not in {"ALL_UTILITY", "AI_DECISION"}:
            raise ValueError(f"Unexpected population tag: {population}")
        if patent in populations and populations[patent] != population:
            raise ValueError(f"Inconsistent population tags for patent {patent}")
        populations[patent] = population
        entity = entity_transform(entity)
        if entity in by_patent[patent]:
            stats["rows_collapsed_after_entity_mapping"] += 1
        by_patent[patent].add(entity)
    stats["patents_with_incidence"] = len(by_patent)
    stats["distinct_patent_entity_pairs"] = sum(map(len, by_patent.values()))
    return dict(by_patent), populations, dict(stats)


def load_incidence(path, transform):
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"patent_id", "entity_id", "population", "year"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Missing required input columns in {path}")
        return deduplicate(reader, transform)


def row_sums(matrix):
    return np.asarray(matrix.sum(axis=1)).ravel()


def row_normalize(matrix):
    totals = row_sums(matrix)
    inverse = np.zeros(totals.size, dtype=np.float64)
    np.divide(1.0, totals, out=inverse, where=totals > 0)
    result = (sparse.diags(inverse, format="csr") @ matrix).tocsr()
    result.eliminate_zeros()
    return result, totals


def build_matrices(assignees, subclasses):
    nodes = sorted({a for team in assignees.values() for a in team})
    categories = sorted({c for group in subclasses.values() for c in group})
    patents = sorted(assignees.keys() | subclasses.keys())
    node_index = {a: i for i, a in enumerate(nodes)}
    cat_index = {c: j for j, c in enumerate(categories)}
    patent_index = {p: j for j, p in enumerate(patents)}
    xr, xc, yr, yc = [], [], [], []
    for patent in sorted(assignees):
        j = patent_index[patent]
        for a in sorted(assignees[patent]):
            xr.append(node_index[a]); xc.append(j)
    for patent in sorted(subclasses):
        i = patent_index[patent]
        for c in sorted(subclasses[patent]):
            yr.append(i); yc.append(cat_index[c])
    # int64 prevents overflow in co-patent counts and exposure counts.
    X = sparse.csr_matrix((np.ones(len(xr), dtype=np.int64), (xr, xc)),
                          shape=(len(nodes), len(patents)))
    Y = sparse.csr_matrix((np.ones(len(yr), dtype=np.int64), (yr, yc)),
                          shape=(len(patents), len(categories)))
    counts = (X @ Y).tocsr()
    counts.sort_indices()
    B, exposure_total = row_normalize(counts)
    A = (X @ X.T).tocsr()
    A.setdiag(0); A.eliminate_zeros(); A.data.fill(1)
    A.sort_indices()
    return nodes, categories, X, counts, B, A, exposure_total


def compute_values(A, B):
    degree = np.diff(A.indptr).astype(np.int64)
    membership_mass = row_sums(B)
    membership_valid = membership_mass > 0
    composition = (A @ B).tocsr()
    composition.eliminate_zeros(); composition.sort_indices()
    normalized, composition_mass = row_normalize(composition)
    # A missing B row is retained as missing, never replaced by a fictitious class.
    covered_neighbors = np.asarray(A @ membership_valid.astype(np.int64)).ravel()
    neighbor_valid = (degree > 0) & (covered_neighbors == degree)
    normalized = sparse.diags(neighbor_valid.astype(float), format="csr") @ normalized
    normalized = normalized.tocsr(); normalized.eliminate_zeros()
    own_H = np.full(A.shape[0], np.nan)
    own_H[membership_valid] = 1 - row_sums(B.multiply(B))[membership_valid]
    neighbor_H = np.full(A.shape[0], np.nan)
    neighbor_H[neighbor_valid] = 1 - row_sums(normalized.multiply(normalized))[neighbor_valid]
    return dict(degree=degree, membership_valid=membership_valid,
                membership_mass=membership_mass, covered_neighbors=covered_neighbors,
                composition=composition, composition_mass=composition_mass,
                neighbor_proportions=normalized, neighbor_valid=neighbor_valid,
                own_H=own_H, neighbor_H=neighbor_H)


def max_error(left, right):
    left, right = np.asarray(left), np.asarray(right)
    return float(np.max(np.abs(left - right))) if left.size else 0.0


def check_invariants(A, B, values):
    valid = values["membership_valid"]
    neighbor_valid = values["neighbor_valid"]
    degree = values["degree"]
    asymmetry = (A - A.T).tocsr(); asymmetry.eliminate_zeros()
    errors = dict(
        B_positive_rows_sum_to_one=max_error(values["membership_mass"][valid], np.ones(valid.sum())),
        B_zero_rows_have_zero_mass=max_error(values["membership_mass"][~valid], np.zeros((~valid).sum())),
        AB_row_sum_equals_covered_neighbor_count=max_error(values["composition_mass"], values["covered_neighbors"]),
        AB_row_sum_equals_degree_on_complete_rows=max_error(values["composition_mass"][neighbor_valid], degree[neighbor_valid]),
        normalized_valid_rows_sum_to_one=max_error(row_sums(values["neighbor_proportions"])[neighbor_valid], np.ones(neighbor_valid.sum())),
        normalized_undefined_rows_are_zero=max_error(row_sums(values["neighbor_proportions"])[~neighbor_valid], np.zeros((~neighbor_valid).sum())),
    )
    assert asymmetry.nnz == 0 and not np.any(A.diagonal())
    assert np.all(A.data == 1) and np.all(B.data >= 0)
    assert all(error <= TOL for error in errors.values()), errors
    assert np.all(np.isnan(values["neighbor_H"][degree == 0]))
    assert np.all(np.isnan(values["own_H"][~valid]))
    for name in ("own_H", "neighbor_H"):
        finite = values[name][np.isfinite(values[name])]
        assert np.all(finite >= -TOL) and np.all(finite <= 1 + TOL)
    return dict(status="PASS", tolerance=TOL, errors=errors,
                A_symmetric=True, A_zero_diagonal=True, A_binary=True,
                B_rows_with_positive_exposure=int(valid.sum()),
                B_rows_without_exposure=int((~valid).sum()))


def row_dict(matrix, i, labels):
    start, stop = matrix.indptr[i:i + 2]
    return {labels[j]: float(v) for j, v in zip(matrix.indices[start:stop], matrix.data[start:stop])}


def dictionary_error(expected, actual):
    return max((abs(expected.get(k, 0) - actual.get(k, 0)) for k in expected.keys() | actual.keys()), default=0.0)


def direct_loop_check(assignees, subclasses, nodes, categories, counts, B, A, values, selected):
    """Independent dictionaries/loops; no SciPy multiplication in the reference calculation."""
    selected = sorted(set(selected))
    selected_set = set(selected)
    neighbors = {a: set() for a in selected}
    for team in assignees.values():
        for a in selected_set.intersection(team):
            neighbors[a].update(team - {a})
    needed = selected_set | {a for ns in neighbors.values() for a in ns}
    expected_counts = {a: Counter() for a in needed}
    for patent, team in assignees.items():
        for a in needed.intersection(team):
            expected_counts[a].update(subclasses.get(patent, set()))
    membership = {}
    for a, c in expected_counts.items():
        total = sum(c.values())
        membership[a] = {k: v / total for k, v in c.items()} if total else {}
    index = {a: i for i, a in enumerate(nodes)}
    errors = Counter()
    details = []
    for a in selected:
        i = index[a]
        errors["exposure_count_max_abs_error"] = max(errors["exposure_count_max_abs_error"], dictionary_error(dict(expected_counts[a]), row_dict(counts, i, categories)))
        errors["membership_B_max_abs_error"] = max(errors["membership_B_max_abs_error"], dictionary_error(membership[a], row_dict(B, i, categories)))
        observed_neighbors = {nodes[j] for j in A.indices[A.indptr[i]:A.indptr[i + 1]]}
        assert observed_neighbors == neighbors[a]
        composition = Counter()
        for neighbor in sorted(neighbors[a]):
            for c, mass in membership[neighbor].items():
                composition[c] += mass
        errors["composition_AB_max_abs_error"] = max(errors["composition_AB_max_abs_error"], dictionary_error(dict(composition), row_dict(values["composition"], i, categories)))
        own_H = 1 - sum(v * v for v in membership[a].values()) if membership[a] else None
        complete = bool(neighbors[a]) and all(membership[b] for b in neighbors[a])
        p = {k: v / len(neighbors[a]) for k, v in composition.items()} if complete else {}
        neighbor_H = 1 - sum(v * v for v in p.values()) if complete else None
        errors["neighbor_proportions_max_abs_error"] = max(errors["neighbor_proportions_max_abs_error"], dictionary_error(p, row_dict(values["neighbor_proportions"], i, categories)))
        for name, expected in (("own_H", own_H), ("neighbor_H", neighbor_H)):
            observed = values[name][i]
            if expected is None:
                assert np.isnan(observed), (a, name)
            else:
                errors[name + "_max_abs_error"] = max(errors[name + "_max_abs_error"], abs(float(observed) - expected))
        details.append(dict(node_id=a, degree=len(neighbors[a]), own_H=own_H, neighbor_H=neighbor_H,
                            categories=len(membership[a]), neighbor_composition_valid=complete))
    assert all(error <= TOL for error in errors.values()), errors
    return dict(status="PASS", reference="independent Python sets, Counters and scalar loops on deduplicated patent records", sampled_nodes=len(selected),
                membership_reference_nodes_including_neighbors=len(needed), tolerance=TOL, max_absolute_errors=dict(errors), nodes=details)


def fixture_records(items):
    return [dict(patent_id=p, entity_id=e, population="ALL_UTILITY", year="2016") for p, e in items]


def run_oracles():
    ar = fixture_records([("p1", "A"), ("p1", "A"), ("p1", "B"), ("p2", "A"), ("p2", "C"), ("p3", "D")])
    cr = fixture_records([("p1", "C01B1/00"), ("p1", "C01B2/00"), ("p1", "C01B2/00"), ("p1", "G06F1/00"), ("p2", "C01B3/00"), ("p3", "G06F2/00")])
    aa, _, ast = deduplicate(iter(ar), lambda x: x)
    cc, _, cst = deduplicate(iter(cr), subclass_of)
    nodes, cats, X, counts, B, A, totals = build_matrices(aa, cc)
    values = compute_values(A, B)
    inv = check_invariants(A, B, values)
    check = direct_loop_check(aa, cc, nodes, cats, counts, B, A, values, nodes)
    ix = {a: i for i, a in enumerate(nodes)}
    assert row_dict(counts, ix["A"], cats) == {"C01B": 2.0, "G06F": 1.0}
    assert abs(values["own_H"][ix["A"]] - 4 / 9) <= TOL
    assert abs(values["neighbor_H"][ix["A"]] - 3 / 8) <= TOL
    assert np.isnan(values["neighbor_H"][ix["D"]]) and values["own_H"][ix["D"]] == 0
    # Missing-CPC fixture keeps the zero membership row, with explicit validity masks.
    ma = {"p1": {"A", "E"}, "p2": {"A"}}
    mc = {"p2": {"C01B"}}
    mn, mk, _, mx, mb, mg, _ = build_matrices(ma, mc)
    mv = compute_values(mg, mb)
    mi = check_invariants(mg, mb, mv)
    ml = direct_loop_check(ma, mc, mn, mk, mx, mb, mg, mv, mn)
    assert np.isnan(mv["neighbor_H"][mn.index("A")])
    assert np.isnan(mv["own_H"][mn.index("E")])
    assert mv["neighbor_H"][mn.index("E")] == 0
    # The source must reject malformed CPC/year values rather than silently assigning them.
    for bad in ["", "G06", "Q01A", "G06F/00"]:
        try:
            subclass_of(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Malformed CPC accepted: {bad!r}")
    try:
        deduplicate(iter([dict(patent_id="p", entity_id="A", population="ALL_UTILITY", year="2015")]), lambda x: x)
    except ValueError:
        pass
    else:
        raise AssertionError("Non-2016 input accepted")
    return dict(status="PASS", multiple_membership_fixture=dict(
        expected_A_counts={"C01B": 2, "G06F": 1}, expected_A_B={"C01B": 2 / 3, "G06F": 1 / 3},
        expected_A_composition={"C01B": 1.5, "G06F": 0.5}, expected_A_neighbor_proportions={"C01B": 0.75, "G06F": 0.25},
        expected_A_own_H=4 / 9, expected_A_neighbor_H=3 / 8,
        deduplication_assignee=ast, deduplication_subclass=cst,
        invariants=inv, independent_loop=check),
        missing_membership_fixture=dict(invariants=mi, independent_loop=ml),
        invalid_CPC_and_year_rejected=True)


def dump_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, header, records):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header); writer.writerows(records)


def main():
    started = time.perf_counter()
    if not OUT.name == "overlap" or not OUT.parent.name == "revision_20261203":
        raise RuntimeError("Refusing to write outside the assigned overlap directory")
    literature_before = {p.name: sha256(p) for p in LITERATURE.glob("*") if p.is_file()}
    oracle = run_oracles()
    dump_json(OUT / "F11_ORACLE_RECEIPT.json", oracle)
    if "--oracles-only" in sys.argv:
        print(json.dumps(dict(status="PASS_ORACLES",output=str(OUT / "F11_ORACLE_RECEIPT.json"))), flush=True)
        return
    paths = [DATA / "assignee_incidence_2016.tsv.gz", DATA / "cpc_group_incidence_2016.tsv.gz"]
    inputs = {p.name: dict(path=str(p), bytes=p.stat().st_size, sha256=sha256(p)) for p in paths}
    assignees, apop, astats = load_incidence(paths[0], lambda x: x)
    subclasses, cpop, cstats = load_incidence(paths[1], subclass_of)
    common = assignees.keys() & subclasses.keys()
    assert all(apop[p] == cpop[p] for p in common), "Input population tags disagree"
    print(json.dumps(dict(stage="incidences_loaded",assignee_patents=len(assignees),subclass_patents=len(subclasses),joined_patents=len(common))), flush=True)
    nodes, categories, X, counts, B, A, exposures = build_matrices(assignees, subclasses)
    values = compute_values(A, B)
    invariants = check_invariants(A, B, values)
    own_classes = np.diff(B.indptr)
    selected = set(nodes[:16])
    selected.update(nodes[i] for i in sorted(range(len(nodes)), key=lambda i: (-int(values["degree"][i]), nodes[i]))[:16])
    selected.update(nodes[i] for i in np.flatnonzero(own_classes > 1)[:16])
    selected.update(nodes[i] for i in np.flatnonzero(values["degree"] == 0)[:16])
    source_oracle = direct_loop_check(assignees, subclasses, nodes, categories, counts, B, A, values, selected)
    dump_json(OUT / "F11_SOURCE_LOOP_CHECK.json", source_oracle)
    sparse_outputs = dict(F11_EXPOSURE_COUNTS_CSR=counts, F11_MEMBERSHIP_B_CSR=B,
                          F11_ASSIGNEE_ADJACENCY_A_CSR=A, F11_ALTER_COMPOSITION_AB_CSR=values["composition"],
                          F11_ALTER_PROPORTIONS_CSR=values["neighbor_proportions"])
    for name, matrix in sparse_outputs.items():
        sparse.save_npz(OUT / (name + ".npz"), matrix, compressed=True)
    ai_affiliations = Counter()
    for patent, team in assignees.items():
        if apop[patent] == "AI_DECISION":
            ai_affiliations.update(team)
    affiliations = np.asarray(X.sum(axis=1)).ravel().astype(np.int64)
    write_csv(OUT / "F11_ASSIGNEE_LABELS.csv.gz", ["row_index", "assignee_id"], enumerate(nodes))
    write_csv(OUT / "F11_CPC_SUBCLASS_LABELS.csv", ["column_index", "cpc_subclass"], enumerate(categories))
    header = ["row_index", "assignee_id", "year", "network", "patent_affiliations", "AI_DECISION_patent_affiliations", "degree",
              "distinct_own_subclasses", "patent_subclass_exposures", "own_membership_row_sum", "own_membership_H", "own_membership_status",
              "neighbors_with_membership", "neighbors_missing_membership", "alter_composition_mass", "alter_distinct_subclasses",
              "alter_H", "alter_composition_status", "cpc_time_basis"]
    def records():
        composition_classes = np.diff(values["composition"].indptr)
        for i, a in enumerate(nodes):
            valid = bool(values["neighbor_valid"][i])
            status = "DEFINED" if valid else ("UNDEFINED_ISOLATE" if values["degree"][i] == 0 else "UNDEFINED_NEIGHBOR_MEMBERSHIP_MISSING")
            yield [i, a, 2016, "assignee_joint_ownership_proxy_binary", int(affiliations[i]), ai_affiliations[a], int(values["degree"][i]),
                   int(own_classes[i]), int(exposures[i]), float(values["membership_mass"][i]),
                   float(values["own_H"][i]) if values["membership_valid"][i] else "",
                   "DEFINED" if values["membership_valid"][i] else "UNDEFINED_NO_CPC_EXPOSURE",
                   int(values["covered_neighbors"][i]), int(values["degree"][i] - values["covered_neighbors"][i]),
                   float(values["composition_mass"][i]), int(composition_classes[i]),
                   float(values["neighbor_H"][i]) if valid else "", status, "CURRENT_CPC_RETROSPECTIVE"]
    write_csv(OUT / "F11_NODE_VALUES_2016.csv.gz", header, records())
    for p in paths:
        assert sha256(p) == inputs[p.name]["sha256"], "Source changed during execution"
    literature_after = {p.name: sha256(p) for p in LITERATURE.glob("*") if p.is_file()}
    assert literature_before == literature_after, "Literature directory changed during execution"
    artifacts = {}
    artifact_names = [name + ".npz" for name in sparse_outputs] + ["F11_ASSIGNEE_LABELS.csv.gz", "F11_CPC_SUBCLASS_LABELS.csv", "F11_NODE_VALUES_2016.csv.gz", "F11_ORACLE_RECEIPT.json", "F11_SOURCE_LOOP_CHECK.json", "run_f11_overlap.py", "README.md"]
    for name in artifact_names:
        p = OUT / name
        artifacts[name] = dict(path=str(p), bytes=p.stat().st_size, sha256=sha256(p))
    valid_H = values["neighbor_H"][values["neighbor_valid"]]
    own_H = values["own_H"][values["membership_valid"]]
    summary = dict(nodes=len(nodes), subclasses=len(categories), edges=A.nnz // 2,
                   isolates=int((values["degree"] == 0).sum()), multiple_membership_nodes=int((own_classes > 1).sum()),
                   no_CPC_membership_nodes=int((~values["membership_valid"]).sum()),
                   neighbor_composition_defined_nodes=int(values["neighbor_valid"].sum()),
                   neighbor_composition_undefined_missing_membership_nodes=int(((values["degree"] > 0) & ~values["neighbor_valid"]).sum()),
                   sparse_nnz={name: int(matrix.nnz) for name, matrix in sparse_outputs.items()},
                   own_H_mean=float(own_H.mean()) if own_H.size else None,
                   neighbor_H_mean_defined=float(valid_H.mean()) if valid_H.size else None,
                   neighbor_H_min_defined=float(valid_H.min()) if valid_H.size else None,
                   neighbor_H_max_defined=float(valid_H.max()) if valid_H.size else None)
    receipt = dict(status="PASS_F11_2016_ALL_OBSERVED_ASSIGNEES", generated_utc=datetime.now(timezone.utc).isoformat(),
                   family="F11_OVERLAPPING_ALTER_COMPOSITION", inputs=inputs, input_counts=dict(assignee=astats,cpc_subclass=cstats),
                   join_diagnostics=dict(joined_patents=len(common),assignee_patents_without_CPC=len(assignees.keys()-subclasses.keys()),
                                         CPC_patents_without_assignee=len(subclasses.keys()-assignees.keys())),
                   formulas=dict(exposure="C_ac = number of distinct 2016 patents with assignee a and at least one group in subclass c",
                                 membership="B_ac = C_ac / sum_c C_ac", adjacency="A_ab = I(a!=b and a,b share at least one patent)",
                                 composition="M=A@B", proportions="p_ac=M_ac/degree(a) when degree>0 and all neighbors have defined B",
                                 heterogeneity="alter_H=1-sum_c p_ac^2; own_membership_H=1-sum_c B_ac^2"),
                   source=dict(paper_id="Overlap26",formula_id="OVERLAP26_composition_heterogeneity",
                               original_doi="10.1016/j.socnet.2025.12.001",original_section="sections2-3,Equation1",
                               verified_registry=str(LITERATURE / "FORMULA_REGISTRY.json")),
                   construction_choice="Derived assignee membership from distinct patent-subclass exposures; not an original-paper patent-data rule. Each assignee and each distinct subclass gets full credit per patent; no per-team-size or per-category fractional credit before row normalization.",
                   scope=["2016 utility-grant incidence pilot only; ALL_UTILITY and AI_DECISION tags retained together without double-counting",
                          "CURRENT CPC snapshot classified retrospectively; NOT CPC known at 2016 grant time",
                          "Assignee joint ownership is a proxy network, not direct evidence of interaction",
                          "Zero-exposure B rows retained as zero-storage/undefined; never treat them as valid distributions",
                          "Isolates retain own membership H but have undefined neighbor composition/H",
                          "No category-augmented constraint, no invented mutually-exclusive GF partition, no longitudinal/general-causal claim"],
                   summary=summary, invariants=invariants, fixture_oracle_status=oracle["status"],source_loop_check=source_oracle,
                   literature_unchanged=dict(verified=True,sha256=literature_after),
                   source_files_unchanged=True, implementation=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,
                        sparse_only_adjacency=True,dense_n_by_n_allocation=False,all_nodes_computed=True,node_degree_guard=None),
                   artifacts=artifacts, elapsed_seconds=round(time.perf_counter()-started,3))
    dump_json(OUT / "F11_EXECUTION_RECEIPT.json", receipt)
    print(json.dumps(dict(status=receipt["status"],summary=summary,elapsed_seconds=receipt["elapsed_seconds"],receipt=str(OUT / "F11_EXECUTION_RECEIPT.json"))), flush=True)


if __name__ == "__main__":
    main()
