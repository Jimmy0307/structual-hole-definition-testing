"""Read-only: run accounting by network, plus the two reuse-only methods and weighted RSH."""
import json, os, warnings
import numpy as np, pandas as pd, pyarrow.parquet as pq
warnings.filterwarnings("ignore")
B="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
V=B+"/v4_disagreement/runs/v4_20261214_r2/"; OUT=os.path.dirname(os.path.abspath(__file__))
M=pd.read_csv(V+"V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); m=M[M.status!="REUSE_ACCEPTED"].copy(); a=pd.read_csv(V+"V4_MEASUREMENT_AGREEMENT.csv",encoding="utf-8-sig")
q=pd.read_csv(B+"/evidence/UPDATED_RUN_QUEUE_OFFLINE_20261213T071244538800Z_13809.csv",encoding="utf-8-sig",low_memory=False)
R={}
ids=set(a.queue_id_a)|set(a.queue_id_b); m["used"]=m.queue_id.isin(ids)
print(pd.crosstab(m.analysis_eligibility,m.used)); print(m[(m.analysis_eligibility==m[m.used].analysis_eligibility.iloc[0])&~m.used].groupby(["method_id","network_layer"]).size())
r=M[M.status=="REUSE_ACCEPTED"].copy(); p=r.queue_id.str.split("|",expand=True); r["method_id"]=p[2]; r["network_layer"]=p[3]; r["window_id"]=p[4]; r["window_class"]=r.window_id.map(lambda w:"ANNUAL" if w.startswith("year") else "ROLLING3" if w.startswith("rolling3") else "ROLLING5" if w.startswith("rolling5") else "POOLED")
al=pd.concat([m,r]); R["networks"]=int(al.drop_duplicates(["network_layer","window_id"]).shape[0]); R["nets_by_layer"]=al.drop_duplicates(["network_layer","window_id"]).network_layer.value_counts().to_dict()
R["done_matrix"]=pd.crosstab(al.network_layer,al.window_class,margins=True).to_dict("index"); R["methods_by_layer_incl_reuse"]=al.assign(b=al.method_id.where(~al.method_id.str.startswith("SHCE"),"SHCE")).groupby("network_layer").b.nunique().to_dict()
R["cells_per_method"]=al.assign(b=al.method_id.where(~al.method_id.str.startswith("SHCE"),"SHCE")).b.value_counts().to_dict()
print([c for c in q.columns]); print(q.status_after_offline.value_counts()); print(pd.crosstab(q.network_layer,q.status_after_offline).to_string())
# weighted RSH 2017
x=m[(m.method_id=="RSH_weighted")&(m.window_id=="year_2017")].iloc[0]
w=pd.read_json(x.result_path,lines=True).set_index("node_id"); b=pq.read_table(m[(m.method_id=="RSH_binary_sociocentric")&(m.network_layer=="assignee_projection")&(m.window_id=="year_2017")].iloc[0].result_path).to_pandas().set_index("node_id")
j=pd.concat([w.rsh_raw.astype(float),b.RSH.astype(float),w.degree],axis=1,keys=["w","b","k"]).dropna(); R["rshw"]=dict(n=len(j),rho_all=float(j.w.corr(j.b,"spearman")),rho_k2=float(j[j.k>=2].w.corr(j[j.k>=2].b,"spearman")),n_k2=int((j.k>=2).sum()),top10=len(set(j.w.nlargest(10).index)&set(j.b.nlargest(10).index)))
# exclusive indicator from 2017 graphs: holes for which B is the only go-between
for L in ["CPC_subclass_projection"]:
  for y in ["year_2017","year_2025"]:
    e=pq.read_table(m[(m.method_id=="dyadic_component")&(m.network_layer==L)&(m.window_id==y)].iloc[0].result_path,columns=["ego_id","alter_id"]).to_pandas()
    n=sorted(set(e.ego_id)|set(e.alter_id)); ix={v:i for i,v in enumerate(n)}; A=np.zeros((len(n),)*2,dtype=np.int32); A[e.ego_id.map(ix),e.alter_id.map(ix)]=1; A|=A.T
    cn=A@A; hole=(A==0)&(cn>0); np.fill_diagonal(hole,False); one=(hole&(cn==1)).astype(int); k=A.sum(1)
    ex=np.array([int(one[np.ix_(A[i]>0,A[i]>0)].sum()//2) for i in range(len(n))]); C=pq.read_table(m[(m.method_id=="three_term_decomposition")&(m.network_layer==L)&(m.window_id==y)].iloc[0].result_path).to_pandas().set_index("node_id").overall_constraint.reindex(n)
    s=pd.DataFrame(dict(ex=ex,C=-C.values,k=k),index=n); R["exclusive_"+y]=dict(n=len(n),nonzero=int((ex>0).sum()),total_holes=int(hole.sum()//2),one_holes=int(one.sum()//2),rho_C=float(s.ex.corr(s.C,"spearman")),top10=len(set(s.ex.nlargest(10).index)&set(s.C.nlargest(10).index)),med_mid=float(np.median(cn[hole])))
json.dump(R,open(OUT+"/accounting_v45.json","w",encoding="utf-8"),ensure_ascii=False,indent=1,default=str); print(json.dumps(R,ensure_ascii=False,indent=1,default=str))
