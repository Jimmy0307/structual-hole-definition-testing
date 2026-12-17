"""Read-only: which firms (real names) each method picks in the assignee co-patenting network, and their real holes."""
import json, os, zipfile
import numpy as np, pandas as pd, pyarrow.parquet as pq, scipy.sparse as sp
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); res={}
M=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); M=M[(M.network_layer=="assignee_projection")&(M.status!="REUSE_ACCEPTED")]
cache=OUT+"/assignee_names.parquet"
if not os.path.exists(cache):
    z=zipfile.ZipFile("C:/NTUST_PAPER/data/patentsview_20261120/g_assignee_disambiguated.tsv.zip")
    t=pd.read_csv(z.open("g_assignee_disambiguated.tsv"),sep="\t",usecols=["assignee_id","disambig_assignee_organization"],dtype=str)
    t.groupby("assignee_id").disambig_assignee_organization.agg(lambda s:s.dropna().value_counts().index[0] if s.notna().any() else "(個人)").rename("name").to_frame().to_parquet(cache)
NM=pd.read_parquet(cache).name.to_dict()
for w in ["year_2017","pooled_2016_2025"]:
    d=f"{R}/networks/assignee_patent_incidence/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); inc=pd.read_parquet(d+"/INCIDENCE.parquet"); N=len(n); ids=n.node_id.values
    pc=inc.patent_id.astype("category").cat.codes.values; B=sp.csr_matrix((np.ones(len(inc)),(pc,inc.node_index)),shape=(pc.max()+1,N)); W=(B.T@B).tocsr(); W.setdiag(0); W.eliminate_zeros(); A=W.copy(); A.data[:]=1
    k=np.asarray(A.sum(1)).ravel(); A2=(A@A).tocsr(); rows=[]
    for i in np.where(k>0)[0]:
        nb=A.indices[A.indptr[i]:A.indptr[i+1]]; m=len(nb); S=A[nb][:,nb].toarray(); t=S.sum()/2; PP=m*(m-1)/2-t
        p=1/k; c=((1/m+(S*(p[nb][:,None])).sum(0)/m)**2).sum()   # binary Burt constraint
        PQ=0.; ex=0
        if PP>0:
            C=A2[nb][:,nb].toarray(); u=np.triu_indices(m,1); h=S[u]==0; v=C[u][h]; PQ=(1/v).sum(); ex=int((v==1).sum())
        rows.append((ids[i],m,t,c,PP,m-2*t/m,PQ,PQ/PP if PP else np.nan,ex))
    D=pd.DataFrame(rows,columns="id k t Constraint P ES PQ Q exclusive".split()).set_index("id"); D["patents"]=n.set_index("node_id").membership_count.reindex(D.index); D["name"]=[NM.get(i,"?") for i in D.index]
    get=lambda m,c: pd.to_numeric(pq.read_table(M[(M.method_id==m)&(M.window_id==w)].iloc[0].result_path).to_pandas().set_index("node_id")[c],errors="coerce").reindex(D.index)
    D["RSH"]=get("RSH_binary_sociocentric","RSH"); D["RSH_avg"]=get("RSH_binary_sociocentric","RSH_normalized"); D["HIS"]=get("HIS","HIS_score"); D["MaxD"]=get("MaxD_objective_restricted","Q_decrease"); D["ISH"]=get("ISH_degree_weighted","ISH"); D["eb"]=get("ego_betweenness","ego_betweenness"); D["kchk"]=get("ego_betweenness","degree")
    print("=====",w,N,"linked",len(D),"edges",int(k.sum()/2),"deg err",abs(D.k-D.kchk).max(),"PQ vs accepted ego betw",abs(D.PQ-D.eb).max(),"P total",D.P.sum(),"excl share",D.exclusive.sum()/D.P.sum())
    r={"n":N,"linked":len(D),"edges":int(k.sum()/2),"top":{}}
    for lab,s in dict(Constraint=-1,P=1,ES=1,RSH=1,ISH=-1,PQ=1,Q=1,HIS=1,MaxD=1).items():
        x=D.assign(v=D[lab]*s).dropna(subset=["v"]).sort_values(["v","P","k"],ascending=False); t=x.head(10); tie=int((x.v>=t.v.iloc[-1]).sum()); q1=int((x.v==x.v.max()).sum())
        r["top"][lab]=dict(tie=tie,best=q1,rows=[[i,a.name_ if hasattr(a,"name_") else D.at[i,"name"],int(a.k),int(a.P),round(float(a[lab]),5),int(a.patents)] for i,a in t.iterrows()]); print(lab,"tie10",tie,"tie1",q1); print("   ",[(x_[1][:38],x_[2],x_[4]) for x_ in r["top"][lab]["rows"]])
    v=D[(D.P>=1)]; rho=v[["Constraint","P","ES","RSH","PQ","Q","HIS","MaxD","k"]].corr("spearman").Constraint; print((-rho).round(3).to_dict()); r["rhoC"]=(-rho).to_dict(); r["P1"]=len(v)
    r["Q_min10"]=[[D.at[i,"name"],int(a.k),int(a.P),round(float(a.Q),4)] for i,a in D[D.k>=10].sort_values("Q",ascending=False).head(10).iterrows()]; print("Q among k>=10",r["Q_min10"],(D.k>=10).sum())
    # holes around chosen firms: biggest by patents
    ix={v:i for i,v in enumerate(ids)}; pat=n.membership_count.values; H={}
    for lab in ["Constraint","PQ","Q","HIS","MaxD"]:
        i=ix[r["top"][lab]["rows"][0][0]]; nb=A.indices[A.indptr[i]:A.indptr[i+1]]; S=A[nb][:,nb].toarray(); C=A2[nb][:,nb].toarray(); L=[(int(min(pat[nb[a]],pat[nb[b]])),int(C[a,b]),NM.get(ids[nb[a]],"?"),NM.get(ids[nb[b]],"?")) for a in range(len(nb)) for b in range(a+1,len(nb)) if S[a,b]==0]
        L.sort(reverse=True); H[lab]=dict(B=NM.get(ids[i]),big=L[:6],only=[q for q in L if q[1]==1][:6]); print(lab,H[lab])
    r["holes"]=H; res[w]=r
json.dump(res,open(OUT+"/firms_v46.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
