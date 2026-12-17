"""GH20 exact dmax=2 economic scenario grid; no calibrated economic claim."""
import csv,gzip,json,time
from collections import defaultdict
from itertools import product,combinations
from pathlib import Path
import pandas as pd
import networkx as nx
BASE=Path(__file__).parent;OUT=BASE/'shce'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def independent_geodesic(g,delta,gamma,eta):
    G=nx.Graph(g);S={n:0. for n in G};H={n:0. for n in G}
    for a in G:
        for b in G:
            if a==b:continue
            try:paths=list(nx.all_shortest_paths(G,a,b))
            except nx.NetworkXNoPath:continue
            if len(paths[0])!=3:continue
            S[a]+=delta
            for path in paths:H[path[1]]+=delta/len(paths)
    edges2=2*G.number_of_edges();factor=(edges2+sum(S.values()))/edges2
    return {n:G.degree(n)+gamma*S[n]+(1-gamma)*H[n]-eta*factor*G.degree(n) for n in G}

def main():
    start=time.time();OUT.mkdir(exist_ok=True)
    protocol=dict(status='EXPLORATORY_SCENARIO_PARAMETERS_RECORDED_BEFORE_RUN',dmax=2,benefit_vector='all ones, normalized sum=n',
                  delta=[.25,.5,.75],gamma=[0.,.25,.5,.75,1.],eta=[0.,.5,1.],
                  reason='two-step special case has exact sparse reduction; all grid cells retained',
                  scope='not full dmax/path-sensitivity study; not economically calibrated; no realized benefit claim',
                  source='GH20_SHCE registry; displayed derivation delta^(ell-1), Table1 prose discrepancy retained')
    (OUT/'SCENARIO_PROTOCOL.json').write_text(json.dumps(protocol,indent=2))
    L=defaultdict(set);R=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):L[r['entity_id']].add(r['patent_id']);R[r['patent_id']].add(r['entity_id'])
    g={n:set().union(*(R[p] for p in ps))-{n} for n,ps in L.items()}
    frame=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet').set_index('node_id')
    distance2={n:len(set().union(*(g[j] for j in g[n]))-g[n]-{n}) if g[n] else 0 for n in g}
    n=len(g);edge2=sum(map(len,g.values()));grid=[];outputs=[]
    # Fixture independent enumeration on several small graphs.
    for G in [nx.path_graph(4),nx.cycle_graph(4),nx.complete_graph(4),nx.star_graph(4)]:
        testg={n:set(G[n]) for n in G};d2={n:len(set().union(*(testg[j] for j in testg[n]))-testg[n]-{n}) for n in G}
        from metrics_v2 import score
        pq={n:score(testg,n)['PQ'] for n in G}
        for delta,gamma,eta in product([.25,.75],[0,.5,1],[0,1]):
            ref=independent_geodesic(testg,delta,gamma,eta);factor=1+delta*sum(d2.values())/(2*G.number_of_edges())
            for node in G:assert abs(ref[node]-(G.degree(node)+gamma*delta*d2[node]+(1-gamma)*2*delta*pq[node]-eta*factor*G.degree(node)))<1e-10
    ids=sorted(g);degree=frame.loc[ids,'degree'];PQ=frame.loc[ids,'PQ'];D2=pd.Series(distance2).loc[ids]
    for delta,gamma,eta in product(protocol['delta'],protocol['gamma'],protocol['eta']):
        factor=1+delta*sum(distance2.values())/edge2
        val=degree+gamma*delta*D2+(1-gamma)*2*delta*PQ-eta*factor*degree
        scenario=f'd{delta}_g{gamma}_e{eta}'
        outputs.append(pd.DataFrame(dict(node_id=ids,scenario=scenario,SHCE=val.to_numpy())))
        grid.append(dict(scenario=scenario,delta=delta,gamma=gamma,eta=eta,dmax=2,cost_factor=factor,
                         min=float(val.min()),max=float(val.max()),spearman_degree=val.corr(degree,method='spearman'),spearman_PQ=val.corr(PQ,method='spearman')))
    pd.concat(outputs,ignore_index=True).to_parquet(OUT/'SHCE_SCENARIO_NODE_VALUES.parquet',index=False)
    pd.DataFrame(grid).to_csv(OUT/'SHCE_PARAMETER_SENSITIVITY.csv',index=False)
    receipt=dict(status='PASS_FULL_ASSIGNEE_EXACT_DMAX2_SCENARIO_GRID',nodes=n,scenarios=len(grid),
                 exact_reduction='S*1=delta*dist2_count; H*1=2*delta*PQ; cost_factor=1+delta*sum(dist2_count)/(2m)',
                 independent_oracle='enumerated all shortest paths on4graphs x12parameter cells',elapsed_seconds=time.time()-start,
                 interpretation='scenario model utility only; parameter calibration absent; not actual economic payoff; dmax>2 pending')
    (OUT/'SHCE_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
