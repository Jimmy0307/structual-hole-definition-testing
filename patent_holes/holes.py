"""List every structural hole and every middleman of a window, and write the Excel / CSV lists.

Hole: two nodes A and C with no tie in the window but at least one node tied to both. That node is a middleman.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .config import ANNUAL, RESULTS, YEARS
from .networks import Network, load

LOG = logging.getLogger(__name__)
LISTS = RESULTS / "hole_lists"
LINKED = "後來哪一年連上(2018–2025)"
SHOWN_MIDDLEMEN = 5
EXCEL_MIN_PATENTS = 50
CSV_SPLIT_PATENTS = 5
# PatentsView files Samsung Electronics and Samsung Display under one id, named after the latter.
RELABEL = {"SAMSUNG DISPLAY CO., LTD.": "SAMSUNG（三星電子與三星顯示器，資料庫同一編號）"}
GENERIC = {"THE", "UNIVERSITY", "NATIONAL", "CHINA", "GENERAL", "BEIJING", "SHANGHAI", "SHENZHEN", "INSTITUTE", "UNITED", "AMERICAN", "KOREA", "JAPAN", "TAIWAN", "TOKYO", "NEW", "ADVANCED", "INTERNATIONAL", "GUANGDONG", "ZHEJIANG", "JIANGSU", "HANGZHOU", "SOUTH", "NORTH", "CENTRE", "CENTER", "FIRST", "GLOBAL", "STATE", "COLLEGE", "RESEARCH", "INDUSTRY", "KOREAN", "SEOUL", "WUHAN", "NANJING"}


def labels(layer: str) -> Callable[[np.ndarray], np.ndarray]:
    if layer == "technology":
        zh = json.loads((ANNUAL.parent / "technology_names_zh.json").read_text(encoding="utf-8"))
        return lambda ids: np.array([f"{zh[i]} {i}" if i in zh else i for i in ids], dtype=object)
    names = pd.read_parquet(ANNUAL / "assignee_names.parquet").set_index("assignee_id").name
    return lambda ids: names.reindex(ids).map(lambda x: RELABEL.get(x, x)).values.astype(object)


def hole_pairs(net: Network) -> pd.DataFrame:
    """Positions of both ends of every hole, the number of middlemen and the depth of the hole.

    Depth is the pair term of Burt (2015) averaged over both directions; the averaging is our choice.
    """
    two = (net.adj @ net.adj).tocsr()
    two.setdiag(0)
    gap = sp.triu(two - two.multiply(net.adj), 1).tocoo()
    gap.eliminate_zeros()
    n, k = gap.data.astype(int), net.degree
    d = pd.DataFrame({"a": gap.row, "c": gap.col, "middlemen": n, "depth": 1 - 0.5 * (n / k[gap.row] + n / k[gap.col])})
    return d.sort_values(["a", "c"], ignore_index=True)


def first_links(layer: str, after: int = 2017) -> dict[tuple[str, str], int]:
    """First later year in which a pair is tied."""
    seen: dict[tuple[str, str], int] = {}
    for year in (y for y in YEARS if y > after):
        net = load(layer, f"year_{year}")
        up = sp.triu(net.adj, 1).tocoo()
        for pair in zip(net.ids[up.row], net.ids[up.col]):
            seen.setdefault(pair, year)
    return seen


def lead_word(name: str) -> str:
    words = re.findall(r"[A-Z0-9&]{3,}", name.upper())
    return words[0] if words and words[0] not in GENERIC else ""


def list_holes(net: Network, later: dict[tuple[str, str], int] | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Readable table of all holes and table of all middlemen."""
    pairs, size, name = hole_pairs(net), net.patents, labels(net.layer)(net.ids)
    near = [set(net.adj.indices[net.adj.indptr[i]:net.adj.indptr[i + 1]].tolist()) for i in range(len(net.ids))]
    around, only, share = np.zeros(len(near), int), np.zeros(len(near), int), np.zeros(len(near))
    shown = []
    for a, c, n in zip(pairs.a, pairs.c, pairs.middlemen):
        mids = np.fromiter(near[a] & near[c], int)
        around[mids] += 1
        share[mids] += 1 / n
        only[mids] += n == 1
        best = mids[np.lexsort((mids, -size[mids]))][:SHOWN_MIDDLEMEN]
        shown.append("、".join(name[best]))
    swap = size[pairs.c.values] > size[pairs.a.values]
    a, c = np.where(swap, pairs.c, pairs.a), np.where(swap, pairs.a, pairs.c)
    table = pd.DataFrame({"A": name[a], "A 專利數": size[a], "C": name[c], "C 專利數": size[c], "有幾個中間人": pairs.middlemen,
                          f"中間人（專利最多的{SHOWN_MIDDLEMEN}個）": shown, "Q 的算法：1/n": (1 / pairs.middlemen).round(4),
                          "RSH 的算法：洞多深": pairs.depth.round(4)})
    if later is not None:
        table[LINKED] = [later.get(p, "沒有") for p in zip(net.ids[pairs.a], net.ids[pairs.c])]
    if net.layer == "technology":
        table["含 Y 開頭標籤"] = np.where([x[0] == "Y" or y[0] == "Y" for x, y in zip(net.ids[a], net.ids[c])], "是", "")
    else:
        lead = np.array([lead_word(x) for x in name], dtype=object)
        table["名稱開頭相同（可能同集團）"] = np.where((lead[a] == lead[c]) & (lead[a] != ""), "是", "")
        table["A 編號"], table["C 編號"] = net.ids[a], net.ids[c]
    table = table.sort_values(["C 專利數", "A 專利數"], ascending=False, kind="stable", ignore_index=True)
    on = around > 0
    middle = pd.DataFrame({"中間人": name[on], "專利數": size[on], "往來對象數": net.degree[on], "身邊有幾個洞（P）": around[on],
                           "只有它接得到的洞": only[on], "Q": (share[on] / around[on]).round(4), "PQ": share[on].round(2), "編號": net.ids[on]})
    return table, middle.sort_values("身邊有幾個洞（P）", ascending=False, kind="stable", ignore_index=True)


def write_excel(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="xlsxwriter") as book:
        book.book.set_properties({"created": datetime(2026, 12, 17)})  # fixed, so identical content gives an identical file
        for title, d in sheets.items():
            d.to_excel(book, sheet_name=title, index=False)
            sheet = book.sheets[title]
            sheet.freeze_panes(1, 0)
            if title == "說明":
                sheet.set_column(0, 0, 120)
                continue
            sheet.autofilter(0, 0, len(d), len(d.columns) - 1)
            for j, column in enumerate(d.columns):
                sheet.set_column(j, j, 60 if column.startswith("中間人（") else 36 if column in ("A", "C", "中間人") else 16)


NOTES = {
    "technology": ["洞＝兩類技術 A 和 C：同一時期沒有任何專利同時標到這兩類，但至少有一類技術 B 和兩邊都有連線。中間人＝那個 B。",
                   "Y 開頭是跨領域標籤，不是真正的技術，建議先篩掉。中文名稱是我們的簡譯；沒有中文的只列代碼。"],
    "assignee": ["洞＝兩家機構 A 和 C：同一時期沒有任何一件美國專利共同掛名，但至少有一家 B 和兩邊都有共同掛名的專利。中間人＝那個 B。",
                 f"十年合併共有 171 萬個洞，超過 Excel 列數上限，這裡只放兩邊都有 {EXCEL_MIN_PATENTS} 件以上專利的。完整名單：python run.py conclude --full-lists",
                 "「名稱開頭相同」只比對第一個英文字，用來提醒可能是同集團，不是正式的集團關係。標「(個人)」的是個人專利權人。",
                 "公司編號與名稱沿用 PatentsView：例如三星電子和三星顯示器是同一個編號；同集團的其他子公司沒有合併。"]}
COMMON_NOTES = ["洞多深：1 最深，表示兩邊的往來對象完全不重疊；依 Burt (2015) 原式逐對計算，再取兩個方向的平均（取平均是我們的做法）。",
                "沒有連線不等於有商業機會；也可能本來就不需要往來，或有合作但沒有共同專利。", "資料：PatentsView，2016–2025 年核准的美國發明專利。"]


def export(layer: str, full: bool) -> dict[str, pd.DataFrame]:
    """Write the lists of one network and return them for the conclusion checks."""
    h17, m17 = list_holes(load(layer, "year_2017"), first_links(layer))
    h10, m10 = list_holes(load(layer, "pooled_2016_2025"), None)
    LISTS.mkdir(parents=True, exist_ok=True)
    low = h10[["A 專利數", "C 專利數"]].min(axis=1)
    kept, title, file = (h10, "十年合併的洞", "技術之間的洞.xlsx") if layer == "technology" else (
        h10[low >= EXCEL_MIN_PATENTS], f"十年合併_兩邊{EXCEL_MIN_PATENTS}件以上", "公司之間的洞.xlsx")
    write_excel(LISTS / file, {"說明": pd.DataFrame({"說明": NOTES[layer] + COMMON_NOTES}), "2017年的洞": h17, "2017年的中間人": m17,
                               title: kept, "十年合併的中間人": m10})
    if full and layer == "assignee":
        for part, d in (("1_兩邊5件以上", h10[low >= CSV_SPLIT_PATENTS]), ("2_其餘", h10[low < CSV_SPLIT_PATENTS])):
            d.to_csv(LISTS / f"公司之間的洞_十年合併_{part}.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
    LOG.info("%s: %s holes in 2017, %s pooled", layer, f"{len(h17):,}", f"{len(h10):,}")
    return {"h17": h17, "m17": m17, "h10": h10, "m10": m10}
