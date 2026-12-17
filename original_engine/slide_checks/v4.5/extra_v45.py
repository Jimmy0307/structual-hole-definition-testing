"""Read-only: pair-level methods, constraint composition, run accounting."""
import json, os, glob, warnings, itertools
import numpy as np, pandas as pd, pyarrow.parquet as pq
warnings.filterwarnings("ignore")
B="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
V=B+"/v4_disagreement/runs/v4_20261214_r2/"; OUT=os.path.dirname(os.path.abspath(__file__))
M=pd.read_csv(V+"V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); m=M[M.status!="REUSE_ACCEPTED"]
G=lambda mid,L,w="year_2017": pq.read_table(m[(m.method_id==mid)&(m.network_layer==L)&(m.window_id==w)].iloc[0].result_path).to_pandas()
has=lambda mid,L,w="year_2017": len(m[(m.method_id==mid)&(m.network_layer==L)&(m.window_id==w)])>0
R={}
a=pd.read_csv(V+"V4_MEASUREMENT_AGREEMENT.csv",encoding="utf-8-sig")
R["inputs_in_comparison"]=len(set(a.queue_id_a)|set(a.queue_id_b)); R["methods_in_comparison"]=sorted(set(a.method_a)|set(a.method_b))
R["cmp_table"]=pd.crosstab(a.network_layer,a.window_class,margins=True).to_dict("index")
s=a[(a.network_layer=="CPC_subclass_projection")&(a.window_id=="year_2017")]; R["cmp_2017_subclass"]=dict(n=len(s),methods=len(set(s.method_a)|set(s.method_b)),same=int((s.weight_stratum=="SAME_GRAPH_SAME_WEIGHT").sum()))
R["result_rows"]=int(m[m.result_rows>0].result_rows.sum()); R["distinct_cells"]=m.groupby("network_layer").agg(c=("queue_id","size"),b=("method_id",lambda x:len({i for i in x if not i.startswith("SHCE")}))).to_dict("index")
g=m.drop_duplicates(["network_layer","window_id"]); R["net_sizes"]={L:m[(m.network_layer==L)&(m.window_id=="year_2017")][["graph_node_count","graph_edge_count","graph_isolate_count"]].dropna().head(1).to_dict("records") for L in m.network_layer.unique()}
# articulation / bridges
R["art"]={f"{L}|{w}":dict(art=int(G("articulation",L,w).is_articulation.sum()),n=len(G("articulation",L,w)),bridges=int(m[(m.method_id=="bridges")&(m.network_layer==L)&(m.window_id==w)].result_rows.iloc[0]) if has("bridges",L,w) else None) for L in ["CPC_subclass_projection","assignee_projection","CPC_group_projection"] for w in ["year_2017","year_2025"] if has("articulation",L,w)}
R["art_all_subclass"]=[int(G("articulation","CPC_subclass_projection",w).is_articulation.sum()) for w in sorted(m[(m.method_id=="articulation")&(m.network_layer=="CPC_subclass_projection")].window_id)]
# constraint composition
R["comp"]={}
for L in ["CPC_subclass_projection","CPC_group_projection","assignee_projection"]:
    d=G("three_term_decomposition",L).dropna(subset=["overall_constraint"]); R["comp"][L]={c:float((d[c]/d.overall_constraint).median()) for c in["C_size","C_density","C_hierarchy"]}; R["comp"][L]["agg"]={c:float(d[c].sum()/d.overall_constraint.sum()) for c in["C_size","C_density","C_hierarchy"]}
for L in ["CPC_subclass_projection","citation_directed"]:
    d=G("covariance_variance_attribution",L); x=d[d.row_kind!="node"].iloc[0]; R["cov_"+L]={k:float(x[k]) for k in["share_D","share_S","share_two_cov","mean_D","mean_S"]}
# pair similarity controls
L="CPC_subclass_projection"; P=None
for k in["Jaccard","cosine","inclusion_index","association_strength","O_over_E_independence"]:
    d=G(k,L).set_index("unit_id"); P=d[["cooccurrence_count"]].copy() if P is None else P; P[k]=d.value
R["pair_rho"]=P.corr("spearman").round(3).to_dict(); R["pair_top3"]={k:P[k].nlargest(3).round(3).to_dict() for k in P}; R["pair_top10_overlap_with_count"]={k:len(set(P[k].nlargest(10).index)&set(P.cooccurrence_count.nlargest(10).index)) for k in P}
R["pair_top100_overlap"]={k:len(set(P[k].nlargest(100).index)&set(P.cooccurrence_count.nlargest(100).index)) for k in P}; R["pairs"]=len(P); R["pairs_OE_lt1"]=int((P.O_over_E_independence<1).sum()); R["pairs_possible"]=664*663//2
# dyadic equality
a1=G("dyadic_component",L).set_index("unit_id").c_ij; a2=G("local_constraint",L).set_index("unit_id").c_ij; R["dyad_vs_local_maxdiff"]=float((a1-a2).abs().max()); R["dyads"]=len(a1)
# two mode
I="assignee_patent_incidence"; e=G("BC_effective_size_binary",I); o=G("Opsahl_native_closure",I); bc=G("BC_constraint_dyadic",I)
red=G("redundancy","assignee_projection").set_index("node_id"); es=(red.degree-red.redundancy)
x=e.set_index("node_id").join(es.rename("es1")); y=x[(x.same_class_contacts>0)].dropna(); R["bc_vs_es"]=dict(n=len(y),rho=float(y.effective_size.corr(y.es1,"spearman")),same=float((np.isclose(y.effective_size,y.es1)).mean()),sparse=len(x),contacts0=int((x.same_class_contacts==0).sum()))
y2=y[y.same_class_contacts>=2]; R["bc_vs_es_k2"]=dict(n=len(y2),rho=float(y2.effective_size.corr(y2.es1,"spearman")),same=float(np.isclose(y2.effective_size,y2.es1).mean()),top10=len(set(y2.effective_size.nlargest(10).index)&set(y2.es1.nlargest(10).index)))
o2=o.dropna(subset=["native_closure"]); cl=G("clustering_closure",L); R["opsahl"]=dict(n=len(o2),median=float(o2.native_closure.median()),mean=float(o2.native_closure.mean()),zero=float((o2.native_closure==0).mean()),glob=float(o2.closed_four_paths.sum()/o2.four_paths.sum()))
d0=G("density","assignee_projection").dropna(subset=["ego_density"]); R["proj_density_assignee"]=dict(n=len(d0),median=float(d0.ego_density.median()),one=float((d0.ego_density==1).mean())); j=o2.set_index("node_id").native_closure.to_frame().join(d0.set_index("node_id").ego_density).dropna(); R["opsahl_vs_proj"]=dict(n=len(j),rho=float(j.corr("spearman").iloc[0,1]),mo=float(j.native_closure.mean()),mp=float(j.ego_density.mean()))
R["bc_dyads"]=len(bc)
h=G("alter_heterogeneity","assignee_projection").dropna(subset=["alter_H"]); w=G("row_stochastic_membership","assignee_projection").set_index("node_id"); R["alterH"]=dict(n=len(h),median=float(h.alter_H.median())); jj=h.set_index("node_id").alter_H.to_frame().join(w.own_membership_H).dropna(); R["alter_vs_own"]=dict(rho=float(jj.corr("spearman").iloc[0,1]),own=float(jj.own_membership_H.median()))
ac=G("alter_composition","assignee_projection"); ac=ac[ac.degree>0]; R["alter_cat_median"]=float(ac.alter_distinct_categories.median())
R["HIS_citation_zero"]={w:int((G("HIS","citation_directed",w).HIS_score>0).sum()) for w in sorted(m[(m.method_id=="HIS")&(m.network_layer=="citation_directed")].window_id)}
# SHCE pairwise
S={k:G(f"SHCE_GH20_dmax10_{k}",L).set_index("node_id").SHCE for k in["eta0_gamma0","eta0_gamma05","eta0_gamma1","eta05_gamma0","eta05_gamma05","eta05_gamma1"]}; R["shce_rho"]=pd.DataFrame(S).corr("spearman").round(3).to_dict()
# reuse
r=M[M.status=="REUSE_ACCEPTED"]; print(r.queue_id.str.split("|").str[2].nunique())
json.dump(R,open(OUT+"/extra_v45.json","w",encoding="utf-8"),ensure_ascii=False,indent=1,default=str); print(json.dumps(R,ensure_ascii=False,indent=1,default=str))
