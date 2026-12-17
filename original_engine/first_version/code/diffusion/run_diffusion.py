"""F07 execution, writes ONLY this diffusion directory."""
import csv
import gzip
import hashlib
from itertools import combinations
import json
from pathlib import Path
import platform
import time
import traceback

import networkx as nx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import scipy
from scipy import sparse,stats
from scipy.sparse.csgraph import connected_components

from his_core import solve,ranks,reference_step,reference_score,maxd_greedy,maxd_partition_objective

ROOT=Path(__file__).resolve().parent
REVISION=ROOT.parent
INCIDENCE=Path('C:/NTUST_PAPER/data/structural_hole_measurement_benchmark_20261202/pilot_2016/assignee_incidence_2016.tsv.gz')
PDF=Path('C:/Users/user/Downloads/2488388.2488461.pdf')
REGISTRY=REVISION/'literature'/'FORMULA_REGISTRY.json'
BASELINE=REVISION/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet'
START=time.perf_counter()


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def write_json(path,data):
    temporary=path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    temporary.replace(path)


def table(path,data):
    frame=pa.Table.from_pylist(data) if isinstance(data,list) else pa.table(data)
    pq.write_table(frame,path,compression='zstd')


def log(stage,**values):
    print(json.dumps({'stage':stage,'elapsed_seconds':round(time.perf_counter()-START,3),**values}),flush=True)


def fingerprint():
    return {str(p):sha(p) for p in (INCIDENCE,PDF,REGISTRY,BASELINE,ROOT/'his_core.py',Path(__file__))}


def network():
    out=ROOT/'network';out.mkdir(exist_ok=True)
    patents={};entities={};row=[];col=[]
    with gzip.open(INCIDENCE,'rt',encoding='utf-8',newline='') as f:
        for item in csv.DictReader(f,delimiter='\t'):
            assert item['year']=='2016'
            p=item['patent_id'];e=item['entity_id']
            if p not in patents:patents[p]=len(patents)
            if e not in entities:entities[e]=len(entities)
            row.append(patents[p]);col.append(entities[e])
    assert len(row)==297978 and len(entities)==43414
    b=sparse.csr_matrix((np.ones(len(row),dtype=np.int32),(np.array(row,dtype=np.int32),np.array(col,dtype=np.int32))),shape=(len(patents),len(entities)))
    duplicates=len(row)-b.nnz;b.data.fill(1)
    w=(b.T@b).tocsr();w.setdiag(0);w.eliminate_zeros();w.sort_indices()
    assert w.nnz//2==7135 and int(w.sum(dtype=np.int64))//2==13868
    a=w.copy();a.data.fill(1)
    count,component=connected_components(a,directed=False)
    sizes=np.bincount(component);largest=int(np.argmax(sizes));indices=np.flatnonzero(component==largest)
    assert len(indices)==3073
    labels=list(entities)
    baseline=pq.read_table(BASELINE,columns=['node_id','degree','component'])
    old=dict(zip(baseline['node_id'].to_pylist(),baseline['degree'].to_pylist()))
    degree=np.diff(a.indptr)
    assert len(old)==len(labels) and all(old[label]==int(degree[i]) for i,label in enumerate(labels))
    lcc=a[indices][:,indices].tocsr()
    sparse.save_npz(out/'assignee_full_binary_csr.npz',a)
    sparse.save_npz(out/'assignee_lcc3073_binary_csr.npz',lcc)
    sparse.save_npz(out/'assignee_lcc3073_weighted_csr.npz',w[indices][:,indices])
    lcc_labels=[labels[i] for i in indices]
    table(out/'FULL_NODE_LABELS.parquet',dict(source_index=np.arange(len(labels),dtype=np.int32),node_id=labels,degree=degree,component=component))
    table(out/'LCC_NODE_LABELS.parquet',dict(entity_index=np.arange(len(indices),dtype=np.int32),source_index=indices.astype(np.int32),node_id=lcc_labels,degree=np.diff(lcc.indptr)))
    diag=dict(full_nodes=len(labels),full_edges=a.nnz//2,source_incidence_rows=len(row),distinct_incidence=b.nnz,
              duplicate_incidence_rows=duplicates,source_patents=len(patents),full_components=count,
              lcc_nodes=lcc.shape[0],lcc_edges=lcc.nnz//2,baseline_all_node_degree_parity=True,
              selection='largest connected component, first-source node order; all other components excluded from F07 scoring',
              graph_semantics='binary undirected assignee joint-patent ownership proxy; not the original paper inventor graph')
    write_json(out/'NETWORK_RECEIPT.json',diag)
    log('network_ready',**diag)
    return lcc,lcc_labels,diag


def pagerank(a):
    start=time.perf_counter();n=a.shape[0];degree=np.diff(a.indptr)
    inverse=np.divide(1.,degree,out=np.zeros(n),where=degree>0)
    transition=a.astype(float).multiply(inverse[:,None]).tocsr()
    r=np.full(n,1./n);damping=.85;tolerance=1e-13
    for iteration in range(1,10001):
        nxt=(1-damping)/n+damping*(transition.T@r+float(r[degree==0].sum())/n)
        delta=float(np.max(np.abs(nxt-r)));r=nxt
        if delta<=tolerance:break
    else:raise RuntimeError('PageRank convergence failure')
    assert np.isclose(r.sum(),1.,atol=1e-12)
    graph=nx.from_scipy_sparse_array(a)
    reference=nx.pagerank(graph,alpha=damping,tol=1e-15,max_iter=10000,weight=None)
    error=max(abs(r[i]-reference[i]) for i in range(n))
    assert error<1e-11
    receipt=dict(algorithm='PageRank',source_choice='Sec.3.1 Eq.4 permits PageRank or HITS',
                 analyst_parameters=dict(damping=damping,uniform_teleportation=True,probability_sum_one=True,tolerance_inf=tolerance),
                 iterations=iteration,last_increment=delta,networkx_parity_max_error=error,seconds=time.perf_counter()-start)
    write_json(ROOT/'AUTHORITY_RECEIPT.json',receipt)
    return r


def adjusted_rand(first,second):
    _,x=np.unique(first,return_inverse=True);_,y=np.unique(second,return_inverse=True)
    contingency=np.bincount(x*(y.max()+1)+y,minlength=(x.max()+1)*(y.max()+1)).reshape(x.max()+1,y.max()+1)
    choose=lambda z:np.sum(z*(z-1)/2.)
    n=len(x);total=n*(n-1)/2;index=choose(contingency)
    left=choose(contingency.sum(axis=1));right=choose(contingency.sum(axis=0));expected=left*right/total
    denominator=(left+right)/2-expected
    return float((index-expected)/denominator) if denominator else 1.


def actual_reference(a,membership,authority,final_importance,final_score):
    # Full actual LCC graph, three deterministic nonempty supercommunities.
    # Both algorithms start afresh: no production fixed point is used as oracle.
    importance=np.where(membership,authority[:,None],0.)
    begin=time.perf_counter()
    for iteration in range(1,1001):
        nxt=reference_step(a,importance,np.full(3,.3))
        delta=float(np.max(nxt-importance));importance=nxt
        if delta<=1e-12:break
    else:raise RuntimeError('Actual-graph literal reference convergence failure')
    score=reference_score(importance)
    error=float(np.max(np.abs(importance-final_importance)))
    score_error=float(np.max(np.abs(score-final_score)))
    assert error<2e-12 and score_error<2e-12
    result=dict(status='PASS',nodes=a.shape[0],communities=3,reference='literal all-subset neighbor recurrence on complete actual LCC',
                partition='canonical primary partition community_id modulo 3; analyst oracle-only coarsening',
                iterations=iteration,reference_seconds=time.perf_counter()-begin,max_importance_error=error,max_score_error=score_error)
    write_json(ROOT/'ACTUAL_LCC_REFERENCE_RECEIPT.json',result)
    return result


def scenario(a,labels,authority,resolution,seed,inputs):
    name=f'louvain_r{resolution:g}_s{seed}'
    out=ROOT/'scenarios'/name;out.mkdir(parents=True,exist_ok=True)
    graph=nx.from_scipy_sparse_array(a)
    partition_start=time.perf_counter()
    communities=nx.community.louvain_communities(graph,weight=None,resolution=resolution,seed=seed)
    communities=sorted((sorted(c) for c in communities),key=lambda c:c[0])
    partition=np.full(len(labels),-1,dtype=np.int32)
    for i,community in enumerate(communities):partition[community]=i
    assert np.all(partition>=0) and sum(map(len,communities))==len(labels) and len(communities)>=2
    membership=np.arange(len(communities))[None,:]==partition[:,None]
    partition_seconds=time.perf_counter()-partition_start
    partition_hash=hashlib.sha256(partition.tobytes()).hexdigest()
    spec=dict(name=name,inputs=inputs,partition_hash=partition_hash,resolution=resolution,seed=seed,
              alpha=.3,beta='0.5 - 0.5**|S|, all |S|>=2',tolerance=1e-12,max_iterations=10000)
    if (out/'SCENARIO_RECEIPT.json').exists():
        receipt=json.loads((out/'SCENARIO_RECEIPT.json').read_text())
        assert receipt['spec']==spec
        stored=np.load(out/'HIS_STATE.npz')
        log('scenario_reused',name=name)
        return name,partition,stored['score'],receipt
    table(out/'PARTITION.parquet',dict(entity_index=np.arange(len(labels),dtype=np.int32),node_id=labels,community=partition))
    importance,score,best_size,history,convergence,_=solve(a,membership,authority)
    average,forced,ranking_seconds=ranks(score,labels)
    np.savez_compressed(out/'HIS_STATE.npz',importance=importance,score=score,authority=authority,partition=partition)
    table(out/'ITERATIONS.parquet',history)
    table(out/'HIS_RANKING.parquet',dict(entity_index=np.arange(len(labels),dtype=np.int32),node_id=labels,
          degree=np.diff(a.indptr),community=partition,pagerank=authority,HIS_score=score,
          average_rank=average,forced_position=forced,maximizing_subset_size=best_size))
    top=[]
    for fraction in (.01,.05,.10):
        k=int(np.ceil(fraction*len(labels)));cutoff=float(np.sort(score)[-k]);selected=score>=cutoff
        top.append(dict(fraction=fraction,requested_k=k,tie_inclusive_achieved=int(selected.sum()),cutoff=cutoff,
                        exact_k_rule='HIS descending, node_id lexicographic within ties',
                        disclaimer='FORCED_TOP_K_ORDERING_NOT_A_VALIDATED_SPANNER_CLASSIFICATION'))
    table(out/'TOP_K.parquet',top)
    upper=sparse.triu(a,k=1,format='coo');edges=np.column_stack((upper.row,upper.col)).astype(np.int32)
    singleton,greedy,maxd_receipt=maxd_greedy(edges,partition,labels)
    singleton_rank,singleton_position,singleton_rank_seconds=ranks(singleton,labels)
    table(out/'MAXD_EQ7_SINGLETON_RANKING.parquet',dict(entity_index=np.arange(len(labels),dtype=np.int32),node_id=labels,
          singleton_cut_decrease=singleton,average_rank=singleton_rank,forced_position=singleton_position))
    table(out/'MAXD_ANALYST_GREEDY_SEQUENCE.parquet',greedy)
    for k in (1,int(np.ceil(.01*len(labels))),int(np.ceil(.05*len(labels))),int(np.ceil(.10*len(labels))),len(labels)):
        selected=[r['entity_index'] for r in greedy[:k]]
        before,after,gain=maxd_partition_objective(edges,partition,selected)
        assert before==maxd_receipt['base_min_cut'] and after==greedy[k-1]['remaining_cut'] and gain==greedy[k-1]['cumulative_cut_decrease']
    receipt=dict(status='PASS_HIS_AND_RESTRICTED_MAXD_EQ7',spec=spec,nodes=len(labels),edges=a.nnz//2,
          community_count=len(communities),community_sizes=list(map(len,communities)),partition_seconds=partition_seconds,
          modularity=float(nx.community.modularity(graph,[set(c) for c in communities],weight=None,resolution=resolution)),
          partition_origin='ANALYST_LOUVAIN_INPUT_SENSITIVITY; NOT_SOURCE_ASSIGNEE_COMMUNITY_DEFINITION',
          HIS_source='Sec.3.1 Eq.2-4, Algorithm 1, final beta*H ranking; experimental alpha/beta Sec.5.1',
          HIS_all_subsets_exact=True,HIS_convergence=convergence,HIS_ranking_seconds=ranking_seconds,
          HIS_score_distinct_exact=int(len(np.unique(score))),HIS_score_min=float(score.min()),HIS_score_max=float(score.max()),
          maxd=maxd_receipt,maxd_singleton_ranking_seconds=singleton_rank_seconds,
          maxd_scope='EXACT_EQ7_ONLY_FOR_DISJOINT_EXHAUSTIVE_COMMUNITY_PARTITIONS; ANALYST_GREEDY_NOT_AL1_OR_AL2',
          maxd_AL2='PENDING_PSEUDOCODE_SIGN_CONFLICT_AND_UNSPECIFIED_CANDIDATE_CONSTANT',
          topk_disclaimer='FORCED_TOP_K_NOT_EMPIRICALLY_VALIDATED_SPANNER_MEMBERSHIP',
          sum_HIS_scores_is_not_claimed_source_set_objective=True)
    write_json(out/'SCENARIO_RECEIPT.json',receipt)
    log('scenario_pass',name=name,communities=len(communities),iterations=convergence['iterations'],solver_seconds=convergence['solver_seconds'],rank_seconds=ranking_seconds,MC=maxd_receipt['base_min_cut'])
    return name,partition,score,receipt


def main():
    oracle=json.loads((ROOT/'ORACLE_RECEIPT.json').read_text());assert oracle['status']=='PASS'
    inputs=fingerprint();write_json(ROOT/'INPUT_RECEIPT.json',inputs)
    a,labels,network_receipt=network()
    authority=pagerank(a)
    table(ROOT/'network'/'INITIAL_AUTHORITY.parquet',dict(entity_index=np.arange(len(labels),dtype=np.int32),node_id=labels,pagerank=authority))
    results=[]
    for resolution in (.5,1.,2.):
        for seed in (20261203,20261204,20261205):
            results.append(scenario(a,labels,authority,resolution,seed,inputs))
    sensitivity=[]
    for left,right in combinations(results,2):
        na,pa_,sa,ra=left;nb,pb_,sb,rb=right
        rank_a=stats.rankdata(-sa,method='average');rank_b=stats.rankdata(-sb,method='average')
        rho=float(stats.spearmanr(rank_a,rank_b).statistic)
        for fraction in (.01,.05,.10):
            k=int(np.ceil(fraction*len(labels)))
            aa=set(np.flatnonzero(sa>=np.sort(sa)[-k]));bb=set(np.flatnonzero(sb>=np.sort(sb)[-k]))
            sensitivity.append(dict(scenario_a=na,scenario_b=nb,partition_adjusted_rand=adjusted_rand(pa_,pb_),
               spearman_HIS=rho,top_fraction=fraction,requested_k=k,achieved_a=len(aa),achieved_b=len(bb),
               jaccard=len(aa&bb)/len(aa|bb),tie_rule='include all exact boundary ties',
               partition_change_is_analyst_input_sensitivity=True))
    table(ROOT/'PARTITION_RANK_SENSITIVITY.parquet',sensitivity)
    primary=next(r for r in results if r[0]=='louvain_r1_s20261203')
    three=primary[1]%3;membership=three[:,None]==np.arange(3)[None,:]
    importance,score,_,history,convergence,_=solve(a,membership,authority)
    actual=actual_reference(a,membership,authority,importance,score)
    np.savez_compressed(ROOT/'ACTUAL_LCC_THREE_COMMUNITY_ORACLE_STATE.npz',importance=importance,score=score,partition=three)
    assert fingerprint()==inputs,'An input source or implementation changed during execution'
    receipt=dict(status='PASS_F07_HIS_LCC3073_AND_MAXD_RESTRICTED_OBJECTIVE',nodes=3073,network=network_receipt,
          scenarios=len(results),partition_seeds=[20261203,20261204,20261205],partition_resolutions=[.5,1.,2.],
          HIS='SOURCE_EQ2_4_ALG1_FINAL_MAX_BETA_H; ALL_SUBSETS_EXACT',
          HIS_optimized_oracle=oracle['status'],actual_LCC_oracle=actual['status'],
          MAXD_EQ7='PASS_EXACT_DISJOINT_EXHAUSTIVE_PARTITION_CASE',MAXD_AL2='PENDING_SOURCE_PSEUDOCODE_GAPS',
          max_iterations_observed=max(r[3]['HIS_convergence']['iterations'] for r in results),
          max_fixed_point_residual=max(r[3]['HIS_convergence']['fixed_point_residual'] for r in results),
          input_hashes_unchanged=True,write_scope=str(ROOT),elapsed_seconds=time.perf_counter()-START,
          versions=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,networkx=nx.__version__),
          limitations=['assignee joint-ownership LCC only, excludes other components and isolates',
                       'analyst Louvain partitions; not original-paper datasets or communities',
                       'forced top-k is not validated spanner classification',
                       'no empirical diffusion/outcome validation',
                       'MaxD disjoint exhaustive partition objective only; analyst greedy not source AL2',
                       'registry PDF xref advisory retained; equation anchors used'])
    write_json(ROOT/'EXECUTION_RECEIPT.json',receipt)
    write_json(ROOT/'STATUS.json',{k:receipt[k] for k in ('status','HIS','MAXD_EQ7','MAXD_AL2','nodes','scenarios')})
    log('complete',**receipt)


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        write_json(ROOT/f'FAILURE_{time.time_ns()}.json',dict(error=repr(exc),traceback=traceback.format_exc()))
        raise
