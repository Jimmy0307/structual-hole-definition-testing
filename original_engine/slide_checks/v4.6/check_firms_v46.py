"""Check: recompute ego betweenness (paths inside the ego net only) and PQ (whole network) vs the accepted results, 2017."""
import numpy as np, pandas as pd, pyarrow.parquet as pq, scipy.sparse as sp, json, os
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
M=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); w="year_2017"
g=lambda l,m,c,st=True: (lambda r: (pd.read_json(r.result_path,lines=True) if r.result_path.endswith("jsonl") else pq.read_table(r.result_path).to_pandas()).set_index("node_id")[c])(M[(M.network_layer==l)&(M.method_id==m)&(M.window_id==w)].iloc[0])
print(M[(M.network_layer=="assignee_projection")&(M.window_id==w)][["method_id","status"]].values.tolist()[:3], M[(M.status=="REUSE_ACCEPTED")][["method_id","network_layer","window_id","result_path"]].drop_duplicates("method_id").to_string()[:2500])
d=f"{R}/networks/assignee_patent_incidence/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); inc=pd.read_parquet(d+"/INCIDENCE.parquet"); ids=n.node_id.values
pc=inc.patent_id.astype("category").cat.codes.values; B=sp.csr_matrix((np.ones(len(inc)),(pc,inc.node_index)),shape=(pc.max()+1,len(n))); A=(B.T@B).tocsr(); A.setdiag(0); A.eliminate_zeros(); A.data[:]=1; k=np.asarray(A.sum(1)).ravel()
eb=np.zeros(len(n))
for i in np.where(k>1)[0]:
    nb=A.indices[A.indptr[i]:A.indptr[i+1]]; S=A[nb][:,nb].toarray(); C=S@S+1; u=np.triu_indices(len(nb),1); eb[i]=(1/C[u][S[u]==0]).sum()
acc=g("assignee_projection","ego_betweenness","ego_betweenness").reindex(ids).values; print("ego betw recomputed vs accepted, max diff",np.nanmax(abs(eb-acc)))
cc=g("assignee_projection","triadic_quadratic_components","node_id".replace("node_id","degree")); 
for m in ["three_term_decomposition","inverse_degree_effect"]: r=M[(M.network_layer=="assignee_projection")&(M.method_id==m)&(M.window_id==w)].iloc[0]; t=pq.read_table(r.result_path).to_pandas(); print(m,list(t.columns)); print(t[t.degree>100].to_string()[:900])
L="CPC_subclass_projection"; j=pd.concat([g(L,"PQ","PQ"),g(L,"ego_betweenness","ego_betweenness")],axis=1); print("subclass PQ vs EB max diff",(j.PQ-j.ego_betweenness).abs().max())
