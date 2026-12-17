"""P4 lane descbetw: covariance_variance_attribution (decision R2-Q4).

Parity stated in advance: JS7 terms bit-identical to the JS_seven_binary_O1 plugin (same metrics_v2 port) and to
metrics_v2.score; window moments equal to an independent np.cov(ddof=0) block sum and to the native
build_js_covariance_audit convention to relative 1e-9; identity residual within 1e-12 + 1e-9 Var(C)."""
import json
import math
import random

import numpy as np
import pytest

import _p4_c1b_testutil as U
import _p4_descbetw_testutil as T

CV = U.plugin("covariance_variance_attribution")
JS = U.plugin("JS_seven_binary_O1")
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")


def _rows(g):
    rows = CV.graph_level(g, CV.PARAMETERS)
    assert all(set(r) == set(CV.OUTPUT_COLUMNS) for r in rows)
    return rows


def test_interface_graph_mode():
    import shb_plugin as plug

    m = plug.load_plugin(U.S / "methods" / "covariance_variance_attribution.py", U.S / "methods")
    assert plug.declared_layers(m) == ["assignee_projection", "CPC_subclass_projection", "CPC_group_projection", "citation_undirected__R1_sym_binary_or"]  # V3.4
    assert m.OUTPUT_COLUMNS[0] == "unit_id" and plug.unit_level(m) == "auto"
    assert m.PARAMETERS["ddof"] == 0 and m.PARAMETERS["grouping"] == {"D": ["t1", "t2", "t3"],
                                                                      "S": ["t4", "t5", "t6", "t7"]}
    est = plug.validated_estimate(m, U.one_mode_graph(U.random_adj(12, 0.4, random.Random(5))))
    assert est["est_seconds"] > 0
    with pytest.raises(ValueError):
        m.compute_chunk(U.one_mode_graph({0: set()}), [0], m.PARAMETERS)


def _manual(adj):
    """Hand recomputation from the JS_seven_binary_O1 plugin output."""
    g = U.one_mode_graph(adj)
    js = U.rows_all(JS, g)
    pop = [r for r in js if r["degree"] >= 2]
    if not pop:
        return None, js
    M = np.asarray([[r[t] for t in TERMS] for r in pop])
    Dv, Sv = M[:, :3].sum(axis=1), M[:, 3:].sum(axis=1)
    return {"n": len(pop), "var_D": Dv.var(), "var_S": Sv.var(), "two_cov": 2 * np.mean((Dv - Dv.mean()) * (Sv - Sv.mean())),
            "var_C": (Dv + Sv).var()}, js


def test_matches_js7_plugin_and_identity_random_graphs():
    rng = random.Random(20261209)
    for _ in range(40):
        adj = U.random_adj(rng.randint(3, 30), rng.choice([0.1, 0.3, 0.6]), rng)
        g = U.one_mode_graph(adj)
        rows = _rows(g)
        nodes, (w,) = rows[:-1], rows[-1:]
        exp, js = _manual(adj)
        for r, j in zip(nodes, js):
            assert r["node_id"] == j["node_id"] and r["degree"] == j["degree"]
            if r["degree"] >= 1:
                assert [r[t] for t in TERMS] == [j[t] for t in TERMS]                   # bit-identical terms
            assert r["in_population"] == (r["degree"] >= 2)
        if exp is None:
            assert w["n_analysed"] == 0 and w["shares_null_reason"] == "EMPTY_POPULATION"
            continue
        assert w["n_analysed"] == exp["n"]
        for key, e in (("var_D", exp["var_D"]), ("var_S", exp["var_S"]), ("two_cov_DS", exp["two_cov"]),
                       ("var_total_direct", exp["var_C"])):
            assert abs(w[key] - e) <= 1e-12 + 1e-9 * abs(e)
        assert w["identity_ok"] is True
        if w["var_total_direct"] > 0:
            assert math.isclose(w["share_D"] + w["share_S"] + w["share_two_cov"], 1.0, rel_tol=1e-9)
        res = CV.oracle(g, rows, CV.PARAMETERS)
        assert res["status"] == "PASS", res


def test_zero_variance_shares_null_and_exclusions():
    cyc = {i: {(i - 1) % 6, (i + 1) % 6} for i in range(6)}                              # regular: Var(C) = 0
    adj = {**cyc, 6: set(), 7: {8}, 8: {7}}
    g = U.one_mode_graph(adj)
    rows = _rows(g)
    w = rows[-1]
    assert w["var_total_direct"] == 0.0 and w["shares_null_reason"] == "TOTAL_VARIANCE_ZERO"
    assert w["share_D"] is None and w["share_S"] is None and w["share_two_cov"] is None
    assert (w["n_all_egos"], w["n_isolates"], w["n_degree1"], w["n_degree_ge2"], w["n_analysed"]) == (9, 1, 2, 6, 6)
    assert w["coverage_of_degree_ge2"] == 1.0 and math.isclose(w["coverage_of_all"], 6 / 9)
    reasons = {r["node_id"]: r["exclusion_reason"] for r in rows[:-1]}
    assert reasons[g["node_ids"][6]] == "DEGREE_0_ISOLATE" and reasons[g["node_ids"][7]] == "DEGREE_1"
    assert json.loads(w["term_covariance_matrix_json"]).__len__() == 7
    assert CV.oracle(g, rows, CV.PARAMETERS)["status"] == "PASS"
    assert len(w["parameter_sha256"]) == 64


def test_matches_native_covariance_audit_convention():
    import _p4_descbetw_common as D

    D.load_native("build_js_covariance_audit")                                            # hash-verified import
    rng = random.Random(4)
    adj = U.random_adj(40, 0.2, rng)
    rows = _rows(U.one_mode_graph(adj))
    pop = [r for r in rows[:-1] if r["in_population"]]
    M = np.cov(np.asarray([[r[t] for t in TERMS] for r in pop]), rowvar=False, ddof=0)    # audit: np.cov ddof=0
    w = rows[-1]
    assert abs(w["var_D"] - M[:3, :3].sum()) <= 1e-12 and abs(w["var_S"] - M[3:, 3:].sum()) <= 1e-12
    assert np.allclose(np.asarray(json.loads(w["term_covariance_matrix_json"])), M, rtol=0, atol=1e-15)


def test_oracle_detects_corruption(tmp_path):
    g = U.sidecar_one_mode(tmp_path / "g", U.random_adj(25, 0.3, random.Random(2)))
    assert CV.domain_check(g) == []
    rows = _rows(g)
    assert CV.oracle(g, rows, CV.PARAMETERS)["status"] == "PASS"
    for key, val in (("var_D", 1.0), ("n_analysed", 3)):
        bad = [dict(r) for r in rows]
        bad[-1][key] = val
        assert CV.oracle(g, bad, CV.PARAMETERS)["status"] == "FAIL"
    bad = [dict(r) for r in rows]
    i = next(k for k, r in enumerate(bad) if r["in_population"])
    bad[i]["t4"] += 1e-6
    assert CV.oracle(g, bad, CV.PARAMETERS)["status"] == "FAIL"
    inc = U.sidecar_two_mode(tmp_path / "inc", {"a": {1, 2}, "b": {2}})
    assert CV.domain_check(inc)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")


def test_real_window_cpc_subclass_2017():
    g = U.real_graph("CPC_subclass_projection", "year_2017")
    rows = _rows(g)
    res = CV.oracle(g, rows, CV.PARAMETERS)
    assert res["status"] == "PASS", res
    w = rows[-1]
    assert w["identity_ok"] and w["graph_fingerprint_sha256"]


def test_real_assignee_year_2016():
    g = T.assignee_graph("year_2016")
    rows = _rows(g)
    res = CV.oracle(g, rows, CV.PARAMETERS)
    assert res["status"] == "PASS", res
    assert rows[-1]["graph_fingerprint_sha256"]
