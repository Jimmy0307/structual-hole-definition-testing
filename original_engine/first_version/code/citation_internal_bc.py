import json,time
from pathlib import Path
import pandas as pd
import networkx as nx
BASE=Path(__file__).parent;OUT=BASE/'citation_internal_centrality'

def main():
    start=time.time();OUT.mkdir(exist_ok=True)
    src=BASE/'citation'/'INTERNAL_2016_UNIQUE_EDGES.parquet'
    df=pd.read_parquet(src);cols=list(df.columns)
    if 'patent_id' in cols:a,b='patent_id','citation_patent_id'
    else:a,b=cols[:2]
    G=nx.DiGraph();G.add_edges_from(df[[a,b]].itertuples(index=False,name=None))
    bc={};weakart=set();weakbridges=0;sizes=[]
    for comp in nx.weakly_connected_components(G):
        H=G.subgraph(comp);sizes.append(len(comp))
        # Each geodesic stays inside its weak component. Raw BC requires no
        # global normalization correction when scores are concatenated.
        bc.update(nx.betweenness_centrality(H,normalized=False))
        U=H.to_undirected();weakart.update(nx.articulation_points(U));weakbridges+=len(list(nx.bridges(U)))
    universe=pd.read_parquet(BASE/'citation'/'CITING_UNIVERSE.parquet')
    idcol='patent_id' if 'patent_id' in universe else universe.columns[0]
    rows=[dict(node_id=n,raw_directed_betweenness=bc.get(n,0.),weak_articulation=n in weakart,
               in_degree=G.in_degree(n) if n in G else 0,out_degree=G.out_degree(n) if n in G else 0) for n in universe[idcol]]
    pd.DataFrame(rows).to_parquet(OUT/'INTERNAL_2016_EXACT_CENTRALITY.parquet',index=False)
    r=dict(status='PASS_FULL_INTERNAL_2016_DIRECTED_BC',nodes=len(rows),unique_edges=len(df),
           nodes_with_any_edge=len(G),largest_nontrivial_weak_component=max(sizes),weak_bridges=weakbridges,
           exact=True,normalization='raw directed ordered-pair path fraction; isolates 0',
           graph_boundary='INTERNAL_2016 only; historical boundary centrality not computed',
           elapsed_seconds=time.time()-start)
    (OUT/'CENTRALITY_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
if __name__=='__main__':main()
