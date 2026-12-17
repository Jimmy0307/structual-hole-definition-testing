"""2016 CPC sparse projection and subclass-only binary metrics.

All writes are restricted to this script's directory. No group-node metrics
are claimed. Parent metrics_v2.py is loaded without writing bytecode.
"""
import csv
import gc
import gzip
import hashlib
import importlib.util
import json
import platform
import re
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import scipy
from scipy import sparse
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parent
SOURCE = Path('C:/NTUST_PAPER/data/structural_hole_measurement_benchmark_20261202/pilot_2016/cpc_group_incidence_2016.tsv.gz')
PARENT = ROOT.parent / 'metrics_v2.py'
EXPECTED = dict(patents=303049, incidence=2578742, entities=163939, edges=8339697)
SUBCLASS = re.compile(r'^[A-HY]\d\d[A-Z]')
START = time.monotonic()
sys.dont_write_bytecode = True


def emit(stage, **kwargs):
    print(json.dumps({'stage': stage, 'elapsed_seconds': round(time.monotonic()-START, 3), **kwargs}), flush=True)


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(4*1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def table(path, columns):
    pq.write_table(pa.table(columns), path, compression='zstd')


def histogram(values):
    keys, counts = np.unique(values, return_counts=True)
    return {str(int(k)): int(v) for k, v in zip(keys, counts)}


def summary(values):
    return dict(min=int(values.min()), max=int(values.max()), mean=float(values.mean()),
                quantiles={str(q): float(np.quantile(values, q)) for q in (0, .25, .5, .75, .9, .95, .99, 1)})


def read_incidence():
    # Fixed-width coordinates; dictionaries hold labels only, never graph edges.
    rows = np.empty(EXPECTED['incidence'], dtype=np.int32)
    cols = np.empty_like(rows)
    patents, entities = {}, {}
    populations = {}
    count = 0
    with gzip.open(SOURCE, 'rt', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        assert reader.fieldnames == ['patent_id', 'entity_id', 'population', 'year'], reader.fieldnames
        for row in reader:
            assert row['year'] == '2016', row
            assert row['patent_id'] and row['entity_id'], row
            assert count < len(rows), 'More incidence rows than expected'
            p, c = row['patent_id'], row['entity_id']
            pi = patents.get(p)
            if pi is None:
                pi = len(patents)
                patents[p] = pi
            ci = entities.get(c)
            if ci is None:
                ci = len(entities)
                entities[c] = ci
            rows[count], cols[count] = pi, ci
            populations[row['population']] = populations.get(row['population'], 0) + 1
            count += 1
            if count % 500000 == 0:
                emit('read_incidence', rows=count, patents=len(patents), entities=len(entities))
    assert count == EXPECTED['incidence'], count
    assert len(patents) == EXPECTED['patents'], len(patents)
    assert len(entities) == EXPECTED['entities'], len(entities)
    matrix = sparse.csr_matrix((np.ones(count, dtype=np.int32), (rows, cols)), shape=(len(patents), len(entities)))
    matrix.sum_duplicates()
    duplicate_rows = count - matrix.nnz
    matrix.data.fill(1)
    matrix.sort_indices()
    labels_p, labels_c = list(patents), list(entities)
    del patents, entities, rows, cols
    gc.collect()
    emit('incidence_ready', shape=list(matrix.shape), nnz=matrix.nnz, duplicates=duplicate_rows)
    return matrix, labels_p, labels_c, dict(raw_incidence_rows=count, duplicate_incidence_rows=duplicate_rows, populations=populations)


def project(matrix):
    # Int32 is safe: each dot product is bounded by the 303,049 patent rows.
    assert matrix.dtype == np.int32 and matrix.shape[0] < np.iinfo(np.int32).max
    emit('projection_start', shape=list(matrix.shape), dtype=str(matrix.dtype))
    product = (matrix.T.tocsc() @ matrix).tocsr()
    product.setdiag(0)
    product.eliminate_zeros()
    product.sum_duplicates()
    product.sort_indices()
    assert product.dtype == np.int32 and np.all(product.data > 0)
    assert (product != product.T).nnz == 0, 'Projection is not symmetric'
    assert not np.any(product.diagonal())
    emit('projection_complete', nodes=product.shape[0], edges=product.nnz//2)
    return product


def save_network(name, matrix, projection, patents, entities, extra):
    out = ROOT / name
    out.mkdir(exist_ok=True)
    sparse.save_npz(out / 'incidence_csr.npz', matrix)
    sparse.save_npz(out / 'projection_weighted_csr.npz', projection)
    binary = projection.copy()
    binary.data = np.ones(projection.nnz, dtype=np.int32)
    sparse.save_npz(out / 'projection_binary_csr.npz', binary)
    degree = np.diff(binary.indptr).astype(np.int64)
    strength = np.asarray(projection.sum(axis=1, dtype=np.int64)).ravel()
    affiliations = np.asarray(matrix.sum(axis=0, dtype=np.int64)).ravel()
    sizes = np.diff(matrix.indptr).astype(np.int64)
    contributions = sizes * (sizes-1) // 2
    component_count, component = connected_components(binary, directed=False)
    component_sizes = np.bincount(component)
    upper = sparse.triu(projection, k=1, format='csr')
    weighted_total = int(upper.sum(dtype=np.int64))
    assert weighted_total == int(contributions.sum()), 'Hyperedge pair-weight conservation failed'
    assert projection.shape == (len(entities), len(entities))
    table(out / 'patent_labels.parquet', dict(patent_index=np.arange(len(patents), dtype=np.int32), patent_id=patents))
    table(out / 'entity_labels.parquet', dict(entity_index=np.arange(len(entities), dtype=np.int32), entity_id=entities))
    table(out / 'node_diagnostics.parquet', dict(entity_index=np.arange(len(entities), dtype=np.int32), entity_id=entities,
          degree=degree, strength=strength, patent_affiliations=affiliations, component=component,
          component_size=component_sizes[component], isolate=degree == 0))
    table(out / 'hyperedge_contributions.parquet', dict(patent_index=np.arange(len(patents), dtype=np.int32),
          patent_id=patents, entity_count=sizes, unordered_pair_contribution=contributions))
    thresholds = [10, 25, 50, 100, 250, 500, 1000]
    large = []
    for cutoff in thresholds:
        selected = sizes >= cutoff
        value = int(contributions[selected].sum())
        large.append(dict(min_entities=cutoff, patents=int(selected.sum()), pair_weight_contribution=value,
                          fraction_of_pair_weight=value/weighted_total if weighted_total else 0.))
    table(out / 'large_hyperedge_counts.parquet', {k: [r[k] for r in large] for k in large[0]})
    largest = np.argsort(-sizes, kind='stable')[:100]
    table(out / 'largest_hyperedges.parquet', dict(patent_index=largest.astype(np.int32),
          patent_id=[patents[i] for i in largest], entity_count=sizes[largest], unordered_pair_contribution=contributions[largest]))
    table(out / 'components.parquet', dict(component=np.arange(component_count, dtype=np.int32), nodes=component_sizes))
    weight_keys, weight_counts = np.unique(upper.data, return_counts=True)
    table(out / 'edge_weight_histogram.parquet', dict(weight=weight_keys, undirected_edges=weight_counts))
    diag = dict(network=name, year=2016, patents=matrix.shape[0], entities=matrix.shape[1], incidence_nnz=matrix.nnz,
                projection_dtype=str(projection.dtype), binary_dtype=str(binary.dtype),
                projection_nnz=projection.nnz, undirected_edges=projection.nnz//2,
                isolates=int((degree == 0).sum()), degree_one=int((degree == 1).sum()), degree_ge_two=int((degree >= 2).sum()),
                components=component_count, largest_component=int(component_sizes.max()),
                component_size_histogram=histogram(component_sizes), degree=summary(degree), degree_histogram=histogram(degree),
                strength=summary(strength), edge_weight=summary(upper.data),
                total_undirected_edge_weight=weighted_total, hyperedge_pair_contribution_sum=int(contributions.sum()),
                hyperedge_pair_weight_conservation=True, hyperedge_size=summary(sizes), hyperedge_size_histogram=histogram(sizes),
                large_hyperedges=large, all_observed_entities_preserved=True,
                label_order='first occurrence in source; zero-based matrix indices',
                projection_definition='B.T @ B; integer shared-patent counts; diagonal removed; no edge filtering',
                pair_contribution_definition='sum_patents choose(distinct entities per patent,2); repeated projected pairs accumulate weight',
                **extra)
    write_json(out / 'NETWORK_DIAGNOSTICS.json', diag)
    emit('network_saved', network=name, nodes=len(entities), edges=projection.nnz//2, isolates=diag['isolates'])
    return binary, diag


def aggregate_subclasses(matrix, labels):
    subclass_labels, mapping, ids = [], np.empty(len(labels), dtype=np.int32), {}
    for i, label in enumerate(labels):
        match = SUBCLASS.match(label)
        assert match, ('Invalid CPC subclass prefix', label)
        prefix = match.group()
        if prefix not in ids:
            ids[prefix] = len(ids)
            subclass_labels.append(prefix)
        mapping[i] = ids[prefix]
    aggregate = sparse.csr_matrix((np.ones(matrix.nnz, dtype=np.int32), mapping[matrix.indices], matrix.indptr.copy()),
                                  shape=(matrix.shape[0], len(ids)))
    aggregate.sum_duplicates()
    aggregate.data.fill(1)
    aggregate.sort_indices()
    table(ROOT / 'group_to_subclass.parquet', dict(group_index=np.arange(len(labels), dtype=np.int32),
          group_id=labels, subclass_index=mapping, subclass_id=[subclass_labels[j] for j in mapping]))
    return aggregate, subclass_labels


def sparse_metrics(a, progress=False):
    """Exact binary undirected O=1 formulas; only sparse square matrices.

    Common-neighbor counts H=A@A are integer. For ego i, PQ is half the
    ordered sum of 1/H_ab over distinct, nonadjacent a,b in N(i).
    Constraint only sums over adjacent alters, matching parent score().
    """
    n = a.shape[0]
    degree = np.diff(a.indptr).astype(np.int64)
    inverse = np.divide(1., degree, out=np.zeros(n, dtype=float), where=degree > 0)
    common = (a @ a).tocsr()
    twice_triangles = np.asarray(common.multiply(a).sum(axis=1, dtype=np.int64)).ravel()
    pairs = degree*(degree-1)//2 - twice_triangles//2
    normalized = a.astype(np.float64).multiply(inverse[:, None]).tocsr()
    ties = (normalized + normalized @ normalized).multiply(a).tocsr()
    ties.data **= 2
    constraint = np.asarray(ties.sum(axis=1)).ravel()
    effective = degree.astype(float) - twice_triangles*inverse
    hierarchy = np.full(n, np.nan)
    pq_score, exclusive = np.zeros(n), np.zeros(n, dtype=np.int64)
    for i in range(n):
        k = degree[i]
        if k > 1:
            weights = ties.data[ties.indptr[i]:ties.indptr[i+1]] / constraint[i]
            hierarchy[i] = float(np.sum(weights*np.log(k*weights))/np.log(k))
        if pairs[i] > 0:
            neighbors = a.indices[a.indptr[i]:a.indptr[i+1]]
            block = common[neighbors][:, neighbors].tocsr()
            block.setdiag(0)
            block.eliminate_zeros()
            adjacent = a[neighbors][:, neighbors]
            unit = block.copy()
            unit.data = (unit.data == 1).astype(np.int32)
            exclusive[i] = (int(unit.sum()) - int(unit.multiply(adjacent).sum()))//2
            block = block.astype(np.float64)
            block.data = 1. / block.data
            pq_score[i] = float(block.sum() - block.multiply(adjacent).sum())/2.
        if progress and (i+1) % 50 == 0:
            emit('subclass_metrics', completed=i+1, total=n)
    constraint[degree == 0] = np.nan
    effective[degree == 0] = np.nan
    return dict(degree=degree, P=pairs, PQ=pq_score, PQ_exclusive=exclusive,
                Q=np.divide(pq_score, pairs, out=np.full(n, np.nan), where=pairs > 0),
                constraint=constraint, effective_size=effective, efficiency=effective*inverse,
                redundancy=degree-effective, hierarchy=hierarchy,
                closure=np.divide(twice_triangles, degree*(degree-1), out=np.full(n, np.nan), where=degree > 1))


def parity(actual, scores):
    spec = importlib.util.spec_from_file_location('cpc_parent_metrics_reference', PARENT)
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    rng = np.random.default_rng(20261203)
    rows = []
    errors = {}
    checked = 0

    def compare(name, a, calculated, selected=None):
        nonlocal checked
        # Sets are permitted here only for tiny fixtures or the subclass graph.
        g = {i: set(map(int, a.indices[a.indptr[i]:a.indptr[i+1]])) for i in range(a.shape[0])}
        for i in range(a.shape[0]) if selected is None else selected:
            truth = reference.score(g, int(i))
            for field, values in calculated.items():
                ref = truth[field]
                value = float(values[i])
                if ref is None:
                    assert np.isnan(value), (name, i, field, value, ref)
                    error = 0.
                else:
                    error = abs(value-float(ref))
                    assert np.isclose(value, ref, rtol=2e-10, atol=2e-10), (name, i, field, value, ref)
                errors[field] = max(errors.get(field, 0.), error)
                rows.append(dict(fixture=name, node=int(i), field=field, sparse_value=None if np.isnan(value) else value,
                                 parent_value=ref, absolute_error=error))
            checked += 1

    # Analytic edge cases: isolate, single tie, open wedge, triangle, star,
    # cycle with shared brokerage, disconnected components, and complete graph.
    fixtures = [sparse.csr_matrix((1,1), dtype=np.int32)]
    for n, edges in [(2, [(0,1)]), (3, [(0,1),(1,2)]), (3, [(0,1),(1,2),(0,2)]),
                     (9, [(0,j) for j in range(1,8)]), (5, [(j,(j+1)%4) for j in range(4)]),
                     (8, [(i,j) for i in range(7) for j in range(i+1,7)])]:
        row = [i for i,j in edges] + [j for i,j in edges]
        col = [j for i,j in edges] + [i for i,j in edges]
        fixtures.append(sparse.csr_matrix((np.ones(len(row), dtype=np.int32), (row,col)), shape=(n,n)))
    for n in (7, 13, 23):
        for probability in (.08, .3, .7, .95):
            row, col = [], []
            for i in range(n):
                for j in range(i+1,n):
                    if rng.random() < probability:
                        row.extend((i,j)); col.extend((j,i))
            fixtures.append(sparse.csr_matrix((np.ones(len(row), dtype=np.int32), (row,col)), shape=(n,n)))
    for number, a in enumerate(fixtures):
        compare(f'analytic_or_seeded_{number}', a, sparse_metrics(a))
    degree = np.diff(actual.indptr)
    selected = np.flatnonzero(degree <= 24)
    selected = selected[np.linspace(0, max(0,len(selected)-1), min(12,len(selected)), dtype=int)]
    if len(selected):
        compare('actual_subclass_full_neighborhood', actual, scores, selected)
    # Include hub-focused induced networks without expensive parent enumeration
    # over every dense full-subclass ego.
    selected = np.argsort(degree, kind='stable')[-18:]
    hub = actual[selected][:, selected].tocsr()
    compare('actual_subclass_hubs_induced_18', hub, sparse_metrics(hub))
    table(ROOT / 'subclass' / 'METRIC_PARITY_REFERENCE.parquet', {k:[r[k] for r in rows] for k in rows[0]})
    result = dict(status='PASS', reference=str(PARENT), reference_sha256=sha(PARENT),
                  seed=20261203, fixture_graphs=len(fixtures)+1, checked_nodes=checked,
                  full_subclass_reference_nodes=int(sum(r['fixture']=='actual_subclass_full_neighborhood' and r['field']=='degree' for r in rows)),
                  field_comparisons=len(rows), max_absolute_error=errors, rtol=2e-10, atol=2e-10,
                  scope='parent parity on analytic/seeded fixtures, low-degree actual subclass egos and hub-induced graph; sparse metrics cover EVERY subclass node',
                  original_paper_source_fidelity='PENDING_SEPARATE_REVIEW')
    write_json(ROOT / 'subclass' / 'METRIC_PARITY_RECEIPT.json', result)
    emit('parity_pass', checked_nodes=checked, comparisons=len(rows))
    return result


def main():
    if (ROOT / 'EXECUTION_RECEIPT.json').exists():
        raise RuntimeError('Existing receipt found; preserve prior run rather than overwrite')
    inputs = dict(source=str(SOURCE), source_sha256=sha(SOURCE), parent_metrics=str(PARENT), parent_sha256=sha(PARENT))
    write_json(ROOT / 'STATUS.json', dict(group_network='RUNNING', group_metrics='PENDING_NOT_EXECUTED', subclass_metrics='PENDING', **inputs))
    matrix, patents, entities, extra = read_incidence()
    weighted = project(matrix)
    assert weighted.nnz//2 == EXPECTED['edges'], (weighted.nnz//2, EXPECTED['edges'])
    binary, group_diag = save_network('group', matrix, weighted, patents, entities, extra)
    del weighted, binary
    gc.collect()
    submatrix, sublabels = aggregate_subclasses(matrix, entities)
    del matrix, entities
    gc.collect()
    subweighted = project(submatrix)
    subbinary, subdiag = save_network('subclass', submatrix, subweighted, patents, sublabels,
          dict(sensitivity_only=True, regex=SUBCLASS.pattern, aggregation='distinct subclass within patent; binary incidence before projection'))
    del submatrix, subweighted, patents
    gc.collect()
    scores = sparse_metrics(subbinary, progress=True)
    degree, P, PQ, Q = (scores[k] for k in ('degree','P','PQ','Q'))
    assert np.all(P >= 0) and np.all(PQ >= -1e-10) and np.all(PQ <= P+1e-8)
    assert np.all(scores['PQ_exclusive'] <= PQ+1e-8)
    assert np.all(np.isfinite(Q[P > 0])) and np.all(np.isnan(Q[P == 0]))
    assert np.allclose((scores['effective_size']*degree - degree - 2*P)[degree > 0], 0, atol=1e-8)
    reference = parity(subbinary, scores)
    table(ROOT / 'subclass' / 'NODE_LEVEL_METRIC_COMPARISON.parquet', dict(
          entity_index=np.arange(len(sublabels), dtype=np.int32), entity_id=sublabels,
          network=['cpc_subclass_2016_binary_sensitivity']*len(sublabels), year=[2016]*len(sublabels),
          **scores, constraint_valid=degree > 0, Q_valid=P > 0,
          constraint_missing_reason=['isolate' if k == 0 else '' for k in degree],
          Q_missing_reason=['P_zero' if p == 0 else '' for p in P]))
    write_json(ROOT / 'subclass' / 'METRIC_DIAGNOSTICS.json', dict(
          status='PASS_ALL_SUBCLASS_NODES_BINARY_O_EQUALS_1', nodes=len(sublabels),
          constraint_valid=int((degree > 0).sum()), Q_valid=int((P > 0).sum()),
          comparison_populations=dict(all_nodes=len(sublabels), nonisolates=int((degree>0).sum()),
                                      degree_ge2=int((degree>=2).sum()), P_positive=int((P>0).sum())),
          max_effective_size_P_identity_error=float(np.max(np.abs((scores['effective_size']*degree-degree-2*P)[degree>0]))),
          semantics='binary undirected O=1; edge weights retained but not used in binary metrics; Q=PQ/P; undefined values stored as NaN'))
    assert inputs['source_sha256'] == sha(SOURCE), 'Source changed during run'
    assert inputs['parent_sha256'] == sha(PARENT), 'Parent metrics changed during run'
    receipt = dict(status='PASS_CPC_NETWORKS_AND_SUBCLASS_BINARY_CORE', **inputs,
          source_and_parent_unchanged=True, group_network='PASS', group_metrics='PENDING_NOT_EXECUTED',
          group_counts={k:group_diag[k] for k in ('patents','entities','incidence_nnz','undirected_edges','isolates','components')},
          subclass_network='PASS_SENSITIVITY', subclass_metrics='PASS_ALL_NODES_BINARY_O_EQUALS_1',
          subclass_counts={k:subdiag[k] for k in ('patents','entities','incidence_nnz','undirected_edges','isolates','components')},
          parity_status=reference['status'], elapsed_seconds=time.monotonic()-START,
          versions=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__, pyarrow=pa.__version__),
          integer_safety='int32 binary incidence and shared-patent products; max dot product <=303049; reductions/pair contributions use int64',
          limitations=['CPC group node metrics NOT EXECUTED', 'subclass aggregation is sensitivity, not a group substitute',
                       '2016 source incidence only; source release/completeness outside supplied file unverified',
                       'binary undirected O=1 only; no weighted/directed metrics or whole-benchmark acceptance',
                       'parent algebraic parity does not establish original-paper source fidelity'])
    write_json(ROOT / 'EXECUTION_RECEIPT.json', receipt)
    write_json(ROOT / 'STATUS.json', {k:receipt[k] for k in ('status','group_network','group_metrics','subclass_network','subclass_metrics')})
    manifest = []
    for path in sorted(ROOT.rglob('*')):
        if path.is_file() and path.suffix in ('.npz','.parquet','.json','.py','.md') and path.name not in ('ARTIFACT_MANIFEST.json','RESOURCE_RECEIPT.json','VERIFICATION_RECEIPT.json'):
            manifest.append(dict(path=path.relative_to(ROOT).as_posix(), bytes=path.stat().st_size, sha256=sha(path)))
    write_json(ROOT / 'ARTIFACT_MANIFEST.json', manifest)
    emit('complete', **receipt)


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        write_json(ROOT / 'FAILURE_RECEIPT.json', dict(status='FAIL', error=repr(exc), traceback=traceback.format_exc(),
                   group_metrics='PENDING_NOT_EXECUTED', elapsed_seconds=time.monotonic()-START))
        raise
