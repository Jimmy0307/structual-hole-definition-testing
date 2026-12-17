"""Draw network pictures for the deck (2017 subclass network + pooled firm network)."""
import json, os
import numpy as np, pandas as pd, networkx as nx, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.patheffects as pe, scipy.sparse as sp
plt.rcParams["font.family"]="Microsoft JhengHei"; plt.rcParams["axes.unicode_minus"]=False
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__)); J=lambda f: json.load(open(f"{OUT}/{f}",encoding="utf-8")); W=J("who_v46.json")["res"]; ZH=J("zh_names.json"); H=J("holes_v46.json")
NAVY,TEAL,OR,BL,GR="#142B43","#087E83","#C2571A","#2E6A9E","#9FB4C0"; ST=[pe.withStroke(linewidth=3,foreground="white")]
w="year_2017"; d=f"{R}/networks/CPC_subclass_projection/{w}"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); e=pd.read_parquet(d+"/EDGES.parquet"); ids=n.node_id.values; s=n.membership_count.values.astype(float)
e["as_"]=e.shared_patent_count/(s[e.u]*s[e.v])*s.sum(); e["val"]=np.sqrt(e.as_)*np.log1p(e.shared_patent_count)
best=pd.concat([e.assign(x=e.u),e.assign(x=e.v)]).sort_values("val",ascending=False).groupby("x").head(4).drop_duplicates(["u","v"])
G=nx.Graph(); G.add_nodes_from(range(len(ids))); G.add_weighted_edges_from(best[["u","v","val"]].itertuples(index=False,name=None))
pos=nx.spring_layout(G,k=0.10,iterations=300,seed=7,weight=None); P=np.array([pos[i] for i in range(len(ids))]); lim=np.percentile(abs(P-np.median(P,0)),98)*1.12; P=np.clip((P-np.median(P,0))/lim,-1.02,1.02); ix={v:i for i,v in enumerate(ids)}
print("drawn edges",len(best),"of",len(e))
def base(ax,col=None,alpha=.75):
    ax.add_collection(matplotlib.collections.LineCollection([[P[a],P[b]] for a,b in best[["u","v"]].values],colors="#C9D5DC",linewidths=.5,alpha=.7,zorder=1))
    ax.scatter(*P.T,s=6+np.sqrt(s)*1.1,c=col if col is not None else "#B8C7D0",alpha=alpha,linewidths=0,zorder=2); ax.set_xlim(-1.1,1.1); ax.set_ylim(-1.1,1.1); ax.axis("off")
def place(ax,pts,texts,color,fs,cw,ch,xl=1.06,yl=1.06):
    """Greedy label placement that avoids both the dots and earlier labels; draws a leader line when moved away."""
    boxes=[(x-.035,x+.035,y-.04,y+.04) for x,y in pts]; hit=lambda q,r: not(q[1]<r[0] or q[0]>r[1] or q[3]<r[2] or q[2]>r[3]); done=[]
    for i in np.argsort([-p[1] for p in pts]):
        x,y=pts[i]; wd=cw*sum(.55 if ord(c)<256 else 1 for c in texts[i])/2; best=None
        for rad in [.085,.12,.17,.23,.30,.38,.47,.57]:
            for an in [90,270,60,120,240,300,30,150,210,330,0,180]:
                dx=np.cos(np.radians(an)); tx=x+dx*(rad+ (wd if abs(dx)>.3 else 0)); ty=y+np.sin(np.radians(an))*rad; q=(tx-wd,tx+wd,ty-ch/2,ty+ch/2)
                if abs(tx)+wd>xl or abs(ty)>yl or any(hit(q,r) for r in boxes+done): continue
                best=(tx,ty,q,rad); break
            if best: break
        if not best: print("no room",texts[i]); continue
        tx,ty,q,rad=best; done.append(q)
        if rad>.1: ax.plot([x,np.clip(x,q[0],q[1])],[y,q[3] if ty<y else q[2]],c=color,lw=.8,zorder=5.5)
        ax.text(tx,ty,texts[i],fontsize=fs,color=color,fontweight="bold",ha="center",va="center",path_effects=ST,zorder=7)
def labels(ax,codes,color,fs=12,cw=.089,ch=.085): place(ax,[tuple(P[ix[c]]) for c in codes],[ZH[c] for c in codes],color,fs,cw,ch)
def panels(specs,fn):
    f,A=plt.subplots(1,3,figsize=(12.15,4.35),dpi=220)
    for ax,(m,color) in zip(A,specs):
        t=[r[0] for r in W[w]["top"][m]]; base(ax,alpha=.55); q=[ix[c] for c in t]; ax.scatter(P[q,0],P[q,1],s=110,c=color,edgecolors="white",linewidths=1.2,zorder=5); labels(ax,t,color)
    f.subplots_adjust(0,0,1,1,.02,0); f.savefig(f"{OUT}/圖/{fn}.png",facecolor="white"); plt.close(f)
panels([("Constraint",TEAL),("MaxD",TEAL),("HIS",BL)],"map1"); panels([("Constraint_count",BL),("Constraint_norm",OR),("Q",OR)],"map2")
# communities
cm=H[w+"|commid"]; pal=["#2E6A9E","#087E83","#C2571A","#8A6BB1","#C29A2B"]; f,ax=plt.subplots(figsize=(6.6,4.9),dpi=220); base(ax,[pal[cm[i]%5] for i in ids],.8)
h=[ix[r[0]] for r in W[w]["top"]["HIS"]]; ax.scatter(P[h,0],P[h,1],s=120,facecolors="none",edgecolors=NAVY,linewidths=2,zorder=5); labels(ax,[r[0] for r in W[w]["top"]["HIS"]],NAVY,11,.052,.07); f.subplots_adjust(0,0,1,1); f.savefig(f"{OUT}/圖/comm.png",facecolor="white"); plt.close(f)
# ego networks
A=np.zeros((len(ids),)*2,int); A[e.u,e.v]=1; A[e.v,e.u]=1
def ego(b,fn,color,lab):
    nb=np.where(A[ix[b]])[0]; rng=np.random.default_rng(3); f,ax=plt.subplots(figsize=(5.6,4.3),dpi=220); m=len(nb)
    if m>40:
        th=np.linspace(0,2*np.pi,m,endpoint=False); order=np.argsort([ids[q] for q in nb]); nb=nb[order]; X=np.c_[np.cos(th),np.sin(th)]
        hs=[(i,j) for i in range(m) for j in range(i+1,m) if not A[nb[i],nb[j]]]; pick=rng.choice(len(hs),2500,replace=False); ax.add_collection(matplotlib.collections.LineCollection([[X[hs[q][0]],X[hs[q][1]]] for q in pick],colors=OR,linewidths=.35,alpha=.16)); ax.scatter(*X.T,s=9,c=BL,zorder=3)
    else:
        th=np.linspace(np.pi/2,np.pi/2+2*np.pi,m,endpoint=False); X=np.c_[np.cos(th),np.sin(th)]
        hs=0
        for i in range(m):
            ax.plot([0,X[i,0]],[0,X[i,1]],c=GR,lw=1.4,zorder=1)
            for j in range(i+1,m):
                if not A[nb[i],nb[j]]: ax.plot(*X[[i,j]].T,c=OR,lw=1.8,ls=(0,(4,2)),zorder=2); hs+=1
                else: ax.plot(*X[[i,j]].T,c="#C9D5DC",lw=1,zorder=1)
        print(b,"holes drawn",hs)
        ax.scatter(*X.T,s=230,c=BL,zorder=3,edgecolors="white")
        for i in range(m): ax.text(X[i,0]*(1.36 if abs(X[i,0])>.9 else 1.23),X[i,1]*1.2,ZH.get(ids[nb[i]],ids[nb[i]]),ha="center",va="center",fontsize=13,color=NAVY,path_effects=ST)
    ax.scatter([0],[0],s=900,c=color,zorder=4,edgecolors="white",linewidths=2); ax.text(0,-.2,lab,ha="center",va="center",fontsize=15,fontweight="bold",color=color,path_effects=ST,zorder=6); ax.set_aspect("equal"); ax.set_xlim(-1.65,1.65); ax.set_ylim(-1.35,1.35); ax.axis("off"); f.subplots_adjust(0,0,1,1); f.savefig(f"{OUT}/圖/{fn}.png",facecolor="white"); plt.close(f)
ego("G01N","ego_G01N",TEAL,"材料檢測分析"); ego("G10C","ego_G10C",OR,"鋼琴")
# firms, pooled
F=J("firms_v46.json")["pooled_2016_2025"]["top"]; d=f"{R}/networks/assignee_patent_incidence/pooled_2016_2025"; n=pd.read_parquet(d+"/NODES.parquet").sort_values("node_index"); inc=pd.read_parquet(d+"/INCIDENCE.parquet"); fid=n.node_id.values; pc=inc.patent_id.astype("category").cat.codes.values
B=sp.csr_matrix((np.ones(len(inc)),(pc,inc.node_index)),shape=(pc.max()+1,len(n))); X=(B.T@B).tocsr(); X.setdiag(0); X.eliminate_zeros(); k=np.diff(X.indptr); sel=np.where(k>=45)[0]; S=X[sel][:,sel]; G=nx.from_scipy_sparse_array(S); G=G.subgraph(max(nx.connected_components(G),key=len)).copy(); pos=nx.spring_layout(G,k=.33,iterations=400,seed=11,weight=None); print("firm map nodes",len(G),"edges",G.number_of_edges())
SHORT={"REGENTS OF THE UNIVERSITY OF CALIFORNIA":"加州大學","SAMSUNG DISPLAY":"三星*","TOYOTA":"豐田","UNIVERSITY OF TEXAS SYSTEM":"德州大學","HONDA":"本田","CENTRE NATIONAL":"法國 CNRS","MASSACHUSETTS INSTITUTE":"MIT","The University of Tokyo":"東京大學","Leland":"史丹佛大學","International Business":"IBM","Hyundai Motor Company":"現代汽車","Kia Motors":"起亞汽車","Commissariat":"法國 CEA","Institut National De La Sante":"法國 INSERM","FRAUNHOFER":"德國 Fraunhofer","STATE GRID":"中國國家電網","BOE Technology Group":"京東方","UNIVERSITY OF MICHIGAN":"密西根大學","ETH Zurich":"蘇黎世 ETH","NIKON":"尼康","University of Sheffield":"雪菲爾大學","BASF":"巴斯夫","Consejo Superior":"西班牙 CSIC"}
def short(nm): return next((v for a,v in SHORT.items() if a.lower() in nm.lower()),nm[:14])
roles={}
for m in ["Constraint","P","RSH","PQ","HIS","MaxD"]:
    for r in F[m]["rows"]: roles.setdefault(r[0],[]).append(m)
nmid={r[0]:r[1] for m in F for r in F[m]["rows"]}; f,ax=plt.subplots(figsize=(7.3,4.9),dpi=220); Q={g:pos[g] for g in G}; arr=np.array(list(Q.values())); c=np.median(arr,0); L=np.percentile(abs(arr-c),97)*1.15; Q={g:np.clip((p-c)/L,-1,1)*[1.45,1] for g,p in Q.items()}
ax.add_collection(matplotlib.collections.LineCollection([[Q[a],Q[b]] for a,b in G.edges],colors="#C9D5DC",linewidths=.5,alpha=.8,zorder=1)); big={g:fid[sel[g]] for g in G}
for g,i in big.items():
    r=roles.get(i,[]); sz=len(set(r)&{"Constraint","P","RSH","PQ"}); hm=bool(set(r)&{"HIS","MaxD"}); col="#B8C7D0" if not r else (TEAL if sz and hm else BL if sz else OR); ax.scatter(*Q[g],s=14 if not r else 130,c=col,zorder=2 if not r else 4,edgecolors="white",linewidths=.8)
L_=[(tuple(Q[g]),short(nmid[i])) for g,i in big.items() if i in roles]; place(ax,[q[0] for q in L_],[q[1] for q in L_],NAVY,12,.073,.078,1.58,1.06)
ax.set_xlim(-1.6,1.6); ax.set_ylim(-1.1,1.12); ax.axis("off"); f.subplots_adjust(0,0,1,1); f.savefig(f"{OUT}/圖/firms.png",facecolor="white"); plt.close(f)
json.dump({m:[[short(r[1]),r[2],r[3],r[4]] for r in F[m]["rows"]] for m in F},open(OUT+"/firm_short.json","w",encoding="utf-8"),ensure_ascii=False); print({m:[short(r[1]) for r in F[m]["rows"]] for m in F}); print("not on map",[short(nmid[i]) for i in roles if i not in big.values()])
