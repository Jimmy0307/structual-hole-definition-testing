"""Read-only: RSH_weighted vs unweighted RSH in every shared window; HIS all-zero citation years."""
import pandas as pd, pyarrow.parquet as pq
B="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
M=pd.read_csv(B+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); m=M[M.status!="REUSE_ACCEPTED"]
a=m[m.method_id=="RSH_weighted"].set_index("window_id").result_path; b=m[(m.method_id=="RSH_binary_sociocentric")&(m.network_layer=="assignee_projection")].set_index("window_id").result_path
worst=0;n=0
for w in a.index.intersection(b.index):
    x=pd.read_json(a[w],lines=True).set_index("node_id").rsh_raw.astype(float); y=pq.read_table(b[w],columns=["node_id","RSH"]).to_pandas().set_index("node_id").RSH.astype(float)
    d=((x-y).abs()/(1+y.abs())).max(); worst=max(worst,d); n+=1
print("windows compared",n,"of",len(a),"missing",set(a.index)-set(b.index),"worst relative diff",worst)
h=m[(m.method_id=="HIS")&(m.network_layer=="citation_directed")]
print({r.window_id:int((pq.read_table(r.result_path,columns=["HIS_score"]).to_pandas().HIS_score.fillna(0).abs()>0).sum()) for r in h.itertuples()})
