"""Numbers printed in the original papers, recomputed with the study's own code. Source page beside each value."""
from __future__ import annotations

import pytest

from patent_holes.ego_measures import ego_table

from .helpers import Edges, complete, network, shadow, star

BORGATTI = [tuple(x) for x in ("AB", "AE", "AF", "AG", "BD", "BG", "CG", "DG", "EG", "FG")]
YU = [("1", "10"), ("1", "4"), ("2", "4"), ("3", "4"), ("4", "5"), ("5", "10"), ("5", "6"), ("6", "10"), ("6", "7"), ("7", "8"), ("7", "9")]
YU_CONSTRAINT = dict(zip(map(str, range(1, 11)), (.5, 1, 1, .25, .5062, .5062, .3333, 1, 1, .5062)))
YU_ISH = dict(zip(map(str, range(1, 11)), (.5041, 1, 1, .2552, .4956, .5069, .3469, 1, 1, .5236)))
EB05 = [("1", "2"), ("1", "3"), ("1", "4"), ("1", "5"), ("2", "3"), ("3", "4")]
EB20 = {2: (1.125, 1.125), 3: (.926, .840), 4: (.766, .684), 5: (.648, .590), 6: (.560, .529), 7: (.493, .486), 8: (.439, .455), 9: (.396, .431), 10: (.361, .411)}

CASES = [
    ("Borgatti 1997 table 2", BORGATTI, "G", "effective_size", 4.67, .005), ("Borgatti 1997 table 3", BORGATTI, "A", "effective_size", 2.50, .005),
    ("Borgatti 1997 table 2", BORGATTI, "G", "efficiency", .778, .0005), ("Borgatti 1997 table 3", BORGATTI, "A", "efficiency", .625, .0005),
    *(("Yu 2017 table 1", YU, k, "constraint", v, .0001) for k, v in YU_CONSTRAINT.items()),
    *(("Yu 2017 table 2", YU, k, "ISH", v, .0001) for k, v in YU_ISH.items()),
    *((f"Everett & Borgatti 2020 table 1, clique {n}", complete(n), "ego", "constraint", v[0], .0011) for n, v in EB20.items()),
    *((f"Everett & Borgatti 2020 table 1, shadow {n}", shadow(n), "ego", "constraint", v[1], .0011) for n, v in EB20.items()),
    ("Burt 2015 p.152", star(5), "ego", "constraint", .20, .005), ("Burt 2015 p.152", complete(5), "ego", "constraint", .65, .005),
    ("Burt 2015 p.152", complete(3), "ego", "constraint", .93, .005), ("Burt 2015 p.152", shadow(3), "ego", "hierarchy", .07, .005),
    ("Burt 2015 p.152", shadow(5), "ego", "hierarchy", .25, .005), ("Burt 2015 p.152", shadow(10), "ego", "hierarchy", .50, .005),
    ("Everett & Borgatti 2005 p.34", EB05, "1", "ego_betweenness", 3.5, 1e-9), ("Burt 2015 p.153", shadow(5), "ego", "ego_betweenness", 3.0, 1e-9),
    ("Borgatti & Everett 2026 p.16", star(8), "ego", "P", 28, 0), ("Borgatti & Everett 2026 p.16", shadow(8), "ego", "P", 21, 0),
    ("Borgatti & Everett 2026 p.16", star(8), "ego", "exclusive_holes", 28, 0), ("Borgatti & Everett 2026 p.16", shadow(8), "ego", "exclusive_holes", 0, 0),
]


@pytest.mark.parametrize(("source", "edges", "node", "measure", "printed", "rounding"), CASES)
def test_printed_value(source: str, edges: Edges, node: str, measure: str, printed: float, rounding: float) -> None:
    value = ego_table(network(edges)).set_index("node_id").loc[node, measure]
    assert value == pytest.approx(printed, abs=max(rounding, 1e-12)), source
