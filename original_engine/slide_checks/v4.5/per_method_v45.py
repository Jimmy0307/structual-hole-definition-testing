"""Read-only: per-method summary from accepted V3.4.1 outputs (annual windows)."""
import json, os, warnings
import numpy as np, pandas as pd, pyarrow.parquet as pq
warnings.filterwarnings("ignore")
R="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
OUT=os.path.dirname(os.path.abspath(__file__))
m=pd.read_csv(R+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig")
m=m[(m.status!="REUSE_ACCEPTED")&(m.window_class=="ANNUAL")]
# method -> [(label, column, sign)] ; sign=-1 : low is better
COL={"HIS":[("HIS","HIS_score",1)],"ISH_degree_weighted":[("ISH","ISH",-1)],"MaxD_objective_restricted":[("MaxD","Q_decrease",1)],
"P":[("P","P",1)],"PQ":[("PQ","PQ",1)],"Q":[("Q","Q",1)],"RSH_binary_sociocentric":[("RSH","RSH",1),("RSH_norm","RSH_normalized",1)],
"constraint_binary":[("constraint_binary","constraint",-1)],"constraint_count":[("constraint_count","constraint",-1)],"constraint_fractional":[("constraint_fractional","constraint",-1)],
"constraint_directed_symmetrized":[("constraint_directed","constraint",-1)],"constraint_maximum_conjecture_binary":[("C_max","constraint_maximum_conjecture_binary",-1)],
"constraint_minimum_binary":[("C_min","constraint_minimum_binary",-1)],"normalized_constraint_binary":[("C_normalized","normalized_constraint",-1)],
"inverse_degree_effect":[("inverse_degree","inverse_degree_effect",-1)],"three_term_decomposition":[("C_overall","overall_constraint",-1)],
"triadic_quadratic_components":[("C_density_part","C_density",-1),("C_hierarchy_part","C_hierarchy",-1)],
"covariance_variance_attribution":[("JS_dyadic","D_dyadic",-1),("JS_structural","S_structural",-1)],
"efficiency":[("efficiency","efficiency",1)],"redundancy":[("redundancy","redundancy",-1)],"hierarchy":[("hierarchy","hierarchy",-1)],
"tie_concentration_effect":[("tie_concentration","tie_concentration",-1)],"shortest_bypass_rho":[("Q_bypass","Q_bypass",1),("PQ_bypass","PQ_bypass",1)],
"walk_discounted_quality":[("Q_walk","Q_walk",1),("PQ_walk","PQ_walk",1)],"ego_betweenness":[("ego_betweenness","ego_betweenness",1)],
"articulation":[("articulation","is_articulation",1)],"degree":[("degree","degree",1)],"strength":[("strength","strength",1)],"density":[("density","ego_density",-1)],
"clustering_closure":[("clustering","clustering_local",-1)],"open_triads":[("open_triads","open_triads",1)],
"alter_heterogeneity":[("alter_H","alter_H",1)],"row_stochastic_membership":[("own_H","own_membership_H",1)],"alter_composition":[("alter_categories","alter_distinct_categories",1)],
**{f"SHCE_GH20_dmax10_eta{e}_gamma{g}":[(f"SHCE_eta{e}_gamma{g}","SHCE",1)] for e in ("0","05") for g in ("0","05","1")}}
def rd(p,cols=None): return pq.read_table(p,columns=cols).to_pandas()
rows=[]; extra={}
for L in ["CPC_subclass_projection","assignee_projection","CPC_group_projection","citation_directed"]:
    for w in sorted(m.window_id.unique()):
        if L in("CPC_group_projection","citation_directed") and w!="year_2017": continue
        g=m[(m.network_layer==L)&(m.window_id==w)].drop_duplicates("method_id")
        S={};deg=None
        for _,x in g.iterrows():
            if x.method_id not in COL or not str(x.result_path).endswith(".parquet"): continue
            names=pq.read_schema(x.result_path).names; want=[c for _,c,_ in COL[x.method_id]]
            d=rd(x.result_path,list(dict.fromkeys(["node_id"]+[c for c in ["degree","row_kind"] if c in names]+want)))
            if "row_kind" in d: d=d[d.row_kind=="node"]
            d=d.set_index(d.node_id.astype(str))
            if deg is None and "degree" in d: deg=d.degree.astype(float)
            for lab,c,s in COL[x.method_id]: S[lab]=pd.to_numeric(d[c],errors="coerce").astype(float)*s
        base=S.get("constraint_binary",S.get("constraint_directed",S.get("C_overall")))
        if base is None: print("no base",L,w); continue
        for lab,v in S.items():
            j=pd.concat([v,base,deg],axis=1,keys=["v","b","k"]).dropna(subset=["v"]); jj=j.dropna()
            sp=lambda a,b: float(a.rank().corr(b.rank())) if len(a)>2 and a.nunique()>1 and b.nunique()>1 else None
            top=lambda s,n: set(s.sort_index().sort_values(ascending=False,kind="stable").index[:n])
            n10=max(1,int(np.ceil(len(jj)*.1)))
            mode=float(v.dropna().value_counts(normalize=True).iloc[0]) if v.notna().any() else None
            tie10=int((jj.v>=jj.v.nlargest(10).min()).sum()) if len(jj)>=10 else None
            rows.append(dict(layer=L,window=w,label=lab,n_all=len(v),n_def=int(v.notna().sum()),rho_C=sp(jj.v,jj.b),rho_k=sp(jj.v,jj.k),
              top10_C=len(top(jj.v,10)&top(jj.b,10)),top10pct_C=len(top(jj.v,n10)&top(jj.b,n10))/n10 if len(jj) else None,tie_at10=tie10,mode_share=mode,n_unique=int(v.nunique()),median=float(v.abs().median()),top5=sorted(jj.v.nlargest(5).index.tolist()) if L.startswith("CPC") else None))
        print(L,w,len(S))
t=pd.DataFrame(rows); t.to_csv(OUT+"/per_method_summary.csv",index=False,encoding="utf-8-sig")
