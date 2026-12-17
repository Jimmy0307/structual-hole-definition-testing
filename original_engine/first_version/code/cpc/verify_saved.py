"""Readback acceptance checks; independent sampled edge and brokerage oracles."""
import gc
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parent
START = time.monotonic()


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(4*1024*1024), b''):
            h.update(data)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def array(frame, key):
    return frame[key].to_numpy()


def main():
    receipt = read_json(ROOT / 'EXECUTION_RECEIPT.json')
    resource = read_json(ROOT / 'RESOURCE_RECEIPT.json')
    assert receipt['status'] == 'PASS_CPC_NETWORKS_AND_SUBCLASS_BINARY_CORE'
    assert resource['status'] == 'PASS' and resource['hard_memory_limit_applied']
    assert resource['peak_job_private_bytes'] < 3_000_000_000
    assert resource['peak_sampled_tree_plus_supervisor_rss_bytes'] < 3_000_000_000
    assert receipt['group_metrics'] == 'PENDING_NOT_EXECUTED'
    assert not (ROOT / 'group' / 'NODE_LEVEL_METRIC_COMPARISON.parquet').exists()
    assert sha(Path(receipt['source'])) == receipt['source_sha256']
    assert sha(Path(receipt['parent_metrics'])) == receipt['parent_sha256']
    manifest = read_json(ROOT / 'ARTIFACT_MANIFEST.json')
    for row in manifest:
        path = ROOT / row['path']
        assert path.stat().st_size == row['bytes'] and sha(path) == row['sha256'], row['path']
    rng = np.random.default_rng(20261203)
    network_results, edge_rows = {}, []
    for name in ('group','subclass'):
        out = ROOT / name
        b = sparse.load_npz(out / 'incidence_csr.npz').tocsr()
        w = sparse.load_npz(out / 'projection_weighted_csr.npz').tocsr()
        a = sparse.load_npz(out / 'projection_binary_csr.npz').tocsr()
        labels = pq.read_table(out / 'entity_labels.parquet')
        patent_labels = pq.read_table(out / 'patent_labels.parquet')
        nodes = pq.read_table(out / 'node_diagnostics.parquet')
        hyper = pq.read_table(out / 'hyperedge_contributions.parquet')
        diag = read_json(out / 'NETWORK_DIAGNOSTICS.json')
        assert b.dtype == w.dtype == a.dtype == np.int32
        assert b.has_canonical_format and a.has_canonical_format and w.has_canonical_format
        assert np.all(b.data == 1) and np.all(a.data == 1) and np.all(w.data > 0)
        assert np.array_equal(a.indices, w.indices) and np.array_equal(a.indptr, w.indptr)
        assert (w != w.T).nnz == 0 and not np.any(w.diagonal())
        assert b.shape == (len(patent_labels), len(labels))
        assert w.shape == a.shape == (len(labels),len(labels))
        assert np.array_equal(array(labels,'entity_index'), np.arange(len(labels)))
        assert np.array_equal(array(patent_labels,'patent_index'), np.arange(len(patent_labels)))
        assert len(set(labels['entity_id'].to_pylist())) == len(labels)
        # Label sets only, never full-group adjacency sets.
        degree = np.diff(a.indptr)
        assert np.array_equal(degree, array(nodes,'degree'))
        assert np.array_equal(np.asarray(w.sum(axis=1,dtype=np.int64)).ravel(), array(nodes,'strength'))
        comps, component = connected_components(a,directed=False)
        assert comps == diag['components'] and np.array_equal(component,array(nodes,'component'))
        sizes = np.diff(b.indptr).astype(np.int64)
        pairs = sizes*(sizes-1)//2
        assert np.array_equal(sizes,array(hyper,'entity_count'))
        assert np.array_equal(pairs,array(hyper,'unordered_pair_contribution'))
        assert int(w.sum(dtype=np.int64)) == int(pairs.sum())*2
        assert int((degree==0).sum()) == diag['isolates']
        assert b.nnz == diag['incidence_nnz'] and w.nnz//2 == diag['undirected_edges']
        # Independently intersect patent column indices, rather than another
        # projection multiplication; include strongest edge and random zeros.
        csc = b.tocsc()
        edge_positions = rng.integers(0,w.nnz,size=128)
        edge_positions = np.append(edge_positions, np.argmax(w.data))
        selected_pairs = [(int(np.searchsorted(w.indptr,int(pos),side='right')-1),int(w.indices[pos])) for pos in edge_positions]
        selected_pairs += [(int(i),int(j)) for i,j in rng.integers(0,w.shape[0],size=(64,2)) if i != j]
        for i,j in selected_pairs:
            left = csc.indices[csc.indptr[i]:csc.indptr[i+1]]
            right = csc.indices[csc.indptr[j]:csc.indptr[j+1]]
            ref = len(np.intersect1d(left,right,assume_unique=True))
            observed = int(w[i,j])
            assert observed == ref,(name,i,j,observed,ref)
            edge_rows.append(dict(network=name,i=i,j=j,saved_weight=observed,patent_intersection_weight=ref))
        network_results[name] = dict(nodes=a.shape[0], edges=a.nnz//2, isolates=int((degree==0).sum()), components=comps,
                                     checked_edge_weights=len(selected_pairs), all_saved_dimensions_degrees_weights_components_valid=True)
        del b,w,a,csc,labels,patent_labels,nodes,hyper
        gc.collect()
        print(json.dumps(dict(stage='readback_network_pass',network=name,**network_results[name])),flush=True)
    # All 303,049 subclass incidence rows must match patent-wise deduplication
    # of source-group prefixes; no summing of group projection weights.
    group = sparse.load_npz(ROOT / 'group' / 'incidence_csr.npz')
    subclass = sparse.load_npz(ROOT / 'subclass' / 'incidence_csr.npz')
    mapping = pq.read_table(ROOT / 'group_to_subclass.parquet')
    prefixes = mapping['subclass_id'].to_pylist()
    assert all(re.match(r'^[A-HY]\d\d[A-Z]',s).group() == prefix for s,prefix in zip(mapping['group_id'].to_pylist(),prefixes))
    ids = array(mapping,'subclass_index').astype(np.int32)
    reconstructed = sparse.coo_matrix((np.ones(group.nnz,dtype=np.int32),
                       (np.repeat(np.arange(group.shape[0],dtype=np.int32), np.diff(group.indptr)), ids[group.indices])),
                       shape=subclass.shape).tocsr()
    reconstructed.data.fill(1)
    assert (reconstructed != subclass).nnz == 0
    assert pq.read_table(ROOT/'group'/'patent_labels.parquet').equals(pq.read_table(ROOT/'subclass'/'patent_labels.parquet'))
    del group,subclass,reconstructed,mapping,prefixes,ids
    gc.collect()
    # Direct ordered-neighborhood definitions on stratified actual subclass
    # egos, including every isolate and both highest-degree egos. This oracle
    # does not call the sparse metrics implementation or parent JS expansion.
    a = sparse.load_npz(ROOT / 'subclass' / 'projection_binary_csr.npz')
    metrics = pq.read_table(ROOT/'subclass'/'NODE_LEVEL_METRIC_COMPARISON.parquet')
    n = a.shape[0]
    assert len(metrics) == n and np.array_equal(array(metrics,'entity_index'), np.arange(n))
    degree = np.diff(a.indptr)
    assert np.array_equal(array(metrics,'degree'),degree)
    assert np.all(np.isnan(array(metrics,'Q')[array(metrics,'P')==0]))
    assert np.all(np.isnan(array(metrics,'constraint')[degree==0]))
    g = {i:set(map(int,a.indices[a.indptr[i]:a.indptr[i+1]])) for i in range(n)}
    ordered = np.argsort(degree,kind='stable')
    selected = np.unique(np.concatenate((np.flatnonzero(degree==0),ordered[np.linspace(0,n-1,12,dtype=int)],ordered[-2:])))
    comparisons = []
    for i in selected:
        neighbors = g[int(i)]
        p = exclusive = 0
        pq_score = 0.
        for j,k in combinations(sorted(neighbors),2):
            if k not in g[j]:
                p += 1
                common = len(g[j]&g[k])
                assert common > 0
                pq_score += 1./common
                exclusive += common == 1
        constraint = sum((1./len(neighbors) + sum(1./(len(neighbors)*len(g[q])) for q in neighbors & g[j]))**2 for j in neighbors) if neighbors else np.nan
        reference = dict(P=p,PQ=pq_score,PQ_exclusive=exclusive,Q=pq_score/p if p else np.nan,constraint=constraint)
        for field,value in reference.items():
            observed = float(array(metrics,field)[i])
            assert np.isclose(observed,value,rtol=2e-10,atol=2e-10,equal_nan=True),(int(i),field,observed,value)
            comparisons.append(dict(node=int(i),degree=int(degree[i]),field=field,saved_value=observed,direct_reference=value,
                                    absolute_error=abs(observed-value) if np.isfinite(value) else None))
        print(json.dumps(dict(stage='direct_ego_pass',node=int(i),degree=int(degree[i]))),flush=True)
    pq.write_table(pa.Table.from_pylist(edge_rows), ROOT/'SAVED_EDGE_PARITY.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(comparisons), ROOT/'subclass'/'DIRECT_EGO_PARITY.parquet',compression='zstd')
    result = dict(status='PASS_SAVED_ARTIFACTS',elapsed_seconds=time.monotonic()-START,
                  manifest_files_verified=len(manifest),source_and_parent_hashes_unchanged=True,
                  networks=network_results, all_subclass_incidence_rows_reconstructed=303049,
                  direct_actual_subclass_egos=len(selected),direct_metric_comparisons=len(comparisons),
                  max_direct_reference_error=max(r['absolute_error'] or 0. for r in comparisons),
                  group_metrics='PENDING_NOT_EXECUTED',whole_benchmark_acceptance='NOT_CLAIMED')
    (ROOT/'VERIFICATION_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__ == '__main__':
    main()
