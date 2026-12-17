"""Read-only: did RSH_weighted really use co-occurrence weights? (assignee network, 2017)"""
import json, os, glob, warnings
import pandas as pd, pyarrow.parquet as pq
from collections import defaultdict
warnings.filterwarnings("ignore")
B="C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
M=pd.read_csv(B+"/v4_disagreement/runs/v4_20261214_r2/V4_INPUT_MANIFEST.csv",encoding="utf-8-sig"); m=M[(M.status!="REUSE_ACCEPTED")&(M.network_layer=="assignee_projection")&(M.window_id=="year_2017")]
G=lambda x: pq.read_table(m[m.method_id==x].iloc[0].result_path).to_pandas()
x=m[m.method_id=="RSH_weighted"].iloc[0]; d=os.path.dirname(x.result_path); print(x.weight_contract,x.result_kind,x.result_path); print(os.listdir(d))
for f in glob.glob(d+"/*.json"): print(os.path.basename(f), open(f,encoding="utf-8").read()[:1800])
e=G("dyadic_component"); nb=defaultdict(set)
for a,b in zip(e.ego_id,e.alter_id): nb[a].add(b)
def rsh(i):
    s=0
    for b in nb[i]:
        for a in nb[i]:
            if a==b or a in nb[b]: continue           # binary m_ba = 1 when linked
            s+=sum(1 for h in nb[b] if a not in nb[h] and h!=a)/len(nb[b])
    return s/2
r=G("RSH_binary_sociocentric").set_index("node_id"); s=G("strength").set_index("node_id"); t=r[(r.degree>=2)&(r.degree<=12)].copy(); t["mine"]=[rsh(i) for i in t.index]; print("binary recompute maxdiff",(t.mine-t.RSH).abs().max(),len(t)); print("nodes with strength!=degree",int((s.strength!=s.degree).sum()),"of k>=2:",int((s[s.degree>=2].strength!=s[s.degree>=2].degree).sum()))
