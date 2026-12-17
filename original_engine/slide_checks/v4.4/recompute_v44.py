"""V4.4 投影片數字重算：只讀 v4_20261214_r2 與已接受結果，輸出 deck_numbers.json。"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path("C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/"
            "implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208")
RUN = ROOT / "v4_disagreement/runs/v4_20261214_r2"
LAYER = "CPC_subclass_projection"
DIAG = {"redundancy","constraint_maximum_conjecture_binary","constraint_minimum_binary","covariance_variance_attribution",
        "inverse_degree_effect","three_term_decomposition","triadic_quadratic_components","JS_seven_binary_O1",
        "JS_seven_count_O1","normalized_constraint_binary"}

def accepted(method, year, col):
    return pd.read_parquet(ROOT/f"accepted/{method}@{LAYER}/year_{year}/RESULT.parquet").set_index("node_id")[col]

def network(year):
    d = ROOT/f"networks/{LAYER}/year_{year}"
    n = pd.read_parquet(d/"NODES.parquet").sort_values("node_index"); e = pd.read_parquet(d/"EDGES.parquet")
    a = np.zeros((len(n),)*2); a[e.u, e.v] = 1; a[e.v, e.u] = 1
    return list(n.node_id), a

def measures(a, ids):
    k = a.sum(1); p = a/np.where(k > 0, k, 1)[:, None]; cn = a@a
    t = np.einsum("ij,ij->i", cn, a)/2; P = k*(k-1)/2 - t
    w = np.where(cn > 0, 1/np.where(cn > 0, cn, 1), 0)*(1-a); np.fill_diagonal(w, 0)
    PQ = np.einsum("ij,ij->i", a@w, a)/2
    return pd.DataFrame({"k": k, "C": (((p+p@p)**2)*a).sum(1), "P": P, "PQ": PQ,
                         "Q": np.where(P > 0, PQ/np.where(P > 0, P, 1), np.nan)}, index=ids), cn

def top(x, c, n=10): return list((x[c].nsmallest(n) if c == "C" else x[c].nlargest(n)).index)
def compare(x):
    z = x.dropna()
    return {"n": len(x), "rho_CQ": (-z.C).corr(z.Q, method="spearman"), "rho_CP": (-z.C).corr(z.P, method="spearman"),
            "top10_CQ": len(set(top(x,"C")) & set(top(x,"Q"))), "top10_CP": len(set(top(x,"C")) & set(top(x,"P")))}

def overall():
    d = pd.read_csv(RUN/"V4_MEASUREMENT_AGREEMENT.csv", encoding="utf-8-sig", low_memory=False)
    f = lambda x: {"n": len(x), "n_valid": int(x.spearman_rho_best1.notna().sum()), "rho": x.spearman_rho_best1.median(), "rev": x.reversal_frequency.median()}
    red = (d.method_a == "redundancy") | (d.method_b == "redundancy")
    core = ~d.method_a.isin(DIAG) & ~d.method_b.isin(DIAG)
    return {"all": f(d), "no_redundancy": f(d[~red]), "core": f(d[core]), "any_reversal": int((d.discordant_pairs > 0).sum()),
            "methods": len(set(d.method_a) | set(d.method_b)), "layer": {k: f(g) for k, g in d.groupby("network_layer")}}

def gaps(a, cn, ids, sets):
    ix = {n: i for i, n in enumerate(ids)}; iu = np.triu_indices(len(ids), 1); op = (a[iu] == 0) & (cn[iu] > 0)
    g = {s: ((a[[ix[i] for i in b]].T@a[[ix[i] for i in b]])[iu] > 0) & op for s, b in sets.items()}
    return {"open": int(op.sum()), "C": int(g["C"].sum()), "Q": int(g["Q"].sum()), "both": int((g["C"] & g["Q"]).sum()),
            "union": int((g["C"] | g["Q"]).sum())}

def main(out):
    res = {"overall": overall(), "years": {}, "max_abs_error": {}}
    for y in range(2016, 2026):
        ids, a = network(y); x, cn = measures(a, ids)
        if y > 2016:  # 2016 的 Constraint/Q 為歷史沿用，V4 無新接受檔，只用重算值
            res["max_abs_error"][y] = max(float(np.nanmax(np.abs(x[c]-accepted(m, y, s).reindex(x.index))))
                for c, m, s in [("C","constraint_binary","constraint"),("P","P","P"),("Q","Q","Q"),("PQ","PQ","PQ")])
        row = compare(x); row["edges"] = int(a.sum()/2); row["rho_kC"] = x.k.corr(-x.C, method="spearman"); row["rho_kQ"] = x.dropna().k.corr(x.dropna().Q, method="spearman")
        keep = [not i.startswith("Y") for i in ids]; w, _ = measures(a[np.ix_(keep, keep)], [i for i in ids if i[0] != "Y"])
        row["noY"] = compare(w[w.k > 0]); row["gaps"] = gaps(a, cn, ids, {"C": top(x,"C"), "Q": top(x,"Q")})
        for lo in (30, 54, 111): row[f"k{lo}"] = compare(x[x.k >= lo])
        res["years"][y] = row
    y = 2017; A = lambda m, c: accepted(m, y, c)
    v = pd.DataFrame({"k": A("P","degree"), "Constraint": A("constraint_binary","constraint"), "ISH": A("ISH_degree_weighted","ISH"), "P": A("P","P"),
        "RSH": A("RSH_binary_sociocentric","RSH"), "RSHn": A("RSH_binary_sociocentric","RSH_normalized"), "Q": A("Q","Q"), "PQ": A("PQ","PQ"),
        "Efficiency": A("efficiency","efficiency"), "HIS": A("HIS","HIS_score")}); v["ES"] = v.Efficiency*v.k
    s = v.copy(); s["Constraint"] *= -1; s["ISH"] *= -1; r = s.rank(ascending=False, method="min")
    res["rho_vs_constraint_2017"] = {c: s.Constraint.corr(s[c], method="spearman") for c in s if c != "Constraint"}
    res["rho_P_Q_2017"] = s.P.corr(s.Q, method="spearman")
    res["cases"] = {n: {"score": v.loc[n].to_dict(), "rank": r.loc[n].to_dict()} for n in ("B27J", "G02C")}
    res["top10"] = {c: [[n, int(v.k[n]), int(r.Constraint[n]), int(r.Q[n])] for n in r[c].nsmallest(10).index] for c in ("Constraint", "Q")}
    res["scatter"] = [[n, int(v.k[n]), int(r.Constraint[n]), None if np.isnan(r.Q[n]) else int(r.Q[n])] for n in v.index]
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    return res

if __name__ == "__main__":
    r = main(Path(__file__).with_name("deck_numbers.json"))
    print({k: v for k, v in r.items() if k not in ("scatter", "years")})
    for y, q in r["years"].items(): print(y, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in q.items() if k in ("rho_CQ","rho_CP","top10_CQ","top10_CP","gaps","rho_kC","rho_kQ")})
