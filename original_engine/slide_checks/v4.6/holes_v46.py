"""Read-only: name the actual holes (A-C pairs) each method points at, 2017 and pooled 2016-2025."""
import json, os
import numpy as np, pandas as pd
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); L="CPC_subclass_projection"; W=json.load(open(OUT+"/who_v46.json",encoding="utf-8")); T=W["titles"]
def net(w):
    d=f"{R}/networks/{L}/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); e=pd.read_parquet(d+"/EDGES.parquet"); N=len(n)
    A=np.zeros((N,N),np.int32); A[e.u,e.v]=1; A[e.v,e.u]=1; return n,e,A
n,e,A=net("year_2017"); print(n.head(2).to_dict("records"),e.head(2).to_dict("records"))
size=["membership_count"]; SIZE_COL="membership_count"
later=set(); 
for y in range(2018,2026):
    nn,ee,_=net(f"year_{y}"); v=nn.node_id.values; later|={tuple(sorted(p)) for p in zip(v[ee.u],v[ee.v])}
def pairs(w):
    n,e,A=net(w); ids=n.node_id.values; k=A.sum(1); cn=A@A; N=len(n); iu=np.triu_indices(N,1); ok=(A[iu]==0)&(cn[iu]>0); a,c=iu[0][ok],iu[1][ok]
    s=n[size[0]].values if size else k; m=cn[a,c]; depth=1-0.5*(m/k[a]+m/k[c])   # mean share of each side's contacts not tied to the other side (Burt15 pair term, binary)
    d=pd.DataFrame(dict(A=ids[a],C=ids[c],mid=m,depth=depth,ka=k[a],kc=k[c],sa=s[a],sc=s[c])); d["minsize"]=d[["sa","sc"]].min(axis=1); d["key"]=[tuple(sorted(x)) for x in zip(d.A,d.C)]
    ix={v:i for i,v in enumerate(ids)}; return n,A,ids,ix,d
out={}
for w in ["year_2017","pooled_2016_2025"]:
    n,A,ids,ix,d=pairs(w); print("=====",w,len(d),"one-mid",int((d.mid==1).sum()),"median mid",d.mid.median())
    if w=="year_2017": d["filled"]=[x in later for x in d.key]; print("filled later: all",d.filled.mean(),"one-mid",d[d.mid==1].filled.mean(),"by minsize>=1000",d[d.minsize>=1000].filled.mean(), len(d[d.minsize>=1000]))
    noY=d[(d.A.str[0]!="Y")&(d.C.str[0]!="Y")&(d.A.str[1:]!="99Z")&(d.C.str[1:]!="99Z")]
    one=noY[noY.mid==1].copy(); one["B"]=[ids[np.where(A[ix[a]]&A[ix[c]])[0][0]] for a,c in zip(one.A,one.C)]
    out[w]=dict(n=len(d),one=int((d.mid==1).sum()),noY=len(noY),onenoY=len(one),brokers=one.B.value_counts().head(15).to_dict()); print(out[w])
    f=lambda x,c: x[c].to_string(index=False)
    cols=["A","C","mid","depth","sa","sc"]+(["filled"] if "filled" in d else [])
    print("ONLY one middleman, biggest"); print(one[~one.B.str.startswith("Y")].sort_values("minsize",ascending=False).head(15)[["B"]+cols].to_string(index=False))
    print("biggest holes overall"); print(noY.sort_values("minsize",ascending=False).head(15)[cols].to_string(index=False))
    print("deepest, min size>=100"); print(noY[noY.minsize>=100].sort_values(["depth","minsize"],ascending=False).head(12)[cols].to_string(index=False))
    for b in ["G01N","G06F","B29C","G10C","B27J","G10H","B05B","B23K","G02C"]:
        if b in ix:
            N=set(ids[A[ix[b]]>0]); q=d[d.A.isin(N)&d.C.isin(N)]; print("B=",b,"k",len(N),"holes",len(q),"meanmid",round(1/ (1/q.mid).mean(),1)); print(q.sort_values("minsize",ascending=False).head(6)[cols].to_string(index=False)); 
            if len(N)<12: print(sorted(N)); print(q[cols].to_string(index=False))
