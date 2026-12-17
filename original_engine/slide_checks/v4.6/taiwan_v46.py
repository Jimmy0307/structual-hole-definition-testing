"""Read-only: real ties among NTUST / NTU / ITRI / TSMC etc. (pooled 2016-2025) and BOE partners (2017)."""
import os, json, numpy as np, pandas as pd, scipy.sparse as sp
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); NM=pd.read_parquet(OUT+"/assignee_names.parquet").name.to_dict()
d=f"{R}/networks/assignee_patent_incidence/pooled_2016_2025"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); inc=pd.read_parquet(d+"/INCIDENCE.parquet"); ids=n.node_id.values; pat=n.membership_count.values; names=[NM.get(i,"?") for i in ids]
pc=inc.patent_id.astype("category").cat.codes.values; B=sp.csr_matrix((np.ones(len(inc)),(pc,inc.node_index)),shape=(pc.max()+1,len(n))); W=(B.T@B).tocsr(); W.setdiag(0); W.eliminate_zeros(); A=(W>0).astype(int)
find=lambda s: max([i for i in range(len(ids)) if names[i].lower()==s.lower()],key=lambda i:pat[i])
S=["NATIONAL TAIWAN UNIVERSITY OF SCIENCE AND TECHNOLOGY","NATIONAL TAIWAN UNIVERSITY","NATIONAL TAIWAN NORMAL UNIVERSITY","Industrial Technology Research Institute","Taiwan Semiconductor Manufacturing Company, Ltd.","International Business Machines Corporation","Intel Corporation"]
ix=[find(s) for s in S]; M=W[ix][:,ix].toarray().astype(int); print(pd.DataFrame(M,index=[s[:22] for s in S]).to_string()); print([(s,int(pat[i]),int(A[i].sum())) for s,i in zip(S,ix)])
i=ix[0]; nb=W[i].indices; print("NTUST partners",[(names[q],int(W[i,q]),int(pat[q])) for q in sorted(nb,key=lambda q:-W[i,q])])
k=len(nb); t=A[nb][:,nb].sum()/2; P=k*(k-1)/2-t; C=(A[nb]@A[:,nb]).toarray(); a=A[nb][:,nb].toarray(); u=np.triu_indices(k,1); h=a[u]==0; v=C[u][h]; print("NTUST k",k,"P",P,"Q",(1/v).mean(),"exclusive",(v==1).sum())
z=[(int(C[p,q]),int(min(pat[nb[p]],pat[nb[q]])),names[nb[p]],names[nb[q]]) for p in range(k) for q in range(p+1,k) if not a[p,q]]; z.sort(key=lambda r:-r[1]); print(z[:12])
