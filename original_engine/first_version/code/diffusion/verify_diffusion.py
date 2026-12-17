"""Saved-state checks and an independent order-statistic fixed-point check."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import time

import networkx as nx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse,stats

from run_diffusion import fingerprint
from his_core import solve

ROOT=Path(__file__).resolve().parent


def main():
    started=time.perf_counter()
    receipt=json.loads((ROOT/'EXECUTION_RECEIPT.json').read_text())
    resource=json.loads((ROOT/'RESOURCE_RECEIPT.json').read_text())
    assert receipt['status']=='PASS_F07_HIS_LCC3073_AND_MAXD_RESTRICTED_OBJECTIVE'
    assert resource['status']=='PASS' and resource['peak_sampled_tree_plus_supervisor_rss_bytes']<3_000_000_000
    inputs=json.loads((ROOT/'INPUT_RECEIPT.json').read_text());assert fingerprint()==inputs
    a=sparse.load_npz(ROOT/'network'/'assignee_lcc3073_binary_csr.npz')
    labels=pq.read_table(ROOT/'network'/'LCC_NODE_LABELS.parquet')['node_id'].to_pylist()
    assert a.shape==(3073,3073) and a.nnz//2==4951
    upper=sparse.triu(a,k=1,format='coo');edges=np.column_stack((upper.row,upper.col))
    graph=nx.from_scipy_sparse_array(a)
    verified=[];max_residual=0.;partitions={};scores={}
    for folder in sorted((ROOT/'scenarios').iterdir()):
        meta=json.loads((folder/'SCENARIO_RECEIPT.json').read_text())
        state=np.load(folder/'HIS_STATE.npz')
        importance=state['importance'];score=state['score'];partition=state['partition'];authority=state['authority']
        n,l=importance.shape;assert n==3073 and l==meta['community_count']
        ranking=pq.read_table(folder/'HIS_RANKING.parquet')
        assert ranking['node_id'].to_pylist()==labels
        assert np.array_equal(ranking['HIS_score'].to_numpy(),score)
        assert np.array_equal(ranking['average_rank'].to_numpy(),stats.rankdata(-score,method='average'))
        found=nx.community.louvain_communities(graph,weight=None,resolution=meta['spec']['resolution'],seed=meta['spec']['seed'])
        found=sorted((sorted(c) for c in found),key=lambda c:c[0])
        reproduced=np.full(n,-1,dtype=np.int32)
        for j,c in enumerate(found):reproduced[c]=j
        assert np.array_equal(reproduced,partition)
        # Direct q-by-q formula, independent of the suffix maximum kernel.
        ordered=np.sort(importance,axis=1)[:,::-1]
        reinforcement=np.zeros_like(importance);score_reference=np.zeros(n)
        for q in range(2,l+1):
            beta=.5-.5**q
            reinforcement=np.maximum(reinforcement,beta*np.minimum(importance,ordered[:,q-1,None]))
            score_reference=np.maximum(score_reference,beta*ordered[:,q-1])
        assert np.array_equal(score_reference,score)
        broadcast=.3*importance+reinforcement
        received=np.zeros_like(importance)
        for v in range(n):
            neighbors=a.indices[a.indptr[v]:a.indptr[v+1]]
            if len(neighbors):received[v]=np.max(broadcast[neighbors],axis=0)
        residual=float(np.max(np.maximum(importance,received)-importance))
        assert residual<=1e-12
        max_residual=max(max_residual,residual)
        assert np.all(importance[np.arange(n),partition]>=authority)
        iterations=pq.read_table(folder/'ITERATIONS.parquet').to_pylist()
        assert len(iterations)==meta['HIS_convergence']['iterations'] and iterations[-1]['max_increment']<=1e-12
        cross=edges[partition[edges[:,0]]!=partition[edges[:,1]]]
        singleton=np.bincount(cross.ravel(),minlength=n)
        saved_singleton=pq.read_table(folder/'MAXD_EQ7_SINGLETON_RANKING.parquet')
        assert np.array_equal(singleton,saved_singleton['singleton_cut_decrease'].to_numpy())
        greedy=pq.read_table(folder/'MAXD_ANALYST_GREEDY_SEQUENCE.parquet').to_pylist()
        covered=np.zeros(len(cross),dtype=bool);selected=np.zeros(n,dtype=bool);before=0
        for row in greedy:
            v=row['entity_index']
            assert not selected[v]
            active=cross[~covered]
            gains=np.bincount(active.ravel(),minlength=n);gains[selected]=-1
            assert gains[v]==gains.max()==row['marginal_cut_decrease']
            selected[v]=True;covered|=(cross[:,0]==v)|(cross[:,1]==v)
            cumulative=int(covered.sum())
            assert cumulative-before==row['marginal_cut_decrease']
            assert cumulative==row['cumulative_cut_decrease'] and len(cross)-cumulative==row['remaining_cut']
            before=cumulative
        assert selected.all() and covered.all()
        partitions[folder.name]=partition;scores[folder.name]=score
        verified.append(dict(scenario=folder.name,nodes=n,communities=l,HIS_fixed_point_residual=residual,
                             partition_seed_reproduced=True,all_MaxD_greedy_prefixes_verified=n))
    sensitivity=pq.read_table(ROOT/'PARTITION_RANK_SENSITIVITY.parquet').to_pylist()
    for row in sensitivity:
        x=partitions[row['scenario_a']];y=partitions[row['scenario_b']]
        cells=Counter(zip(map(int,x),map(int,y)));left=Counter(map(int,x));right=Counter(map(int,y))
        pairs=lambda counts:sum(v*(v-1)/2 for v in counts)
        total=len(x)*(len(x)-1)/2;left_pairs=pairs(left.values());right_pairs=pairs(right.values())
        expected=left_pairs*right_pairs/total
        denominator=(left_pairs+right_pairs)/2-expected
        ari=(pairs(cells.values())-expected)/denominator if denominator else 1.
        assert np.isclose(ari,row['partition_adjusted_rand'],atol=1e-14)
        sa=scores[row['scenario_a']];sb=scores[row['scenario_b']];k=row['requested_k']
        aa=set(np.flatnonzero(sa>=np.sort(sa)[-k]));bb=set(np.flatnonzero(sb>=np.sort(sb)[-k]))
        assert len(aa)==row['achieved_a'] and len(bb)==row['achieved_b']
        assert np.isclose(len(aa&bb)/len(aa|bb),row['jaccard'])
    # Numerical rank sensitivity at the primary analyst partition.
    primary='louvain_r1_s20261203';partition=partitions[primary]
    membership=partition[:,None]==np.arange(int(partition.max())+1)[None,:]
    authority=np.load(ROOT/'scenarios'/primary/'HIS_STATE.npz')['authority']
    strict=solve(a,membership,authority,tolerance=1e-14)
    old=scores[primary];new=strict[1];tolerance_rows=[]
    for fraction in (.01,.05,.10):
        k=int(np.ceil(fraction*len(labels)));aa=set(np.flatnonzero(old>=np.sort(old)[-k]));bb=set(np.flatnonzero(new>=np.sort(new)[-k]))
        tolerance_rows.append(dict(primary=primary,fraction=fraction,requested_k=k,
            achieved_epsilon_1e12=len(aa),achieved_epsilon_1e14=len(bb),jaccard=len(aa&bb)/len(aa|bb),
            disclaimer='numerical tie boundary sensitivity; forced selections are not validated labels'))
    pq.write_table(pa.Table.from_pylist(tolerance_rows),ROOT/'CONVERGENCE_RANK_SENSITIVITY.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(verified),ROOT/'SAVED_STATE_VERIFICATION.parquet',compression='zstd')
    result=dict(status='PASS_SAVED_F07_ARTIFACTS',scenarios=len(verified),nodes_per_scenario=3073,
                seeded_partitions_reproduced=len(verified),independent_all_subset_orderstat_fixed_point_checks=len(verified),
                max_fixed_point_residual=max_residual,MaxD_exact_objective_greedy_prefixes_verified=len(verified)*3073,
                independent_ARI_and_topk_rows_verified=len(sensitivity),
                primary_strict_tolerance_iterations=strict[4]['iterations'],
                primary_tolerance_score_max_change=float(np.max(np.abs(old-new))),
                primary_tolerance_topk=tolerance_rows,inputs_unchanged=True,
                elapsed_seconds=time.perf_counter()-started,MAXD_AL2='PENDING_SOURCE_GAPS')
    (ROOT/'VERIFICATION_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
