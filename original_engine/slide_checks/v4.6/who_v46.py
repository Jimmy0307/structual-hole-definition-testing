"""Read-only: which categories / hole pairs does each method pick? Windows: each year, pooled 2016-2025."""
import json, os, io, zipfile, warnings
import numpy as np, pandas as pd, pyarrow.parquet as pq
warnings.filterwarnings("ignore")
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); L="CPC_subclass_projection"
M=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); M=M[(M.status!="REUSE_ACCEPTED")&(M.network_layer==L)]
z=zipfile.ZipFile("C:/NTUST_PAPER/data/patentsview_20261120/g_cpc_title.tsv.zip")
T=pd.read_csv(z.open("g_cpc_title.tsv"),sep="\t",usecols=["cpc_subclass","cpc_subclass_title"]).drop_duplicates("cpc_subclass").set_index("cpc_subclass").cpc_subclass_title.str.strip().to_dict()
COL={"Constraint":("constraint_binary","constraint",-1),"Constraint_count":("constraint_count","constraint",-1),"Constraint_norm":("normalized_constraint_binary","normalized_constraint",-1),"P":("P","P",1),"Efficiency":("efficiency","efficiency",1),"RSH":("RSH_binary_sociocentric","RSH",1),"RSH_avg":("RSH_binary_sociocentric","RSH_normalized",1),"ISH":("ISH_degree_weighted","ISH",-1),"Q":("Q","Q",1),"PQ":("PQ","PQ",1),"Q_walk":("walk_discounted_quality","Q_walk",1),"HIS":("HIS","HIS_score",1),"MaxD":("MaxD_objective_restricted","Q_decrease",1),"Betweenness":("ego_betweenness","ego_betweenness",1),"Degree":("degree","degree",1),"Strength":("strength","strength",1)}
wins=[f"year_{y}" for y in range(2017,2026)]+["pooled_2016_2025"]; res={}
for w in wins:
    d=f"{R}/networks/{L}/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); e=pd.read_parquet(d+"/EDGES.parquet"); ids=list(n.node_id); N=len(ids)
    A=np.zeros((N,N),np.int32); A[e.u,e.v]=1; A[e.v,e.u]=1; k=A.sum(1); cn=A@A; hole=(A==0)&(cn>0); np.fill_diagonal(hole,False)
    S=pd.DataFrame(index=ids); 
    for lab,(mid,c,s) in COL.items():
        x=M[(M.method_id==mid)&(M.window_id==w)]
        if len(x): S[lab]=pd.to_numeric(pq.read_table(x.iloc[0].result_path).to_pandas().set_index("node_id")[c],errors="coerce").reindex(ids)*s
    S["ES"]=(S.Efficiency if "Efficiency" in S else np.nan)*k
    ix={v:i for i,v in enumerate(ids)}; r={"n":N,"edges":int(A.sum()//2),"holes":int(hole.sum()//2),"one":int((hole&(cn==1)).sum()//2),"top":{},"tie":{}}
    for lab in S:
        v=S[lab].dropna().sort_index(); t=v.sort_values(ascending=False,kind="stable").index[:10]; r["top"][lab]=[[a,int(k[ix[a]]),round(float(abs(v[a])),5)] for a in t]; r["tie"][lab]=int((v>=v[t[-1]]).sum())
    r["rank"]={lab:S[lab].rank(ascending=False,method="min").dropna().astype(int).to_dict() for lab in S}; r["deg"]=dict(zip(ids,map(int,k)))
    res[w]=r; print(w,N,r["edges"],r["holes"],r["one"])
    for lab in ["Constraint","Constraint_count","P","RSH","RSH_avg","Efficiency","Q","PQ","Q_walk","HIS","MaxD","Betweenness","Constraint_norm","Strength"]:
        if lab in r["top"] and w in("year_2017","year_2025","pooled_2016_2025"): print("  ",lab,[(a,b) for a,b,_ in r["top"][lab]],"tie",r["tie"][lab])
    if w in("year_2017","pooled_2016_2025"):
        np.savez_compressed(f"{OUT}/net_{w}.npz",A=A.astype(np.int8),cn=cn,ids=np.array(ids))
json.dump(dict(res=res,titles={k:v for k,v in T.items() if k in set(sum([list(r["deg"]) for r in res.values()],[]))}),open(OUT+"/who_v46.json","w",encoding="utf-8"),ensure_ascii=False)
Y=wins[:-1]
for lab in ["Constraint","P","RSH","RSH_avg","Q","PQ","HIS","MaxD","Betweenness","Constraint_norm","Constraint_count","Q_walk"]:
    c=pd.Series([a for w in Y for a,_,_ in res[w]["top"].get(lab,[])]).value_counts(); print(lab,c.head(14).to_dict())
names=set(a for w in wins for lab in res[w]["top"] for a,_,_ in res[w]["top"][lab]); print(len(names))
for a in sorted(names): print(a,T.get(a,"?")[:130])
