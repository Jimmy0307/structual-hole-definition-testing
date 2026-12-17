"""Read-only: identity checks behind the 'same number, two names' statements + method x network counts."""
import json, os, warnings
import numpy as np, pandas as pd, pyarrow.parquet as pq
warnings.filterwarnings("ignore")
B="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); M=pd.read_csv(B+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); m=M[M.status!="REUSE_ACCEPTED"]
L="CPC_subclass_projection"; A="assignee_projection"
def G(mid,w,l=L): return pq.read_table(m[(m.method_id==mid)&(m.network_layer==l)&(m.window_id==w)].iloc[0].result_path).to_pandas().set_index("node_id")
R={}; mx=lambda a,b: float((a-b).abs().max()); sp=lambda a,b: float(a.corr(b,"spearman")); top=lambda a,b,n=10: len(set(a.sort_index().nlargest(n).index)&set(b.sort_index().nlargest(n).index))
rows=[]
for y in range(2017,2026):
    w=f"year_{y}"; C=G("constraint_binary",w).constraint; P=G("P",w); Q=G("Q",w).Q; W=G("walk_discounted_quality",w); ef=G("efficiency",w); es=ef.efficiency*ef.degree; k=P.degree.astype(float); SB=G("shortest_bypass_rho",w); PQ=G("PQ",w).PQ
    t=G("three_term_decomposition",w); js=G("JS_seven_binary_O1",w); H=G("hierarchy",w)
    rows.append(dict(y=y,P_open=mx(P.P,G("open_triads",w).open_triads),dens_clust=mx(G("density",w).ego_density,G("clustering_closure",w).clustering_local),js_sum=mx(js.terms_sum,C),three_sum=mx(t.C_size+t.C_density+t.C_hierarchy,C),ES_id=mx(es,1+2*P.P/k),PQ_id=mx(PQ,P.P*Q.fillna(0)),
      ES_C=sp(es,-C),ES_top=top(es,-C),Qw_Q=sp(W.Q_walk,Q),Qw_top=top(W.Q_walk.dropna(),Q.dropna()),Qsb_half=float((SB.Q_bypass.dropna()==.5).mean()),H_k=sp(H.hierarchy,k),size_share=float(t.C_size.sum()/C.sum()),dens_share=float(t.C_density.sum()/C.sum()),hier_share=float(t.C_hierarchy.sum()/C.sum())))
d=pd.DataFrame(rows); print(d.round(4).to_string()); R["years"]=d.to_dict("records")
cv=[]
for w in sorted(m[(m.method_id=="covariance_variance_attribution")&(m.network_layer==L)].window_id):
    if w.startswith("year"):
        x=pq.read_table(m[(m.method_id=="covariance_variance_attribution")&(m.network_layer==L)&(m.window_id==w)].iloc[0].result_path).to_pandas(); x=x[x.row_kind!="node"].iloc[0]; cv.append([w,float(x.share_D),float(x.share_S),float(x.share_two_cov)])
R["cov"]=cv; print(cv)
x=m[(m.method_id=="RSH_weighted")&(m.window_id=="year_2017")].iloc[0]; w=pd.read_json(x.result_path,lines=True).set_index("node_id").rsh_raw.astype(float); b=G("RSH_binary_sociocentric","year_2017",A).RSH; R["rshw_maxdiff"]=mx(w,b); print("rshw",R["rshw_maxdiff"],w.max(),b.max())
r=M[M.status=="REUSE_ACCEPTED"].copy(); p=r.queue_id.str.split("|",expand=True); r["method_id"]=p[2]; r["network_layer"]=p[3]
al=pd.concat([m,r]); al["b"]=al.method_id.where(~al.method_id.str.startswith("SHCE"),"SHCE"); ct=pd.crosstab(al.b,al.network_layer); R["method_by_network"]=ct.to_dict("index")
s=m[(m.network_layer==L)&(m.window_id=="year_2017")]; R["n_isolate_assignee"]=int((G("P","year_2017",A).degree>0).sum()) if len(m[(m.method_id=="P")&(m.network_layer==A)&(m.window_id=="year_2017")]) else int((b*0+G("RSH_binary_sociocentric","year_2017",A).degree>0).sum())
json.dump(R,open(OUT+"/verify_v45.json","w",encoding="utf-8"),ensure_ascii=False,indent=1); print(ct.to_string())
