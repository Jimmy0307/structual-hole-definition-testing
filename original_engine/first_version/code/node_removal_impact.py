import csv,gzip,json,time,math
from collections import defaultdict,Counter
from itertools import combinations
from pathlib import Path
import networkx as nx
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'removal_impact'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def main():
    start=time.time();OUT.mkdir(exist_ok=True);by=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):by[r['patent_id']].add(r['entity_id'])
    G=nx.Graph()
    for team in by.values():G.add_nodes_from(team);G.add_edges_from(combinations(sorted(team),2))
    bridges=list(nx.bridges(G));incident=Counter(n for edge in bridges for n in edge)
    pd.DataFrame([dict(a=a,b=b,is_bridge=True) for a,b in bridges]).to_csv(OUT/'ASSIGNEE_BRIDGE_EDGES.csv',index=False)
    rows=[]
    for comp in nx.connected_components(G):
        H=G.subgraph(comp).copy();arts=set(nx.articulation_points(H));size=len(H)
        for node in H:
            if size==1:pieces=[]
            elif node in arts:
                V=nx.subgraph_view(H,filter_node=lambda n:n!=node)
                pieces=[len(c) for c in nx.connected_components(V)]
            else:pieces=[size-1]
            disruption=math.comb(size-1,2)-sum(math.comb(n,2) for n in pieces)
            rows.append(dict(node_id=node,original_component_size=size,is_articulation=node in arts,
                             fragments_after_removal=len(pieces),component_count_change=len(pieces)-1,
                             newly_disconnected_surviving_pairs=disruption,incident_bridge_edges=incident[node]))
    d=pd.DataFrame(rows);d.to_parquet(OUT/'ASSIGNEE_EXACT_NODE_REMOVAL.parquet',index=False)
    assert (d.newly_disconnected_surviving_pairs>=0).all()
    assert int(d.is_articulation.sum())==941 and len(bridges)==3092
    r=dict(status='PASS_FULL_2016_ASSIGNEE_EXACT_REMOVAL_IMPACT',nodes=len(G),edges=G.number_of_edges(),
           bridge_edges=len(bridges),articulation_nodes=int(d.is_articulation.sum()),
           interpretation='connectivity of surviving nodes; removed-ego endpoint pairs excluded; other components unaffected',
           elapsed_seconds=time.time()-start)
    (OUT/'REMOVAL_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
if __name__=='__main__':main()
