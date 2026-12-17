"""Bounded sparse He16 HAM checkpoint on the 2016 assignee LCC only."""
import csv, gzip, hashlib, json, os, platform, subprocess, sys, time
from collections import Counter
from datetime import datetime,timezone
from itertools import combinations
from pathlib import Path
import networkx as nx
import numpy as np
import pandas as pd
import scipy
from scipy import sparse, stats
from ham_sparse import make_B,objectives,assemble,update,projector_distance,row_scores,EPSILON

OUT=Path(__file__).resolve().parent
REV=OUT.parent
SOURCE=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')
METRIC=REV/'assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet'
PDF=Path(r'C:\Users\user\Downloads\rfp1184-heA.pdf')
REGISTRY=REV/'literature/FORMULA_REGISTRY.json'
SEED=20261203
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(n,v):
    p=OUT/n;assert p.resolve().parent==OUT
    p.write_text(json.dumps(v,indent=2,allow_nan=False),encoding='utf-8')
def dense_B(A):
    # Independent neighbor-loop operator, never calls make_B or sparse update.
    n=len(A);B=np.eye(n)
    for i in range(n):
        neighbors=[j for j in range(n) if A[i,j]!=0]
        if not neighbors:raise ValueError('dense oracle isolate')
        for j in neighbors:B[i,j]-=1/len(neighbors)
    return B
def dense_step(A,F,m):
    B=dense_B(A)
    P=np.array([[sum(B[i,j]*F[j,c] for j in range(len(A))) for c in range(m)] for i in range(len(A))])
    normsq=np.array([sum(x*x for x in row) for row in P])
    q=np.array([1/(2*np.sqrt(x+1e-4)) for x in normsq])
    R=np.zeros((len(A),len(A)))
    for i in range(len(A)):R+=q[i]*np.outer(B[i],B[i])
    vals,U=np.linalg.eigh(R)
    return U[:,:m],vals,R,float(sum(np.sqrt(normsq))),float(sum(np.sqrt(normsq+1e-4)))
def oracle():
    rng=np.random.default_rng(SEED)
    asymmetric=nx.path_graph(16)
    for a,b in combinations(range(16),2):
        if rng.random()<.18:asymmetric.add_edge(a,b)
    graphs={'path12':nx.path_graph(12),'cycle12':nx.cycle_graph(12),'star12':nx.star_graph(11),'asymmetric16':asymmetric}
    records=[]
    for name,G in graphs.items():
        A=nx.to_numpy_array(G,dtype=float)
        assert len(A)<=32
        B=make_B(sparse.csr_matrix(A))
        for m in [2,4,8]:
            F=np.linalg.qr(np.random.default_rng(SEED).normal(size=(len(A),m)),mode='reduced')[0]
            dense,vals,Rdense,j0,s0=dense_step(A,F,m)
            new,diag=update(B,F,m)
            j,s=objectives(B,F)
            q,R=assemble(B,F)
            X=np.random.default_rng(SEED+1).normal(size=(len(A),3))
            action_error=float(np.max(np.abs(R@X-Rdense@X)))
            eig_error=float(np.max(np.abs(np.array(diag['selected_eigenvalues'])-vals[:m])))
            gap=float(vals[m]-vals[m-1]);projector=float(np.linalg.norm(new@new.T-dense@dense.T))
            O=np.linalg.qr(np.random.default_rng(SEED+2).normal(size=(m,m)))[0]
            rotated=F@O
            jr,sr=objectives(B,rotated);qr,Rr=assemble(B,rotated)
            score,rank=row_scores(F);rs,rr=row_scores(rotated)
            rotation_score_error=float(np.max(np.abs(score-rs)))
            assert action_error<1e-9 and eig_error<1e-8
            assert abs(j-j0)<1e-10 and abs(s-s0)<1e-10
            assert abs(jr-j)<1e-10 and abs(sr-s)<1e-10 and np.max(abs(qr-q))<1e-10
            assert rotation_score_error<1e-12 and np.array_equal(rank,rr)
            if gap>1e-7:assert projector<1e-5
            assert diag['orthogonality_error']<1e-8
            assert abs(np.trace(new.T@Rdense@new)-vals[:m].sum())<1e-8
            records.append({'graph':name,'m':m,'n':len(A),'action_error':action_error,'eigenvalue_error':eig_error,'boundary_gap':gap,'projector_error':projector,'projector_comparison':'checked_unique_cutoff' if gap>1e-7 else 'tied_cutoff_nonunique_not_forced','rotation_score_error':rotation_score_error,'rotation_rank_invariant':True,'raw_objective_error':abs(j-j0),'smoothed_objective_error':abs(s-s0),'status':'PASS'})
    # Independent dense/sparse trajectories on one connected asymmetric graph.
    A=nx.to_numpy_array(asymmetric,dtype=float);B=make_B(sparse.csr_matrix(A));trajectories=[]
    for m in [2,4,8]:
        F=np.linalg.qr(np.random.default_rng(SEED).normal(size=(16,m)),mode='reduced')[0];Fd=F.copy()
        for step in range(1,7):
            Fn,diag=update(B,F,m);Dn,e,Rd,j0,s0=dense_step(A,Fd,m)
            j,s=objectives(B,Fn)
            BD=dense_B(A);res=BD@Dn
            densej=float(np.linalg.norm(res,axis=1).sum());denses=float(np.sqrt(np.square(res).sum(axis=1)+1e-4).sum())
            err=float(np.linalg.norm(Fn@Fn.T-Dn@Dn.T))
            assert abs(j-densej)<1e-7 and abs(s-denses)<1e-7
            assert err<1e-5
            trajectories.append({'m':m,'step':step,'raw_objective_error':abs(j-densej),'smoothed_objective_error':abs(s-denses),'projector_error':err})
            F,Fd=Fn,Dn
    save('SYNTHETIC_ORACLE_RECEIPT.json',{'status':'PASS_SMALL_SYNTHETIC_ONLY','oracle_independence':'Explicit neighbor averages, outer-product dense R and numpy.linalg.eigh; no production sparse helper in dense reference','dense_n_cap':32,'single_step_cases':records,'multistep_asymmetric_cases':trajectories,'right_orthogonal_invariants':['raw and smoothed objective','Q weights','node row norms','tolerance-aware average ranks'],'not_established':['global optimum','m-invariance','full-graph coverage','diffusion validity']})
    print('ORACLE_PASS',len(records),len(trajectories),flush=True)

def graph_source():
    reg=json.loads(REGISTRY.read_text(encoding='utf-8-sig'))
    formula=next(x for x in reg['formulas'] if x['formula_id']=='HE16_HAM')
    assert sha(PDF)==formula['source']['sha256']=='8663ecb610da6cf4f0d8eb3fd8bc0de33ce0fb022a668ac24ce4b941986d5275'
    metrics=pd.read_parquet(METRIC,columns=['node_id','degree','strength','affiliation_count','component'])
    assert metrics.node_id.is_unique
    incidence=pd.read_csv(SOURCE,sep='\t',usecols=['patent_id','entity_id'],dtype=str,keep_default_na=False)
    assert incidence.patent_id.ne('').all() and incidence.entity_id.ne('').all()
    G=nx.Graph();aff=Counter();weights=Counter()
    for pid,group in incidence.groupby('patent_id',sort=False):
        nodes=sorted(set(group.entity_id));G.add_nodes_from(nodes)
        for a in nodes:aff[a]+=1
        for a,b in combinations(nodes,2):weights[a,b]+=1
    G.add_edges_from(weights)
    strength=Counter()
    for (a,b),w in weights.items():strength[a]+=w;strength[b]+=w
    assert len(G)==len(metrics)==43414
    for node,deg,st,a,comp in metrics.itertuples(index=False,name=None):
        assert G.degree(node)==deg and strength[node]==st and aff[node]==a
    components=sorted(nx.connected_components(G),key=lambda c:(-len(c),min(c)))
    lcc=components[0];assert len(lcc)==3073
    assert set(metrics.loc[metrics.component.eq(metrics.component.value_counts().idxmax()),'node_id'])==lcc
    ids=sorted(lcc);H=G.subgraph(ids).copy();A=nx.to_scipy_sparse_array(H,nodelist=ids,weight=None,format='csr',dtype=float)
    sparse.save_npz(OUT/'LCC_ADJACENCY.npz',A)
    pd.DataFrame({'node_id':ids}).to_csv(OUT/'LCC_NODE_ORDER.csv',index=False)
    pd.DataFrame({'node_id':sorted(set(G)-lcc)}).to_csv(OUT/'EXCLUDED_NODE_IDS.csv',index=False)
    source_paths=[PDF,REGISTRY,SOURCE,METRIC,REV/'assignee_2016/EXECUTION_RECEIPT.json']
    gate={'checked_utc':now(),'source_formula':formula,'pdf_algorithm_pages_visually_checked':[4,6],'pdf_context_pages_read':[3,4,5,6,7],'epsilon':1e-4,'epsilon_origin':'PDF p4 Eq7 text','domain':'2016 binary undirected co-assignee LCC only','full_graph_nodes':len(G),'full_graph_edges':G.number_of_edges(),'full_graph_components':len(components),'full_graph_isolates':nx.number_of_isolates(G),'lcc_nodes':len(H),'lcc_edges':H.number_of_edges(),'excluded_nodes':len(G)-len(H),'excluded_components':len(components)-1,'parent_degree_strength_affiliation_matches_all_nodes':True,'parent_LCC_membership_match':True,'incidence_rows':len(incidence),'distinct_incidence_pairs':len(incidence.drop_duplicates()),'full_graph_scoring_status':'NOT_RUN_DISCONNECTED_DOMAIN_UNRESOLVED','SHII_status':'NOT_RUN_WRITTEN_FRACTION_VS_TABLE_VALUES_ABOVE_1_UNRESOLVED','sources':{str(p):{'sha256':sha(p),'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in source_paths},'patent_source_release_provenance':'UNVERIFIED'}
    save('HAM_SOURCE_AND_DOMAIN_RECEIPT.json',gate)
    print('LCC_READY',len(H),H.number_of_edges(),flush=True)
    return gate

def write_checkpoint(m,F):
    temp=OUT/f'CHECKPOINT_m{m}.tmp.npz';target=OUT/f'CHECKPOINT_m{m}.npz'
    np.savez_compressed(temp,F=F,m=np.array(m))
    os.replace(temp,target)
def worker(m):
    t0=time.perf_counter();A=sparse.load_npz(OUT/'LCC_ADJACENCY.npz');B=make_B(A)
    F=np.linalg.qr(np.random.default_rng(SEED).normal(size=(A.shape[0],m)),mode='reduced')[0]
    raw,smoothed=objectives(B,F);initialraw,initialsmooth=raw,smoothed
    trace=[];stable=0;status='NONCONVERGED_ITERATION_CAP';last_error=None
    write_checkpoint(m,F)
    try:
        for iteration in range(1,51):
            new,diag=update(B,F,m,SEED)
            newraw,newsm=objectives(B,new)
            relative=abs(newsm-smoothed)/max(1.,abs(smoothed));dist=projector_distance(F,new)
            increased=newsm-smoothed>1e-8*max(1.,smoothed)
            valid=bool(np.isfinite(new).all() and diag['orthogonality_error']<=1e-8 and diag['eigen_residual_relative']<=1e-6 and not increased)
            row={'iteration':iteration,'raw_objective':newraw,'smoothed_objective':newsm,'relative_smoothed_change':relative,'subspace_projector_distance':dist,'raw_objective_delta':newraw-raw,'smoothed_objective_delta':newsm-smoothed,'smoothed_objective_increased':increased,'numeric_valid':valid,'elapsed_seconds':time.perf_counter()-t0,**{k:v for k,v in diag.items() if k!='selected_eigenvalues'},'selected_eigenvalues_json':json.dumps(diag['selected_eigenvalues'])}
            trace.append(row);pd.DataFrame(trace).to_csv(OUT/f'ITERATION_TRACE_m{m}.csv',index=False,float_format='%.17g')
            if not valid:status='NUMERIC_GATE_FAILED';break
            F=new;raw,smoothed=newraw,newsm;write_checkpoint(m,F)
            stable=stable+1 if relative<=1e-7 and dist<=1e-5 else 0
            if stable>=3:status='CONVERGED_SCENARIO_TOLERANCES';break
    except Exception as exc:
        status='SPARSE_SOLVER_OR_RESOURCE_GATE_FAILED';last_error={'type':type(exc).__name__,'message':str(exc)}
    save(f'WORKER_RECEIPT_m{m}.json',{'m':m,'seed':SEED,'epsilon':EPSILON,'status':status,'completed_iterations':len(trace),'initial_raw_objective':initialraw,'initial_smoothed_objective':initialsmooth,'checkpoint_raw_objective':raw,'checkpoint_smoothed_objective':smoothed,'stable_updates':stable,'elapsed_seconds':time.perf_counter()-t0,'error':last_error,'domain':'LCC only','global_optimum_claim':False})

def main():
    freeze=json.loads((OUT/'HAM_PROTOCOL_FREEZE_RECEIPT.json').read_text())
    assert sha(OUT/'HAM_PROTOCOL.md')==freeze['protocol_sha256']
    save('HAM_RUN_RECEIPT.json',{'status':'STARTED','started_utc':now(),'protocol':freeze,'script_sha256':sha(__file__),'sparse_core_sha256':sha(OUT/'ham_sparse.py')})
    gate=graph_source();oracle()
    start=time.perf_counter();statuses=[];ids=pd.read_csv(OUT/'LCC_NODE_ORDER.csv',dtype=str).node_id
    scores=[];topsets=[]
    for m in [2,4,8]:
        remaining=300-(time.perf_counter()-start)
        if remaining<=0:
            statuses.append({'m':m,'status':'NOT_STARTED_SWEEP_WALL_BUDGET'});continue
        env=os.environ.copy();env['OPENBLAS_NUM_THREADS']='1';env['OMP_NUM_THREADS']='1';env['MKL_NUM_THREADS']='1'
        try:
            proc=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--worker',str(m)],capture_output=True,text=True,env=env,timeout=min(90,remaining))
            (OUT/f'WORKER_LOG_m{m}.txt').write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
            status=json.loads((OUT/f'WORKER_RECEIPT_m{m}.json').read_text()) if (OUT/f'WORKER_RECEIPT_m{m}.json').exists() else {'m':m,'status':'WORKER_FAILED_NO_RECEIPT','returncode':proc.returncode}
        except subprocess.TimeoutExpired:
            tracepath=OUT/f'ITERATION_TRACE_m{m}.csv'
            n=len(pd.read_csv(tracepath)) if tracepath.exists() else 0
            status={'m':m,'status':'NONCONVERGED_HARD_WALL_CHECKPOINT','completed_iterations':n,'hard_timeout_seconds':min(90,remaining)}
            save(f'WORKER_RECEIPT_m{m}.json',status)
        statuses.append(status)
        cp=OUT/f'CHECKPOINT_m{m}.npz'
        if cp.exists():
            F=np.load(cp)['F'];v,rank=row_scores(F)
            frame=pd.DataFrame({'node_id':ids,'m':m,'HAM_row_norm':v,'HAM_ascending_rank':rank,'lower_score_more_spanner_like':True,'domain':'LCC_3073_only','run_status':status['status']})
            for fraction in [.01,.05,.10]:
                k=int(np.ceil(len(ids)*fraction));boundary=np.sort(np.round(v,12))[k-1];selected=np.round(v,12)<=boundary
                frame[f'top_{int(fraction*100)}pct_scenario']=selected
                topsets.append({'m':m,'fraction':fraction,'requested_ceil_k':k,'achieved_tie_inclusive_n':int(selected.sum()),'boundary_rounded_score':float(boundary)})
            frame.to_csv(OUT/f'HAM_LCC_SCORES_m{m}.csv',index=False,float_format='%.17g');scores.append(frame)
        print('HAM_M_FINISHED',m,status['status'],status.get('completed_iterations'),flush=True)
    correlations=[];overlaps=[]
    for a,b in combinations(scores,2):
        ma,mb=int(a.m.iloc[0]),int(b.m.iloc[0]);assert a.node_id.equals(b.node_id)
        correlations.append({'m_a':ma,'m_b':mb,'n':len(a),'spearman_row_norm':float(stats.spearmanr(a.HAM_ascending_rank,b.HAM_ascending_rank).statistic),'status_a':a.run_status.iloc[0],'status_b':b.run_status.iloc[0]})
        for pct in [1,5,10]:
            sa=set(a.loc[a[f'top_{pct}pct_scenario'],'node_id']);sb=set(b.loc[b[f'top_{pct}pct_scenario'],'node_id'])
            overlaps.append({'m_a':ma,'m_b':mb,'top_percent':pct,'n_a':len(sa),'n_b':len(sb),'intersection':len(sa&sb),'union':len(sa|sb),'jaccard':len(sa&sb)/len(sa|sb)})
    pd.DataFrame(correlations).to_csv(OUT/'M_SENSITIVITY_RANK_CORRELATIONS.csv',index=False)
    pd.DataFrame(overlaps).to_csv(OUT/'M_SENSITIVITY_TOP_SET_OVERLAP.csv',index=False)
    save('TOP_SET_SCENARIOS.json',topsets)
    unchanged={p:sha(p)==x['sha256'] for p,x in gate['sources'].items()}
    assert all(unchanged.values()) and sha(OUT/'HAM_PROTOCOL.md')==freeze['protocol_sha256']
    convergence=all(s['status']=='CONVERGED_SCENARIO_TOLERANCES' for s in statuses)
    save('HAM_RUN_RECEIPT.json',{'status':'BOUNDED_LCC_OBJECTIVE_RUN_COMPLETE' if convergence else 'BOUNDED_LCC_CHECKPOINT_PARTIAL_NONCONVERGED_OR_FAILED','completed_utc':now(),'protocol':freeze,'m_statuses':statuses,'sweep_elapsed_seconds':time.perf_counter()-start,'source_hashes_unchanged':unchanged,'versions':{'python':platform.python_version(),'numpy':np.__version__,'scipy':scipy.__version__,'pandas':pd.__version__,'networkx':nx.__version__},'script_sha256':sha(__file__),'sparse_core_sha256':sha(OUT/'ham_sparse.py'),'scope':'LCC3073 only, Algorithm1 lines1-8 continuous objective/scoring; line9 K-means and SHII not run','all_node_or_full_F08_or_phaseK_pass':False,'sensitivity_count':len(scores),'output_hashes':{p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name not in ['HAM_RUN_RECEIPT.json','HAM_REPORT.md','HAM_VALIDATION_RECEIPT.json']}})

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--worker':worker(int(sys.argv[2]))
    else:
        try:main()
        except Exception as e:
            save('HAM_FAILURE_RECEIPT.json',{'checked_utc':now(),'status':'FAILED_NOT_PASS','error_type':type(e).__name__,'message':str(e)})
            raise
