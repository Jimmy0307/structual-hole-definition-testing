"""Numbers used on the V4.6 slides only."""
import json, os, numpy as np, pandas as pd, pyarrow.parquet as pq
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); L="CPC_subclass_projection"; W=json.load(open(OUT+"/who_v46.json",encoding="utf-8"))["res"]
M=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); M=M[(M.status!="REUSE_ACCEPTED")&(M.network_layer==L)]
g=lambda m,w,c: pd.to_numeric(pq.read_table(M[(M.method_id==m)&(M.window_id==w)].iloc[0].result_path).to_pandas().set_index("node_id")[c],errors="coerce")
res={"rho":{},"params":{}}
for w in ["year_2017","pooled_2016_2025"]:
    r={m:pd.Series(v) for m,v in W[w]["rank"].items()}; df=pd.DataFrame(r); c=df.corr("spearman"); res["rho"][w]=c.round(4).to_dict(); print(w,c.loc["Constraint"].round(3).to_dict(),"PQ-EB",c.loc["PQ"].get("Betweenness"))
for m in ["shortest_bypass_rho","walk_discounted_quality","normalized_constraint_binary","constraint_maximum_conjecture_binary"]:
    t=pq.read_table(M[(M.method_id==m)&(M.window_id=="year_2017")].iloc[0].result_path).to_pandas(); print(m,t.columns.tolist()); print(t.head(2).to_dict("records"))
def net(w):
    d=f"{R}/networks/{L}/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); e=pd.read_parquet(d+"/EDGES.parquet"); A=np.zeros((len(n),)*2,np.int32); A[e.u,e.v]=1; A[e.v,e.u]=1; return n.node_id.values,A,e
ids,A,e=net("year_2017"); later=set()
for y in range(2018,2026):
    i2,_,e2=net(f"year_{y}"); later|={tuple(sorted(p)) for p in zip(i2[e2.u],i2[e2.v])}
cn=A@A; u=np.triu_indices(len(ids),1); ok=(A[u]==0)&(cn[u]>0); m=cn[u][ok]; fl=np.array([tuple(sorted((ids[a],ids[b]))) in later for a,b in zip(u[0][ok],u[1][ok])])
res["fill"]=[]
for lo,hi,lab in [(1,1,"1 個"),(2,5,"2–5 個"),(6,20,"6–20 個"),(21,100,"21–100 個"),(101,999,"超過 100 個")]: q=(m>=lo)&(m<=hi); res["fill"].append([lab,int(q.sum()),round(float(fl[q].mean()),6)])
print(res["fill"],fl.mean())
Y=[f"year_{y}" for y in range(2017,2026)]; res["grid"]={}
for lab in ["Constraint","Q","HIS","MaxD"]:
    s=pd.DataFrame({w[-4:]:pd.Series({r[0]:i+1 for i,r in enumerate(W[w]["top"][lab])}) for w in Y}); s["n"]=s.notna().sum(axis=1); s=s.sort_values("n",ascending=False); res["grid"][lab]=[[i,int(r.n),[None if pd.isna(r[str(y)]) else int(r[str(y)]) for y in range(2017,2026)]] for i,r in s.iterrows()]; print(lab,len(s),(s.n==9).sum())
res["HIStie"]={w[-4:]:W[w]["tie"]["HIS"] for w in Y+["pooled_2016_2025"]}; res["HISbest"]=None; print(res["HIStie"])
ms=["Constraint","P","ES","Efficiency","RSH","RSH_avg","PQ","Betweenness","Degree","ISH","MaxD","HIS","Strength","Constraint_count","Constraint_norm","Q","Q_walk"]
S={m:{r[0] for r in W["year_2017"]["top"][m]} for m in ms}; res["overlap"]=[[len(S[a]&S[b]) for b in ms] for a in ms]; res["overlap_names"]=ms; print(pd.DataFrame(res["overlap"],index=ms,columns=ms).to_string())
json.dump(res,open(OUT+"/num46.json","w",encoding="utf-8"),ensure_ascii=False)
