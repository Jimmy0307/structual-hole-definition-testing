"""Exact group-node binary metrics with bounded rectangular CSR products.

Writes only cpc/group_metrics and cpc/group/NODE_LEVEL_BINARY_CORE.parquet.
Group Q/PQ/JS are not computed. Checkpoints are bound to input and code hashes.
"""
import argparse
from datetime import datetime, timezone
import gc
import hashlib
import json
import math
from pathlib import Path
import sys
import time
import traceback
import types

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import scipy
from scipy import sparse

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'group_metrics'
SOURCE = ROOT / 'group' / 'projection_binary_csr.npz'
WEIGHTED = ROOT / 'group' / 'projection_weighted_csr.npz'
LABELS = ROOT / 'group' / 'entity_labels.parquet'
PARENT = ROOT.parent / 'metrics_v2.py'
ALGORITHM = 'binary_csr_rectangular_v1'
START = time.monotonic()
sys.dont_write_bytecode = True


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, data):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    temporary.replace(path)


def log(stage, **data):
    print(json.dumps({'stage':stage, 'elapsed_seconds':round(time.monotonic()-START,3), **data}), flush=True)


def input_spec(batch_size):
    return dict(algorithm=ALGORITHM, worker_sha256=sha(Path(__file__)), binary_projection_sha256=sha(SOURCE),
                weighted_projection_sha256=sha(WEIGHTED), entity_labels_sha256=sha(LABELS),
                batch_size=batch_size, nodes=163939, scope='ALL_2016_CPC_GROUP_NODES',
                semantics='binary undirected O=1; Burt sums over existing edges only',
                pending=['Q','PQ','PQ_exclusive','JS1_to_JS7','hierarchy'])


def load():
    a = sparse.load_npz(SOURCE).tocsr()
    assert a.shape == (163939,163939) and a.nnz == 2*8339697
    assert a.dtype == np.int32 and a.has_canonical_format and np.all(a.data == 1)
    degree = np.diff(a.indptr).astype(np.int64)
    labels = pq.read_table(LABELS)['entity_id'].to_pylist()
    assert len(labels) == a.shape[0]
    log('loaded', nodes=a.shape[0], edges=a.nnz//2, max_degree=int(degree.max()))
    return a, degree, labels


def normalized_adjacency(a, degree):
    normalized = a.astype(np.float64)
    inverse = np.divide(1.,degree,out=np.zeros(len(degree)),where=degree>0)
    normalized.data *= np.repeat(inverse, np.diff(a.indptr))
    return normalized


def calculate(a, normalized, degree, start, stop):
    """No global A^2 or global A D^-1 A is formed.

    For each rectangular block R=A[start:stop], T=(R@A) masked by R.
    Twice the closed alter pairs is sum_j T_ij. For B=R@(D^-1 A),
    C_i=(k_i + 2*sum_existing B_ij + sum_existing B_ij^2)/k_i^2.
    The k_i term includes direct edges with B_ij=0 as well.
    """
    started = time.monotonic()
    rows = a[start:stop]
    product = rows @ a
    triangle_product_nnz = product.nnz
    masked = product.multiply(rows)
    twice = np.asarray(masked.sum(axis=1,dtype=np.int64)).ravel()
    assert np.all(twice % 2 == 0), 'Odd triangle count'
    del product, masked
    product = rows.astype(np.float64) @ normalized
    weighted_product_nnz = product.nnz
    masked = product.multiply(rows).tocsr()
    indirect = np.asarray(masked.sum(axis=1)).ravel()
    masked.data **= 2
    squared = np.asarray(masked.sum(axis=1)).ravel()
    del product, masked
    k = degree[start:stop]
    triangles = twice//2
    pairs = k*(k-1)//2
    open_pairs = pairs-triangles
    constraint = np.divide(k+2*indirect+squared, k.astype(float)**2,
                           out=np.full(len(k),np.nan),where=k>0)
    effective = k.astype(float)-np.divide(twice,k,out=np.full(len(k),np.nan),where=k>0)
    efficiency = np.divide(effective,k,out=np.full(len(k),np.nan),where=k>0)
    closed = np.divide(triangles,pairs,out=np.full(len(k),np.nan),where=pairs>0)
    opened = np.divide(open_pairs,pairs,out=np.full(len(k),np.nan),where=pairs>0)
    assert np.all(open_pairs >= 0) and np.all(triangles <= pairs)
    assert np.allclose((effective*k-k-2*open_pairs)[k>0],0,rtol=0,atol=3e-8)
    assert np.allclose((closed+opened)[pairs>0],1,rtol=0,atol=1e-14)
    assert np.all(constraint[k>0] > 0)
    data = dict(entity_index=np.arange(start,stop,dtype=np.int32),degree=k,
                alter_pairs=pairs,closed_alter_pairs=triangles,P=open_pairs,
                closure=closed,open_closure=opened,effective_size=effective,
                efficiency=efficiency,constraint=constraint,
                constraint_valid=k>0,closure_valid=pairs>0)
    return data, dict(start=start,stop=stop,rows=stop-start,compute_seconds=time.monotonic()-started,
                      triangle_rectangular_product_nnz=triangle_product_nnz,
                      weighted_rectangular_product_nnz=weighted_product_nnz,max_degree=int(k.max()),
                      rectangular_shape=[stop-start,a.shape[0]])


def check_frame(frame,degree,start,stop):
    assert len(frame) == stop-start
    assert np.array_equal(frame['entity_index'].to_numpy(),np.arange(start,stop))
    assert np.array_equal(frame['degree'].to_numpy(),degree[start:stop])
    expected=['entity_index','degree','alter_pairs','closed_alter_pairs','P','closure','open_closure',
              'effective_size','efficiency','constraint','constraint_valid','closure_valid']
    assert frame.column_names == expected


def parity(a,degree,labels):
    # Load a precise parent source snapshot without altering the shared parent.
    text = PARENT.read_bytes()
    parent_sha = hashlib.sha256(text).hexdigest()
    snapshot = OUT / f'parent_reference_{parent_sha[:16]}.py.txt'
    if not snapshot.exists():
        snapshot.write_bytes(text)
    reference = types.ModuleType('readonly_cpc_parent_reference')
    exec(compile(text,str(PARENT),'exec'),reference.__dict__)
    selected=[]
    # Deterministic source-order sampling within degree strata; never build
    # the group graph as Python sets. A local two-hop reference supplies all
    # adjacency sets accessed by score(), with global degrees intact.
    for low,high in ((0,0),(1,1),(2,2),(3,4),(5,8),(9,12),(13,16)):
        choices=np.flatnonzero((degree>=low)&(degree<=high))
        if len(choices):
            selected.extend(map(int,choices[np.linspace(0,len(choices)-1,min(8,len(choices)),dtype=int)]))
    unique = sorted(set(selected))
    rows=[]
    for i in unique:
        first=a.indices[a.indptr[i]:a.indptr[i+1]]
        nodes=set(map(int,first)); nodes.add(i)
        for j in first:
            nodes.update(map(int,a.indices[a.indptr[j]:a.indptr[j+1]]))
        g={j:set(map(int,a.indices[a.indptr[j]:a.indptr[j+1]])) for j in nodes}
        truth=reference.score(g,i)
        block_start=i//32*32
        path=OUT/'batches'/f'batch_{block_start:06d}_{min(block_start+32,len(degree)):06d}.parquet'
        # Find by metadata ranges for batch sizes other than the default 32.
        if not path.exists():
            size=json.loads((OUT/'RUN_SPEC.json').read_text())['batch_size']
            block_start=i//size*size
            path=OUT/'batches'/f'batch_{block_start:06d}_{min(block_start+size,len(degree)):06d}.parquet'
        observed=pq.read_table(path).slice(i-block_start,1).to_pylist()[0]
        for field in ('degree','P','closure','effective_size','efficiency','constraint'):
            actual=observed[field]
            target=truth[field]
            if target is None:
                assert actual is None or np.isnan(actual),(i,field,actual,target)
                error=0.
            else:
                error=abs(actual-target)
                assert np.isclose(actual,target,rtol=2e-11,atol=2e-11),(i,field,actual,target)
            rows.append(dict(entity_index=i,entity_id=labels[i],degree=int(degree[i]),field=field,
                             calculated=actual,reference=target,absolute_error=error))
        del g
    pq.write_table(pa.Table.from_pylist(rows),OUT/'PARENT_PARITY.parquet',compression='zstd')
    receipt=dict(status='PASS',reference=str(PARENT),reference_sha256=parent_sha,
                 reference_snapshot=snapshot.name,checked_group_nodes=len(unique),field_comparisons=len(rows),
                 degree_strata=[0,1,2,[3,4],[5,8],[9,12],[13,16]],
                 max_absolute_error=max(r['absolute_error'] for r in rows),rtol=2e-11,atol=2e-11,
                 local_reference='exact two-hop adjacency only; all queried sets retain full global degrees',
                 source_fidelity='BINARY_UNDIRECTED_O_EQUALS_1_RESTRICTED; ORIGINAL_PAPER_FIDELITY_NOT_CLAIMED')
    save_json(OUT/'PARENT_PARITY_RECEIPT.json',receipt)
    return receipt


def profile(args):
    a,degree,labels=load()
    normalized=normalized_adjacency(a,degree)
    # One contiguous block containing the maximum-degree ego is deliberately
    # used as the first measured batch, rather than claiming a memory blocker.
    start=int(np.argmax(degree))//args.batch_size*args.batch_size
    stop=min(start+args.batch_size,len(degree))
    _,stats=calculate(a,normalized,degree,start,stop)
    result=dict(status='PASS_PROFILE',created_utc=stamp(),**stats,
                algorithm=ALGORITHM,source_sha256=sha(SOURCE),
                note='one contiguous batch containing maximum-degree ego; not a whole-run runtime guarantee')
    save_json(OUT/'PROFILE_RECEIPT.json',result)
    log('profile_complete',**result)


def run(args):
    assert (OUT/'PROFILE_RECEIPT.json').is_file(), 'Profile must run first'
    assert json.loads((OUT/'PROFILE_RESOURCE_RECEIPT.json').read_text())['status']=='PASS'
    spec=input_spec(args.batch_size)
    spec_path=OUT/'RUN_SPEC.json'
    if spec_path.exists():
        assert json.loads(spec_path.read_text())==spec,'Checkpoint spec differs from code/input/batch size'
    else:
        save_json(spec_path,spec)
    batches=OUT/'batches'; batches.mkdir(exist_ok=True)
    a,degree,labels=load()
    normalized=normalized_adjacency(a,degree)
    n=len(degree)
    resumed=completed=0
    timing_path=OUT/'batch_timings.jsonl'
    last=time.monotonic()
    save_json(OUT/'STATUS.json',dict(group_core='RUNNING',nodes=n,completed_nodes=0,Q_PQ_JS='PENDING_NOT_EXECUTED'))
    with timing_path.open('a',encoding='utf-8') as timings:
        for start in range(0,n,args.batch_size):
            stop=min(start+args.batch_size,n)
            path=batches/f'batch_{start:06d}_{stop:06d}.parquet'
            if path.exists():
                frame=pq.read_table(path)
                check_frame(frame,degree,start,stop)
                resumed+=len(frame)
            else:
                data,stats=calculate(a,normalized,degree,start,stop)
                frame=pa.table(data)
                check_frame(frame,degree,start,stop)
                temporary=path.with_suffix('.parquet.tmp')
                pq.write_table(frame,temporary,compression='zstd')
                temporary.replace(path)
                stats['parquet_sha256']=sha(path)
                timings.write(json.dumps(stats)+'\n');timings.flush()
            completed=stop
            if time.monotonic()-last>=20 or stop==n:
                status=dict(group_core='RUNNING',nodes=n,completed_nodes=completed,resumed_nodes=resumed,
                            completed_batches=math.ceil(completed/args.batch_size),Q_PQ_JS='PENDING_NOT_EXECUTED')
                save_json(OUT/'STATUS.json',status)
                log('checkpoint',**status)
                last=time.monotonic()
    del normalized
    gc.collect()
    reference=parity(a,degree,labels)
    frames=[pq.read_table(batches/f'batch_{start:06d}_{min(start+args.batch_size,n):06d}.parquet')
            for start in range(0,n,args.batch_size)]
    merged=pa.concat_tables(frames)
    merged=merged.add_column(1,'entity_id',pa.array(labels))
    temporary=ROOT/'group'/'NODE_LEVEL_BINARY_CORE.parquet.tmp'
    pq.write_table(merged,temporary,compression='zstd')
    temporary.replace(ROOT/'group'/'NODE_LEVEL_BINARY_CORE.parquet')
    assert input_spec(args.batch_size)==spec,'Projection, labels, or worker changed during run'
    result=dict(status='PASS_ALL_GROUP_NODES_BINARY_CORE',created_utc=stamp(),nodes=n,edges=a.nnz//2,
                checkpoint_batches=math.ceil(n/args.batch_size),batch_size=args.batch_size,
                resumed_nodes=resumed,computed_nodes=n-resumed,elapsed_seconds=time.monotonic()-START,
                isolates=int((degree==0).sum()),degree_ge2=int((degree>=2).sum()),
                completed_metrics=['degree','closed_alter_pairs','P','closure','open_closure','effective_size','efficiency','constraint'],
                Q_PQ_JS='PENDING_NOT_EXECUTED',parity=reference['status'],run_spec=spec,
                combined_output='group/NODE_LEVEL_BINARY_CORE.parquet',
                validity='P=0 for isolates; constraint/ES/efficiency NaN for isolates; closure/open_closure NaN for degree<2',
                resource_receipt='RUN_RESOURCE_RECEIPT.json (written by monitor after worker exit)',
                limitations=['binary undirected O=1 only','2016 supplied CPC group incidence scope only',
                             'original paper source fidelity not established','Q/PQ/JS and hierarchy not computed'])
    save_json(OUT/'EXECUTION_RECEIPT.json',result)
    save_json(OUT/'STATUS.json',dict(group_core=result['status'],nodes=n,completed_nodes=n,Q_PQ_JS='PENDING_NOT_EXECUTED'))
    log('complete',**result)


def verify(args):
    receipt=json.loads((OUT/'EXECUTION_RECEIPT.json').read_text())
    resources=json.loads((OUT/'RUN_RESOURCE_RECEIPT.json').read_text())
    assert receipt['status']=='PASS_ALL_GROUP_NODES_BINARY_CORE' and resources['status']=='PASS'
    assert input_spec(receipt['batch_size'])==receipt['run_spec']
    a,degree,labels=load()
    frame=pq.read_table(ROOT/'group'/'NODE_LEVEL_BINARY_CORE.parquet')
    assert len(frame)==len(degree)
    assert frame['entity_id'].to_pylist()==labels
    assert np.array_equal(frame['entity_index'].to_numpy(),np.arange(len(degree)))
    assert np.array_equal(frame['degree'].to_numpy(),degree)
    values={key:frame[key].to_numpy() for key in frame.column_names if key!='entity_id'}
    pairs=degree*(degree-1)//2
    assert np.array_equal(values['P']+values['closed_alter_pairs'],pairs)
    mask=degree>0
    identity=values['effective_size']*degree-degree-2*values['P']
    assert np.allclose(identity[mask],0,rtol=0,atol=3e-8)
    assert np.allclose(values['efficiency'][mask],values['effective_size'][mask]/degree[mask],rtol=1e-14)
    assert np.allclose((values['closure']+values['open_closure'])[degree>1],1,rtol=0,atol=1e-14)
    for key in ('effective_size','efficiency','constraint'):
        assert np.all(np.isnan(values[key][~mask]))
        assert np.all(np.isfinite(values[key][mask]))
    assert np.all((values['constraint'][mask]>=1./degree[mask]-1e-13))
    assert np.all((values['closure'][degree>1]>=0)&(values['closure'][degree>1]<=1))
    # Independent intersections for actual egos spanning all degrees, including
    # both largest hubs; only per-ego row unions, never a global set graph.
    ordered=np.argsort(degree,kind='stable')
    selected=np.unique(np.concatenate((ordered[np.linspace(0,len(degree)-1,32,dtype=int)],ordered[-2:])))
    comparisons=[]
    for i in selected:
        neighbors=a.indices[a.indptr[i]:a.indptr[i+1]]
        twice=0; accum=0.
        for j in neighbors:
            others=a.indices[a.indptr[j]:a.indptr[j+1]]
            common=np.intersect1d(neighbors,others,assume_unique=True)
            twice+=len(common)
            accum+=(1.+np.sum(1./degree[common]))**2
        assert twice%2==0
        refs=dict(closed_alter_pairs=twice//2,P=int(pairs[i]-twice//2),
                  constraint=accum/(len(neighbors)**2) if len(neighbors) else np.nan)
        for key,target in refs.items():
            actual=values[key][i]
            assert np.isclose(actual,target,atol=2e-11,rtol=2e-11,equal_nan=True),(int(i),key,float(actual),target)
            comparisons.append(dict(entity_index=int(i),degree=int(degree[i]),field=key,
                                    calculated=float(actual),reference=float(target),
                                    absolute_error=float(abs(actual-target)) if np.isfinite(target) else 0.))
        log('direct_ego_pass',entity_index=int(i),degree=int(degree[i]))
    pq.write_table(pa.Table.from_pylist(comparisons),OUT/'DIRECT_EGO_PARITY.parquet',compression='zstd')
    # Verify every atomic checkpoint against its recorded hash and merged rows.
    timings=[json.loads(line) for line in (OUT/'batch_timings.jsonl').read_text().splitlines()]
    hashes={r['start']:r for r in timings}
    size=receipt['batch_size']
    for start in range(0,len(degree),size):
        stop=min(start+size,len(degree))
        path=OUT/'batches'/f'batch_{start:06d}_{stop:06d}.parquet'
        assert sha(path)==hashes[start]['parquet_sha256']
        saved=pq.read_table(path)
        check_frame(saved,degree,start,stop)
        merged=frame.slice(start,stop-start).drop(['entity_id'])
        for key in saved.column_names:
            x=saved[key].to_numpy(); y=merged[key].to_numpy()
            assert np.array_equal(x,y,equal_nan=True),(start,key)
    result=dict(status='PASS_ALL_GROUP_SAVED_METRICS',nodes=len(degree),
                source_scope='ALL_163939_CPC_GROUP_NODES',checkpoint_batches_verified=receipt['checkpoint_batches'],
                all_node_degree_P_ES_efficiency_closure_identities='PASS',
                max_ES_P_identity_error=float(np.max(np.abs(identity[mask]))),
                direct_actual_egos=len(selected),direct_field_comparisons=len(comparisons),
                max_direct_reference_error=max(r['absolute_error'] for r in comparisons),
                isolate_count=int((~mask).sum()),source_and_projection_hashes_preserved=True,
                Q_PQ_JS='PENDING_NOT_EXECUTED',elapsed_seconds=time.monotonic()-START)
    save_json(OUT/'VERIFICATION_RECEIPT.json',result)
    log('verify_complete',**result)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--phase',choices=['profile','run','verify'],required=True)
    parser.add_argument('--batch-size',type=int,choices=[16,32],default=32)
    args=parser.parse_args()
    OUT.mkdir(exist_ok=True)
    try:
        {'profile':profile,'run':run,'verify':verify}[args.phase](args)
    except BaseException as exc:
        save_json(OUT/f'FAILURE_{args.phase}_{time.time_ns()}.json',dict(phase=args.phase,error=repr(exc),traceback=traceback.format_exc()))
        raise


if __name__=='__main__':
    main()
