"""Step 5: recompute every headline number of the V4.7 slides and compare it with the printed value."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import holes
from .config import ANNUAL, REFERENCE, RESULTS, YEARS
from .measure import scores
from .networks import load

SMALL_IS_BEST = {"constraint", "constraint_count", "ISH"}
MAIN = ("constraint", "P", "effective_size", "RSH", "RSH_average", "ISH", "efficiency", "PQ", "Q", "HIS", "MaxD", "degree", "strength_count", "constraint_count")


# PatentsView ids of the two institutions named in the slides
CNRS, CALIFORNIA = "7d46dab2-c28d-4974-9e52-c7fa2ae3ac16", "6ce04dde-f383-4923-8798-780d1a608ed6"


def oriented(table: pd.DataFrame) -> pd.DataFrame:
    """Same direction for all: larger means a better broker. Indexed by node id, which also breaks ties."""
    t = table.set_index("node_id").sort_index()
    return t.assign(**{c: -t[c] for c in SMALL_IS_BEST})


def top(t: pd.DataFrame, measure: str, n: int = 10) -> list[str]:
    return list(t[measure].dropna().sort_values(ascending=False, kind="stable").index[:n])


def rho(t: pd.DataFrame, x: str, y: str) -> float:
    d = t[[x, y]].dropna()
    return float(d[x].corr(d[y], method="spearman"))


def decile_jaccard(t: pd.DataFrame, x: str, y: str) -> float:
    """Share of nodes in both top-10% lists; ties at the cut are all kept."""
    d = t[[x, y]].dropna()
    cut = int(np.ceil(len(d) / 10))
    a, b = ({*d.index[d[c] >= d[c].nlargest(cut).iloc[-1]]} for c in (x, y))
    return len(a & b) / len(a | b)


def yearly() -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    tables = {y: oriented(scores("technology", f"year_{y}")) for y in YEARS}
    rows = [{"year": y, "rho_constraint_P": rho(t, "constraint", "P"), "rho_constraint_P_where_Q_defined": rho(t[t.Q.notna()], "constraint", "P"), "rho_constraint_Q": rho(t, "constraint", "Q"),
             "top10_same_P": len({*top(t, "constraint")} & {*top(t, "P")}), "top10_same_Q": len({*top(t, "constraint")} & {*top(t, "Q")}),
             "rho_binary_count": rho(t, "constraint", "constraint_count"), "top_decile_binary_count": decile_jaccard(t, "constraint", "constraint_count")}
            for y, t in tables.items()]
    return pd.DataFrame(rows).set_index("year"), tables


def coverage(window: str, chosen: list[str]) -> float:
    """Share of all holes that at least one chosen middleman touches."""
    net = load("technology", window)
    pairs, a = holes.hole_pairs(net), net.adj[np.flatnonzero(np.isin(net.ids, chosen))].toarray()
    return float(((a[:, pairs.a] * a[:, pairs.c]).sum(0) > 0).mean())


def technology_facts() -> dict[str, float]:
    table, by_year = yearly()
    table.to_csv(RESULTS / "yearly_agreement.csv", lineterminator="\n")
    t, pooled = by_year[2017], oriented(scores("technology", "pooled_2016_2025"))
    place = t[[*MAIN]].rank(ascending=False, method="min")
    place.sort_values("constraint").to_csv(RESULTS / "technology_ranks_2017.csv", lineterminator="\n")
    recent = range(2017, 2026)
    lists = {m: pd.Series([n for y in recent for n in top(by_year[y], m)]).value_counts() for m in ("constraint", "Q")}
    pd.DataFrame({(w, m): top(s, m) for w, s in ((2017, t), ("2016-2025", pooled)) for m in MAIN}, index=range(1, 11)).T.rename_axis(
        ["window", "measure"]).to_csv(RESULTS / "technology_top10.csv", lineterminator="\n")
    net = load("technology", "year_2017")
    pairs = holes.hole_pairs(net)
    group = by_year[2017].community.reindex(net.ids).values
    facts = {f"rho_constraint_P_{y}": table.rho_constraint_P_where_Q_defined[y] for y in YEARS} | {f"rho_constraint_Q_{y}": table.rho_constraint_Q[y] for y in YEARS}
    facts |= {f"top10_same_P_{y}": table.top10_same_P[y] for y in YEARS} | {f"top10_same_Q_{y}": table.top10_same_Q[y] for y in YEARS}
    facts |= {f"rho_2017_{m}": rho(t, "constraint", m) for m in ("Q", "efficiency", "RSH_average", "HIS", "PQ", "effective_size", "RSH", "P", "ISH", "degree")}
    facts |= {f"rank_{n}_{m}": place.loc[n, m] for n in ("B27J", "G02C") for m in ("constraint", "RSH", "RSH_average", "Q")}
    return facts | {
        "rho_2017_degree_Q": rho(t, "degree", "Q"), "top10_same_Q_pooled": len({*top(pooled, "constraint")} & {*top(pooled, "Q")}),
        "constraint_names_in_9_years": len(lists["constraint"]), "constraint_every_year": int((lists["constraint"] == 9).sum()),
        "Q_names_in_9_years": len(lists["Q"]), "Q_every_year": int((lists["Q"] == 9).sum()),
        "coverage_constraint_2017": coverage("year_2017", top(t, "constraint")), "coverage_Q_2017": coverage("year_2017", top(t, "Q")),
        "holes_between_communities_2017": float((group[pairs.a] != group[pairs.c]).mean()),
        "median_rho_binary_count": float(table.rho_binary_count.loc[2017:].median()),
        "median_top_decile_binary_count": float(table.top_decile_binary_count.loc[2017:].median())}


def hole_facts(full_lists: bool) -> dict[str, float]:
    tech, firm = holes.export("technology", False), holes.export("assignee", full_lists)
    h, linked = tech["h17"], tech["h17"][holes.LINKED] != "沒有"
    n, middle = h["有幾個中間人"], firm["m10"].set_index("編號")["身邊有幾個洞（P）"]
    facts = {f"filled_{lo}_{hi}": float(linked[n.between(lo, hi)].mean()) for lo, hi in ((1, 1), (2, 5), (6, 20), (21, 100), (101, 999))}
    pd.Series({**facts, "filled_all": float(linked.mean())}, name="share").to_csv(RESULTS / "holes_filled_later.csv", index_label="middlemen", lineterminator="\n")
    return facts | {
        "filled_all": float(linked.mean()), "tech_holes_2017": len(h), "tech_single_2017": int((n == 1).sum()), "tech_holes_pooled": len(tech["h10"]),
        "firm_holes_2017": len(firm["h17"]), "firm_single_2017": int((firm["h17"]["有幾個中間人"] == 1).sum()),
        "firm_holes_pooled": len(firm["h10"]), "firm_single_pooled": int((firm["h10"]["有幾個中間人"] == 1).sum()),
        "firm_perfect_Q_pooled": int((firm["m10"].Q == 1).sum()), "firm_holes_cnrs": int(middle[CNRS]), "firm_holes_california": int(middle[CALIFORNIA])}


def firm_facts() -> dict[str, float]:
    t = scores("assignee", "pooled_2016_2025")
    s, names = oriented(t), pd.read_parquet(ANNUAL / "assignee_names.parquet").set_index("assignee_id").name
    pd.DataFrame({m: list(names.reindex(top(s, m))) for m in MAIN}, index=range(1, 11)).T.rename_axis("measure").to_csv(
        RESULTS / "company_top10_pooled.csv", encoding="utf-8-sig", lineterminator="\n")
    yearly_rho = [rho(oriented(scores("assignee", f"year_{y}")), "constraint", "degree") for y in range(2017, 2026)]
    return {"firms_median_rho_constraint_degree": float(np.median(yearly_rho)), "firms_with_partner_pooled": len(t), "firms_pooled": len(load("assignee", "pooled_2016_2025").ids)}


def archive_facts() -> dict[str, float]:
    """Numbers that summarise the original 2,907 runs; read from the archived tables, not recomputed here."""
    runs = pd.read_csv(REFERENCE / "all_2907_results.csv", encoding="utf-8-sig")
    pairs = pd.read_csv(REFERENCE / "method_comparisons_7507.csv", encoding="utf-8-sig")
    valid = pairs[pairs.spearman_rho_best1.notna()]
    by_network = valid.groupby("network_layer").reversal_frequency.median()
    return {"runs": len(runs), "comparisons": len(pairs), "valid_comparisons": len(valid), "median_reversal": valid.reversal_frequency.median(),
            **{f"median_reversal_{k}": v for k, v in by_network.items()}}


def run(full_lists: bool = False) -> bool:
    RESULTS.mkdir(exist_ok=True)
    cohort = pd.read_csv(ANNUAL / "cohort.csv")
    got = {"patents": int(cohort.patents.sum()), **technology_facts(), **hole_facts(full_lists), **firm_facts(), **archive_facts()}
    printed = json.loads((REFERENCE / "slides_v4_7_numbers.json").read_text(encoding="utf-8"))
    rows = []
    for key, (value, digits, text, *correction) in printed.items():
        expected, result = (correction or [value])[0], float(got[key])
        same = abs(result - expected) <= 0.5 * 10 ** -digits + 1e-9 if digits else result == expected
        rows.append((text, value, round(result, digits + 2), same, "簡報有誤，以重算為準" if correction else "", key))
    table = pd.DataFrame(rows, columns=["結論", "簡報上的數字", "這次重算", "一致", "備註", "代號"])
    table.to_csv(RESULTS / "conclusions.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
    print(table.drop(columns="代號").to_string())
    print(f"{int(table['一致'].sum())} / {len(table)} headline numbers reproduced, including {int((table['備註'] != '').sum())} where the slide is known to be wrong")
    return bool(table["一致"].all())
