"""Export every structural hole between companies (co-assignee network). Read-only on the source networks.

Usage: python export_firm_holes_v46.py [output folder]   (default: this file's folder, which must hold assignee_names.parquet)
"""
import os
import re
import sys

import numpy as np
import pandas as pd
import scipy.sparse as sp

ROOT = ("C:/NTUST_PAPER/outputs/00_CURRENT/STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202/revision_20261203/"
        "implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208/networks/"
        "assignee_patent_incidence/")
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
TOP_MIDDLEMEN = 5
EXCEL_MIN_PATENTS = 50
CSV_SPLIT_PATENTS = 5
EXCEL_ROWS = 1_048_575
# PatentsView files Samsung Electronics and Samsung Display under one assignee id, named after the latter.
RELABEL = {"SAMSUNG DISPLAY CO., LTD.": "SAMSUNG（三星電子與三星顯示器，資料庫同一編號）"}
GENERIC = {"THE", "UNIVERSITY", "NATIONAL", "CHINA", "GENERAL", "BEIJING", "SHANGHAI", "SHENZHEN", "INSTITUTE", "UNITED", "AMERICAN",
           "KOREA", "JAPAN", "TAIWAN", "TOKYO", "NEW", "ADVANCED", "INTERNATIONAL", "GUANGDONG", "ZHEJIANG", "JIANGSU", "HANGZHOU", "SOUTH",
           "NORTH", "CENTRE", "CENTER", "FIRST", "GLOBAL", "STATE", "COLLEGE", "RESEARCH", "INDUSTRY", "KOREAN", "SEOUL", "WUHAN", "NANJING"}


def load(window: str) -> tuple[pd.DataFrame, sp.csr_matrix]:
    nodes = pd.read_parquet(f"{ROOT}{window}/NODES.parquet").sort_values("node_index").reset_index(drop=True)
    inc = pd.read_parquet(f"{ROOT}{window}/INCIDENCE.parquet")
    rows = inc.patent_id.astype("category").cat.codes.values
    b = sp.csr_matrix((np.ones(len(inc), np.int32), (rows, inc.node_index)), shape=(rows.max() + 1, len(nodes)))
    adj = (b.T @ b).tocsr()
    adj.setdiag(0)
    adj.eliminate_zeros()
    adj.data[:] = 1
    adj.sort_indices()
    return nodes, adj


def first_links() -> dict:
    seen = {}
    for year in range(2018, 2026):
        nodes, adj = load(f"year_{year}")
        ids, upper = nodes.node_id.values, sp.triu(adj, 1).tocoo()
        for u, v in zip(upper.row, upper.col):
            seen.setdefault(tuple(sorted((ids[u], ids[v]))), year)
    return seen


def lead_word(name: str) -> str:
    words = re.findall(r"[A-Z0-9&]{3,}", name.upper())
    return words[0] if words and words[0] not in GENERIC else ""


def holes(window: str, names: dict, later: dict | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    nodes, adj = load(window)
    ids, size = nodes.node_id.values, nodes.membership_count.values
    label = np.array([str(names.get(i, i)) for i in ids], dtype=object)
    lead = [lead_word(x) for x in label]
    k = np.diff(adj.indptr)
    nbr = [adj.indices[adj.indptr[i]:adj.indptr[i + 1]] for i in range(len(ids))]
    two = (adj @ adj).tocsr()
    two.setdiag(0)
    pair = sp.triu(two - two.multiply(adj), 1).tocoo()
    pair.eliminate_zeros()
    p, only, share = np.zeros(len(ids), np.int64), np.zeros(len(ids), np.int64), np.zeros(len(ids))
    rows = []
    for a, c, n in zip(pair.row, pair.col, pair.data.astype(int)):
        mids = np.intersect1d(nbr[a], nbr[c], assume_unique=True)
        if len(mids) != n:
            raise ValueError(f"middleman count mismatch {ids[a]} {ids[c]}")
        p[mids] += 1
        share[mids] += 1 / n
        if n == 1:
            only[mids] += 1
        if size[c] > size[a]:
            a, c = c, a
        best = mids[np.argsort(-size[mids], kind="stable")][:TOP_MIDDLEMEN]
        row = [label[a], size[a], label[c], size[c], n, "、".join(label[m] for m in best), round(1 / n, 4),
               round(1 - 0.5 * (n / k[a] + n / k[c]), 4)]
        if later is not None:
            row.append(later.get(tuple(sorted((ids[a], ids[c]))), "沒有"))
        rows.append([*row, "是" if lead[a] and lead[a] == lead[c] else "", ids[a], ids[c]])
    cols = ["A 公司／機構", "A 專利數", "C 公司／機構", "C 專利數", "有幾個中間人", "中間人（專利最多的5個）", "Q 的算法：1/n", "RSH 的算法：洞多深"]
    cols += ["後來哪一年有共同專利(2018–2025)"] if later is not None else []
    table = pd.DataFrame(rows, columns=[*cols, "名稱開頭相同（可能同集團）", "A 編號", "C 編號"])
    table = table.sort_values(["C 專利數", "A 專利數"], ascending=False, kind="stable").reset_index(drop=True)
    has = p > 0
    mid = pd.DataFrame({"公司／機構": label[has], "專利數": size[has], "合作對象數": k[has], "身邊有幾個洞（P）": p[has],
                        "只有它接得到的洞": only[has], "Q": (share[has] / p[has]).round(4), "PQ": share[has].round(2), "編號": ids[has]})
    return table, mid.sort_values("身邊有幾個洞（P）", ascending=False).reset_index(drop=True)


def check(h17: pd.DataFrame, m17: pd.DataFrame, h10: pd.DataFrame, m10: pd.DataFrame) -> None:
    assert (len(h17), len(h10)) == (76439, 1713380), (len(h17), len(h10))
    assert (h17["有幾個中間人"] == 1).sum() == 69860 and (h10["有幾個中間人"] == 1).sum() == 1466550
    assert m17["身邊有幾個洞（P）"].sum() == 84477 == h17["有幾個中間人"].sum()
    assert m10["身邊有幾個洞（P）"].sum() == 2102165 == h10["有幾個中間人"].sum()
    by_name = m10.set_index("公司／機構")["身邊有幾個洞（P）"]
    assert m10["身邊有幾個洞（P）"].iloc[0] == 363804 and m10["身邊有幾個洞（P）"].iloc[1] == 145014, by_name.head(3).to_dict()
    assert (m17["身邊有幾個洞（P）"] == 561).any()


def notes(total: int, kept: int) -> pd.DataFrame:
    return pd.DataFrame({"說明": [
        "洞＝兩家公司 A 和 C：同一時期沒有任何一件美國專利共同掛名，但至少有一家 B 和兩邊都有共同掛名的專利。",
        "中間人＝那個 B。大學、研究機構、個人專利權人也算在內，標「(個人)」的是個人。",
        "「2017年公司的洞」：全部 76,439 個，一列一個。",
        f"「十年合併_兩邊{EXCEL_MIN_PATENTS}件以上」：2016–2025 合併共有 {total:,} 個洞，超過 Excel 一張表 1,048,576 列的上限，所以這裡只放兩邊都有 {EXCEL_MIN_PATENTS} 件以上專利的 {kept:,} 個。",
        f"完整名單在同資料夾兩個 CSV：「公司的洞_十年合併_1」是兩邊都有 {CSV_SPLIT_PATENTS} 件以上；「公司的洞_十年合併_2」是剩下的。兩個加起來就是全部，都可以直接用 Excel 開。",
        "洞多深：1 最深，表示兩邊的合作對象完全不重疊；依 Burt (2015) 原式逐對計算，再取兩個方向的平均（取平均是我們的做法）。",
        "「名稱開頭相同」只比對第一個英文字，用來提醒可能是同集團的子公司，不是正式的集團關係。空白不代表一定沒有關係。",
        "公司編號與名稱沿用 PatentsView 的整理結果：例如三星電子和三星顯示器被併成同一個編號；同集團的其他子公司則沒有合併。",
        "只看得到美國專利上的共同掛名。沒有共同專利，不代表兩家公司沒有合作、買賣或授權，也不代表有合作機會。",
        "資料：PatentsView 專利權人檔，2016–2025 年核准的發明專利。"]})


def write_excel(path: str, sheets: dict) -> None:
    with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
        for name, d in sheets.items():
            assert len(d) <= EXCEL_ROWS, name
            d.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes(1, 0)
            if name == "說明":
                ws.set_column(0, 0, 130)
                continue
            ws.autofilter(0, 0, len(d), len(d.columns) - 1)
            for j, c in enumerate(d.columns):
                ws.set_column(j, j, 60 if c.startswith("中間人") else 38 if "公司" in c else 16)


def main() -> None:
    table = pd.read_parquet(OUT + "/assignee_names.parquet")
    names = {i: RELABEL.get(n, n) for i, n in table.iloc[:, 0].items()}
    h17, m17 = holes("year_2017", names, first_links())
    h10, m10 = holes("pooled_2016_2025", names, None)
    check(h17, m17, h10, m10)
    low = h10[["A 專利數", "C 專利數"]].min(axis=1)
    kept = h10[low >= EXCEL_MIN_PATENTS]
    parts = {1: h10[low >= CSV_SPLIT_PATENTS], 2: h10[low < CSV_SPLIT_PATENTS]}
    for i, d in parts.items():
        assert len(d) <= EXCEL_ROWS
        d.to_csv(f"{OUT}/公司的洞_十年合併_{i}_{'兩邊5件以上' if i == 1 else '其餘'}.csv", index=False, encoding="utf-8-sig")
    write_excel(OUT + "/公司的洞完整清單.xlsx", {
        "說明": notes(len(h10), len(kept)), "2017年公司的洞": h17, "2017年的中間人": m17,
        f"十年合併_兩邊{EXCEL_MIN_PATENTS}件以上": kept, "十年合併的中間人": m10})
    print("excel pooled", len(kept), "csv", {i: len(d) for i, d in parts.items()}, "middlemen", len(m17), len(m10))
    linked = h17["後來哪一年有共同專利(2018–2025)"] != "沒有"
    same = "名稱開頭相同（可能同集團）"
    print("2017 later linked", linked.sum(), round(linked.mean(), 4), "same lead", (h17[same] == "是").sum(), (h10[same] == "是").sum())
    print("names missing", h10["A 公司／機構"].eq(h10["A 編號"]).sum() + h10["C 公司／機構"].eq(h10["C 編號"]).sum())
    for d in (h17, h10, m17, m10):
        print(d.head(8).iloc[:, :6].to_string(), "\n")


if __name__ == "__main__":
    main()
