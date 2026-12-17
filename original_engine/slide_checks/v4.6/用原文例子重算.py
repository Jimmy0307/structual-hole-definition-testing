"""Recompute the worked examples printed in the original papers with the formulas exactly as our slides state them.

Every expected number below is copied from the paper page named beside it. Nothing here uses the research code.
"""
import itertools
import json
import math
import sys

Graph = dict[str, set[str]]


def graph(edges: list[tuple[str, str]]) -> Graph:
    g: Graph = {}
    for a, b in edges:
        g.setdefault(a, set()).add(b)
        g.setdefault(b, set()).add(a)
    return g


def star(n: int) -> list[tuple[str, str]]:
    return [("ego", f"a{i}") for i in range(n)]


def complete(n: int) -> Graph:
    return graph(star(n) + [(f"a{i}", f"a{j}") for i, j in itertools.combinations(range(n), 2)])


def shadow(n: int) -> Graph:
    return graph(star(n) + [("a0", f"a{i}") for i in range(1, n)])


def dyadic(g: Graph, i: str, w=lambda g, a, b: 1) -> dict[str, float]:
    """Slide 9: (p_ij + sum_q p_iq p_qj)^2 for each contact j."""
    p = lambda a, b: w(g, a, b) / sum(w(g, a, x) for x in g[a])
    return {j: (p(i, j) + sum(p(i, q) * p(q, j) for q in g[i] & g[j])) ** 2 for j in g[i]}


def constraint(g: Graph, i: str, **kw) -> float:
    return sum(dyadic(g, i, **kw).values())


def ish(g: Graph, i: str) -> float:
    return constraint(g, i, w=lambda g, a, b: len(g[a]) + len(g[b]))


def hierarchy(g: Graph, i: str) -> float:
    c, n = dyadic(g, i), len(g[i])
    mean = sum(c.values()) / n
    return sum(v / mean * math.log(v / mean) for v in c.values()) / (n * math.log(n))


def ties(g: Graph, i: str) -> int:
    return sum(b in g[a] for a, b in itertools.combinations(sorted(g[i]), 2))


def effective_size(g: Graph, i: str) -> float:
    return len(g[i]) - 2 * ties(g, i) / len(g[i])


def holes(g: Graph, i: str, local: bool = False) -> list[int]:
    """Number of middlemen n(a,c) for every unconnected pair around i; local = count only inside i's circle."""
    inside = g[i] | {i}
    return [len(g[a] & g[c] & inside) if local else len(g[a] & g[c]) for a, c in itertools.combinations(sorted(g[i]), 2) if c not in g[a]]


def closed_four_paths(member: dict[str, set[str]]) -> tuple[int, int]:
    """Slide 12 (Opsahl): closed / all 4-paths a-p-i-q-b; closed when a and b share a further group."""
    total = closed = 0
    for i in member:
        for p, q in itertools.permutations(member[i], 2):
            for a, b in itertools.product(member, repeat=2):
                if a < b and len({a, b, i}) == 3 and p in member[a] and q in member[b]:
                    total += 1
                    closed += bool((member[a] & member[b]) - {p, q})
    return closed, total


def one_mode_closure(member: dict[str, set[str]]) -> float:
    g = {a: {b for b in member if b != a and member[a] & member[b]} for a in member}
    two = [(b, c) for a in g for b, c in itertools.combinations(sorted(g[a]), 2)]
    return sum(c in g[b] for b, c in two) / len(two)


def normalised(c: float, n: int) -> float:
    top = (2 * n - 1) ** 2 / n ** 3 if n < 8 else (n + 1) ** 2 * (n * n + 4 * n - 4) / (4 * n ** 4)
    return (c - 1 / n) / (top - 1 / n)


def eq5(c: float, n: int) -> float:
    return n * n * (n * c - 1) / (3 * n * n - 4 * n + 1) if n < 8 else 4 * n ** 3 * (n * c - 1) / ((n - 1) * (n ** 3 + 3 * n * n + 8 * n + 4))


BORGATTI = graph([tuple(x) for x in ("AB", "AE", "AF", "AG", "BD", "BG", "CG", "DG", "EG", "FG")])
YU = graph([("1", "10"), ("1", "4"), ("2", "4"), ("3", "4"), ("4", "5"), ("5", "10"), ("5", "6"), ("6", "10"), ("6", "7"), ("7", "8"), ("7", "9")])
YU_SH = dict(zip(map(str, range(1, 11)), (.5, 1, 1, .25, .5062, .5062, .3333, 1, 1, .5062)))
YU_ISH = dict(zip(map(str, range(1, 11)), (.5041, 1, 1, .2552, .4956, .5069, .3469, 1, 1, .5236)))
EB05 = graph([("1", "2"), ("1", "3"), ("1", "4"), ("1", "5"), ("2", "3"), ("3", "4")])
EB20 = {2: (1.125, 1.125), 3: (.926, .840), 4: (.766, .684), 5: (.648, .590), 6: (.560, .529), 7: (.493, .486), 8: (.439, .455), 9: (.396, .431), 10: (.361, .411)}
OPSAHL = {"1": {"A", "B"}, "2": {"A", "C"}, "3": {"B", "C"}, "4": {"C"}}

Row = tuple[str, str, float, float, float]


def rows() -> list[Row]:
    out: list[Row] = [
        ("Effective Size", "Borgatti 1997 表 2，節點 G", 4.67, effective_size(BORGATTI, "G"), .005),
        ("Effective Size", "Borgatti 1997 表 3，節點 A", 2.50, effective_size(BORGATTI, "A"), .005),
        ("Efficiency", "Borgatti 1997 表 2，節點 G", .778, effective_size(BORGATTI, "G") / 6, .0005),
        ("Efficiency", "Borgatti 1997 表 3，節點 A", .625, effective_size(BORGATTI, "A") / 4, .0005)]
    out += [("Constraint", f"Yu 2017 表 1，節點 {k}", v, constraint(YU, k), .0001) for k, v in YU_SH.items()]
    out += [("ISH", f"Yu 2017 表 2，節點 {k}", v, ish(YU, k), .0001) for k, v in YU_ISH.items()]
    out += [("Constraint（全連）", f"E&B 2020 表 1，{n} 個對象", v[0], constraint(complete(n), "ego"), .0011) for n, v in EB20.items()]
    out += [("Constraint（影子）", f"E&B 2020 表 1，{n} 個對象", v[1], constraint(shadow(n), "ego"), .0011) for n, v in EB20.items()]
    out += [("Constraint", "Burt 2015 第 152 頁，5 人不相連（×100）", 20, 100 * constraint(graph(star(5)), "ego"), .5),
            ("Constraint", "Burt 2015 第 152 頁，5 人全相連（×100）", 65, 100 * constraint(complete(5), "ego"), .5),
            ("Constraint", "Burt 2015 第 152 頁，3 人全相連（×100）", 93, 100 * constraint(complete(3), "ego"), .5),
            ("Hierarchy", "Burt 2015 第 152 頁，3 人夥伴型（×100）", 7, 100 * hierarchy(shadow(3), "ego"), .5),
            ("Hierarchy", "Burt 2015 第 152 頁，5 人夥伴型（×100）", 25, 100 * hierarchy(shadow(5), "ego"), .5),
            ("Hierarchy", "Burt 2015 第 152 頁，10 人夥伴型（×100）", 50, 100 * hierarchy(shadow(10), "ego"), .5),
            ("Ego betweenness", "E&B 2005 第 34 頁", 3.5, sum(1 / n for n in holes(EB05, "1", local=True)), 1e-9),
            ("Ego betweenness", "Burt 2015 第 153 頁，5 人夥伴型", 3.0, sum(1 / n for n in holes(shadow(5), "ego", local=True)), 1e-9),
            ("P", "B&E 2026 稿本第 16 頁，8 個對象", 28, len(holes(graph(star(8)), "ego")), 0),
            ("P", "B&E 2026 稿本第 16 頁，多一個競爭者", 21, len(holes(shadow(8), "ego")), 0),
            ("PQe（Exclusive）", "B&E 2026 稿本第 16 頁，8 個對象", 28, sum(n == 1 for n in holes(graph(star(8)), "ego")), 0),
            ("PQe（Exclusive）", "B&E 2026 稿本第 16 頁，多一個競爭者", 0, sum(n == 1 for n in holes(shadow(8), "ego")), 0),
            ("Opsahl 封閉率", "Opsahl 稿本第 7 頁圖 3，直接算", .6, (lambda r: r[0] / r[1])(closed_four_paths(OPSAHL)), 1e-9),
            ("一般封閉率", "Opsahl 稿本第 7 頁圖 3，簡化後再算", .75, one_mode_closure(OPSAHL), 1e-9)]
    return out


def identities() -> None:
    """Slide 9's normalisation equals the paper's Eq. (5); slide 10's ES = 1 + 2P/k equals k - 2t/k."""
    for n in range(2, 200):
        for c in (1 / n, .1, .3, .7):
            assert math.isclose(normalised(c, n), eq5(c, n), abs_tol=1e-9), (n, c)
    for g in (BORGATTI, YU, EB05, shadow(9), complete(6)):
        for i in g:
            assert math.isclose(effective_size(g, i), 1 + 2 * len(holes(g, i)) / len(g[i])), i
            assert math.isclose(sum(c for c in dyadic(g, i).values()), constraint(g, i))


def main() -> None:
    identities()
    table = [(m, where, want, round(got, 4), abs(got - want) <= tol) for m, where, want, got, tol in rows()]
    for r in table:
        print("OK " if r[4] else "DIFF", *r[:4], sep=" | ")
    print(sum(r[4] for r in table), "/", len(table))
    if len(sys.argv) > 1:
        json.dump(table, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
