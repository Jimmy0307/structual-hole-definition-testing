"""Read-only: real ties/holes around chosen firms; also export a drawable firm network."""
import json, os, numpy as np, pandas as pd, scipy.sparse as sp
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); NM=pd.read_parquet(OUT+"/assignee_names.parquet").name.to_dict(); res={}
for w in ["year_2017","pooled_2016_2025"]:
    d=f"{R}/networks/assignee_patent_incidence/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); inc=pd.read_parquet(d+"/INCIDENCE.parquet"); ids=n.node_id.values; pat=n.membership_count.values; names=np.array([NM.get(i,"?") for i in ids])
    pc=inc.patent_id.astype("category").cat.codes.values; B=sp.csr_matrix((np.ones(len(inc)),(pc,inc.node_index)),shape=(pc.max()+1,len(n))); W=(B.T@B).tocsr(); W.setdiag(0); W.eliminate_zeros(); k=np.diff(W.indptr)
    def find(s): c=[i for i in range(len(ids)) if s.lower() in names[i].lower()]; return max(c,key=lambda i:pat[i]) if c else None
    S=["REGENTS OF THE UNIVERSITY OF CALIFORNIA","Taiwan Semiconductor Manufacturing Company, Ltd","Microsoft Technology","General Electric Company","TOYOTA JIDOSHA","International Business Machines","SAMSUNG DISPLAY","Intel Corporation","HONDA MOTOR","Industrial Technology Research","National Taiwan University","National Taiwan University of Science"] if w[0]=="p" else ["BOE Technology Group"]
    ix=[find(s) for s in S]; print(w,[(names[i],int(pat[i]),int(k[i])) for i in ix])
    M=W[ix][:,ix].toarray().astype(int); print(pd.DataFrame(M,index=[s[:14] for s in S],columns=[s[:7] for s in S]).to_string())
    A=(W>0).astype(int)
    for i in range(len(ix)):
        for j in range(i+1,len(ix)):
            if M[i,j]==0:
                c=(A[ix[i]].multiply(A[ix[j]])).nonzero()[1]; print("hole",S[i][:22],"|",S[j][:22],"mids",len(c),[names[q] for q in c][:5])
    if w[0]=="y":
        i=ix[0]; nb=W[i].indices; print([(names[q],int(W[i,q]),int(pat[q])) for q in sorted(nb,key=lambda q:-W[i,q])]); s=(A[nb][:,nb]).sum(); print("ties among partners",s); print("BOE-named or subsidiary",sum("BOE" in names[q].upper() for q in nb),len(nb))
    sam=find("SAMSUNG DISPLAY"); raw=ids[sam]; res[w]=raw; print(raw)
