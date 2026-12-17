"""Exact full CPC P/Q/PQ using sparse rectangular endpoint blocks.

R_ab = 1/(A^2)_ab on nonadjacent distinct endpoints. Then
PQ_i = .5 * sum_a A_ai (R A)_ai. No dense N x N matrix is formed.
"""
import hashlib,json,sys,time
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import sparse
import networkx as nx
from metrics_v2 import score
BASE=Path(__file__).parent;OUT=BASE/'cpc_pair_quality';BATCH=16

def contribution(A,rows):
    Ar=A[rows];C=(Ar@A).tocsr()
    C=C-C.multiply(Ar)
    ridx=np.repeat(np.arange(len(rows)),np.diff(C.indptr))
    C.data[C.indices==np.asarray(rows)[ridx]]=0;C.eliminate_zeros()
    R=C.astype(np.float64);R.data=1/R.data
    part=np.asarray(Ar.multiply(R@A).sum(axis=0)).ravel()/2
    E=C.astype(np.float64);E.data=(E.data==1).astype(float);E.eliminate_zeros()
    exclusive=np.asarray(Ar.multiply(E@A).sum(axis=0)).ravel()/2
    return part,exclusive

def oracle():
    mx=0.
    for seed in range(30):
        G=nx.gnp_random_graph(8,.1+.02*seed,seed=seed)
        A=sparse.csr_matrix(nx.to_scipy_sparse_array(G,nodelist=list(range(8)),dtype=np.int32))
        pq=np.zeros(8);ex=np.zeros(8)
        for start in range(0,8,3):
            p,e=contribution(A,np.arange(start,min(start+3,8)));pq+=p;ex+=e
        g={i:set(G[i]) for i in G}
        for i in range(8):
            ref=score(g,i);mx=max(mx,abs(pq[i]-ref['PQ']))
            assert abs(pq[i]-ref['PQ'])<1e-10 and ex[i]==ref['PQ_exclusive']
    return dict(status='PASS',independent_graphs=30,egos=240,max_error=mx)

def main():
    OUT.mkdir(exist_ok=True);start=time.time();tests=oracle()
    src=BASE/'cpc'/'group'/'projection_binary_csr.npz';A=sparse.load_npz(src).astype(np.int32).tocsr();n=A.shape[0]
    spec=dict(source_sha256=hashlib.file_digest(src.open('rb'),'sha256').hexdigest(),batch=BATCH,nodes=n,algorithm='rectangular_endpoint_share_v1')
    if '--profile' in sys.argv:
        rows=np.argsort(-np.diff(A.indptr))[:BATCH];t0=time.time();p,e=contribution(A,rows)
        r=dict(status='PROFILE_PASS',seconds=time.time()-t0,rows=len(rows),max_degree=int(np.diff(A.indptr).max()),oracle=tests,spec=spec)
        (OUT/'PROFILE_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r));return
    specfile=OUT/'RUN_SPEC.json'
    if specfile.exists():assert json.loads(specfile.read_text())==spec
    else:specfile.write_text(json.dumps(spec,indent=2))
    checkpoints=sorted(OUT.glob('checkpoint_*.npz'));pq=np.zeros(n);ex=np.zeros(n);resume=0
    if checkpoints:
        cp=np.load(checkpoints[-1]);pq=cp['pq'];ex=cp['ex'];resume=int(cp['next_row'])
    worker=contribution
    implementation='full_rectangular_product_v1'
    if '--gather' in sys.argv:
        from cpc_quality_profile_v2 import gathered
        worker=gathered
        implementation='masked_output_gather_v2'
    peak=0
    import psutil
    for a in range(resume,n,BATCH):
        p,e=worker(A,np.arange(a,min(a+BATCH,n)));pq+=p;ex+=e
        rss=psutil.Process().memory_info().rss;peak=max(peak,rss)
        if rss>2_500_000_000:raise MemoryError('CPC pair-quality RSS exceeded recorded2.5GBguard; resume from last checkpoint')
        if (a//BATCH+1)%100==0 or a+BATCH>=n:
            nextrow=min(a+BATCH,n)
            np.savez_compressed(OUT/f'checkpoint_{nextrow:09d}.npz',pq=pq,ex=ex,next_row=nextrow)
            progress=dict(rows_completed=nextrow,nodes=n,elapsed_seconds=time.time()-start,peak_rss_bytes=peak)
            (OUT/'CHECKPOINT.json').write_text(json.dumps(progress,indent=2));print(json.dumps(progress),flush=True)
    core=pd.read_parquet(BASE/'cpc'/'group'/'NODE_LEVEL_BINARY_CORE.parquet')
    labels=pd.read_parquet(BASE/'cpc'/'group'/'entity_labels.parquet')
    assert np.array_equal(core.entity_index.to_numpy(),np.arange(n))
    assert np.array_equal(labels.entity_index.to_numpy(),np.arange(n))
    assert np.array_equal(core.entity_id.to_numpy(),labels.entity_id.to_numpy())
    P=core['P'].to_numpy();valid=P>0
    assert (pq<=P+1e-6).all() and (pq>=-1e-6).all()
    assert np.allclose(ex,np.round(ex),atol=1e-8)
    df=labels.copy();df['P']=P;df['PQ']=pq;df['Q']=np.divide(pq,P,out=np.full(n,np.nan),where=valid);df['PQ_exclusive']=np.round(ex).astype('int64')
    df.to_parquet(OUT/'CPC_GROUP_P_Q_PQ.parquet',index=False)
    r=dict(status='PASS_FULL_CPC_GROUP_PAIR_OPPORTUNITY_EXCLUSIVITY',nodes=n,P_positive=int(valid.sum()),oracle=tests,
           elapsed_seconds=time.time()-start,resumed_rows=resume,peak_rss_bytes=peak,source=spec,implementation=implementation,
           note='binary undirected global common neighbors; exact endpoint blocks; JS/longerbypass not computed')
    (OUT/'PAIR_QUALITY_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
if __name__=='__main__':main()
