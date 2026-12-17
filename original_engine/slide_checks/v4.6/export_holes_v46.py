"""Export every structural hole (A-C pair) and every middleman to one Excel workbook. Read-only on the source networks."""
import json
import os

import numpy as np
import pandas as pd

ROOT = ("C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/"
        "implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208/networks/CPC_subclass_projection/")
OUT = os.path.dirname(os.path.abspath(__file__))
WHO = json.load(open(OUT + "/who_v46.json", encoding="utf-8"))
ZH = json.load(open(OUT + "/zh_names.json", encoding="utf-8"))
TITLES = WHO["titles"]


def name(code: str) -> str:
    return ZH.get(code) or TITLES.get(code, "").capitalize()


def load(window: str) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
    nodes = pd.read_parquet(f"{ROOT}{window}/NODES.parquet").sort_values("node_index")
    edges = pd.read_parquet(f"{ROOT}{window}/EDGES.parquet")
    adj = np.zeros((len(nodes),) * 2, np.int32)
    adj[edges.u, edges.v] = adj[edges.v, edges.u] = 1
    return nodes.node_id.values, adj, nodes


def first_links() -> dict:
    seen = {}
    for year in range(2018, 2026):
        ids, adj, _ = load(f"year_{year}")
        for u, v in zip(*np.nonzero(np.triu(adj))):
            seen.setdefault(tuple(sorted((ids[u], ids[v]))), year)
    return seen


def holes(window: str, later: dict | None) -> pd.DataFrame:
    ids, adj, nodes = load(window)
    size, k, common = nodes.membership_count.values, adj.sum(1), adj @ adj
    order = np.argsort(-size, kind="stable")
    iu = np.triu_indices(len(ids), 1)
    keep = (adj[iu] == 0) & (common[iu] > 0)
    rows = []
    for a, c in zip(iu[0][keep], iu[1][keep]):
        mids = order[(adj[a, order] & adj[c, order]) == 1]
        n = len(mids)
        row = [ids[a], name(ids[a]), int(size[a]), ids[c], name(ids[c]), int(size[c]), n,
               "、".join(f"{name(ids[j])[:24]}({ids[j]})" for j in mids[:5]), round(1 / n, 4), round(1 - 0.5 * (n / k[a] + n / k[c]), 4)]
        if later is not None:
            row.append(later.get(tuple(sorted((ids[a], ids[c]))), "沒有"))
        row.append("是" if "Y" in (ids[a][0], ids[c][0]) else "")
        rows.append(row)
    cols = ["A 代碼", "A 技術", "A 專利數", "C 代碼", "C 技術", "C 專利數", "有幾個中間人", "中間人（專利最多的5個）", "Q 的算法：1/n", "RSH 的算法：洞多深"]
    cols += (["後來哪一年連上(2018–2025)"] if later is not None else []) + ["含 Y 開頭標籤"]
    d = pd.DataFrame(rows, columns=cols)
    return d.assign(m=d[["A 專利數", "C 專利數"]].min(axis=1)).sort_values("m", ascending=False).drop(columns="m")


def brokers(window: str) -> pd.DataFrame:
    ids, adj, nodes = load(window)
    common = adj @ adj
    top = {m: {r[0]: i + 1 for i, r in enumerate(WHO["res"][window]["top"][m][:10])} for m in ("Constraint", "Q")}
    rows = []
    for i, code in enumerate(ids):
        nb = np.flatnonzero(adj[i])
        sub, cm = adj[np.ix_(nb, nb)], common[np.ix_(nb, nb)]
        gap = np.triu(sub == 0, 1)
        p = int(gap.sum())
        rows.append([code, name(code), int(nodes.membership_count.values[i]), len(nb), p, int((cm[gap] == 1).sum()),
                     round(float((1 / cm[gap]).mean()), 4) if p else None, top["Constraint"].get(code, ""), top["Q"].get(code, "")])
    return pd.DataFrame(rows, columns=["代碼", "技術", "專利數", "往來對象數", "身邊有幾個洞（P）", "只有它接得到的洞", "Q", "Constraint 前10名", "Q 前10名"]).sort_values("身邊有幾個洞（P）", ascending=False)


h17, h10 = holes("year_2017", first_links()), holes("pooled_2016_2025", None)
b17 = brokers("year_2017")
assert len(h17) == 169066 and len(h10) == 141196, (len(h17), len(h10))
ref = {r[0]: r[2] for r in WHO["res"]["year_2017"]["top"]["Q"]}
assert all(abs(b17.set_index("代碼").Q[c] - v) < 1e-3 for c, v in ref.items()), ref
assert (h17["有幾個中間人"] == 1).sum() == 6858 == b17["只有它接得到的洞"].sum()
note = pd.DataFrame({"說明": [
    "洞＝一對技術 A 和 C：同一時期沒有任何專利同時標到這兩類，但至少有一個技術 B 和兩邊都有連線。",
    "中間人＝那個 B。一個洞可以有很多中間人，一個中間人身邊也可以有很多洞。",
    "「2017年的洞」「十年合併的洞」：一列就是一個洞。預設排序是兩邊專利都多的排前面，可自行篩選。",
    "「2017年的中間人」：一列是一個技術，列出它身邊有幾個洞，以及是否進入 Constraint、Q 的前10名。",
    "洞多深：1 最深，表示兩邊的往來對象完全不重疊；依 Burt (2015) 原式逐對計算，取兩個方向的平均。",
    "中文名稱是我們自己的簡譯；沒有中文的用官方英文標題。Y 開頭是跨領域標籤，不是真正的技術，建議先篩掉。",
    "沒有連上不等於有商業機會，可能只是兩個技術本來就不需要結合。",
    "資料：PatentsView 技術分類檔，技術大類網絡。"]})
path = OUT + "/結構洞完整清單.xlsx"
with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
    for sheet, d in {"說明": note, "2017年的洞": h17, "2017年的中間人": b17, "十年合併的洞": h10}.items():
        d.to_excel(xw, sheet_name=sheet, index=False)
        ws = xw.sheets[sheet]
        ws.freeze_panes(1, 0)
        if sheet == "說明":
            ws.set_column(0, 0, 110)
            continue
        ws.autofilter(0, 0, len(d), len(d.columns) - 1)
        for j, c in enumerate(d.columns):
            ws.set_column(j, j, 60 if c.startswith("中間人") else 26 if "技術" in c else 15)
print(os.path.getsize(path), h17.head(4).to_string(), b17.head(3).to_string())
