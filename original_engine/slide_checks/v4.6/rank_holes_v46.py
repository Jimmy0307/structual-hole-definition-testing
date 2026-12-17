"""Read-only: rank every hole (A-C pair) under each method's own rule; communities behind HIS/MaxD; save JSON for slides."""
import json, os
import numpy as np, pandas as pd, pyarrow.parquet as pq
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); L="CPC_subclass_projection"; T=json.load(open(OUT+"/who_v46.json",encoding="utf-8"))["titles"]
M=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); M=M[(M.status!="REUSE_ACCEPTED")&(M.network_layer==L)]
G=lambda m,w: pq.read_table(M[(M.method_id==m)&(M.window_id==w)].iloc[0].result_path).to_pandas().set_index("node_id")
def net(w):
    d=f"{R}/networks/{L}/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); e=pd.read_parquet(d+"/EDGES.parquet"); A=np.zeros((len(n),)*2,np.int32); A[e.u,e.v]=1; A[e.v,e.u]=1; return n,e,A
later={}
for y in range(2018,2026):
    n,e,_=net(f"year_{y}"); v=n.node_id.values
    for p in zip(v[e.u],v[e.v]): later.setdefault(tuple(sorted(p)),y)
out={}
for w in ["year_2017","pooled_2016_2025"]:
    n,e,A=net(w); ids=n.node_id.values; k=A.sum(1); cn=A@A; iu=np.triu_indices(len(n),1); ok=(A[iu]==0)&(cn[iu]>0); a,c=iu[0][ok],iu[1][ok]; s=n.membership_count.values; m=cn[a,c]
    d=pd.DataFrame(dict(A=ids[a],C=ids[c],a=a,c=c,mid=m,depth=1-0.5*(m/k[a]+m/k[c]),sa=s[a],sc=s[c])); d["mn"]=d[["sa","sc"]].min(axis=1); d["yr"]=[later.get(tuple(sorted(x))) for x in zip(d.A,d.C)]
    plain=~(d.A.str[0].eq("Y")|d.C.str[0].eq("Y")|d.A.str.endswith("99Z")|d.C.str.endswith("99Z")); lo=1000 if w=="year_2017" else 5000; b=d[plain&(d.mn>=lo)]
    mids=lambda r,q=4:[ids[j] for j in sorted(np.where(A[r.a]&A[r.c])[0],key=lambda j:-s[j])][:q]
    print("=====",w,"holes",len(d),"big",len(b),"dist of mid",d.mid.describe().round(1).to_dict()); print("by n-mid bucket filled later", d.assign(b=pd.cut(d.mid,[0,1,5,20,100,999])).groupby("b").agg(n=("mid","size"),filled=("yr",lambda x:x.notna().mean())).to_dict() if w=="year_2017" else "")
    sec=[]
    for nm,q in dict(big=d[plain].sort_values("mn",ascending=False),few=b.sort_values(["mid","mn"],ascending=[True,False]),deep=b.sort_values(["depth","mn"],ascending=False),many=b.sort_values("mid",ascending=False)).items():
        rows=[dict(A=r.A,C=r.C,mid=int(r.mid),depth=round(r.depth,3),sa=int(r.sa),sc=int(r.sc),yr=None if pd.isna(r.yr) else int(r.yr),B=mids(r)) for r in q.head(10).itertuples()]; out[w+"|"+nm]=rows; print(nm); [print("  ",x) for x in rows]
    h=G("HIS",w); x=G("MaxD_objective_restricted",w); print("same partition",(h.community_id==x.community_id).mean()); cm=h.join(n.set_index("node_id").membership_count); vc=cm.groupby("community_id"); print("communities",vc.ngroups)
    out[w+"|comm"]=[]
    for cid,g in sorted(vc,key=lambda q:-len(q[1])):
        if len(g)<5: continue
        top=g.membership_count.sort_values(ascending=False).head(6).index.tolist(); secs=pd.Series([i[0] for i in g.index]).value_counts().head(4).to_dict(); out[w+"|comm"].append(dict(id=int(cid),n=len(g),top=top,secs=secs)); print("  comm",cid,len(g),secs,top)
        same=d.merge(h.community_id.rename("ca"),left_on="A",right_index=True).merge(h.community_id.rename("cc"),left_on="C",right_index=True)
    print("holes across communities",(same.ca!=same.cc).mean()); out[w+"|cross"]=float((same.ca!=same.cc).mean()); out[w+"|commid"]=h.community_id.astype(int).to_dict()
    bt=b.copy(); out[w+"|stat"]=dict(n=len(d),one=int((d.mid==1).sum()),big=len(b),filled=float(d.yr.notna().mean()),filled1=float(d[d.mid==1].yr.notna().mean()))
json.dump(out,open(OUT+"/holes_v46.json","w",encoding="utf-8"),ensure_ascii=False)
