"""hierarchy plugin V3.2 candidate (anchor Burt 2015 p.152 per researcher decision R5-A4; Burt 1992 pp.70-71
UNVERIFIED_LOCAL).  Staged as p4_staging_v3_2/hierarchy/test_method_hierarchy.py; the orchestrator copies it
byte-identical to S/tests/test_method_hierarchy.py at the switch point.  Plugin under test: S/methods/hierarchy.py when
this file runs from S/tests and that plugin exists, else the staged p4_staging_v3_2/hierarchy/hierarchy.py.

Checks: harness interface; Burt (2015) Fig. 1 worked values (source numeric oracle); exhaustive labelled graphs n <= 6
against (a) a first-principles dense brute force of Burt's c_ij and H and (b) bit-exact metrics_v2.score; boundary
semantics (empty graph, isolates, degree 1, disconnected); oracle PASS on receipt-backed sidecars and FAIL on corrupted
rows; layer/weight domain refusals; real CPC_subclass year_2016 parity (skipped unless >= 9 GiB RAM is free).
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import sys

import pytest

_HERE = Path(__file__).resolve().parent
_S = _HERE.parent if _HERE.name == "tests" else _HERE.parents[1]
if str(_S / "tests") not in sys.path:
    sys.path.insert(0, str(_S / "tests"))
import _p4_c1b_testutil as U  # noqa: E402

INSTALLED = U.S / "methods" / "hierarchy.py"
STAGED = U.S / "p4_staging_v3_2" / "hierarchy" / "hierarchy.py"
PLUGIN = INSTALLED if (_HERE.name == "tests" and INSTALLED.is_file()) else STAGED


def _load():
    import shb_plugin as plug

    return plug.load_plugin(PLUGIN, U.S / "methods")


H = _load()


def assignee_graph(adj: dict) -> dict:
    """P0-core-shaped graph (no network_layer key -> assignee_projection)."""
    g = dict(U.one_mode_graph(adj))
    for key in ("network_layer", "graph_type"):
        g.pop(key)
    return g


def brute(adj: dict, i: int) -> tuple[float | None, float | None]:
    """First-principles Burt: p_xy = a_xy / sum_y a_xy; c_ij = (p_ij + sum_{q != i,j} p_iq p_qj)^2."""
    n = len(adj)
    A = [[1.0 if y in adj[x] else 0.0 for y in range(n)] for x in range(n)]
    P = [[(A[x][y] / sum(A[x])) if sum(A[x]) else 0.0 for y in range(n)] for x in range(n)]
    alters = sorted(adj[i])
    if not alters:
        return None, None
    c = [(P[i][j] + math.fsum(P[i][q] * P[q][j] for q in range(n) if q not in (i, j))) ** 2 for j in alters]
    total = math.fsum(c)
    k = len(alters)
    if k == 1:
        return None, total
    return math.fsum((v / total) * math.log(k * v / total) for v in c) / math.log(k), total


# ---------------------------------------------------------------------------------------------------- interface

def test_interface_layers_and_estimate():
    import shb_plugin as plug

    assert H.METHOD_ID == "hierarchy" and H.UNIT_LEVEL == "node"
    assert plug.declared_layers(H) == ["CPC_subclass_projection", "CPC_group_projection", "assignee_projection"]
    assert plug.declared_graph_type(H) == "one_mode_undirected"
    for layer in ("inventor_projection", "citation_directed", "CPC_patent_incidence", "assignee_patent_incidence"):
        assert plug.layer_domain_block(H, layer, "one_mode_undirected") is not None
    for path, sha in H.SOURCE["native_code_sha256"].items():
        assert U._sha(Path(path)) == sha
    assert "UNVERIFIED_LOCAL" in H.ANCHOR["primary_named_by_researcher"]
    assert H.PARAMETERS["decision_ref"] == "RESEARCHER_DECISIONS_P4.md R5-A4"
    assert H.PARAMETERS["burt1992_pp70_71_eq2_8_2_9"] == "UNVERIFIED_LOCAL"
    assert H.PARAMETERS["formula_anchor"].endswith(H.ANCHOR["author_restatement_pdf_sha256"])
    assert H.PARAMETERS["degree_one_semantics"] == "undefined_null_zero_over_zero"
    assert H.PARAMETERS["rounding_residue"] == "not_clamped_native_semantics"
    est = plug.validated_estimate(H, U.one_mode_graph(U.random_adj(12, 0.4, random.Random(5))))
    assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0


# ---------------------------------------------------------------------------------- Burt (2015) Fig. 1 (PDF p. 3)

def _fig1(kind: str, n: int) -> dict:
    """Ego 0 with contacts 1..n; contact 1 = 'A'.  broker: no alter ties; partner: A tied to all; clique: complete."""
    adj = {v: set() for v in range(n + 1)}
    for a in range(1, n + 1):
        adj[0].add(a)
        adj[a].add(0)
    for a in range(1, n + 1):
        for b in range(a + 1, n + 1):
            if kind == "clique" or (kind == "partner" and a == 1):
                adj[a].add(b)
                adj[b].add(a)
    return adj


FIG1 = {  # (kind, size): (hierarchy x 100, constraint x 100, contact constraints x 100 or None)
    ("broker", 3): (0, 33, [11, 11, 11]), ("partner", 3): (7, 84, [44, 20, 20]), ("clique", 3): (0, 93, [31, 31, 31]),
    ("broker", 5): (0, 20, [4] * 5), ("partner", 5): (25, 59, [36, 6, 6, 6, 6]), ("clique", 5): (0, 65, [13] * 5),
    ("broker", 10): (0, 10, None), ("partner", 10): (50, 41, None), ("clique", 10): (0, 36, None),
}


@pytest.mark.parametrize("key", sorted(FIG1))
def test_burt2015_fig1_worked_values(key):
    kind, size = key
    h100, c100, contacts = FIG1[key]
    adj = _fig1(kind, size)
    row = H.compute_chunk(assignee_graph(adj), [0], H.PARAMETERS)[0]
    assert round(100 * row["hierarchy"]) == h100
    assert round(100 * row["constraint_C"]) == c100
    if contacts is not None:
        import networkx as nx

        G = nx.Graph([(a, b) for a in adj for b in adj[a]])
        assert [round(100 * nx.local_constraint(G, 0, j)) for j in range(1, size + 1)] == contacts


# ---------------------------------------------------------------------------------------------- exhaustive n <= 6

def _check(adj: dict, native) -> None:
    rows = H.compute_chunk(assignee_graph(adj), list(range(len(adj))), H.PARAMETERS)
    gs = {i: set(adj[i]) for i in adj}
    for i, row in enumerate(rows):
        h_ref, c_ref = brute(adj, i)
        k = len(adj[i])
        assert row["degree"] == k
        assert row["hierarchy"] == native.score(gs, i)["hierarchy"]          # bit-exact native parity
        if h_ref is None:
            assert row["hierarchy"] is None
        else:
            assert abs(row["hierarchy"] - h_ref) <= 1e-12
        assert (row["constraint_C"] is None) == (c_ref is None)
        if c_ref is not None:
            assert abs(row["constraint_C"] - c_ref) <= 1e-12
        assert row["undefined_reason"] == {0: "ISOLATE_UNDEFINED", 1: "DEGREE_ONE_UNDEFINED_ZERO_OVER_ZERO"}.get(k)


def test_exhaustive_n_le_6_and_random_vs_bruteforce_and_native():
    import _p4_c1b_common as K

    native = K.load_native("metrics_v2")
    oracle_mod = U.lane_c1_oracle()
    count = 0
    for n in range(1, 7):
        for adj in oracle_mod.all_graphs(n):
            _check(adj, native)
            count += 1
    rng = random.Random(20261209)
    for _ in range(60):
        _check(U.random_adj(rng.randint(7, 15), rng.choice([0.15, 0.4, 0.8]), rng), native)
    assert count == 33867


def test_boundaries_empty_isolate_degree_one_disconnected_star():
    empty = assignee_graph({})
    assert H.domain_check(empty) == [] and H.compute_chunk(empty, [], H.PARAMETERS) == []
    adj = {0: {1, 2, 3}, 1: {0}, 2: {0}, 3: {0}, 4: set(), 5: {6}, 6: {5}}
    rows = H.compute_chunk(assignee_graph(adj), list(range(7)), H.PARAMETERS)
    assert abs(rows[0]["hierarchy"]) <= 1e-15 and rows[0]["undefined_reason"] is None        # star: no concentration
    assert rows[4] == {"node_id": "n004", "degree": 0, "hierarchy": None, "constraint_C": None,
                       "undefined_reason": "ISOLATE_UNDEFINED"}
    for i in (1, 2, 3, 5, 6):
        assert rows[i]["hierarchy"] is None and rows[i]["undefined_reason"] == "DEGREE_ONE_UNDEFINED_ZERO_OVER_ZERO"
        assert rows[i]["constraint_C"] == 1.0                                                   # c = (1/1)^2
    with pytest.raises(ValueError):
        H.compute_chunk(assignee_graph(adj), [0], {**H.PARAMETERS, "formula_version": "other"})


# --------------------------------------------------------------------------------------------- oracle and domain

def test_oracle_pass_on_sidecars_and_assignee_and_fail_on_corruption(tmp_path):
    rng = random.Random(17)
    for idx in range(30):
        adj = U.random_adj(rng.randint(2, 18), rng.choice([0.1, 0.35, 0.8]), rng)
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", adj, layer=rng.choice(["CPC_subclass_projection", "CPC_group_projection"]))
        assert H.domain_check(g) == []
        rows = H.compute_chunk(g, list(range(g["node_count"])), H.PARAMETERS)
        res = H.oracle(g, rows, H.PARAMETERS)
        assert res["status"] == "PASS", res
    g = assignee_graph(_fig1("partner", 5) | {6: set()})
    rows = H.compute_chunk(g, list(range(g["node_count"])), H.PARAMETERS)
    assert H.oracle(g, rows, H.PARAMETERS)["status"] == "PASS"
    bad = [dict(r) for r in rows]
    bad[0]["hierarchy"] += 1e-9
    assert H.oracle(g, bad, H.PARAMETERS)["status"] == "FAIL"
    bad = [dict(r) for r in rows]
    bad[6]["undefined_reason"] = None
    assert H.oracle(g, bad, H.PARAMETERS)["status"] == "FAIL"
    bad = [dict(r) for r in rows]
    bad[1]["hierarchy"] = 0.0                                   # degree-1 null must not become a zero
    assert H.oracle(g, bad, H.PARAMETERS)["status"] == "FAIL"


def test_domain_refusals(tmp_path):
    inv = U.sidecar_one_mode(tmp_path / "inv", {0: {1}, 1: {0}}, layer="inventor_projection")
    assert H.domain_check(inv)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")
    weighted = {**assignee_graph({0: {1}, 1: {0}}), "weights": ((1.0,), (1.0,))}
    assert any("WEIGHTS" in f for f in H.domain_check(weighted))


def test_determinism():
    g = assignee_graph(U.random_adj(20, 0.3, random.Random(2)))
    a = H.compute_chunk(g, list(range(20)), H.PARAMETERS)
    assert U.serialize(a) == U.serialize(H.compute_chunk(g, list(range(20)), H.PARAMETERS))


def test_real_window_cpc_subclass_2016_parity():
    import psutil

    if psutil.virtual_memory().available < 9 * (1 << 30):
        pytest.skip("machine-safety rule: real-data runs need >= 9 GiB available RAM")
    g = U.real_graph("CPC_subclass_projection", "year_2016")
    assert H.domain_check(g) == []
    rows = H.compute_chunk(g, list(range(g["node_count"])), H.PARAMETERS)
    res = H.oracle(g, rows, H.PARAMETERS)
    assert res["status"] == "PASS", res
    assert res["details"]["native_parity_checked"] > 0
